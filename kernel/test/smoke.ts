// kernel/test/smoke.ts
// Smoke test for the kernel skeleton + slice-0 plumbing. Run with plain
// Node (no build, no deps):
//   node kernel/test/smoke.ts
//
// Proves: registration, duplicate/unknown errors, start -> running, one
// module reaching the other through the bus only (including
// request/response), stop -> stopped; plus slice 0:
//   (1) tool registry rejects duplicate <module>.<verb> names;
//   (2) /health and /modules require a bearer token;
//   (3) a hung module start times out instead of blocking forever;
//   (4) the event log is bounded in memory, persisted as JSONL, and
//       replayed on restart;
//   (5) the IPC transport carries envelopes between two remote hosts
//       (event both ways + short request/response) and rejects a
//       duplicate tool from a remote host;
//   (6) provider liveness reports key presence (names only) + reachability.

import assert from "node:assert/strict";
import { connect } from "node:net";
import type { Socket } from "node:net";
import { readFileSync, unlinkSync } from "node:fs";
import { InProcessBus } from "../src/bus.ts";
import { resolveConfig } from "../src/config.ts";
import { KernelError } from "../src/errors.ts";
import { PersistentEventLog } from "../src/eventlog.ts";
import { IpcTransport } from "../src/ipc.ts";
import { probeProviders } from "../src/liveness.ts";
import { ModuleRegistry } from "../src/registry.ts";
import { createKernelServer } from "../src/server.ts";
import { ToolRegistry } from "../src/tools.ts";
import type { KernelMessage, Logger, ModuleManifest } from "../src/types.ts";

const logger: Logger = {
  debug: () => {},
  info: () => {},
  warn: (message) => {
    console.warn(message);
  },
  error: (message) => {
    console.error(message);
  },
};

// --- Minimal NDJSON client for the IPC transport test -------------------
class TestClient {
  socket: Socket;
  buffer = "";
  frames: Array<Record<string, unknown>> = [];
  closed = false;
  onMessage?: (message: KernelMessage) => void;

  constructor(socketPath: string) {
    this.socket = connect(socketPath);
    this.socket.setEncoding("utf-8");
    this.socket.on("data", (chunk: string) => {
      this.buffer += chunk;
      let newline = this.buffer.indexOf("\n");
      while (newline >= 0) {
        const line = this.buffer.slice(0, newline).trim();
        this.buffer = this.buffer.slice(newline + 1);
        if (line.length > 0) {
          const frame = JSON.parse(line) as Record<string, unknown>;
          this.frames.push(frame);
          if (frame.type === "message" && this.onMessage) {
            this.onMessage(frame.message as KernelMessage);
          }
        }
        newline = this.buffer.indexOf("\n");
      }
    });
    this.socket.on("close", () => {
      this.closed = true;
    });
  }

  send(frame: unknown): void {
    this.socket.write(`${JSON.stringify(frame)}\n`, "utf-8");
  }

  async waitFor(predicate: (frame: Record<string, unknown>) => boolean, timeoutMs = 3000): Promise<Record<string, unknown>> {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      const found = this.frames.find(predicate);
      if (found) return found;
      await new Promise((resolve) => setTimeout(resolve, 10));
    }
    throw new Error(`timed out waiting for frame (got ${JSON.stringify(this.frames)})`);
  }

  async waitClosed(timeoutMs = 3000): Promise<void> {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (this.closed) return;
      await new Promise((resolve) => setTimeout(resolve, 10));
    }
    throw new Error("timed out waiting for socket close");
  }

  close(): void {
    this.socket.destroy();
  }
}

async function main(): Promise<void> {
  const bus = new InProcessBus(logger);
  const config = resolveConfig();
  const registry = new ModuleRegistry(bus, config, logger);

  const received: Array<KernelMessage> = [];

  const pingManifest: ModuleManifest = {
    id: "stub-ping",
    version: "0.1.0",
    provides: ["ping"],
    emits: ["ping"],
    subscribes: [],
  };
  const pongManifest: ModuleManifest = {
    id: "stub-pong",
    version: "0.1.0",
    provides: [],
    emits: [],
    subscribes: ["ping"],
  };

  registry.register(pingManifest, () => ({ start: () => {}, stop: () => {} }));
  registry.register(pongManifest, (context) => ({
    start: () => {
      context.bus.subscribe("ping", (message) => {
        received.push(message);
      });
    },
    stop: () => {},
  }));

  // Duplicate registration is an error.
  assert.throws(() => {
    registry.register(pingManifest, () => ({}));
  }, KernelError);
  // Starting an unknown module is an error.
  await assert.rejects(registry.start("no-such-module"), KernelError);

  await registry.start("stub-ping");
  await registry.start("stub-pong");
  assert.equal(registry.state("stub-ping"), "running");
  assert.equal(registry.state("stub-pong"), "running");

  // One module talks to the other only through the bus.
  bus.publish("ping", { hello: "world" }, { from: "stub-ping" });
  assert.equal(received.length, 1);
  assert.equal(received[0].topic, "ping");
  assert.equal(received[0].from, "stub-ping");
  assert.deepEqual(received[0].payload, { hello: "world" });
  assert.equal(
    bus.eventLog().some((entry) => entry.message.topic === "ping"),
    true,
  );

  // Request/response over the same bus, with a correlation id.
  bus.subscribe("echo", (message) => {
    bus.respond(message, { echo: message.payload });
  });
  const reply = await bus.request("echo", "hello", { from: "stub-ping", timeoutMs: 1000 });
  assert.deepEqual(reply, { echo: "hello" });

  await registry.stop("stub-ping");
  await registry.stop("stub-pong");
  assert.equal(registry.state("stub-ping"), "stopped");
  assert.equal(registry.state("stub-pong"), "stopped");
  assert.equal(registry.health("stub-pong").healthy, false);

  console.log("smoke: base ok (2 stub modules, bus delivery + request/response proven, both stopped)");

  // --- (1) Tool registry: duplicate <module>.<verb> rejected -----------
  const tools = new ToolRegistry();
  tools.register({ name: "stub-ping.ping", description: "ping", moduleId: "stub-ping", inputSchema: {} });
  assert.throws(
    () => tools.register({ name: "stub-ping.ping", description: "again", moduleId: "stub-ping", inputSchema: {} }),
    (err: unknown) => err instanceof KernelError && err.code === "MODULE_ALREADY_REGISTERED",
  );
  // Same verb under a different module is a different tool — allowed.
  tools.register({ name: "stub-pong.ping", description: "ping", moduleId: "stub-pong", inputSchema: {} });
  // Malformed names and wrong-module prefixes are rejected.
  assert.throws(() => tools.register({ name: "ping", description: "x", moduleId: "stub-ping", inputSchema: {} }), KernelError);
  assert.throws(
    () => tools.register({ name: "stub-pong.ping", description: "x", moduleId: "stub-ping", inputSchema: {} }),
    KernelError,
  );
  // A module that declares a duplicate tool fails to start. The real
  // duplicate case under the <module>.<verb> prefix rule is a
  // re-register (restart) of the same module id while its old tools are
  // still in the table — so pre-register the tool, then start it.
  registry.register(
    { id: "stub-dup", version: "0.1.0", provides: ["stub-dup.echo"], emits: [], subscribes: [] },
    () => ({
      tools: [{ name: "stub-dup.echo", description: "echo", moduleId: "stub-dup", inputSchema: {} }],
    }),
  );
  registry.tools.register({ name: "stub-dup.echo", description: "echo", moduleId: "stub-dup", inputSchema: {} });
  await assert.rejects(registry.start("stub-dup"), KernelError);
  assert.equal(registry.state("stub-dup"), "failed");
  console.log("smoke: (1) tool registry ok (duplicate rejected, same verb under another module allowed)");

  // --- (3) Start timeout: a hung module cannot block the caller --------
  registry.register(
    { id: "stub-hung", version: "0.1.0", provides: [], emits: [], subscribes: [] },
    () => ({ start: () => new Promise<void>(() => {}) }),
  );
  await assert.rejects(registry.start("stub-hung", 50), (err: unknown) => {
    return err instanceof KernelError && err.code === "REQUEST_TIMEOUT";
  });
  assert.equal(registry.state("stub-hung"), "failed");
  console.log("smoke: (3) start timeout ok (hung module failed after 50ms, caller unblocked)");

  // --- (4) Bounded, persisted event log + replay ------------------------
  const logPath = `/dev/shm/wanees-smoke-events-${process.pid}.jsonl`;
  const persistent = new PersistentEventLog({ filePath: logPath, maxInMemory: 3 });
  const bus2 = new InProcessBus(logger, { maxInMemoryEvents: 3, eventLog: persistent });
  for (let i = 0; i < 5; i++) bus2.publish("test.n", { i }, { from: "smoke" });
  assert.equal(bus2.eventLog().length, 3, "in-memory ring is bounded to 3");
  assert.deepEqual(bus2.eventLog()[0].message.payload, { i: 2 }, "ring keeps the newest entries");
  assert.equal(persistent.failedWrites, 0, "all 5 events persisted");
  const lines = readFileSync(logPath, "utf-8").trim().split("\n");
  assert.equal(lines.length, 5, "JSONL file holds all 5 events");
  // A fresh bus on the same file replays the tail on restart.
  const bus3 = new InProcessBus(logger, { eventLog: new PersistentEventLog({ filePath: logPath }) });
  assert.equal(bus3.eventLog().length, 5, "restart replays all persisted events");
  assert.deepEqual(bus3.eventLog()[4].message.payload, { i: 4 });
  const after = bus3.publish("test.n", { i: 5 }, { from: "smoke" });
  assert.equal(bus3.eventLog()[5].seq, 5, "sequence continues across restart, no reuse");
  assert.equal(after.topic, "test.n");
  unlinkSync(logPath);
  console.log("smoke: (4) persisted event log ok (ring bounded to 3, 5/5 JSONL, replay + seq continuity)");

  // --- (2) Auth on /health and /modules ----------------------------------
  const serverConfig = { ...resolveConfig(), server: { host: "127.0.0.1", port: 0 } };
  const server = createKernelServer({
    registry,
    bus,
    config: serverConfig,
    logger,
    authToken: "smoke-test-token-0123456789",
  });
  await server.start();
  const base = `http://127.0.0.1:${server.port()}`;
  const noAuth = await fetch(`${base}/health`);
  assert.equal(noAuth.status, 401, "no token -> 401");
  const wrongAuth = await fetch(`${base}/health`, { headers: { Authorization: "Bearer nope" } });
  assert.equal(wrongAuth.status, 401, "wrong token -> 401");
  const health = await fetch(`${base}/health`, {
    headers: { Authorization: "Bearer smoke-test-token-0123456789" },
  });
  assert.equal(health.status, 200, "right token -> 200");
  const healthBody = (await health.json()) as { status: string; providers: unknown[] };
  assert.equal(healthBody.status, "ok");
  assert.ok(Array.isArray(healthBody.providers));
  const modulesRes = await fetch(`${base}/modules`, {
    headers: { Authorization: "Bearer smoke-test-token-0123456789" },
  });
  assert.equal(modulesRes.status, 200);
  const modulesBody = (await modulesRes.json()) as { modules: unknown[] };
  assert.ok(Array.isArray(modulesBody.modules));
  // No token at all -> the server refuses to boot.
  assert.throws(
    () => createKernelServer({ registry, bus, config: serverConfig, logger, authToken: "" }),
    KernelError,
  );
  await server.stop();
  console.log("smoke: (2) auth ok (/health + /modules 401 without token, 200 with it, no-token boot refused)");

  // --- (5) IPC transport: two remote hosts, events + request/response ---
  const socketPath = `/dev/shm/wanees-smoke-ipc-${process.pid}.sock`;
  const ipcBus = new InProcessBus(logger);
  const ipcTools = new ToolRegistry();
  const ipc = new IpcTransport({ bus: ipcBus, logger, socketPath, tools: ipcTools });
  await ipc.start();
  const peerA = new TestClient(socketPath);
  const peerB = new TestClient(socketPath);
  peerA.send({
    type: "register",
    moduleId: "peer-a",
    provides: ["peer-a.echo"],
    emits: ["peer.ping"],
    subscribes: ["peer.pong"],
    tools: [{ name: "peer-a.echo", description: "echo", moduleId: "peer-a", inputSchema: {} }],
  });
  peerB.send({
    type: "register",
    moduleId: "peer-b",
    provides: ["peer-b.echo"],
    emits: ["peer.pong"],
    subscribes: ["peer.ping", "echo"],
    tools: [{ name: "peer-b.echo", description: "echo", moduleId: "peer-b", inputSchema: {} }],
  });
  await peerA.waitFor((f) => f.type === "registered");
  await peerB.waitFor((f) => f.type === "registered");
  assert.equal(ipc.listHosts().length, 2);
  // Event peer-a -> peer-b (and the reverse direction too).
  peerB.onMessage = (message) => {
    if (message.topic === "echo" && message.kind === "request" && message.replyTo) {
      peerB.send({
        type: "publish",
        message: {
          id: `resp-${message.correlationId}`,
          topic: message.replyTo,
          from: "peer-b",
          kind: "response",
          correlationId: message.correlationId,
          at: new Date().toISOString(),
          payload: { echo: message.payload },
        },
      });
    }
    if (message.topic === "peer.ping" && message.to === "peer-b") {
      peerB.send({
        type: "publish",
        message: {
          id: `pong-${message.id}`,
          topic: "peer.pong",
          from: "peer-b",
          to: "peer-a",
          kind: "event",
          at: new Date().toISOString(),
          payload: { pingId: (message.payload as { pingId: string }).pingId },
        },
      });
    }
  };
  peerA.send({
    type: "publish",
    message: {
      id: "ping-1",
      topic: "peer.ping",
      from: "peer-a",
      to: "peer-b",
      kind: "event",
      at: new Date().toISOString(),
      payload: { pingId: "ping-1" },
    },
  });
  const pong = await peerA.waitFor(
    (f) => f.type === "message" && (f.message as KernelMessage).topic === "peer.pong",
  );
  assert.equal(((pong.message as KernelMessage).payload as { pingId: string }).pingId, "ping-1");
  // Short request/response: kernel -> peer-b -> kernel.
  const echoReply = await ipcBus.request<{ echo: unknown }>(
    "echo",
    { hello: "world" },
    { from: "kernel", timeoutMs: 2000 },
  );
  assert.deepEqual(echoReply, { echo: { hello: "world" } });
  // A third host trying to claim another module's tool name is rejected
  // + disconnected. (Under the <module>.<verb> prefix rule the
  // rejection is VALIDATION_ERROR — a host cannot even name another
  // module's tool; the duplicate-name rejection itself is proven at
  // the registry level in (1), and a same-id reconnect is rejected as
  // MODULE_ALREADY_REGISTERED by the already-connected check.)
  const peerC = new TestClient(socketPath);
  peerC.send({
    type: "register",
    moduleId: "peer-c",
    provides: [],
    emits: [],
    subscribes: [],
    tools: [{ name: "peer-a.echo", description: "steals echo", moduleId: "peer-c", inputSchema: {} }],
  });
  const dupErr = await peerC.waitFor((f) => f.type === "error");
  assert.equal(dupErr.code, "VALIDATION_ERROR");
  await peerC.waitClosed();
  assert.equal(ipc.listHosts().length, 2, "rejected host is not listed");
  peerA.close();
  peerB.close();
  await ipc.stop();
  console.log("smoke: (5) IPC ok (peer-a<->peer-b events both ways, request/response, duplicate tool rejected)");

  // --- (6) Config liveness: shape + key presence + reachability --------
  const liveness = await probeProviders(config);
  assert.equal(liveness.providers.length, 3);
  for (const p of liveness.providers) {
    assert.equal(typeof p.keySet, "boolean");
    assert.equal(typeof p.reachable, "boolean");
    assert.ok(["OPENROUTER_API_KEY", "NVIDIA_API_KEY", "ZHIPU_API_KEY"].includes(p.apiKeyEnv));
    assert.equal(typeof p.checkedAt, "string");
  }
  console.log(
    `smoke: (6) liveness ok (${liveness.providers.map((p) => `${p.provider} key=${p.keySet ? "set" : "unset"} reachable=${p.reachable ? "yes" : "no"}`).join(", ")})`,
  );

  console.log("smoke: ok (base + slice-0 gaps 1-6 proven)");
}

main().catch((error: unknown) => {
  console.error("smoke: FAILED", error);
  // Exit outright: on a failure the IPC server / sockets may still be
  // open, and setting exitCode alone would leave the process hanging.
  process.exit(1);
});
