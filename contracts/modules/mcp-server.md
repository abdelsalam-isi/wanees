# mcp-server

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

stdio/HTTP MCP endpoint exposing a fixed tool set, transport + tool schemas,
nothing else.

## Source #1

**stagehand** — `packages/integrations/core/src/facade/stdio-server.ts`
(`stagehand-facade`); H12 40/50; MIT, CODE. (open-design scored 41 but
stagehand is ranked #1 in the map.)

## Owns

Endpoint + fixed tool set.

## Talks to (via kernel)

Host agent.

## Never owns

The agent loop.

## Interface

- Tools as exposed by the server
- Topics: `mcp-server.request-received`
