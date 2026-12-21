# mcp-client

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Server registry/config, transports (stdio/SSE/streamable HTTP), OAuth, tool
discovery + namespacing (`mcp__<server>__<tool>`), call routing with filtering.

## Source #1

**KiloCode** — `packages/opencode/src/mcp/` + `marketplace/mcp-entry.ts`;
H12 46/50, H67 46/50; MIT, CODE.

## Owns

Registry, transports, OAuth, discovery, routing.

## Talks to (via kernel)

Agent loop, approval gate, installer.

## Interface

- Tools: `mcp.call` / `mcp.list-servers`
- Topics: `mcp.server-added`, `mcp.tool-called`
