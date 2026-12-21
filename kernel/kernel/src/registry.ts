// kernel/src/registry.ts
// Module registry: the kernel's only record of what exists and what runs.
//
// Enforcement, by construction: a module factory receives a ModuleContext
// containing ONLY { bus, config, logger, moduleConfig }. The registry never
// hands out another module, itself, or the server — so a module physically
// cannot reach another module except through the bus.

import { KernelError, ValidationError } from "./errors.ts";
import { LifecycleMachine } from "./lifecycle.ts";
import { ToolRegistry } from "./tools.ts";
import type {
  KernelConfig,
  Logger,
  MessageBus,
  ModuleContext,
  ModuleFactory,
  ModuleInstance,
  ModuleManifest,
  ModuleId,
  ModuleState,
  ToolDefinition,
} from "./types.ts";

// A hung module must never block the caller indefinitely (gap 3). The
// sidecar is the first hung-module risk: a Hermes turn can run minutes,
// so start/stop are bounded and fail loudly on timeout. (A timed-out
// start/stop cannot cancel the underlying promise — it keeps running in
// the background — so the timeout is a caller bound, not a kill.)
export const DEFAULT_START_TIMEOUT_MS = 15_000;
export const DEFAULT_STOP_TIMEOUT_MS = 10_000;

function withTimeout<T>(promise: Promise<T>, timeoutMs: number, label: string): Promise<T> {
  // NOTE: this timer is deliberately NOT unref'd. A pending start/stop
  // must hold the event loop until it settles — an unref'd timer lets a
  // script with a hung module exit silently (code 0) instead of failing
  // loudly with REQUEST_TIMEOUT.
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(
        new KernelError("REQUEST_TIMEOUT", `${label} timed out after ${timeoutMs}ms`, {
          retryable: true,
          details: { label, timeoutMs },
        }),
      );
    }, timeoutMs);
  });
  return Promise.race([promise, timeout]).finally(() => {
    if (timer !== undefined) clearTimeout(timer);
  });
}

export interface ModuleSummary {
  id: ModuleId;
  version: string;
  state: ModuleState;
  provides: Array<string>;
  emits: Array<string>;
  subscribes: Array<string>;
}

export interface ModuleHealth {
  id: ModuleId;
  state: ModuleState;
  healthy: boolean;
  detail?: string;
}

interface ModuleEntry {
  manifest: ModuleManifest;
  factory: ModuleFactory;
  machine: LifecycleMachine;
  instance?: ModuleInstance;
  lastError?: string;
}

export class ModuleRegistry {
  bus: MessageBus;
  config: KernelConfig;
  logger: Logger;
  entries: Map<ModuleId, ModuleEntry>;
  tools: ToolRegistry;
  startTimeoutMs: number;
  stopTimeoutMs: number;

  constructor(
    bus: MessageBus,
    config: KernelConfig,
    logger: Logger,
    options?: { startTimeoutMs?: number; stopTimeoutMs?: number },
  ) {
    this.bus = bus;
    this.config = config;
    this.logger = logger;
    this.entries = new Map();
    this.tools = new ToolRegistry();
    this.startTimeoutMs = options?.startTimeoutMs ?? DEFAULT_START_TIMEOUT_MS;
    this.stopTimeoutMs = options?.stopTimeoutMs ?? DEFAULT_STOP_TIMEOUT_MS;
  }

  register(manifest: ModuleManifest, factory: ModuleFactory): void {
    validateManifest(manifest);
    if (this.entries.has(manifest.id)) {
      throw new KernelError(
        "MODULE_ALREADY_REGISTERED",
        `Module "${manifest.id}" is already registered`,
        { details: { id: manifest.id } },
      );
    }
    // Registration only records the manifest + factory. Nothing runs yet:
    // instantiation happens in start(), so a bad factory cannot break boot.
    this.entries.set(manifest.id, {
      manifest,
      factory,
      machine: new LifecycleMachine(),
    });
  }

  async start(id: ModuleId, timeoutMs?: number): Promise<void> {
    const entry = this.require(id);
    entry.machine.transition("starting");
    try {
      await withTimeout(
        (async () => {
          const context: ModuleContext = {
            bus: this.bus,
            config: this.config,
            logger: this.logger,
            moduleConfig: entry.manifest.config ?? {},
          };
          const instance = await entry.factory(context);
          entry.instance = instance;
          if (instance.start) await instance.start();
          // Tools register at start, not at register(): a duplicate
          // <module>.<verb> fails the start, and the module goes to
          // `failed` instead of running with a shadowed tool.
          if (instance.tools) {
            for (const def of instance.tools) {
              if (def.moduleId !== id) {
                throw new ValidationError(
                  `Module "${id}" may only register its own tools (got "${def.name}")`,
                );
              }
            }
            this.tools.registerAll(instance.tools);
          }
        })(),
        timeoutMs ?? this.startTimeoutMs,
        `start module "${id}"`,
      );
      entry.machine.transition("running");
    } catch (err) {
      entry.lastError = err instanceof Error ? err.message : String(err);
      entry.machine.transition("failed");
      throw err;
    }
  }

  async stop(id: ModuleId, timeoutMs?: number): Promise<void> {
    const entry = this.require(id);
    entry.machine.transition("stopping");
    try {
      await withTimeout(
        (async () => {
          if (entry.instance && entry.instance.stop) {
            await entry.instance.stop();
          }
        })(),
        timeoutMs ?? this.stopTimeoutMs,
        `stop module "${id}"`,
      );
    } catch (err) {
      entry.lastError = err instanceof Error ? err.message : String(err);
      entry.machine.transition("failed");
      throw err;
    }
    entry.instance = undefined;
    entry.machine.transition("stopped");
  }

  // Best-effort shutdown helper for the server: one failing module must
  // not prevent the rest from stopping.
  async stopAll(): Promise<void> {
    for (const entry of this.entries.values()) {
      if (entry.machine.state !== "running") continue;
      try {
        await this.stop(entry.manifest.id);
      } catch (err) {
        this.logger.error(`Failed to stop module "${entry.manifest.id}"`, {
          error: err instanceof Error ? err.message : String(err),
        });
      }
    }
  }

  // Kernel-wide tool inventory (gap 1): every registered tool, by name.
  listTools(): Array<ToolDefinition> {
    return this.tools.list();
  }

  state(id: ModuleId): ModuleState {
    return this.require(id).machine.state;
  }

  health(id: ModuleId): ModuleHealth {
    const entry = this.require(id);
    const state = entry.machine.state;
    if (state !== "running") {
      return { id, state, healthy: false, detail: `module is ${state}` };
    }
    const instance = entry.instance;
    if (!instance || !instance.health) {
      return { id, state, healthy: true };
    }
    try {
      const result = instance.health();
      if (result === true) return { id, state, healthy: true };
      if (result === false) {
        return { id, state, healthy: false, detail: "module reported unhealthy" };
      }
      return { id, state, healthy: true, detail: result };
    } catch (err) {
      return {
        id,
        state,
        healthy: false,
        detail: err instanceof Error ? err.message : String(err),
      };
    }
  }

  list(): Array<ModuleSummary> {
    return Array.from(this.entries.values(), (entry) => ({
      id: entry.manifest.id,
      version: entry.manifest.version,
      state: entry.machine.state,
      provides: [...entry.manifest.provides],
      emits: [...entry.manifest.emits],
      subscribes: [...entry.manifest.subscribes],
    }));
  }

  require(id: ModuleId): ModuleEntry {
    const entry = this.entries.get(id);
    if (!entry) {
      throw new KernelError("MODULE_NOT_FOUND", `Unknown module "${id}"`, {
        details: { id },
      });
    }
    return entry;
  }
}

function validateManifest(manifest: ModuleManifest): void {
  if (
    !manifest ||
    typeof manifest.id !== "string" ||
    !/^[a-z0-9][a-z0-9-]*$/.test(manifest.id)
  ) {
    throw new ValidationError("Module id must be a lowercase kebab-case string");
  }
  if (typeof manifest.version !== "string" || !/^\d+\.\d+\.\d+$/.test(manifest.version)) {
    throw new ValidationError(`Module "${manifest.id}": version must be semver (x.y.z)`);
  }
  for (const list of [manifest.provides, manifest.emits, manifest.subscribes]) {
    if (!Array.isArray(list) || list.some((item) => typeof item !== "string")) {
      throw new ValidationError(
        `Module "${manifest.id}": provides/emits/subscribes must be arrays of strings`,
      );
    }
  }
}
