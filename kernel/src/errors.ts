// kernel/src/errors.ts
// The kernel error taxonomy, as code.
//
// Why classes, not bare codes: callers can `instanceof ApprovalDenied`
// without string-matching, while `code` stays stable for logs, the bus and
// any future wire format. `retryable` answers the one question every
// recovery loop asks first: is trying again ever useful?

import type { KernelErrorCode } from "./types.ts";

export interface KernelErrorOptions {
  cause?: unknown;
  retryable?: boolean;
  details?: Record<string, unknown>;
}

export class KernelError extends Error {
  code: KernelErrorCode;
  retryable: boolean;
  details?: Record<string, unknown>;

  constructor(code: KernelErrorCode, message: string, options?: KernelErrorOptions) {
    super(message);
    this.name = "KernelError";
    this.code = code;
    this.retryable = options?.retryable ?? false;
    this.details = options?.details;
    if (options?.cause !== undefined) {
      this.cause = options.cause;
    }
  }
}

// A tool call failed. Retryable by default: tools fail transiently
// (network blip, rate limit) and the agent loop decides the budget.
export class ToolError extends KernelError {
  constructor(message: string, options?: KernelErrorOptions) {
    super("TOOL_ERROR", message, { retryable: true, ...options });
  }
}

// The user (or policy) said no to a consequential action. Never retry
// the same action — only a new decision can release it.
export class ApprovalDenied extends KernelError {
  constructor(message: string, options?: KernelErrorOptions) {
    super("APPROVAL_DENIED", message, { retryable: false, ...options });
  }
}

// The approval request expired before anyone decided. The action must be
// re-requested, not executed late — this is a distinct state from denied.
export class ApprovalExpired extends KernelError {
  constructor(message: string, options?: KernelErrorOptions) {
    super("APPROVAL_EXPIRED", message, { retryable: false, ...options });
  }
}

// A quota/limit was hit. Not retryable: retrying immediately can never
// help; the next attempt belongs after the quota window resets.
export class QuotaExceeded extends KernelError {
  constructor(message: string, options?: KernelErrorOptions) {
    super("QUOTA_EXCEEDED", message, { retryable: false, ...options });
  }
}

// An external model/provider call failed. Retryable: providers fail
// transiently, and the caller (not the error) owns backoff + budget.
export class ProviderError extends KernelError {
  constructor(message: string, options?: KernelErrorOptions) {
    super("PROVIDER_ERROR", message, { retryable: true, ...options });
  }
}

// Bad input: config, manifest, message, or arguments. Never retry
// unchanged input — fix the input first.
export class ValidationError extends KernelError {
  constructor(message: string, options?: KernelErrorOptions) {
    super("VALIDATION_ERROR", message, { retryable: false, ...options });
  }
}

// A module tried to cross an isolation boundary (another user's/session's
// data, another module's internals). Hard stop, never retry.
export class IsolationViolation extends KernelError {
  constructor(message: string, options?: KernelErrorOptions) {
    super("ISOLATION_VIOLATION", message, { retryable: false, ...options });
  }
}
