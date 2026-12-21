// kernel/src/office-docs.ts
// office-docs module: structured content -> real .pptx / .xlsx files.
//
// Borrows B4 + B5 (owner-approved 1 Dec 2026), both implemented in the
// Python package `merge/wanees/office_docs/` (python-pptx / openpyxl):
//   B4 — open-design pptx skills + deck-export.ts (Apache-2.0);
//   B5 — goose xlsx tool design, ported to openpyxl (Apache-2.0).
// This TS module is only the kernel surface: it registers the
// `office-docs.create-pptx` / `office-docs.create-xlsx` tools, answers
// them over the bus, and spawns the office venv python
// (`merge/.venv-office/bin/python -m wanees.office_docs`) with the spec
// on stdin. No document bytes pass through the bus; only the spec in
// and a summary (path, slide/sheet counts, formulas) out. The .pptx /
// .xlsx bytes are written by the Python builder straight to the
// caller's output path.

import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { KernelError, ValidationError } from "./errors.ts";
import type {
  Logger,
  ModuleContext,
  ModuleFactory,
  ModuleInstance,
  ModuleManifest,
  ToolDefinition,
} from "./types.ts";

export const OFFICE_TIMEOUT_MS = 120_000;

// merge/ sits next to kernel/ (this file is kernel/src/office-docs.ts).
export function mergeDir(): string {
  return fileURLToPath(new URL("../../merge", import.meta.url));
}

export function officePython(): string {
  return join(mergeDir(), ".venv-office", "bin", "python");
}

export interface OfficeResult {
  ok: boolean;
  path?: string;
  error?: string;
  [key: string]: unknown;
}

function runOffice(command: "pptx" | "xlsx", spec: unknown, outPath: string): OfficeResult {
  const python = officePython();
  if (!existsSync(python)) {
    throw new KernelError(
      "INTERNAL_ERROR",
      `office-docs: office venv python missing at ${python} (merge/.venv-office not provisioned)`,
    );
  }
  if (typeof outPath !== "string" || outPath.length === 0) {
    throw new ValidationError("office-docs: outPath must be a non-empty string");
  }
  const proc = spawnSync(python, ["-m", "wanees.office_docs", command, outPath], {
    cwd: mergeDir(),
    input: JSON.stringify(spec ?? {}),
    encoding: "utf-8",
    timeout: OFFICE_TIMEOUT_MS,
  });
  if (proc.error) {
    throw new KernelError("INTERNAL_ERROR", `office-docs: failed to spawn office python: ${proc.error.message}`);
  }
  if (proc.status !== 0) {
    // The CLI reports failures as {"ok": false, "error": ...} on stdout;
    // stderr only carries tracebacks. Prefer the structured error.
    const lastLine = (proc.stdout || "").trim().split("\n").filter(Boolean).pop() ?? "";
    try {
      const reported = JSON.parse(lastLine) as OfficeResult;
      if (reported && reported.error) {
        throw new KernelError("INTERNAL_ERROR", `office-docs: builder error: ${reported.error}`);
      }
    } catch (err) {
      if (err instanceof KernelError) throw err;
    }
    const detail = (proc.stderr || "").trim().slice(-500) || `exit ${proc.status}`;
    throw new KernelError("INTERNAL_ERROR", `office-docs: builder failed: ${detail}`);
  }
  const lastLine = (proc.stdout || "").trim().split("\n").filter(Boolean).pop() ?? "";
  let result: OfficeResult;
  try {
    result = JSON.parse(lastLine) as OfficeResult;
  } catch {
    throw new KernelError("INTERNAL_ERROR", `office-docs: builder returned unparseable output: ${lastLine.slice(0, 200)}`);
  }
  if (!result.ok) {
    throw new KernelError("INTERNAL_ERROR", `office-docs: builder error: ${result.error ?? "unknown"}`);
  }
  return result;
}

export function createPptx(deck: unknown, outPath: string): OfficeResult {
  return runOffice("pptx", deck, outPath);
}

export function createXlsx(workbook: unknown, outPath: string): OfficeResult {
  return runOffice("xlsx", workbook, outPath);
}

export const officeDocsManifest: ModuleManifest = {
  id: "office-docs",
  version: "0.1.0",
  provides: ["office-docs.create-pptx", "office-docs.create-xlsx"],
  emits: ["office-docs.created"],
  subscribes: ["office-docs.create-pptx", "office-docs.create-xlsx"],
};

export const officeDocsTools: Array<ToolDefinition> = [
  {
    name: "office-docs.create-pptx",
    description: "Build a real .pptx from a structured deck spec (title/bullets/table slides, consistent navy+gold design) and write it to outPath.",
    moduleId: "office-docs",
    inputSchema: {
      type: "object",
      properties: {
        deck: { type: "object" },
        outPath: { type: "string" },
      },
      required: ["deck", "outPath"],
    },
  },
  {
    name: "office-docs.create-xlsx",
    description: "Build a real .xlsx from a structured workbook spec (worksheets, typed cells, live formulas) and write it to outPath.",
    moduleId: "office-docs",
    inputSchema: {
      type: "object",
      properties: {
        workbook: { type: "object" },
        outPath: { type: "string" },
      },
      required: ["workbook", "outPath"],
    },
  },
];

function payloadRecord(payload: unknown): Record<string, unknown> {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new ValidationError("office-docs: payload must be an object");
  }
  return payload as Record<string, unknown>;
}

export const createOfficeDocsModule: ModuleFactory = (context: ModuleContext): ModuleInstance => {
  const logger: Logger = context.logger;
  return {
    tools: officeDocsTools,
    start: () => {
      context.bus.subscribe("office-docs.create-pptx", (message) => {
        try {
          const input = payloadRecord(message.payload);
          const result = createPptx(input.deck, String(input.outPath ?? ""));
          context.bus.publish("office-docs.created", { format: "pptx", path: result.path }, { from: "office-docs" });
          context.bus.respond(message, { ok: true, ...result }, "office-docs");
        } catch (err) {
          context.bus.respond(
            message,
            { ok: false, error: err instanceof Error ? err.message : String(err) },
            "office-docs",
          );
        }
      });
      context.bus.subscribe("office-docs.create-xlsx", (message) => {
        try {
          const input = payloadRecord(message.payload);
          const result = createXlsx(input.workbook, String(input.outPath ?? ""));
          context.bus.publish("office-docs.created", { format: "xlsx", path: result.path }, { from: "office-docs" });
          context.bus.respond(message, { ok: true, ...result }, "office-docs");
        } catch (err) {
          context.bus.respond(
            message,
            { ok: false, error: err instanceof Error ? err.message : String(err) },
            "office-docs",
          );
        }
      });
      logger.info("office-docs module started (builders: python-pptx / openpyxl via merge/.venv-office)");
    },
    health: () => {
      if (!existsSync(officePython())) {
        return "office venv python missing — run the merge office venv setup";
      }
      return true;
    },
  };
};
