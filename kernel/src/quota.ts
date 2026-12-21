// kernel/src/quota.ts
// Quota module: daily per-user plan token quota (kernel-side enforcement).
//
// Borrow B2 (owner-approved 1 Dec 2026): the quota/billing module of
// OpenMausBot (Apache-2.0), rebuilt for this kernel — NOT copied verbatim.
// What was taken is the design, not the code:
//   - an append-only JSONL usage ledger, one file per month, read
//     incrementally (OpenMausBot `server/usage-caps.ts`);
//   - counted tokens = fresh input + output, cached input deducted
//     (`capTokens`: input - min(cachedInput, input) + output);
//   - a warn band at 80% of a limit (`CAP_WARN_PERCENT`).
// What is different here: OpenMausBot caps a whole server / bot in USD
// and tokens; this module caps ONE USER per UTC day by PLAN
// (FREE 300K / PRO 3M / MAX 9M / ULTRA 27M, merge plan §6), which
// neither base engine has. The Usage/Billing surface reads the same
// ledger through `quota.usage`.
//
// Ledger format (shared with the Python delegate-side client,
// `merge/wanees/quota_client.py` — both sides read/write the same files,
// so a check on either side sees the other's records):
//   <dataDir>/quota/usage-<YYYY-MM>.jsonl, one JSON object per line:
//   {"userId","day":"YYYY-MM-DD","input":n,"output":n,"cachedInput":n,
//    "at":"ISO-8601","model":"..."}
// The kernel must run with WANEES_DATA_DIR pointing at the merge data
// dir for the two sides to share one ledger (see quota_client.py).

import { appendFileSync, existsSync, mkdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { ValidationError } from "./errors.ts";
import type {
  Logger,
  ModuleContext,
  ModuleFactory,
  ModuleInstance,
  ModuleManifest,
  ToolDefinition,
} from "./types.ts";

// Daily token limits per plan (merge plan §6). A plan is a name, never a
// price: billing amounts live outside this module.
export const PLAN_LIMITS = {
  FREE: 300_000,
  PRO: 3_000_000,
  MAX: 9_000_000,
  ULTRA: 27_000_000,
} as const;
export type PlanId = keyof typeof PLAN_LIMITS;

// Warn when usage reaches this share of the daily limit (same 80% band
// OpenMausBot uses for its caps).
export const CAP_WARN_PERCENT = 80;

const DAY_MS = 24 * 60 * 60_000;

export interface UsageRow {
  userId: string;
  day: string;
  input: number;
  output: number;
  cachedInput: number;
  at: string;
  model?: string;
}

export interface QuotaCheck {
  allowed: boolean;
  plan: PlanId;
  limit: number;
  used: number;
  remaining: number;
  percent: number;
  warn: boolean;
  reached: boolean;
  periodKey: string;
  resetsAt: number;
}

export interface QuotaUsage extends Omit<QuotaCheck, "allowed"> {
  requested?: number;
}

export function dayKey(now: Date): string {
  return now.toISOString().slice(0, 10);
}

export function monthKey(now: Date): string {
  return now.toISOString().slice(0, 7);
}

export function nextUtcMidnightMs(now: Date): number {
  return Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()) + DAY_MS;
}

function positive(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : 0;
}

// The tokens a quota counts: fresh input plus output. Cached input is
// not billed twice, so it is deducted (never below zero).
export function countedTokens(row: Pick<UsageRow, "input" | "output" | "cachedInput">): number {
  const input = positive(row.input);
  return Math.max(0, input - Math.min(positive(row.cachedInput), input)) + positive(row.output);
}

export function isPlanId(value: unknown): value is PlanId {
  return typeof value === "string" && value in PLAN_LIMITS;
}

interface CachedMonth {
  file: string;
  size: number;
  mtimeMs: number;
  // Counted tokens per "<userId>|<day>".
  sums: Map<string, number>;
}

export class QuotaStore {
  dataDir: string;
  dir: string;
  cache: Map<string, CachedMonth>;

  constructor(dataDir: string) {
    this.dataDir = dataDir;
    this.dir = join(dataDir, "quota");
    this.cache = new Map();
  }

  ledgerFile(month: string): string {
    return join(this.dir, `usage-${month}.jsonl`);
  }

  private readMonth(month: string): CachedMonth {
    const file = this.ledgerFile(month);
    const sums = new Map<string, number>();
    let size = 0;
    let mtimeMs = 0;
    if (existsSync(file)) {
      const stat = statSync(file);
      size = stat.size;
      mtimeMs = stat.mtimeMs;
      for (const line of readFileSync(file, "utf-8").split("\n")) {
        if (!line) continue;
        let value: unknown;
        try {
          value = JSON.parse(line);
        } catch {
          continue;
        }
        if (!value || typeof value !== "object") continue;
        const row = value as Partial<UsageRow>;
        if (typeof row.userId !== "string" || typeof row.day !== "string") continue;
        const key = `${row.userId}|${row.day}`;
        sums.set(key, (sums.get(key) ?? 0) + countedTokens(row as UsageRow));
      }
    }
    const cached: CachedMonth = { file, size, mtimeMs, sums };
    this.cache.set(month, cached);
    return cached;
  }

  private month(month: string): CachedMonth {
    const cached = this.cache.get(month);
    if (!cached) return this.readMonth(month);
    const file = this.ledgerFile(month);
    if (!existsSync(file)) {
      if (cached.size !== 0) return this.readMonth(month);
      return cached;
    }
    const stat = statSync(file);
    if (stat.size !== cached.size || stat.mtimeMs !== cached.mtimeMs) {
      return this.readMonth(month);
    }
    return cached;
  }

  usedToday(userId: string, now = new Date()): number {
    const month = monthKey(now);
    const day = dayKey(now);
    return this.month(month).sums.get(`${userId}|${day}`) ?? 0;
  }

  record(row: Omit<UsageRow, "day" | "at"> & { at?: string; day?: string }): QuotaUsage & { counted: number } {
    if (typeof row.userId !== "string" || row.userId.length === 0) {
      throw new ValidationError("quota.record: userId must be a non-empty string");
    }
    for (const field of ["input", "output", "cachedInput"] as const) {
      const value = row[field];
      if (value !== undefined && (typeof value !== "number" || !Number.isFinite(value) || value < 0)) {
        throw new ValidationError(`quota.record: ${field} must be a non-negative number`);
      }
    }
    const now = row.at ? new Date(row.at) : new Date();
    if (Number.isNaN(now.getTime())) {
      throw new ValidationError("quota.record: at must be an ISO-8601 date");
    }
    const full: UsageRow = {
      userId: row.userId,
      day: row.day ?? dayKey(now),
      input: row.input ?? 0,
      output: row.output ?? 0,
      cachedInput: row.cachedInput ?? 0,
      at: now.toISOString(),
      ...(row.model ? { model: row.model } : {}),
    };
    mkdirSync(this.dir, { recursive: true });
    appendFileSync(this.ledgerFile(monthKey(now)), `${JSON.stringify(full)}\n`, "utf-8");
    // The append changed the file: drop the cached month so the next
    // read re-counts from disk (the Python client may also append).
    this.cache.delete(monthKey(now));
    const counted = countedTokens(full);
    return { ...this.usage(full.userId, "FREE", now), counted };
  }

  check(userId: string, plan: PlanId, requestedTokens: number, now = new Date()): QuotaCheck {
    if (!isPlanId(plan)) {
      throw new ValidationError(`quota.check: unknown plan ${JSON.stringify(plan)}`);
    }
    if (typeof requestedTokens !== "number" || !Number.isFinite(requestedTokens) || requestedTokens < 0) {
      throw new ValidationError("quota.check: tokens must be a non-negative number");
    }
    const limit = PLAN_LIMITS[plan];
    const used = this.usedToday(userId, now);
    const percent = Math.min(999, Math.round((used / limit) * 100));
    const reached = used >= limit;
    return {
      allowed: used + requestedTokens <= limit,
      plan,
      limit,
      used,
      remaining: Math.max(0, limit - used),
      percent,
      warn: percent >= CAP_WARN_PERCENT,
      reached,
      periodKey: dayKey(now),
      resetsAt: nextUtcMidnightMs(now),
    };
  }

  usage(userId: string, plan: PlanId, now = new Date()): QuotaUsage {
    const { allowed: _allowed, ...rest } = this.check(userId, plan, 0, now);
    return rest;
  }
}

export const quotaManifest: ModuleManifest = {
  id: "quota",
  version: "0.1.0",
  provides: ["quota.check", "quota.record", "quota.usage"],
  emits: ["quota.checked", "quota.recorded"],
  subscribes: ["quota.check", "quota.record", "quota.usage"],
};

export const quotaTools: Array<ToolDefinition> = [
  {
    name: "quota.check",
    description: "Check whether a user may spend N more tokens today under their plan (FREE 300K / PRO 3M / MAX 9M / ULTRA 27M per UTC day).",
    moduleId: "quota",
    inputSchema: {
      type: "object",
      properties: {
        userId: { type: "string" },
        plan: { type: "string", enum: Object.keys(PLAN_LIMITS) },
        tokens: { type: "number" },
      },
      required: ["userId", "plan", "tokens"],
    },
  },
  {
    name: "quota.record",
    description: "Record one model call's token use (input/output/cachedInput) for a user in the daily quota ledger.",
    moduleId: "quota",
    inputSchema: {
      type: "object",
      properties: {
        userId: { type: "string" },
        input: { type: "number" },
        output: { type: "number" },
        cachedInput: { type: "number" },
        model: { type: "string" },
      },
      required: ["userId", "input", "output"],
    },
  },
  {
    name: "quota.usage",
    description: "Usage/Billing surface data: a user's spend today against their plan limit (used, remaining, percent, warn, reset time).",
    moduleId: "quota",
    inputSchema: {
      type: "object",
      properties: {
        userId: { type: "string" },
        plan: { type: "string", enum: Object.keys(PLAN_LIMITS) },
      },
      required: ["userId", "plan"],
    },
  },
];

function payloadRecord(payload: unknown): Record<string, unknown> {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new ValidationError("quota: payload must be an object");
  }
  return payload as Record<string, unknown>;
}

export const createQuotaModule: ModuleFactory = (context: ModuleContext): ModuleInstance => {
  const store = new QuotaStore(context.config.storage.dataDir);
  const logger: Logger = context.logger;
  return {
    tools: quotaTools,
    start: () => {
      context.bus.subscribe("quota.check", (message) => {
        try {
          const input = payloadRecord(message.payload);
          const result = store.check(
            String(input.userId ?? ""),
            input.plan as PlanId,
            Number(input.tokens ?? 0),
          );
          context.bus.publish("quota.checked", result, { from: "quota" });
          context.bus.respond(message, { ok: true, ...result }, "quota");
        } catch (err) {
          context.bus.respond(
            message,
            { ok: false, error: err instanceof Error ? err.message : String(err) },
            "quota",
          );
        }
      });
      context.bus.subscribe("quota.record", (message) => {
        try {
          const input = payloadRecord(message.payload);
          const result = store.record({
            userId: String(input.userId ?? ""),
            input: Number(input.input ?? 0),
            output: Number(input.output ?? 0),
            cachedInput: Number(input.cachedInput ?? 0),
            ...(typeof input.model === "string" ? { model: input.model } : {}),
          });
          context.bus.publish("quota.recorded", { userId: input.userId, counted: result.counted }, { from: "quota" });
          context.bus.respond(message, { ok: true, ...result }, "quota");
        } catch (err) {
          context.bus.respond(
            message,
            { ok: false, error: err instanceof Error ? err.message : String(err) },
            "quota",
          );
        }
      });
      context.bus.subscribe("quota.usage", (message) => {
        try {
          const input = payloadRecord(message.payload);
          const result = store.usage(String(input.userId ?? ""), input.plan as PlanId);
          context.bus.respond(message, { ok: true, ...result }, "quota");
        } catch (err) {
          context.bus.respond(
            message,
            { ok: false, error: err instanceof Error ? err.message : String(err) },
            "quota",
          );
        }
      });
      logger.info("quota module started (plans FREE 300K / PRO 3M / MAX 9M / ULTRA 27M per UTC day)");
    },
  };
};
