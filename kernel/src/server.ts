// kernel/src/server.ts
// Server shell: HTTP entry point wiring registry + bus. Nothing more.
//
// Why so thin: the kernel owns transport and lifecycle, never capability
// logic. There are deliberately NO routes for any of the 26 modules —
// each module will add its own routes later, behind the kernel, when it
// exists. Today the server answers only: "am I up?" and "what is loaded?"
//
// Auth (gap 2, plan §3d): /health and /modules REQUIRE a bearer token.
// The loopback bind alone was never enough. The token is minted by the
// pairing flow (plan §3c); until that flow exists the runner loads it
// from WANEES_KERNEL_TOKEN or from a 0600 token file under the data dir.
// The server refuses to start without a token — an open kernel is a bug,
// not a default. Token comparison is constant-time; the value is never
// logged.

import { createServer } from "node:http";
import type { IncomingMessage, Server, ServerResponse } from "node:http";
import { timingSafeEqual } from "node:crypto";
import { KernelError, ValidationError } from "./errors.ts";
import type { ModuleRegistry } from "./registry.ts";
import type { KernelConfig, Logger, MessageBus } from "./types.ts";
import type { LivenessReport } from "./liveness.ts";

export interface KernelServerOptions {
  registry: ModuleRegistry;
  bus: MessageBus;
  config: KernelConfig;
  logger: Logger;
  // Bearer token for /health and /modules. Required: no token, no boot.
  authToken: string;
  // Latest provider-liveness report (names + keySet + reachable only,
  // never key values). Refreshed by the runner; /health serves the cache.
  liveness?: () => LivenessReport | undefined;
}

export interface KernelServer {
  start(): Promise<void>;
  stop(): Promise<void>;
  url(): string;
  // Bound port once running (0 before start / when unbound).
  port(): number;
}

function bearerMatches(header: string | string[] | undefined, token: string): boolean {
  if (typeof header !== "string") return false;
  const prefix = "Bearer ";
  if (!header.startsWith(prefix)) return false;
  const presented = Buffer.from(header.slice(prefix.length), "utf-8");
  const expected = Buffer.from(token, "utf-8");
  if (presented.length !== expected.length) return false;
  try {
    return timingSafeEqual(presented, expected);
  } catch {
    return false;
  }
}

export function createKernelServer(options: KernelServerOptions): KernelServer {
  const { registry, bus, config, logger } = options;
  if (typeof options.authToken !== "string" || options.authToken.length < 16) {
    throw new ValidationError(
      "Kernel server requires an authToken of at least 16 characters (pairing mints it; see run.ts)",
    );
  }
  const authToken = options.authToken;
  const startedAt = new Date().toISOString();
  let server: Server | undefined;
  let running = false;

  function sendJson(res: ServerResponse, status: number, body: unknown): void {
    res.writeHead(status, { "content-type": "application/json; charset=utf-8" });
    res.end(JSON.stringify(body));
  }

  function handle(req: IncomingMessage, res: ServerResponse): void {
    const host = req.headers.host ?? "127.0.0.1";
    const url = new URL(req.url ?? "/", `http://${host}`);
    if (req.method !== "GET") {
      sendJson(res, 405, { error: "method_not_allowed" });
      return;
    }
    if (!bearerMatches(req.headers.authorization, authToken)) {
      sendJson(res, 401, { ok: false, error: { code: "UNAUTHORIZED", message: "Bearer token required" } });
      return;
    }
    if (url.pathname === "/health") {
      const liveness = options.liveness?.();
      sendJson(res, 200, {
        ok: true,
        status: "ok",
        startedAt,
        uptimeSeconds: Math.floor(process.uptime()),
        modules: registry.list().length,
        tools: registry.listTools().length,
        busEvents: bus.eventLog().length,
        providers: liveness?.providers ?? [],
      });
      return;
    }
    if (url.pathname === "/modules") {
      sendJson(res, 200, { ok: true, modules: registry.list(), tools: registry.listTools() });
      return;
    }
    sendJson(res, 404, { ok: false, error: { code: "not_found", message: "not_found" } });
  }

  async function start(): Promise<void> {
    if (running) {
      throw new KernelError("INTERNAL_ERROR", "Kernel server is already running");
    }
    const httpServer = createServer(handle);
    server = httpServer;
    await new Promise<void>((resolve, reject) => {
      httpServer.once("error", reject);
      httpServer.listen(config.server.port, config.server.host, () => {
        httpServer.removeListener("error", reject);
        running = true;
        logger.info(`Kernel listening on ${config.server.host}:${config.server.port}`);
        resolve();
      });
    });
  }

  async function stop(): Promise<void> {
    if (!running || !server) return;
    running = false;
    const httpServer = server;
    server = undefined;
    // Stop accepting, drain briefly, then force-close lingering sockets.
    await new Promise<void>((resolve) => {
      const timer = setTimeout(() => {
        if (typeof httpServer.closeAllConnections === "function") {
          httpServer.closeAllConnections();
        }
        resolve();
      }, 5000);
      if (typeof timer.unref === "function") timer.unref();
      httpServer.close(() => {
        clearTimeout(timer);
        resolve();
      });
    });
    // Modules stop after the socket is closed, so no new work arrives
    // while a module is shutting down.
    await registry.stopAll();
    logger.info("Kernel stopped");
  }

  function url(): string {
    return `http://${config.server.host}:${config.server.port}`;
  }

  function port(): number {
    if (!server) return 0;
    const address = server.address();
    if (address && typeof address === "object") return address.port;
    return 0;
  }

  return { start, stop, url, port };
}
