// kernel/src/lifecycle.ts
// The module lifecycle state machine.
//
// Why a machine, not ad-hoc flags: "is it running?" must have exactly one
// answer everywhere, and illegal moves (stop a module that never started,
// restart a stopped one) must fail loudly at the transition, not silently
// corrupt state later.
//
// Shape: registered -> starting -> running -> stopping -> stopped, plus
// failed. `stopped` is terminal (restart = re-register); `failed` allows
// one retry back to `starting`, or a clean move to `stopped`.

import { KernelError } from "./errors.ts";
import type { ModuleState } from "./types.ts";

const TRANSITIONS: Record<ModuleState, Array<ModuleState>> = {
  registered: ["starting"],
  starting: ["running", "failed"],
  running: ["stopping", "failed"],
  stopping: ["stopped", "failed"],
  stopped: [],
  failed: ["starting", "stopped"],
};

export class LifecycleMachine {
  state: ModuleState;

  constructor(initial: ModuleState = "registered") {
    this.state = initial;
  }

  canTransition(to: ModuleState): boolean {
    return TRANSITIONS[this.state].includes(to);
  }

  transition(to: ModuleState): ModuleState {
    if (!this.canTransition(to)) {
      throw new KernelError(
        "INVALID_TRANSITION",
        `Illegal lifecycle transition: ${this.state} -> ${to}`,
        { details: { from: this.state, to } },
      );
    }
    this.state = to;
    return this.state;
  }
}
