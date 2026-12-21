# code-loop

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Edit/run/observe cycle (file write/edit, shell serve/build/test, verifier that
opens the artifact itself — browser screenshot + console logs for web,
test-runner output for code — feeding failures back as next input), failure
signature (parsed "what broke, where"), loop guard (bounded retry budget,
explicit "verified" terminal state).

## Source #1

**Dyad** — `src/ipc/handlers/chat_stream_handlers.ts` (`run_build`, `run_tests`)
+ `tsc.ts`; CODE 90/100 (H4 45 + H36 45); MIT, CODE.

## Owns

Edit/run/observe cycle, failure signature, loop guard.

## Talks to (via kernel)

File tools + shell, browser/test runner, planner.

## Never owns

The model, the artifact.

## Interface

- Tools: `code-loop.build` / `code-loop.test` / `code-loop.verify`
- Topics: `code-loop.verified`, `code-loop.failed`
