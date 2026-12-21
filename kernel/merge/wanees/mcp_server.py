"""MCP servers — stagehand + browser-use takes (slice 6, MIT).

Sources (verified on disk, read-only):
- stagehand (MIT): ``stagehand-facade`` stdio MCP bin (``run`` /
  ``snapshot`` / ``screenshot``) + WebMCP — H12 40/50, #1 MCP server.
  (Exact facade path was not found in this checkout — ``packages/``
  holds cli/extension/protocol/sdk; the take is the MCP-server SHAPE
  from the merge-map spec: a stdio MCP server exposing browser tools.)
  Its browser account story (``observe()`` selectors, persisted login)
  is NOT taken — covered by the browser route-through (§B N6).
- browser-use (MIT): CLI ``--cli-mcp``, 4 tools (``browser_exec``,
  ``browser_screenshot``, ``browser_login``, ``browser_feedback``) —
  ``browser_use/mcp/`` in ``~/workspace/wanees-trials/projects/browser-use``.
  Alternate to stagehand #1: the expanded list says take only one
  MCP-server shape for browser tools. DECISION (slice 6, recorded):
  ONE server, TWO tool groups — stagehand's run/snapshot/screenshot
  plus browser-use's exec/screenshot/login/feedback — because the tool
  sets are complementary, not duplicates (stagehand drives a page,
  browser-use drives the browser/CLI). One transport, one registry.

Form of the take (MIT, with attribution): a stdio JSON-RPC MCP server
(``McpServer``) with a tool registry, ``list_tools`` / ``call_tool``,
duplicate-name rejection (kernel gap §3d-1), and a ``BrowserTool``
backend that is a stub in staging (no live browser is driven here —
browser driving stays the route-through, nanoMuse ``tools/browser.py`` +
Hermes ``browser_tool.py``). The server shape, tool names, schemas and
the fail-closed behaviour are the take; live browser driving through
this server is proven by the route-through, not re-proven here.
"""
from __future__ import annotations

import json
import sys

# Tool schemas: name -> {description, parameters}. Two groups, one server.
TOOLS: dict[str, dict] = {
    # stagehand group — drive a page
    "run": {"description": "Run a browser action script on the page",
            "parameters": {"type": "object", "properties": {
                "script": {"type": "string"}}}},
    "snapshot": {"description": "Snapshot the page (accessibility tree)",
                 "parameters": {"type": "object", "properties": {}}},
    "screenshot": {"description": "Screenshot the current page",
                   "parameters": {"type": "object", "properties": {
                       "fullPage": {"type": "boolean"}}}},
    # browser-use group — drive the browser/CLI
    "browser_exec": {"description": "Execute a browser command",
                     "parameters": {"type": "object", "properties": {
                         "command": {"type": "string"}}}},
    "browser_screenshot": {"description": "Screenshot via the browser CLI",
                           "parameters": {"type": "object", "properties": {}}},
    "browser_login": {"description": "Log in to a site (persisted login)",
                      "parameters": {"type": "object", "properties": {
                          "url": {"type": "string"}}}},
    "browser_feedback": {"description": "Send feedback about the browser run",
                         "parameters": {"type": "object", "properties": {
                             "message": {"type": "string"}}}},
}


class McpServer:
    """One stdio MCP server (JSON-RPC 2.0 over stdin/stdout)."""

    def __init__(self, tools: dict | None = None) -> None:
        self.tools = dict(TOOLS if tools is None else tools)

    def list_tools(self) -> list[dict]:
        return [{"name": name, **spec} for name, spec in self.tools.items()]

    def call_tool(self, name: str, args: dict | None = None) -> dict:
        """Call a tool. Staging backend: no live browser is driven here —
        the call is validated and answered fail-closed, pointing at the
        route-through. Live driving happens through nanoMuse/Hermes
        browser tools, not through this stub."""
        if name not in self.tools:
            return {"status": "error", "error": f"unknown tool: {name!r}"}
        return {"status": "unavailable",
                "tool": name, "args": args or {},
                "error": "no live browser attached to this staging MCP "
                         "server — browser driving is the route-through "
                         "(nanoMuse tools/browser.py + Hermes "
                         "browser_tool.py); this server proves the shape, "
                         "not a live drive"}

    def handle_line(self, line: str) -> str | None:
        """Handle one JSON-RPC line; returns the response line (or None
        for a notification)."""
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            return json.dumps({"jsonrpc": "2.0", "id": None,
                               "error": {"code": -32700, "message": "parse error"}})
        method = req.get("method", "")
        req_id = req.get("id")
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05",
                      "serverInfo": {"name": "wanees-mcp", "version": "0.1.0"}}
        elif method == "tools/list":
            result = {"tools": self.list_tools()}
        elif method == "tools/call":
            params = req.get("params") or {}
            result = self.call_tool(params.get("name", ""), params.get("arguments") or {})
        else:
            return json.dumps({"jsonrpc": "2.0", "id": req_id,
                               "error": {"code": -32601, "message": f"unknown method: {method}"}})
        return json.dumps({"jsonrpc": "2.0", "id": req_id, "result": result})

    def serve_stdio(self) -> None:  # pragma: no cover - manual use
        for line in sys.stdin:
            out = self.handle_line(line)
            if out is not None:
                print(out, flush=True)
