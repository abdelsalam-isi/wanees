// kernel/src/types.ts
// Shared contracts for the Wanees kernel.
//
// Why one file: every module, the bus, the registry and the server agree on
// these shapes. Modules never import each other — they only import this file
// (plus errors.ts), so a contract change is visible in exactly one place.
//
// Erasable-syntax TypeScript only (no enums / namespaces / parameter
// properties / decorators) so the files run under Node 24 type stripping
// with zero dependencies and no build step.

export type ModuleId = string;

export type ModuleState =
  | "registered"
  | "starting"
  | "running"
  | "stopping"
  | "stopped"
  | "failed";

export type KernelErrorCode =
  | "TOOL_ERROR"
  | "APPROVAL_DENIED"
  | "APPROVAL_EXPIRED"
  | "QUOTA_EXCEEDED"
  | "PROVIDER_ERROR"
  | "VALIDATION_ERROR"
  | "ISOLATION_VIOLATION"
  | "REQUEST_TIMEOUT"
  | "MODULE_NOT_FOUND"
  | "MODULE_ALREADY_REGISTERED"
  | "INVALID_TRANSITION"
  | "INTERNAL_ERROR";

export type MessageKind = "event" | "request" | "response";

export interface ToolDefinition {
  name: string;
  description: string;
  moduleId: ModuleId;
  // JSON Schema for the tool's input, kept as plain data (no validator here).
  inputSchema: Record<string, unknown>;
}

export interface ModuleManifest {
  id: ModuleId;
  version: string;
  // Tool names the module provides, bus topics it emits, topics it listens to.
  provides: Array<string>;
  emits: Array<string>;
  subscribes: Array<string>;
  // The module's own config slice (plain data, never secrets).
  config?: Record<string, unknown>;
}

export interface KernelMessage {
  id: string;
  topic: string;
  from: ModuleId;
  to?: ModuleId;
  kind: MessageKind;
  correlationId?: string;
  replyTo?: string;
  at: string;
  payload: unknown;
}

export interface KernelEvent {
  seq: number;
  at: string;
  message: KernelMessage;
}

export type MessageHandler = (message: KernelMessage) => void | Promise<void>;

export interface PublishOptions {
  from?: ModuleId;
  to?: ModuleId;
  kind?: MessageKind;
  correlationId?: string;
  replyTo?: string;
}

export interface RequestOptions {
  from?: ModuleId;
  timeoutMs?: number;
}

export interface MessageBus {
  publish(topic: string, payload: unknown, options?: PublishOptions): KernelMessage;
  // Ingest a message built elsewhere (e.g. a remote IPC host) with its
  // own id/at preserved, so traces match across processes.
  ingest(message: KernelMessage): KernelMessage;
  subscribe(topic: string, handler: MessageHandler): () => void;
  // Every message, any topic — the IPC transport's routing hook.
  subscribeAll(handler: MessageHandler): () => void;
  request<T>(topic: string, payload: unknown, options?: RequestOptions): Promise<T>;
  respond(message: KernelMessage, payload: unknown, from?: ModuleId): void;
  eventLog(): Array<KernelEvent>;
  eventLogSince(seq: number): Array<KernelEvent>;
}

export interface Logger {
  debug(message: string, meta?: Record<string, unknown>): void;
  info(message: string, meta?: Record<string, unknown>): void;
  warn(message: string, meta?: Record<string, unknown>): void;
  error(message: string, meta?: Record<string, unknown>): void;
}

export interface SessionContext {
  sessionId: string;
  userId: string;
  locale: "ar" | "en";
  computerId?: string;
  createdAt: string;
}

export type ComputerMode = "private" | "shared";

export interface ProviderEndpoint {
  provider: "openrouter" | "nvidia" | "zhipu";
  baseUrl: string;
  model?: string;
  // Name of the environment variable holding the key — never the key itself.
  apiKeyEnv: string;
}

export interface ServerConfig {
  host: string;
  port: number;
}

export interface LimitsConfig {
  messagesPerDay: number;
  maxConcurrentWorkers: number;
}

export interface StorageConfig {
  dataDir: string;
}

export interface KernelConfig {
  server: ServerConfig;
  computerMode: ComputerMode;
  providers: Array<ProviderEndpoint>;
  limits: LimitsConfig;
  storage: StorageConfig;
}

export interface ModuleContext {
  // The ONLY things a module ever receives: bus + config + logger.
  // No module reference, no registry, no direct access to other modules.
  bus: MessageBus;
  config: KernelConfig;
  logger: Logger;
  // The module's own slice of config (from its manifest), nothing else's.
  moduleConfig: Record<string, unknown>;
}

export interface ModuleInstance {
  start?: () => void | Promise<void>;
  stop?: () => void | Promise<void>;
  health?: () => boolean | string;
  tools?: Array<ToolDefinition>;
}

export type ModuleFactory = (context: ModuleContext) => ModuleInstance | Promise<ModuleInstance>;
