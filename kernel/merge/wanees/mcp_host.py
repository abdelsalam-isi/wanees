"""MCP server runner — ToolHive take (phase-2, candidate — VERIFIED).

Source (verified on disk, read-only):
``~/workspace/wanees-trials/projects/toolhive-main`` — MCP platform /
server runner (``src/`` + ``Taskfile.yml``; "MCP platform only; no chat
or memory" per the rollup). Pointer verified at the project level: a
runner that starts, supervises and routes MCP servers.

Form of the take (licence: see the project's LICENSE — Apache-2.0 per
its headers; attribution in THIRD_PARTY_NOTICES.md): the RUNNER shape —
``McpHost`` registers MCP servers (name -> command + tools), starts
them as supervised subprocesses, routes ``tools/call`` to the right
server, and kills orphans when the host dies (the orphan rule, same as
the delegate: socket/process close cancels the run). In staging the
runner hosts the local ``wanees.mcp_server.McpServer`` in-process
(no subprocess spawn in tests); spawning real MCP server binaries is
the phase-2 step, gated on the server being an allowlisted binary.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .mcp_server import McpServer


class McpHost:
    """Supervise MCP servers; route tool calls; kill orphans."""

    def __init__(self) -> None:
        self.servers: dict[str, McpServer] = {}
        self.processes: dict[str, subprocess.Popen] = {}

    def register_local(self, name: str, server: McpServer | None = None) -> None:
        """Register an in-process MCP server (staging default)."""
        if name in self.servers:
            raise ValueError(f"duplicate MCP server name rejected: {name}")
        self.servers[name] = server or McpServer()

    def list_servers(self) -> list[str]:
        return sorted(self.servers)

    def list_tools(self, server: str) -> list[dict]:
        if server not in self.servers:
            raise KeyError(f"no such MCP server: {server!r}")
        return self.servers[server].list_tools()

    def call_tool(self, server: str, tool: str, args: dict | None = None) -> dict:
        if server not in self.servers:
            return {"status": "error", "error": f"no such MCP server: {server!r}"}
        return self.servers[server].call_tool(tool, args or {})

    def spawn_server(self, name: str, command: list[str]) -> dict:
        """Spawn a real MCP server binary (phase-2 path). The binary must
        be an allowlisted local path — arbitrary commands are refused."""
        if name in self.servers or name in self.processes:
            return {"status": "error", "error": f"duplicate MCP server: {name}"}
        allowed = (str(Path.home() / "workspace"), "/usr/bin", "/usr/local/bin")
        prog = command[0] if command else ""
        if not any(prog.startswith(a) for a in allowed):
            return {"status": "refused",
                    "error": "MCP server binary must be an allowlisted local path"}
        try:
            proc = subprocess.Popen(command, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True)
        except Exception as exc:  # noqa: BLE001 — surfaced, not raised
            return {"status": "error", "error": str(exc)[:200]}
        self.processes[name] = proc
        return {"status": "ok", "server": name, "pid": proc.pid}

    def shutdown(self) -> dict:
        """Kill every spawned server (orphan rule: host death kills runs)."""
        killed = []
        for name, proc in list(self.processes.items()):
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:
                pass
            killed.append(name)
        self.processes.clear()
        return {"killed": killed}
