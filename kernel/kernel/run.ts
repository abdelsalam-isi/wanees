// kernel/run.ts
// Kernel runner: wires config + persisted bus + registry + authed HTTP
// server + IPC transport, then serves until SIGINT/SIGTERM.
//
// Run:  node kernel/run.ts
// Env:  WANEES_DATA_DIR (default ./data), WANEES_HOST, WANEES_PORT,
//       WANEES_KERNEL_TOKEN (else a token is minted into
//       <dataDir>/kernel-token, mode 0600, and reused across restarts),
//       WANEES_IPC_TCP=1 (loopback-TCP fallback instead of the Unix socket).
//
// The token VALUE is never logged. Only its source (env vs file) and the
// socket path are printed.

import { randomBytes } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { InProcessBus } from "./src/bus.ts";
import { configFromEnv } from "./src/config.ts";
import { PersistentEventLog } from "./src/eventlog.ts";
import { IpcTransport } from "./src/ipc.ts";
import { probeProviders } from "./src/liveness.ts";
import type { LivenessReport } from "./src/liveness.ts";
import { createOfficeDocsModule, officeDocsManifest } from "./src/office-docs.ts";
import { createQuotaModule, quotaManifest } from "./src/quota.ts";
import { ModuleRegistry } from "./src/registry.ts";
import { createKernelServer } from "./src/server.ts";
import type { Logger } from "./src/types.ts";

const logger: Logger = {
  debug: (message) => console.debug(`[debug] ${message}`),
  info: (message, meta) => console.log(`[info] ${message}${meta ? ` ${JSON.stringify(meta)}` : ""}`),
  warn: (message, meta) => console.warn(`[warn] ${message}${meta ? ` ${JSON.stringify(meta)}` : ""}`),
  error: (message, meta) => console.error(`[error] ${message}${meta ? ` ${JSON.stringify(meta)}` : ""}`),
};

function loadOrMintToken(dataDir: string): { token: string; source: string } {
  const fromEnv = process.env.WANEES_KERNEL_TOKEN;
  if (typeof fromEnv === "string" && fromEnv.length >= 16) {
    return { token: fromEnv, source: "env:WANEES_KERNEL_TOKEN" };
  }
  mkdirSync(dataDir, { recursive: true });
  const tokenFile = join(dataDir, "kernel-token");
  if (existsSync(tokenFile)) {
    const saved = readFileSync(tokenFile, "utf-8").trim();
    if (saved.length >= 16) return { token: saved, source: `file:${tokenFile}` };
  }
  const minted = randomBytes(32).toString("hex");
  try {
    writeFileSync(tokenFile, `${minted}\n`, { encoding: "utf-8", mode: 0o600 });
    logger.info(`Minted kernel token into ${tokenFile} (mode 0600)`);
  } catch (err) {
    // The sandbox write gate can EPERM an exec-spawned write at any
    // moment. The token still works for this run; it just will not
    // survive a restart. Reported, not hidden.
    logger.warn("Could not persist kernel token file; token is memory-only for this run", {
      error: err instanceof Error ? err.message : String(err),
    });
  }
  return { token: minted, source: "minted-this-run" };
}

async function main(): Promise<void> {
  const config = configFromEnv(process.env);
  const dataDir = config.storage.dataDir;
  mkdirSync(dataDir, { recursive: true });

  const { token, source } = loadOrMintToken(dataDir);
  logger.info(`Kernel token source: ${source} (value never logged)`);

  const eventLog = new PersistentEventLog({ filePath: join(dataDir, "events.jsonl") });
  const bus = new InProcessBus(logger, { eventLog });
  const registry = new ModuleRegistry(bus, config, logger);

  // Borrow takes (owner-approved 1 Dec 2026): quota (B2) + office-docs
  // (B4/B5). Registered + started here so the kernel serves them; a
  // failed module start fails boot loudly rather than running unenforced.
  registry.register(quotaManifest, createQuotaModule);
  registry.register(officeDocsManifest, createOfficeDocsModule);
  await registry.start("quota");
  await registry.start("office-docs");

  let liveness: LivenessReport | undefined;
  const refreshLiveness = async (): Promise<void> => {
    try {
      liveness = await probeProviders(config);
      logger.info(
        "Provider liveness: " +
          liveness.providers
            .map((p) => `${p.provider} key=${p.keySet ? "set" : "unset"} reachable=${p.reachable ? "yes" : "no"}`)
            .join(", "),
      );
    } catch (err) {
      logger.error("Provider liveness probe failed", {
        error: err instanceof Error ? err.message : String(err),
      });
    }
  };
  await refreshLiveness();
  const livenessTimer = setInterval(() => void refreshLiveness(), 60_000);
  if (typeof livenessTimer.unref === "function") livenessTimer.unref();

  const server = createKernelServer({
    registry,
    bus,
    config,
    logger,
    authToken: token,
    liveness: () => liveness,
  });

  const useTcp = process.env.WANEES_IPC_TCP === "1";
  const ipc = new IpcTransport({
    bus,
    logger,
    socketPath: useTcp ? undefined : join(dataDir, "ipc.sock"),
    tcpHost: config.server.host,
    tcpPort: config.server.port + 2,
    tools: registry.tools,
  });

  await ipc.start();
  await server.start();
  logger.info(`Kernel up: ${server.url()} (auth required), IPC ${ipc.listenAddress()}`);
  logger.info(`Registered hosts: ${JSON.stringify(ipc.listHosts())}`);

  let stopping = false;
  const shutdown = async (signal: string): Promise<void> => {
    if (stopping) return;
    stopping = true;
    logger.info(`Received ${signal}, shutting down`);
    clearInterval(livenessTimer);
    await ipc.stop();
    await server.stop();
    process.exit(0);
  };
  process.on("SIGINT", () => void shutdown("SIGINT"));
  process.on("SIGTERM", () => void shutdown("SIGTERM"));
}

main().catch((error: unknown) => {
  console.error("kernel: FAILED to start", error);
  process.exitCode = 1;
});
