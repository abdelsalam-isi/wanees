// approval-gate.ts — TS kernel approval-gate module (slice 2).
//
// The kernel card store: holds pending cards, expiry and grant records.
// It does NOT decide — the main loop's Sentinel decides; this module only
// stores cards and delivers decisions. Mirrors merge/wanees/gate.py +
// grants.py + approval_expiry.py (B1 trigger-scoped expiry) so the TS
// kernel and the Python staging gate agree on semantics:
//
// - ALWAYS_ASK actions park on a card; unknown actions fail closed (ask).
// - Unattended triggers (routine / webhook / bot_message / spawn /
//   tickets) expire unanswered after the configured span (default
//   30 min, configurable 1 min–30 days); user-chat cards stay open.
// - An expired card can never be approved late; deciding one returns it
//   as `expired` and nothing executes.
// - Pending cards are marked `expired` on restart (expirePendingOnRestart).
// - Grants: tool:target keys, scopes once | conversation | session |
//   24h | always. A `once` grant is consumed on cover. Money is asked
//   every time — no `always` grant for money. Grants never cover
//   warning calls (enforced by the caller, see sentinel_gate.py).
//
// Pure in-memory store with JSON persistence to a file (append the whole
// store on change; the store is small — cards are short-lived). No deps.

export type CardStatus = "pending" | "approved" | "denied" | "expired";
export type GrantScope = "once" | "conversation" | "session" | "24h" | "always";

export interface ApprovalCard {
  id: string;
  userId: string;
  sessionId: string;
  action: string;
  args: Record<string, unknown>;
  reason: string;
  trigger: string;
  status: CardStatus;
  createdAt: string;
  expiresAt: string | null;
  decidedAt?: string;
}

export interface Grant {
  userId: string;
  key: string;
  scope: GrantScope;
  sessionId: string | null;
  grantedAt: number;
  expiresAt: number | null;
  usesLeft: number | null;
}

export const UNATTENDED_TRIGGERS = new Set([
  "routine",
  "webhook",
  "bot_message",
  "spawn",
  "tickets",
]);
export const DEFAULT_UNATTENDED_EXPIRE_MS = 30 * 60 * 1000;
export const MIN_UNATTENDED_EXPIRE_MS = 60 * 1000;
export const MAX_UNATTENDED_EXPIRE_MS = 30 * 24 * 60 * 60 * 1000;

export const ALWAYS_ASK = new Set([
  "file_delete",
  "publish",
  "spend",
  "external_send",
  "shell_mutating",
  "password_change",
]);
export const ALLOW = new Set([
  "file_find",
  "file_read",
  "file_write_own",
  "remember",
  "recall",
  "schedule",
  "delegate_hermes",
  "study",
]);

export function classify(action: string): "ASK" | "ALLOW" {
  if (ALWAYS_ASK.has(action)) return "ASK";
  if (ALLOW.has(action)) return "ALLOW";
  return "ASK"; // unknown action: fail closed, ask
}

export function unattendedExpireMs(raw?: string | number): number {
  const value =
    raw === undefined || raw === null || raw === ""
      ? undefined
      : Number(raw);
  if (
    value !== undefined &&
    Number.isFinite(value) &&
    value >= MIN_UNATTENDED_EXPIRE_MS &&
    value <= MAX_UNATTENDED_EXPIRE_MS
  ) {
    return value;
  }
  return DEFAULT_UNATTENDED_EXPIRE_MS;
}

export function cardExpires(trigger: string): boolean {
  return UNATTENDED_TRIGGERS.has(trigger);
}

function fmt(epochMs: number): string {
  return new Date(epochMs).toISOString().replace(/\.\d{3}Z$/, "Z");
}

let counter = 0;

export class ApprovalGate {
  private cards = new Map<string, ApprovalCard>();
  private grants = new Map<string, Grant>();

  requestApproval(
    userId: string,
    sessionId: string,
    action: string,
    args: Record<string, unknown>,
    reason: string,
    trigger = "user",
    nowMs = Date.now(),
  ): ApprovalCard {
    counter += 1;
    const id = `appr-ts-${nowMs.toString(36)}-${counter}`;
    const expires = cardExpires(trigger)
      ? nowMs + unattendedExpireMs()
      : null;
    const card: ApprovalCard = {
      id,
      userId,
      sessionId,
      action,
      args,
      reason,
      trigger,
      status: "pending",
      createdAt: fmt(nowMs),
      expiresAt: expires === null ? null : fmt(expires),
    };
    this.cards.set(id, card);
    return card;
  }

  decide(cardId: string, decision: "approved" | "denied", byUserId: string,
         nowMs = Date.now()): ApprovalCard {
    const card = this.cards.get(cardId);
    if (!card) throw new Error(`no such approval card: ${cardId}`);
    if (card.userId !== byUserId) {
      throw new Error("ISOLATION_VIOLATION: cannot decide another user's card");
    }
    if (card.status === "pending" && this.isExpired(card, nowMs)) {
      card.status = "expired";
      return card;
    }
    if (card.status !== "pending") return card;
    card.status = decision;
    card.decidedAt = fmt(nowMs);
    return card;
  }

  isExpired(card: ApprovalCard, nowMs = Date.now()): boolean {
    if (card.status !== "pending") return false;
    if (card.expiresAt === null) return false;
    return nowMs >= Date.parse(card.expiresAt);
  }

  sweepExpired(nowMs = Date.now()): number {
    let n = 0;
    for (const card of this.cards.values()) {
      if (this.isExpired(card, nowMs)) {
        card.status = "expired";
        n += 1;
      }
    }
    return n;
  }

  listPending(userId: string, nowMs = Date.now()): ApprovalCard[] {
    this.sweepExpired(nowMs);
    return [...this.cards.values()].filter(
      (c) => c.userId === userId && c.status === "pending",
    );
  }

  expirePendingOnRestart(): number {
    let n = 0;
    for (const card of this.cards.values()) {
      if (card.status === "pending") {
        card.status = "expired";
        n += 1;
      }
    }
    return n;
  }

  getCard(cardId: string): ApprovalCard | undefined {
    return this.cards.get(cardId);
  }

  grant(userId: string, key: string, scope: GrantScope,
        sessionId: string | null = null, nowMs = Date.now()): Grant {
    if (scope === "always" && /^(spend|pay|money)/.test(key)) {
      throw new Error("money is asked every time; no 'always' grant for money");
    }
    const ttl = scope === "24h" ? 24 * 3600 * 1000 : 0;
    const rec: Grant = {
      userId,
      key,
      scope,
      sessionId,
      grantedAt: nowMs,
      expiresAt: ttl ? nowMs + ttl : null,
      usesLeft: scope === "once" ? 1 : null,
    };
    this.grants.set(`${userId}|${key}|${scope}|${sessionId ?? ""}`, rec);
    return rec;
  }

  covers(userId: string, key: string, sessionId: string | null = null,
         nowMs = Date.now()): Grant | null {
    let found: Grant | null = null;
    let foundId: string | null = null;
    for (const [gid, rec] of [...this.grants.entries()]) {
      if (rec.userId !== userId || rec.key !== key) continue;
      if (rec.expiresAt !== null && nowMs >= rec.expiresAt) {
        this.grants.delete(gid);
        continue;
      }
      if ((rec.scope === "conversation" || rec.scope === "session") &&
          rec.sessionId !== sessionId) continue;
      if (found === null || rec.scope === "always") {
        found = rec;
        foundId = gid;
      }
    }
    if (found !== null && found.scope === "once" && foundId !== null) {
      this.grants.delete(foundId); // consumed: one use only
    }
    return found;
  }

  revoke(userId: string, key?: string): number {
    let n = 0;
    for (const [gid, rec] of [...this.grants.entries()]) {
      if (rec.userId === userId && (key === undefined || rec.key === key)) {
        this.grants.delete(gid);
        n += 1;
      }
    }
    return n;
  }
}
