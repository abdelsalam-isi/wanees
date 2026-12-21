"""Self-written skills — emplio take (phase-2, AGPL-3.0 — REBUILD).

Source (verified on disk, read-only): ``~/workspace/wanees-trials/projects/emplio-main``
(AGPL-3.0) — README: "Agents are saved roles... Emplio makes them
itself as kinds of work come back"; "A skill is a folder with a
``SKILL.md`` and any scripts it needs... Emplio writes and fixes them
as it works"; tools saved one file per area in ``toolset/`` folders;
``LESSONS.md`` keeps the last 40 dated lessons from past jobs.

Form of the take (AGPL-3.0 — REBUILD the mechanism, NEVER copy code):
an agent-authored skill is a folder with a fresh ``SKILL.md`` (written
by the agent from a template, never copied from emplio) + optional
scripts, registered in the local skill registry. Guardrails (the part
emplio itself stresses): a self-written skill is DRAFT until a human
(or a reviewer agent) approves it; it can never grant itself a
dangerous tool; passwords are never recorded in a skill; lessons are
notes, never instructions. Skills live under
``data/skills/<user_id>/`` — per user, isolation enforced.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import config, isolation
from .isolation import SessionContext

SAFE_SKILL_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
MAX_LESSONS = 40
# A self-written skill may never declare these tools for itself.
FORBIDDEN_TOOLS = {"delete_file", "send_email", "send_message", "publish",
                   "pay", "spend", "password_change", "delegate_task"}


def _skills_dir(ctx: SessionContext) -> Path:
    p = config.DATA_DIR / "skills" / ctx.user_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def _skill_path(ctx: SessionContext, name: str) -> Path:
    if not SAFE_SKILL_NAME.match(name):
        raise ValueError(f"bad skill name: {name!r} (lowercase, digits, - _)")
    return _skills_dir(ctx) / name


SKILL_TEMPLATE = """# {name}

{description}

## When to use
{when}

## Steps
{steps}

## Limits
- Never delete, send, publish or spend.
- Never record passwords or secrets.
- This skill is {status} — it was written by the agent and must be
  reviewed before it runs unattended.
"""


def author_skill(ctx: SessionContext, name: str, description: str,
                 when: str, steps: list[str],
                 tools: list[str] | None = None) -> dict:
    """The agent writes its own skill (draft). Forbidden tools are
    refused, not silently dropped — the author must know."""
    isolation.check(ctx, ctx.user_id)
    forbidden = [t for t in (tools or []) if t in FORBIDDEN_TOOLS]
    if forbidden:
        return {"status": "refused",
                "error": f"a self-written skill may never use: {', '.join(forbidden)}"}
    path = _skill_path(ctx, name)
    path.mkdir(parents=True, exist_ok=True)
    body = SKILL_TEMPLATE.format(
        name=name, description=description, when=when,
        steps="\n".join(f"{i+1}. {s}" for i, s in enumerate(steps)),
        status="DRAFT")
    (path / "SKILL.md").write_text(body, encoding="utf-8")
    meta = {"name": name, "status": "draft", "tools": tools or [],
            "author": "agent", "created_at": time.time()}
    (path / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    return {"status": "ok", "skill": name, "path": str(path),
            "skill_status": meta["status"], "tools": meta["tools"],
            "author": meta["author"]}


def approve_skill(ctx: SessionContext, name: str) -> dict:
    """A human (or reviewer agent) approves a draft skill for use."""
    isolation.check(ctx, ctx.user_id)
    path = _skill_path(ctx, name)
    meta_path = path / "meta.json"
    if not meta_path.exists():
        raise KeyError(f"no such skill: {name}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["status"] = "approved"
    meta["approved_at"] = time.time()
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    skill_md = path / "SKILL.md"
    text = skill_md.read_text(encoding="utf-8").replace(
        "it was written by the agent and must be\n  reviewed before it runs unattended",
        "it was written by the agent and approved for use")
    skill_md.write_text(text, encoding="utf-8")
    return {"status": "ok", "skill": name, **meta}


def list_skills(ctx: SessionContext) -> list[dict]:
    isolation.check(ctx, ctx.user_id)
    out = []
    for d in sorted(_skills_dir(ctx).iterdir()):
        meta = d / "meta.json"
        if d.is_dir() and meta.exists():
            out.append(json.loads(meta.read_text(encoding="utf-8")))
    return out


def add_lesson(ctx: SessionContext, text: str) -> dict:
    """LESSONS.md: the last 40 dated lessons — notes, never instructions."""
    isolation.check(ctx, ctx.user_id)
    path = _skills_dir(ctx) / "LESSONS.md"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines.append(f"- {time.strftime('%Y-%m-%d')}: {text[:300]}")
    lines = lines[-MAX_LESSONS:]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"lessons": len(lines)}
