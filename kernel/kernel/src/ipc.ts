// kernel/src/ipc.ts
// Sidecar IPC transport (gap 5, plan §3d) — the MessageBus seam.
//
// The bus is in-process; the two Python engines are not. This transport
// carries KernelMessage envelopes between them and the kernel over a
// Unix socket (preferred) or loopback TCP, as newline-delimited JSON
// (NDJSON, one frame per line). Both engines are PEER remote module
// hosts — `wanees-main` (nanoMuse loop) and `wanees-hermes` (Hermes
// delegate) — each registers with its provides/emits/subscribes and each
// emits events. There is no one-way hierarchy here: the delegate is a
// full turn loop that emits progress/done events, never a dumb function
// call, and the bus carries those events the same way it carries the
// main loop's.
//
// Frame protocol (client -> server):
//   {"type":"register","moduleId":"wanees-main","provides":[...],
//    "emits":[...],"subscribes":[...],"tools":[{name,description,moduleId,inputSchema}?]}
//   {"type":"publish","message":{KernelMessage}}   // event | request | response
// Server -> client:
//   {"type":"registered","moduleId":"..."}          // register accepted
//   {"type":"message","message":{KernelMessage}}   // a bus message for this host
//   {"type":"error","code":"...","message":"..."}  // register/publish rejected
//
// Routing rules:
// - A remote host's publish is ingested onto the local bus with its own
//   id/at preserved, so traces match across processes.
// - Every bus message is forwarded to each remote host subscribed to its
//   topic — except the host it came from. `to` is honoured by the
//   receiving host (it replies only to messages addressed to it).
// - Request/response is for SHORT calls only (default timeout 5 s, the
//   bus default). A remote request's replyTo topic is tracked by
//   correlationId and the response is forwarded to the waiting host.
//   Turns, approvals and delegations are EVENTS, never requests — a turn
//   runs minutes, a card waits up to an hour, a delegation runs up to
//   its task timeout, all far past any request timeout.
// - A duplicate tool name from a remote host is rejected (error frame +
//   connection closed); the ToolRegistry is the single source of truth.

import { createServer } from "node:net";
import type { Server, Socket } from "node:net";
import { existsSync, unlinkSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { KernelError, ValidationError } from "./errors.ts";
import type { Logger, MessageBus, ToolDefinition } from "./types.ts";
import type { ToolRegistry } from "./tools.ts";

export interface IpcTransportOptions {
  bus: MessageBus;
  logger: Logger;
  // Unix socket path (preferred). When set, tcp is not used.
  socketPath?: string;
  // Loopback-TCP fallback: host must stay loopback.
  tcpHost?: string;
  tcpPort?: number;
  tools?: ToolRegistry;
  // Max bytes per NDJSON line (default 10 MB).
  maxLineBytes?: number;
}

interface RemoteHost {
  moduleId: string;
  provides: Array<string>;
  emits: Array<string>;
  subscribes: Array<string>;
  socket: Socket;
  buffer: string;
  registered: boolean;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export class IpcTransport {
  bus: MessageBus;
  logger: Logger;
  socketPath?: string;
  tcpHost: string;
  tcpPort: number;
  tools?: ToolRegistry;
  maxLineBytes: number;
  server?: Server;
  hosts: Map<string, RemoteHost>;
  pendingReplies: Map<string, string>; // correlationId -> waiting moduleId
  unsubscribeAll?: () => void;

  constructor(options: IpcTransportOptions) {
    this.bus = options.bus;
    this.logger = options.logger;
    this.socketPath = options.socketPath;
    this.tcpHost = options.tcpHost ?? "127.0.0.1";
    this.tcpPort = options.tcpPort ?? 3102;
    this.tools = options.tools;
    this.maxLineBytes = options.maxLineBytes ?? 10 * 1024 * 1024;
    this.hosts = new Map();
    this.pendingReplies = new Map();
  }

  listenAddress(): string {
    return this.socketPath ? `unix:${this.socketPath}` : `tcp://${this.tcpHost}:${this.tcpPort}`;
  }

  listHosts(): Array<{ moduleId: string; subscribes: Array<string>; emits: Array<string> }> {
    return Array.from(this.hosts.values(), (host) => ({
      moduleId: host.moduleId,
      subscribes: [...host.subscribes],
      emits: [...host.emits],
    }));
  }

  async start(): Promise<void> {
    if (this.server) throw new KernelError("INTERNAL_ERROR", "IPC transport is already running");
    // Route every bus message out to subscribed remote hosts.
    this.unsubscribeAll = this.bus.subscribeAll((message) => {
      for (const host of this.hosts.values()) {
        if (!host.registered) continue;
        if (message.from === host.moduleId) continue; // never echo back to sender
        const isReply =
          message.correlationId !== undefined &&
          this.pendingReplies.get(message.correlationId) === host.moduleId;
        if (!isReply && !host.subscribes.includes(message.topic)) continue;
        this.send(host, { type: "message", message });
      }
    });
    const server = createServer((socket) => this.onConnection(socket));
    this.server = server;
    await new Promise<void>((resolve, reject) => {
      server.once("error", reject);
      if (this.socketPath) {
        if (existsSync(this.socketPath)) unlinkSync(this.socketPath);
        server.listen(this.socketPath, () => {
          server.removeListener("error", reject);
          this.logger.info(`IPC listening on unix:${this.socketPath}`);
          resolve();
        });
      } else {
        server.listen(this.tcpPort, this.tcpHost, () => {
          server.removeListener("error", reject);
          this.logger.info(`IPC listening on tcp://${this.tcpHost}:${this.tcpPort}`);
          resolve();
        });
      }
    });
  }

  async stop(): Promise<void> {
    if (this.unsubscribeAll) {
      this.unsubscribeAll();
      this.unsubscribeAll = undefined;
    }
    for (const host of this.hosts.values()) {
      try {
        host.socket.destroy();
      } catch {
        // Best-effort shutdown.
      }
    }
    this.hosts.clear();
    this.pendingReplies.clear();
    const server = this.server;
    this.server = undefined;
    if (!server) return;
    await new Promise<void>((resolve) => {
      server.close(() => resolve());
    });
    if (this.socketPath && existsSync(this.socketPath)) {
      try {
        unlinkSync(this.socketPath);
      } catch {
        // Socket file already gone.
      }
    }
  }

  send(host: RemoteHost, frame: unknown): void {
    try {
      host.socket.write(`${JSON.stringify(frame)}\n`, "utf-8");
    } catch (err) {
      this.logger.error(`IPC send to "${host.moduleId}" failed`, {
        error: err instanceof Error ? err.message : String(err),
      });
    }
  }

  sendError(socket: Socket, code: string, message: string): void {
    try {
      socket.write(`${JSON.stringify({ type: "error", code, message })}\n`, "utf-8");
    } catch {
      // Socket already gone.
    }
  }

  onConnection(socket: Socket): void {
    const host: RemoteHost = {
      moduleId: "",
      provides: [],
      emits: [],
      subscribes: [],
      socket,
      buffer: "",
      registered: false,
    };
    socket.setEncoding("utf-8");
    socket.on("data", (chunk: string) => {
      host.buffer += chunk;
      if (host.buffer.length > this.maxLineBytes + 1024) {
        this.sendError(socket, "VALIDATION_ERROR", "Frame exceeds maximum size");
        socket.destroy();
        return;
      }
      let newline = host.buffer.indexOf("\n");
      while (newline >= 0) {
        const line = host.buffer.slice(0, newline).trim();
        host.buffer = host.buffer.slice(newline + 1);
        if (line.length > 0) this.onFrame(host, line);
        if (socket.destroyed) return;
        newline = host.buffer.indexOf("\n");
      }
    });
    socket.on("close", () => this.onDisconnect(host));
    socket.on("error", (err) => {
      this.logger.error("IPC socket error", { error: err.message });
    });
  }

  onDisconnect(host: RemoteHost): void {
    if (!host.registered) return;
    this.hosts.delete(host.moduleId);
    if (this.tools) this.tools.removeModule(host.moduleId);
    this.logger.info(`IPC host left: ${host.moduleId}`);
    this.bus.publish("ipc.host-left", { moduleId: host.moduleId }, { from: "kernel" });
  }

  onFrame(host: RemoteHost, line: string): void {
    let frame: unknown;
    try {
      frame = JSON.parse(line) as unknown;
    } catch {
      this.sendError(host.socket, "VALIDATION_ERROR", "Frame is not valid JSON");
      return;
    }
    if (!isRecord(frame) || typeof frame.type !== "string") {
      this.sendError(host.socket, "VALIDATION_ERROR", "Frame must be an object with a string \"type\"");
      return;
    }
    try {
      if (frame.type === "register") this.onRegister(host, frame);
      else if (frame.type === "publish") this.onPublish(host, frame);
      else this.sendError(host.socket, "VALIDATION_ERROR", `Unknown frame type "${frame.type}"`);
    } catch (err) {
      const code = err instanceof KernelError ? err.code : "VALIDATION_ERROR";
      this.sendError(host.socket, code, err instanceof Error ? err.message : String(err));
      // A rejected registration (e.g. duplicate tool) is fatal to the
      // connection: the host must fix its manifest and reconnect.
      if (frame.type === "register") host.socket.destroy();
    }
  }

  onRegister(host: RemoteHost, frame: Record<string, unknown>): void {
    if (host.registered) {
      throw new ValidationError("Host is already registered");
    }
    const moduleId = frame.moduleId;
    if (typeof moduleId !== "string" || !/^[a-z0-9][a-z0-9-]*$/.test(moduleId)) {
      throw new ValidationError("register.moduleId must be a lowercase kebab-case string");
    }
    if (this.hosts.has(moduleId)) {
      throw new KernelError("MODULE_ALREADY_REGISTERED", `Remote host "${moduleId}" is already connected`, {
        details: { id: moduleId },
      });
    }
    for (const key of ["provides", "emits", "subscribes"] as const) {
      const list = frame[key];
      if (!Array.isArray(list) || list.some((item) => typeof item !== "string")) {
        throw new ValidationError(`register.${key} must be an array of strings`);
      }
    }
    const tools = frame.tools ?? [];
    if (!Array.isArray(tools)) {
      throw new ValidationError("register.tools must be an array");
    }
    // Tools register (and duplicate-check) BEFORE the host is accepted,
    // so a collision can never leave a half-registered host behind.
    if (this.tools) {
      for (const raw of tools) {
        if (!isRecord(raw)) throw new ValidationError("register.tools entries must be objects");
        this.tools.register(raw as unknown as ToolDefinition);
      }
    }
    host.moduleId = moduleId;
    host.provides = [...(frame.provides as Array<string>)];
    host.emits = [...(frame.emits as Array<string>)];
    host.subscribes = [...(frame.subscribes as Array<string>)];
    host.registered = true;
    this.hosts.set(moduleId, host);
    this.logger.info(`IPC host joined: ${moduleId}`);
    this.send(host, { type: "registered", moduleId });
    this.bus.publish("ipc.host-joined", { moduleId }, { from: "kernel" });
  }

  onPublish(host: RemoteHost, frame: Record<string, unknown>): void {
    if (!host.registered) {
      throw new ValidationError("Host must register before publishing");
    }
    const message = frame.message;
    if (!isRecord(message) || typeof message.topic !== "string" || message.topic.length === 0) {
      throw new ValidationError("publish.message must be a KernelMessage with a non-empty topic");
    }
    if (message.from !== host.moduleId) {
      throw new ValidationError(
        `publish.message.from "${String(message.from)}" does not match registered host "${host.moduleId}"`,
      );
    }
    const kind = message.kind;
    if (kind !== "event" && kind !== "request" && kind !== "response") {
      throw new ValidationError(`publish.message.kind must be event|request|response, got "${String(kind)}"`);
    }
    if (kind === "request" && typeof message.correlationId === "string") {
      // Track the waiter so the response finds its way back.
      this.pendingReplies.set(message.correlationId, host.moduleId);
      // A stale entry must not route a late response forever.
      setTimeout(() => {
        this.pendingReplies.delete(message.correlationId as string);
      }, 30_000).unref();
    }
    this.bus.ingest({
      id: typeof message.id === "string" ? message.id : randomUUID(),
      topic: message.topic,
      from: host.moduleId,
      to: typeof message.to === "string" ? message.to : undefined,
      kind,
      correlationId: typeof message.correlationId === "string" ? message.correlationId : undefined,
      replyTo: typeof message.replyTo === "string" ? message.replyTo : undefined,
      at: typeof message.at === "string" ? message.at : new Date().toISOString(),
      payload: message.payload ?? null,
    });
  }
}
