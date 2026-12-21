// kernel/src/bus.ts
// In-process message bus: the only way modules talk to each other.
//
// Why in-process, not a network bus: the kernel and its modules run in one
// backend server (hybrid rule — a boundary only where a real one exists).
// The MessageBus interface is the seam: a network transport module can
// replace this class later without touching any module.
//
// The event log is append-only and in-memory by design for the skeleton:
// no persistence, no network. See the flaw note in the report.

import { randomUUID } from "node:crypto";
import { KernelError, ValidationError } from "./errors.ts";
import type { PersistentEventLog } from "./eventlog.ts";
import type {
  KernelEvent,
  KernelMessage,
  Logger,
  MessageBus,
  MessageHandler,
  PublishOptions,
  RequestOptions,
} from "./types.ts";

export interface InProcessBusOptions {
  // In-memory ring bound (default 1000). Oldest entries drop first.
  maxInMemoryEvents?: number;
  // When set, every event is also appended to this persisted log, and
  // the log's tail is replayed into the ring on construction.
  eventLog?: PersistentEventLog;
}

export class InProcessBus implements MessageBus {
  handlers: Map<string, Set<MessageHandler>>;
  allHandlers: Set<MessageHandler>;
  log: Array<KernelEvent>;
  seq: number;
  logger: Logger;
  maxInMemoryEvents: number;
  persistentLog?: PersistentEventLog;

  constructor(logger: Logger, options?: InProcessBusOptions) {
    this.handlers = new Map();
    this.allHandlers = new Set();
    this.log = [];
    this.seq = 0;
    this.logger = logger;
    this.maxInMemoryEvents = options?.maxInMemoryEvents ?? 1000;
    this.persistentLog = options?.eventLog;
    if (this.persistentLog) {
      const { entries, skippedCorrupt } = this.persistentLog.replay();
      if (entries.length > 0) {
        this.log = entries;
        this.seq = entries[entries.length - 1].seq + 1;
        this.logger.info(`Event log replayed: ${entries.length} events restored`, {
          skippedCorrupt,
        });
      } else if (skippedCorrupt > 0) {
        this.logger.warn(`Event log replay skipped ${skippedCorrupt} corrupt lines`);
      }
    }
  }

  publish(topic: string, payload: unknown, options?: PublishOptions): KernelMessage {
    const message: KernelMessage = {
      id: randomUUID(),
      topic,
      from: options?.from ?? "kernel",
      to: options?.to,
      kind: options?.kind ?? "event",
      correlationId: options?.correlationId,
      replyTo: options?.replyTo,
      at: new Date().toISOString(),
      payload,
    };
    return this.ingest(message);
  }

  ingest(message: KernelMessage): KernelMessage {
    if (!message || typeof message.topic !== "string" || message.topic.length === 0) {
      throw new ValidationError("Cannot ingest a message without a non-empty topic");
    }
    if (typeof message.id !== "string" || message.id.length === 0) {
      message = { ...message, id: randomUUID() };
    }
    if (typeof message.at !== "string" || message.at.length === 0) {
      message = { ...message, at: new Date().toISOString() };
    }
    const entry: KernelEvent = { seq: this.seq, at: message.at, message };
    this.seq += 1;
    this.log.push(entry);
    // Bounded ring: oldest entries drop first, so the log can never
    // grow forever in memory (gap 4). The persisted log keeps the tail.
    while (this.log.length > this.maxInMemoryEvents) this.log.shift();
    if (this.persistentLog) {
      const ok = this.persistentLog.append(entry);
      if (!ok) {
        this.logger.error("Event log persist failed (in-memory only for this event)", {
          error: this.persistentLog.lastWriteError ?? "unknown",
          failedWrites: this.persistentLog.failedWrites,
        });
      }
    }

    const handlers = this.handlers.get(message.topic);
    if (handlers) {
      // Copy the set: a handler may subscribe/unsubscribe mid-delivery.
      for (const handler of Array.from(handlers)) {
        this.deliver(handler, message);
      }
    }
    for (const handler of Array.from(this.allHandlers)) {
      this.deliver(handler, message);
    }
    return message;
  }

  deliver(handler: MessageHandler, message: KernelMessage): void {
    try {
      const result = handler(message);
      if (result !== undefined) {
        // A failing async handler must not crash the bus or other handlers.
        Promise.resolve(result).catch((err: unknown) => {
          this.logger.error("bus handler failed", { topic: message.topic, error: String(err) });
        });
      }
    } catch (err) {
      this.logger.error("bus handler failed", { topic: message.topic, error: String(err) });
    }
  }

  subscribe(topic: string, handler: MessageHandler): () => void {
    let set = this.handlers.get(topic);
    if (!set) {
      set = new Set();
      this.handlers.set(topic, set);
    }
    set.add(handler);
    let active = true;
    return () => {
      if (!active) return;
      active = false;
      set.delete(handler);
    };
  }

  subscribeAll(handler: MessageHandler): () => void {
    this.allHandlers.add(handler);
    let active = true;
    return () => {
      if (!active) return;
      active = false;
      this.allHandlers.delete(handler);
    };
  }

  request<T>(topic: string, payload: unknown, options?: RequestOptions): Promise<T> {
    const correlationId = randomUUID();
    const replyTo = `__reply__/${correlationId}`;
    const timeoutMs = options?.timeoutMs ?? 5000;
    return new Promise<T>((resolve, reject) => {
      let done = false;
      let off: () => void = () => {};
      const timer = setTimeout(() => {
        if (done) return;
        done = true;
        off();
        reject(
          new KernelError("REQUEST_TIMEOUT", `No response on "${topic}" within ${timeoutMs}ms`, {
            retryable: true,
            details: { topic, timeoutMs },
          }),
        );
      }, timeoutMs);
      if (typeof timer.unref === "function") timer.unref();
      // Subscribe BEFORE publishing: delivery is synchronous, so a reply
      // sent before this subscription would be lost.
      off = this.subscribe(replyTo, (message) => {
        if (message.correlationId !== correlationId) return;
        if (done) return;
        done = true;
        clearTimeout(timer);
        off();
        resolve(message.payload as T);
      });
      this.publish(topic, payload, {
        from: options?.from ?? "kernel",
        kind: "request",
        correlationId,
        replyTo,
      });
    });
  }

  respond(message: KernelMessage, payload: unknown, from?: string): void {
    if (!message.replyTo) {
      throw new ValidationError("Cannot respond: message has no replyTo topic");
    }
    this.publish(message.replyTo, payload, {
      from: from ?? "kernel",
      kind: "response",
      correlationId: message.correlationId,
    });
  }

  eventLog(): Array<KernelEvent> {
    return [...this.log];
  }

  eventLogSince(seq: number): Array<KernelEvent> {
    return this.log.filter((entry) => entry.seq >= seq);
  }
}
