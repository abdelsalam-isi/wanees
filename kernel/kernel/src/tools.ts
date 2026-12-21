// kernel/src/tools.ts
// Tool registry: kernel-wide unique <module>.<verb> tool names.
//
// Gap 1 (plan §3d): the skeleton had only the ToolDefinition type, so
// nothing stopped two modules claiming the same tool name. Hermes' 322
// tools + nanoMuse's tools register here as <module>.<verb>; a collision
// is rejected at registration time, never at call time.
//
// Error-code note: the 12 KernelErrorCode values are a closed contract,
// so a duplicate tool name reuses MODULE_ALREADY_REGISTERED (the
// contract's "duplicate registration is an error" code) with details
// naming the tool and both claimants.

import { KernelError, ValidationError } from "./errors.ts";
import type { ToolDefinition } from "./types.ts";

const TOOL_NAME_RE = /^[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*$/;

export class ToolRegistry {
  tools: Map<string, ToolDefinition>;

  constructor() {
    this.tools = new Map();
  }

  register(def: ToolDefinition): void {
    if (!def || typeof def.name !== "string" || !TOOL_NAME_RE.test(def.name)) {
      throw new ValidationError(
        `Tool name must be "<module>.<verb>" (lowercase kebab-case): ${JSON.stringify(def?.name)}`,
      );
    }
    const [modulePart] = def.name.split(".");
    if (modulePart !== def.moduleId) {
      throw new ValidationError(
        `Tool "${def.name}" must start with its owning module id "${def.moduleId}"`,
      );
    }
    if (typeof def.description !== "string" || def.description.length === 0) {
      throw new ValidationError(`Tool "${def.name}" must have a non-empty description`);
    }
    const existing = this.tools.get(def.name);
    if (existing) {
      throw new KernelError(
        "MODULE_ALREADY_REGISTERED",
        `Tool "${def.name}" is already registered by module "${existing.moduleId}" (attempted by "${def.moduleId}")`,
        { details: { tool: def.name, existingModule: existing.moduleId, attemptedModule: def.moduleId } },
      );
    }
    this.tools.set(def.name, {
      name: def.name,
      description: def.description,
      moduleId: def.moduleId,
      inputSchema: def.inputSchema ?? {},
    });
  }

  registerAll(defs: Array<ToolDefinition>): void {
    for (const def of defs) this.register(def);
  }

  get(name: string): ToolDefinition | undefined {
    return this.tools.get(name);
  }

  has(name: string): boolean {
    return this.tools.has(name);
  }

  list(): Array<ToolDefinition> {
    return Array.from(this.tools.values());
  }

  listForModule(moduleId: string): Array<ToolDefinition> {
    return this.list().filter((def) => def.moduleId === moduleId);
  }

  // A module that is removed (re-register path) takes its tools with it.
  removeModule(moduleId: string): void {
    for (const [name, def] of Array.from(this.tools.entries())) {
      if (def.moduleId === moduleId) this.tools.delete(name);
    }
  }
}
