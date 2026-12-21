// kernel/src/config.ts
// Config schema + defaults + validation.
//
// Rules enforced here, not by convention:
// - No secrets in config, ever. Provider entries carry only a base URL and
//   the NAME of the env var holding the key (apiKeyEnv). A key value in
//   config is rejected outright.
// - Model providers are external APIs only (OpenRouter / NVIDIA / Zhipu).
//   The kernel never calls a model itself; these endpoints are just where
//   a future model module will point.
// - Defaults encode the owner decisions: shared computer for free users,
//   5 concurrent workers (the parallel-agents floor).

import { ValidationError } from "./errors.ts";
import type { ComputerMode, KernelConfig, ProviderEndpoint } from "./types.ts";

export const DEFAULT_CONFIG: KernelConfig = {
  server: { host: "127.0.0.1", port: 3100 },
  computerMode: "shared",
  providers: [
    {
      provider: "openrouter",
      baseUrl: "https://openrouter.ai/api/v1",
      apiKeyEnv: "OPENROUTER_API_KEY",
    },
    {
      provider: "nvidia",
      baseUrl: "https://integrate.api.nvidia.com/v1",
      apiKeyEnv: "NVIDIA_API_KEY",
    },
    {
      provider: "zhipu",
      baseUrl: "https://open.bigmodel.cn/api/paas/v4",
      apiKeyEnv: "ZHIPU_API_KEY",
    },
  ],
  limits: { messagesPerDay: 300, maxConcurrentWorkers: 5 },
  storage: { dataDir: "./data" },
};

const PROVIDER_NAMES = ["openrouter", "nvidia", "zhipu"] as const;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function rejectUnknownKeys(record: Record<string, unknown>, allowed: Array<string>): void {
  for (const key of Object.keys(record)) {
    if (!allowed.includes(key)) {
      throw new ValidationError(`Unknown config key "${key}"`);
    }
  }
}

function requireHttpsUrl(value: unknown, label: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new ValidationError(`${label} must be a non-empty string`);
  }
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new ValidationError(`${label} is not a valid URL: ${value}`);
  }
  if (url.protocol !== "https:") {
    throw new ValidationError(`${label} must use https: ${value}`);
  }
  return value;
}

function validateProvider(input: unknown, index: number): ProviderEndpoint {
  if (!isRecord(input)) {
    throw new ValidationError(`providers[${index}] must be an object`);
  }
  rejectUnknownKeys(input, ["provider", "baseUrl", "model", "apiKeyEnv"]);
  // Secret guard: a key value here means someone pasted a credential into
  // config. Fail loudly instead of ever storing it.
  for (const secretKey of ["apiKey", "api_key", "token", "secret"]) {
    if (secretKey in input) {
      throw new ValidationError(
        `providers[${index}]: "${secretKey}" must never appear in config — use apiKeyEnv (an environment variable name) instead`,
      );
    }
  }
  if (typeof input.provider !== "string" || !PROVIDER_NAMES.includes(input.provider as (typeof PROVIDER_NAMES)[number])) {
    throw new ValidationError(`providers[${index}]: provider must be one of ${PROVIDER_NAMES.join(", ")}`);
  }
  const baseUrl = requireHttpsUrl(input.baseUrl, `providers[${index}].baseUrl`);
  if (typeof input.apiKeyEnv !== "string" || !/^[A-Z][A-Z0-9_]*$/.test(input.apiKeyEnv)) {
    throw new ValidationError(
      `providers[${index}]: apiKeyEnv must be an UPPER_SNAKE_CASE environment variable name`,
    );
  }
  if (input.model !== undefined && (typeof input.model !== "string" || input.model.length === 0)) {
    throw new ValidationError(`providers[${index}]: model must be a non-empty string`);
  }
  return {
    provider: input.provider as ProviderEndpoint["provider"],
    baseUrl,
    model: input.model as string | undefined,
    apiKeyEnv: input.apiKeyEnv,
  };
}

// Strict validation of a COMPLETE config. Use resolveConfig() when you have
// a partial override — it merges onto defaults first, then validates.
export function validateConfig(input: unknown): KernelConfig {
  if (!isRecord(input)) {
    throw new ValidationError("Config must be an object");
  }
  rejectUnknownKeys(input, ["server", "computerMode", "providers", "limits", "storage"]);

  if (!isRecord(input.server)) {
    throw new ValidationError("config.server must be an object");
  }
  rejectUnknownKeys(input.server, ["host", "port"]);
  if (typeof input.server.host !== "string" || input.server.host.length === 0) {
    throw new ValidationError("config.server.host must be a non-empty string");
  }
  if (
    typeof input.server.port !== "number" ||
    !Number.isInteger(input.server.port) ||
    input.server.port < 1 ||
    input.server.port > 65535
  ) {
    throw new ValidationError("config.server.port must be an integer between 1 and 65535");
  }

  if (input.computerMode !== "private" && input.computerMode !== "shared") {
    throw new ValidationError('config.computerMode must be "private" or "shared"');
  }

  if (!Array.isArray(input.providers) || input.providers.length === 0) {
    throw new ValidationError("config.providers must be a non-empty array");
  }
  const providers = input.providers.map((entry, index) => validateProvider(entry, index));

  if (!isRecord(input.limits)) {
    throw new ValidationError("config.limits must be an object");
  }
  rejectUnknownKeys(input.limits, ["messagesPerDay", "maxConcurrentWorkers"]);
  if (
    typeof input.limits.messagesPerDay !== "number" ||
    !Number.isInteger(input.limits.messagesPerDay) ||
    input.limits.messagesPerDay < 1
  ) {
    throw new ValidationError("config.limits.messagesPerDay must be an integer >= 1");
  }
  if (
    typeof input.limits.maxConcurrentWorkers !== "number" ||
    !Number.isInteger(input.limits.maxConcurrentWorkers) ||
    input.limits.maxConcurrentWorkers < 1 ||
    input.limits.maxConcurrentWorkers > 64
  ) {
    throw new ValidationError("config.limits.maxConcurrentWorkers must be an integer between 1 and 64");
  }

  if (!isRecord(input.storage)) {
    throw new ValidationError("config.storage must be an object");
  }
  rejectUnknownKeys(input.storage, ["dataDir"]);
  if (typeof input.storage.dataDir !== "string" || input.storage.dataDir.length === 0) {
    throw new ValidationError("config.storage.dataDir must be a non-empty string");
  }

  return {
    server: { host: input.server.host, port: input.server.port },
    computerMode: input.computerMode as ComputerMode,
    providers,
    limits: {
      messagesPerDay: input.limits.messagesPerDay,
      maxConcurrentWorkers: input.limits.maxConcurrentWorkers,
    },
    storage: { dataDir: input.storage.dataDir },
  };
}

function section(patch: Record<string, unknown>, key: string): Record<string, unknown> {
  const value = patch[key];
  if (value === undefined) return {};
  if (!isRecord(value)) {
    throw new ValidationError(`config.${key} must be an object`);
  }
  return value;
}

// Merge a partial override onto the defaults, then validate the result.
export function resolveConfig(partial?: unknown): KernelConfig {
  if (partial === undefined) {
    return validateConfig(JSON.parse(JSON.stringify(DEFAULT_CONFIG)) as unknown);
  }
  if (!isRecord(partial)) {
    throw new ValidationError("Config override must be an object");
  }
  const merged: Record<string, unknown> = {
    server: { ...DEFAULT_CONFIG.server, ...section(partial, "server") },
    computerMode: partial.computerMode ?? DEFAULT_CONFIG.computerMode,
    providers: partial.providers ?? DEFAULT_CONFIG.providers,
    limits: { ...DEFAULT_CONFIG.limits, ...section(partial, "limits") },
    storage: { ...DEFAULT_CONFIG.storage, ...section(partial, "storage") },
  };
  return validateConfig(merged);
}

// Env overrides. Only these variables are read; a bad value fails
// validation in resolveConfig() instead of silently becoming a default.
export function configFromEnv(env: Record<string, string | undefined>): KernelConfig {
  const partial: Record<string, unknown> = {};
  const server: Record<string, unknown> = {};
  if (env.WANEES_HOST) server.host = env.WANEES_HOST;
  if (env.WANEES_PORT) server.port = Number(env.WANEES_PORT);
  if (Object.keys(server).length > 0) partial.server = server;
  if (env.WANEES_COMPUTER_MODE) partial.computerMode = env.WANEES_COMPUTER_MODE;
  const limits: Record<string, unknown> = {};
  if (env.WANEES_MESSAGES_PER_DAY) limits.messagesPerDay = Number(env.WANEES_MESSAGES_PER_DAY);
  if (env.WANEES_MAX_WORKERS) limits.maxConcurrentWorkers = Number(env.WANEES_MAX_WORKERS);
  if (Object.keys(limits).length > 0) partial.limits = limits;
  if (env.WANEES_DATA_DIR) partial.storage = { dataDir: env.WANEES_DATA_DIR };
  return resolveConfig(partial);
}
