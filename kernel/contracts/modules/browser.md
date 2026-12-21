# browser

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Headed/headless Chromium session (navigate/click/type/snapshot/extract),
cookie/profile store surviving restarts, secrets path where credentials never
enter the model transcript.

## Source #1

**gemini-cli** — `packages/core/src/agents/browser/browserAgentFactory.ts` +
`browserManager.ts`; H7 43/50; Apache-2.0, CODE.

## Owns

Chromium session, cookie/profile store, secrets path.

## Talks to (via kernel)

Agent loop, account vault, approval gate.

## Interface

- Tools: `browser.open` / `browser.act` / `browser.extract`
- Topics: `browser.navigated`, `browser.login-required`
