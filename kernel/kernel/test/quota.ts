// kernel/test/quota.ts
// Unit tests for the quota module (borrow B2). Run with plain Node
// (no build, no deps):
//   node kernel/test/quota.ts
//
// Proves: FREE 300K / PRO 3M / MAX 9M / ULTRA 27M daily limits, the
// allow/block boundary, cached-input deduction, the 80% warn band, UTC
// day rollover, the Usage surface, and the module answering over the bus.

import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { InProcessBus } from "../src/bus.ts";
import { resolveConfig } from "../src/config.ts";
import { ModuleRegistry } from "../src/registry.ts";
import {
  CAP_WARN_PERCENT,
  PLAN_LIMITS,
  QuotaStore,
  countedTokens,
  createQuotaModule,
  quotaManifest,
  quotaTools,
} from "../src/quota.ts";
import type { Logger } from "../src/types.ts";

const logger: Logger = { debug: () => {}, info: () => {}, warn: () => {}, error: () => {} };
const dir = mkdtempSync(join(tmpdir(), "wanees-quota-test-"));
const DAY = new Date("2026-12-01T10:00:00.000Z");
const NEXT_DAY = new Date("2026-12-02T00:00:01.000Z");

let passed = 0;
async function check(name: string, fn: () => void | Promise<void>): Promise<void> {
  await fn();
  passed += 1;
  console.log(`ok - ${name}`);
}

async function main(): Promise<void> {
  await check("counted tokens deduct cached input", () => {
    assert.equal(countedTokens({ input: 1000, output: 100, cachedInput: 400 }), 700);
    assert.equal(countedTokens({ input: 100, output: 0, cachedInput: 500 }), 0);
    assert.equal(countedTokens({ input: 0, output: 50, cachedInput: 0 }), 50);
  });

  await check("plan limits are FREE 300K / PRO 3M / MAX 9M / ULTRA 27M", () => {
    assert.deepEqual(PLAN_LIMITS, { FREE: 300_000, PRO: 3_000_000, MAX: 9_000_000, ULTRA: 27_000_000 });
    assert.equal(CAP_WARN_PERCENT, 80);
  });

  const store = new QuotaStore(dir);

  await check("FREE boundary: 299,999 used allows 1 more, 300,000 blocks", () => {
    store.record({ userId: "u-free", input: 200_000, output: 99_999, at: DAY.toISOString() });
    const oneMore = store.check("u-free", "FREE", 1, DAY);
    assert.equal(oneMore.allowed, true);
    assert.equal(oneMore.used, 299_999);
    assert.equal(oneMore.remaining, 1);
    store.record({ userId: "u-free", input: 1, output: 0, at: DAY.toISOString() });
    const blocked = store.check("u-free", "FREE", 1, DAY);
    assert.equal(blocked.allowed, false);
    assert.equal(blocked.used, 300_000);
    assert.equal(blocked.reached, true);
    assert.equal(blocked.remaining, 0);
    assert.equal(blocked.periodKey, "2026-12-01");
    assert.equal(blocked.resetsAt, Date.UTC(2026, 11, 2));
  });

  await check("PRO allows 3M, blocks past it; higher plans scale", () => {
    assert.equal(store.check("u-pro", "PRO", 3_000_000, DAY).allowed, true);
    assert.equal(store.check("u-pro", "PRO", 3_000_001, DAY).allowed, false);
    assert.equal(store.check("u-max", "MAX", 9_000_000, DAY).allowed, true);
    assert.equal(store.check("u-ultra", "ULTRA", 27_000_000, DAY).allowed, true);
    assert.equal(store.check("u-ultra", "ULTRA", 27_000_001, DAY).allowed, false);
  });

  await check("warn band at 80%, usage surface reports it", () => {
    store.record({ userId: "u-warn", input: 240_000, output: 0, at: DAY.toISOString() });
    const usage = store.usage("u-warn", "FREE", DAY);
    assert.equal(usage.percent, 80);
    assert.equal(usage.warn, true);
    assert.equal(usage.reached, false);
    assert.equal(usage.used, 240_000);
    assert.equal(usage.limit, 300_000);
    const below = store.usage("u-pro", "PRO", DAY);
    assert.equal(below.percent, 0);
    assert.equal(below.warn, false);
  });

  await check("UTC day rollover resets the count", () => {
    assert.equal(store.check("u-free", "FREE", 1, NEXT_DAY).allowed, true);
    assert.equal(store.check("u-free", "FREE", 1, NEXT_DAY).used, 0);
    assert.equal(store.check("u-free", "FREE", 1, NEXT_DAY).periodKey, "2026-12-02");
  });

  await check("cached input is deducted from the recorded count", () => {
    store.record({ userId: "u-cache", input: 1000, output: 100, cachedInput: 400, at: DAY.toISOString() });
    assert.equal(store.usedToday("u-cache", DAY), 700);
  });

  await check("unknown plan and negative tokens fail closed", () => {
    assert.throws(() => store.check("u-x", "GOLD" as never, 1, DAY), /unknown plan/);
    assert.throws(() => store.check("u-x", "FREE", -1, DAY), /non-negative/);
    assert.throws(() => store.record({ userId: "u-x", input: -5, output: 0 }), /non-negative/);
    assert.throws(() => store.record({ userId: "", input: 1, output: 0 }), /userId/);
  });

  await check("record returns the counted tokens and fresh usage", () => {
    const result = store.record({ userId: "u-ret", input: 500, output: 500, model: "test-model", at: DAY.toISOString() });
    assert.equal(result.counted, 1000);
    assert.equal(result.used, 1000);
  });

  await check("module registers, starts, lists its tools, answers over the bus", async () => {
    const config = resolveConfig({ storage: { dataDir: dir } });
    const bus = new InProcessBus(logger);
    const registry = new ModuleRegistry(bus, config, logger);
    registry.register(quotaManifest, createQuotaModule);
    assert.deepEqual(
      quotaTools.map((t) => t.name),
      ["quota.check", "quota.record", "quota.usage"],
    );
    await registry.start("quota");
    assert.equal(registry.state("quota"), "running");
    assert.deepEqual(
      registry.listTools().map((t) => t.name),
      ["quota.check", "quota.record", "quota.usage"],
    );
    const reply = await bus.request<{ ok: boolean; allowed: boolean; used: number }>(
      "quota.check",
      { userId: "u-bus", plan: "FREE", tokens: 10 },
      { from: "test" },
    );
    assert.equal(reply.ok, true);
    assert.equal(reply.allowed, true);
    assert.equal(reply.used, 0);
    const recorded = await bus.request<{ ok: boolean; counted: number }>(
      "quota.record",
      { userId: "u-bus", input: 100, output: 50 },
      { from: "test" },
    );
    assert.equal(recorded.ok, true);
    assert.equal(recorded.counted, 150);
    const after = await bus.request<{ ok: boolean; used: number }>(
      "quota.usage",
      { userId: "u-bus", plan: "FREE" },
      { from: "test" },
    );
    assert.equal(after.ok, true);
    assert.equal(after.used, 150);
    const bad = await bus.request<{ ok: boolean; error: string }>(
      "quota.check",
      { userId: "u-bus", plan: "GOLD", tokens: 10 },
      { from: "test" },
    );
    assert.equal(bad.ok, false);
    assert.match(bad.error, /unknown plan/);
    await registry.stop("quota");
    assert.equal(registry.state("quota"), "stopped");
  });

  console.log(`\nquota: ${passed} checks passed`);
}

try {
  await main();
} finally {
  rmSync(dir, { recursive: true, force: true });
}
