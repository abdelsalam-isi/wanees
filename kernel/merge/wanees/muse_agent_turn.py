"""Full MuseAgent.run() turn — closes the slice-1 caveat (slice 2).

Slice 1 left this open: "a full ``MuseAgent.run()`` turn owning the chat
is NOT wired yet (main-loop composition, slice 2)". This module wires
it: the REAL nanoMuse ``MuseAgent`` (trial tree, read-only, never
edited) runs a turn in the staging venv (``merge/.venv-slice1-main`` —
pydantic + httpx + openai present), with:

- LLM via nanoMuse's own factory, OpenRouter-compatible endpoint
  (OpenRouter free Nemotron — the proven fallback model), key via
  environment only (name only in code/logs, value never printed);
- real Sentinel (ask mode, HeadlessUI that DENIES every approval —
  fail-closed: a proof turn that needs approval stops, never runs
  blind);
- real MemoryStore (staging data dir — never the trial tree, never
  live v1);
- tools: nanoMuse Remember/Recall/Forget + Terminate only (safe set;
  the delegate_hermes tool shim is added by ``run_muse_turn`` callers
  that need delegation — the proof turn below does not);
- a task budget (max 30 steps, token cap from the session guard).

This is the main-loop composition: the WaneesLoop owns routing +
proactive delivery; a turn that needs the real nanoMuse loop runs here.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

from . import config, delegate

_MUSE_DATA = config.DATA_DIR / "muse-agent"


def _ensure_nanomuse_on_path() -> None:
    import sys
    tree = str(config.NANOMUSE_TREE)
    if tree not in sys.path:
        sys.path.insert(0, tree)


def build_agent(user_id: str, session_id: str):
    """Construct the real MuseAgent for a staging turn. Returns
    (agent, ui, data_dir). Raises with a clear reason when the real
    nanoMuse package cannot be constructed here."""
    _ensure_nanomuse_on_path()
    delegate._load_dotenv()
    from nanomuse.agent.core import MuseAgent
    from nanomuse.config import Settings
    from nanomuse.llm import budget as task_budget  # noqa: F401  (used in run)
    from nanomuse.llm.factory import create_llm
    from nanomuse.memory.store import MemoryStore
    from nanomuse.sentinel.audit import AuditLog
    from nanomuse.sentinel.gate import Sentinel
    from nanomuse.tools.base import ToolCollection
    from nanomuse.tools.memory_tools import Forget, Recall, Remember
    from nanomuse.tools.terminate import Terminate
    from nanomuse.ui import HeadlessUI

    data_dir = _MUSE_DATA / user_id
    (data_dir / "workspace").mkdir(parents=True, exist_ok=True)
    key_name = config.provider_configured() or "OPENROUTER_API_KEY"
    api_key = os.environ.get("OPENROUTER_API_KEY", "") or os.environ.get("NVIDIA_API_KEY", "")
    settings = Settings(data_dir=data_dir)
    settings.llm.provider = "openai"
    settings.llm.base_url = "https://openrouter.ai/api/v1"
    settings.llm.model = delegate.FALLBACK_MODEL
    settings.llm.api_key = api_key
    settings.llm.max_tokens = 4096
    settings.agent.workspace = data_dir / "workspace"
    settings.agent.language = "ar"
    settings.sentinel.mode = "ask"
    ui = HeadlessUI(approve=False)  # fail-closed: proof turns deny approvals
    audit = AuditLog(data_dir / "audit.jsonl", session_id=session_id)
    sentinel = Sentinel(settings.sentinel, audit, ui)
    memory = MemoryStore(data_dir / "memory.db")
    tools = ToolCollection(Terminate())
    for tool_cls in (Remember, Recall, Forget):
        try:
            tools.add(tool_cls(memory))  # type: ignore[arg-type]
        except Exception:
            try:
                tools.add(tool_cls(store=memory))  # type: ignore[call-arg]
            except Exception:
                pass
    agent = MuseAgent(settings, create_llm(settings.llm, data_dir),
                      tools, sentinel, ui, audit, memory=memory,
                      session_file=None, conversation_id=session_id)
    return agent, ui, data_dir


def run_muse_turn(user_id: str, session_id: str, text: str) -> dict:
    """Run one real MuseAgent turn. Returns reply + evidence.

    The turn owns the chat: recall -> model -> Sentinel-guarded tools ->
    reply. Approvals are denied by the HeadlessUI, so a turn that needs
    one ends parked/denied — recorded, never executed.
    """
    _ensure_nanomuse_on_path()
    from nanomuse.llm import budget as task_budget
    agent, ui, data_dir = build_agent(user_id, session_id)
    settings = agent.settings
    token = task_budget.begin(settings.agent.budget)
    try:
        reply = asyncio.run(agent.run(text, run="person"))
    finally:
        task_budget.end(token)
    approvals = [e[1] for e in ui.events if e[0] == "approval"]
    tool_calls = [e[1] for e in ui.events if e[0] == "tool_call"]
    sentinel_events = [e[1] for e in ui.events if e[0] == "sentinel"]
    return {"status": "ok", "reply": reply, "user_id": user_id,
            "session_id": session_id, "model": settings.llm.model,
            "provider": "openrouter", "approvals_requested": approvals,
            "tool_calls": tool_calls, "sentinel": sentinel_events,
            "data_dir": str(data_dir),
            "note": "real MuseAgent.run() turn; approvals denied by "
                    "HeadlessUI (fail-closed)"}
