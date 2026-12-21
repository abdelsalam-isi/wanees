// kernel/src/liveness.ts
// Config liveness (gap 6, plan §3d): config proves shape, never that a
// key is set or a provider answers. Each process probes its providers at
// startup and reports health — a silent dead key is a bug, not a state.
//
// The probe sends NO credentials anywhere: it does a plain unauthenticated
// GET of the provider base URL. Any HTTP response (even 401/404/405)
// proves the provider answers; a network error or timeout proves it
// does not. Key presence is reported by environment-variable NAME only —
// the value is never read into a string that could be logged, stored or
// displayed (only its non-emptiness is checked).

import type { KernelConfig, ProviderEndpoint } from "./types.ts";

export interface ProviderLiveness {
  provider: string;
  apiKeyEnv: string;
  keySet: boolean;
  reachable: boolean;
  httpStatus?: number;
  error?: string;
  checkedAt: string;
}

export interface LivenessReport {
  providers: Array<ProviderLiveness>;
  allKeysSet: boolean;
  allReachable: boolean;
  checkedAt: string;
}

export async function probeProvider(
  endpoint: ProviderEndpoint,
  timeoutMs = 5000,
): Promise<ProviderLiveness> {
  const checkedAt = new Date().toISOString();
  // Presence only: the value itself is never copied, logged or returned.
  const raw = process.env[endpoint.apiKeyEnv];
  const keySet = typeof raw === "string" && raw.length > 0;
  try {
    const response = await fetch(endpoint.baseUrl, {
      method: "GET",
      redirect: "manual",
      signal: AbortSignal.timeout(timeoutMs),
    });
    return {
      provider: endpoint.provider,
      apiKeyEnv: endpoint.apiKeyEnv,
      keySet,
      reachable: true,
      httpStatus: response.status,
      checkedAt,
    };
  } catch (err) {
    return {
      provider: endpoint.provider,
      apiKeyEnv: endpoint.apiKeyEnv,
      keySet,
      reachable: false,
      error: err instanceof Error ? err.message : String(err),
      checkedAt,
    };
  }
}

export async function probeProviders(
  config: KernelConfig,
  timeoutMs = 5000,
): Promise<LivenessReport> {
  const providers = await Promise.all(
    config.providers.map((endpoint) => probeProvider(endpoint, timeoutMs)),
  );
  return {
    providers,
    allKeysSet: providers.every((p) => p.keySet),
    allReachable: providers.every((p) => p.reachable),
    checkedAt: new Date().toISOString(),
  };
}
