// kernel/src/eventlog.ts
// Bounded, persisted event log (gap 4, plan §3d).
//
// The skeleton kept events in an unbounded in-memory array, lost on
// restart. This file is the persistence half: append-only JSONL on disk
// (one line per KernelEvent), an in-memory ring owned by the bus that
// keeps only the last N entries, and replay of the tail on boot so
// approvals + audit survive a restart.
//
// Model: nanoMuse's audit.jsonl — append-only JSONL, one record per line.
// The same shape is already the v1 thin slice's audit log
// (merge/wanees/audit.py, per-user JSONL). The approval-gate module
// (slice 1) owns its own card store on the same pattern and marks its
// still-pending cards `expired` on restart; this file gives it the
// replay primitive and the marker convention, it does not own cards.
//
// Writes are best-effort durable, never fatal: if the disk write fails
// (the sandbox write gate can EPERM an exec-spawned write at any moment)
// the failure is counted and logged by the caller and the bus keeps
// serving from memory. A restart in that degraded window replays
// whatever reached disk; the gap is reported, not hidden.

import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, statSync } from "node:fs";
import { dirname } from "node:path";
import type { KernelEvent } from "./types.ts";

export interface PersistentEventLogOptions {
  filePath: string;
  // How many entries replay keeps in memory on boot (default 1000).
  maxInMemory?: number;
  // Rotate the file when it grows past this many bytes (default 10 MB).
  maxBytes?: number;
}

export class PersistentEventLog {
  filePath: string;
  maxInMemory: number;
  maxBytes: number;
  // Writes that failed (e.g. sandbox write gate). Never silently zero.
  failedWrites: number;
  lastWriteError?: string;

  constructor(options: PersistentEventLogOptions) {
    this.filePath = options.filePath;
    this.maxInMemory = options.maxInMemory ?? 1000;
    this.maxBytes = options.maxBytes ?? 10 * 1024 * 1024;
    this.failedWrites = 0;
    mkdirSync(dirname(this.filePath), { recursive: true });
  }

  // Read the file tail back: the last maxInMemory well-formed events.
  // Corrupt lines are skipped and counted, never fatal.
  replay(): { entries: Array<KernelEvent>; skippedCorrupt: number } {
    if (!existsSync(this.filePath)) return { entries: [], skippedCorrupt: 0 };
    const text = readFileSync(this.filePath, "utf-8");
    const lines = text.split("\n").filter((line) => line.trim().length > 0);
    const tail = lines.slice(-this.maxInMemory);
    const entries: Array<KernelEvent> = [];
    let skippedCorrupt = 0;
    for (const line of tail) {
      try {
        const parsed = JSON.parse(line) as KernelEvent;
        if (typeof parsed.seq !== "number" || !parsed.message || typeof parsed.message.topic !== "string") {
          skippedCorrupt += 1;
          continue;
        }
        entries.push(parsed);
      } catch {
        skippedCorrupt += 1;
      }
    }
    return { entries, skippedCorrupt };
  }

  append(event: KernelEvent): boolean {
    try {
      if (existsSync(this.filePath) && statSync(this.filePath).size >= this.maxBytes) {
        renameSync(this.filePath, `${this.filePath}.1`);
      }
      appendFileSync(this.filePath, `${JSON.stringify(event)}\n`, "utf-8");
      return true;
    } catch (err) {
      this.failedWrites += 1;
      this.lastWriteError = err instanceof Error ? err.message : String(err);
      return false;
    }
  }
}
