// kernel/test/office-docs.ts
// Unit tests for the office-docs module (borrows B4 + B5). Run with
// plain Node (no build, no deps):
//   node kernel/test/office-docs.ts
//
// Proves: the module registers and lists its tools, answers over the
// bus, and the full path works end to end — a deck spec becomes a real
// .pptx on disk and a workbook spec becomes a real .xlsx with live
// formulas, both verified by the summaries the builders return.

import assert from "node:assert/strict";
import { existsSync, mkdtempSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { InProcessBus } from "../src/bus.ts";
import { resolveConfig } from "../src/config.ts";
import { createOfficeDocsModule, officeDocsManifest, officeDocsTools } from "../src/office-docs.ts";
import { ModuleRegistry } from "../src/registry.ts";
import type { Logger } from "../src/types.ts";

const logger: Logger = { debug: () => {}, info: () => {}, warn: () => {}, error: () => {} };
const dir = mkdtempSync(join(tmpdir(), "wanees-office-docs-test-"));

const DECK = {
  title: "Test Deck",
  slides: [
    { layout: "title", title: "Test Deck", subtitle: "Proof build" },
    { layout: "bullets", title: "Points", bullets: ["first point", "second point"] },
    { layout: "table", title: "Numbers", headers: ["Item", "Amount"], rows: [["Rent", "500"], ["Food", "300"]] },
  ],
};

const WORKBOOK = {
  sheets: [
    {
      name: "Budget", title: "November budget",
      headers: ["Item", "Amount"],
      rows: [["Rent", 500], ["Food", 300], ["Transport", 200]],
      formulas: { B6: "=SUM(B3:B5)" },
      column_widths: [20, 12],
    },
  ],
};

let passed = 0;
async function check(name: string, fn: () => void | Promise<void>): Promise<void> {
  await fn();
  passed += 1;
  console.log(`ok - ${name}`);
}

async function main(): Promise<void> {
  const config = resolveConfig({ storage: { dataDir: dir } });
  const bus = new InProcessBus(logger);
  const registry = new ModuleRegistry(bus, config, logger);
  registry.register(officeDocsManifest, createOfficeDocsModule);

  await check("module lists its tools", () => {
    assert.deepEqual(
      officeDocsTools.map((t) => t.name),
      ["office-docs.create-pptx", "office-docs.create-xlsx"],
    );
  });

  await registry.start("office-docs");
  assert.equal(registry.state("office-docs"), "running");
  assert.equal(registry.health("office-docs").healthy, true);

  await check("deck spec becomes a real .pptx over the bus", async () => {
    const outPath = join(dir, "deck.pptx");
    const reply = await bus.request<{ ok: boolean; path: string; slides: number; slide_texts: Array<Array<string>> }>(
      "office-docs.create-pptx",
      { deck: DECK, outPath },
      { from: "test", timeoutMs: 120_000 },
    );
    assert.equal(reply.ok, true);
    assert.equal(reply.slides, 3);
    assert.equal(reply.path, outPath);
    assert.equal(existsSync(outPath), true);
    assert.ok(statSync(outPath).size > 1000);
    const flat = reply.slide_texts.flat().join(" | ");
    for (const expected of ["Test Deck", "first point", "Rent"]) {
      assert.ok(flat.includes(expected), `missing ${expected} in ${flat}`);
    }
  });

  await check("workbook spec becomes a real .xlsx with live formulas", async () => {
    const outPath = join(dir, "book.xlsx");
    const reply = await bus.request<{
      ok: boolean; path: string; format: string;
      formulas: Record<string, Record<string, string>>;
    }>(
      "office-docs.create-xlsx",
      { workbook: WORKBOOK, outPath },
      { from: "test", timeoutMs: 120_000 },
    );
    assert.equal(reply.ok, true);
    assert.equal(reply.format, "xlsx");
    assert.equal(existsSync(outPath), true);
    assert.ok(statSync(outPath).size > 1000);
    assert.deepEqual(reply.formulas, { Budget: { B6: "=SUM(B3:B5)" } });
  });

  await check("bad spec fails closed over the bus", async () => {
    const reply = await bus.request<{ ok: boolean; error: string }>(
      "office-docs.create-pptx",
      { deck: { slides: [] }, outPath: join(dir, "empty.pptx") },
      { from: "test", timeoutMs: 120_000 },
    );
    assert.equal(reply.ok, false);
    assert.match(reply.error, /non-empty 'slides'/);
  });

  await registry.stop("office-docs");
  assert.equal(registry.state("office-docs"), "stopped");

  console.log(`\noffice-docs: ${passed} checks passed`);
}

try {
  await main();
} finally {
  rmSync(dir, { recursive: true, force: true });
}
