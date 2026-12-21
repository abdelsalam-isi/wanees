"""Muse-style orchestration — kernel-managed coordinator + workers.

Owner core correction (1 Dec 2026): Wanees works exactly like Muse —
the main assistant talks to the user AND distributes heavy work to
sub-agents. This module is that orchestration, kernel-managed:

- A heavy/multi-part task is decomposed into sub-tasks; each worker is a
  bounded delegation (Hermes via delegate_hermes) or a kernel tool action,
  with its own brief, sub-budget (per-worker session token guard + shared
  daily quota/cost caps booked exactly), and workspace scope.
- Workers run in parallel; the ledger tracks pending/running/done/failed.
- One nesting level: a worker may coordinate its own piece (depth cap 2:
  main -> coordinator workers -> their workers). Hermes' own delegate_task
  stays excluded — sub-agents are kernel-spawned and kernel-gated.
- Safety is inherited: every worker runs under the Sentinel gate
  (consequential actions park on cards; F1–F4 apply), per-user isolation,
  and a per-worker audit trail.
- The coordinator verifies each worker's claim (non-empty result; file
  claims checked on disk), merges results, names failures honestly, and
  reports proactively (Wanees messages first) via wanees.proactive.
- Chat stays responsive: run_task returns immediately; status is queryable
  live («مين شغال على إيه؟»).
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import audit, config, isolation, proactive
from .isolation import SessionContext

MAX_DEPTH = 2
_EXECUTOR = ThreadPoolExecutor(max_workers=6, thread_name_prefix="wanees-worker")
_LOCK = threading.Lock()


def _db_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "orchestration.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()), timeout=10.0)
    c.execute("CREATE TABLE IF NOT EXISTS runs ("
              "id TEXT PRIMARY KEY, user_id TEXT, session_id TEXT, task TEXT,"
              " status TEXT, created_at REAL, finished_at REAL,"
              " merged_summary TEXT, output_file TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS workers ("
              "id TEXT PRIMARY KEY, run_id TEXT, parent_id TEXT, depth INTEGER,"
              " kind TEXT, brief TEXT, status TEXT, budget_tokens INTEGER,"
              " tokens_used INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0,"
              " result TEXT, error TEXT, verify_note TEXT,"
              " started_at REAL, finished_at REAL)")
    c.commit()
    return c


def _set_worker(wid: str, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    c = _conn()
    try:
        c.execute(f"UPDATE workers SET {cols} WHERE id=?",
                  (*fields.values(), wid))
        c.commit()
    finally:
        c.close()


def _set_run(rid: str, **fields) -> None:
    cols = ", ".join(f"{k}=?" for k in fields)
    c = _conn()
    try:
        c.execute(f"UPDATE runs SET {cols} WHERE id=?", (*fields.values(), rid))
        c.commit()
    finally:
        c.close()


# --- decomposition -------------------------------------------------------------

_HEAVY_VERBS = re.compile(r"ابحث|لخّص|لخص|اكتب|قارن|جهّز|جهز|راجع|حلّل|حلل|ابحثي")


def decompose(task: str, subtasks: list | None = None) -> list[dict]:
    """Explicit subtasks win; else split numbered/segmented heavy tasks."""
    if subtasks:
        out = []
        for s in subtasks:
            if isinstance(s, str):
                out.append({"kind": "delegate", "brief": s})
            else:
                out.append({"kind": s.get("kind", "delegate"),
                            "brief": s.get("brief", ""),
                            "tool": s.get("tool"), "args": s.get("args") or {},
                            "expect_file": s.get("expect_file"),
                            "expect_contains": s.get("expect_contains") or [],
                            "subtasks": s.get("subtasks")})
        return out
    parts = [p.strip(" -•") for p in re.split(r"\n|؛|;", task or "") if p.strip()]
    numbered = [p for p in parts if re.match(r"^\d+[\.\)\-]\s*", p)]
    if len(numbered) >= 2:
        return [{"kind": "delegate",
                 "brief": re.sub(r"^\d+[\.\)\-]\s*", "", p)} for p in numbered]
    if len(parts) >= 2 and _HEAVY_VERBS.search(task or ""):
        return [{"kind": "delegate", "brief": p} for p in parts]
    return [{"kind": "delegate", "brief": task}]


def is_heavy(task: str) -> bool:
    return len(decompose(task)) >= 2


# --- worker execution ------------------------------------------------------------

def _default_worker(ctx: SessionContext, spec: dict) -> dict:
    if spec.get("kind") == "tool":
        from . import tools
        out = tools.call(ctx, spec["tool"], **(spec.get("args") or {}))
        return {"status": out.get("status", "ok"),
                "resultText": json.dumps(out, ensure_ascii=False)[:4000],
                "raw": out,
                "usage": {"tokens": 0, "cost_usd": 0.0, "model_calls": 0}}
    from .delegate import delegate_hermes
    # Gate inheritance, exactly: classify first. SAFE workers run (the
    # run itself was user-initiated); ASK-class workers park on a card
    # through the normal delegation gate; DENY never runs.
    from . import sentinel_gate
    gated = sentinel_gate.guard_delegation(ctx, spec["brief"], trigger="user")
    # F3 wave, coordinator form: a SAFE-classified, non-consequential,
    # untainted worker runs (the run itself was user-initiated in chat);
    # anything else keeps the guard's decision (ASK parks, DENY refuses).
    if gated["decision"] == "ASK":
        from . import policy as _policy, taint as _taint
        cls = gated.get("classification") or {}
        if (cls.get("decision") == "SAFE"
                and not gated.get("consequential")
                and not _taint.is_tainted(ctx.user_id, ctx.session_id)):
            return delegate_hermes(ctx, spec["brief"], trigger="user",
                                   gate_checked=True)
    if gated["decision"] == "DENY":
        return {"status": "blocked", "resultText": "",
                "note": "worker denied by gate: " + "; ".join(gated["reasons"]),
                "error_kind": "gate_denied",
                "usage": {"tokens": 0, "cost_usd": 0.0, "model_calls": 0}}
    if gated["decision"] == "ASK":
        card = gated.get("card") or {}
        from . import gate as _gate
        return {"status": "parked", "approval_id": card.get("id"),
                "resultText": _gate.parked_reply(card) if card else "",
                "note": "worker parked on approval card; nothing ran",
                "usage": {"tokens": 0, "cost_usd": 0.0, "model_calls": 0}}
    return delegate_hermes(ctx, spec["brief"], trigger="user",
                           gate_checked=True)


def _verify(ctx: SessionContext, spec: dict, result: dict) -> tuple[bool, str]:
    text = (result.get("resultText") or "").strip()
    status = result.get("status")
    if status == "parked":
        return True, f"parked on card {result.get('approval_id')} (gate inherited)"
    if status in ("blocked", "refused", "error", "failed"):
        return False, f"worker status={status}: {result.get('note') or result.get('error_kind') or ''}"
    if not text:
        return False, "empty result"
    ef = spec.get("expect_file")
    if ef:
        p = isolation.user_workspace(ctx) / ef
        if not p.exists():
            return False, f"claimed file {ef} missing on disk"
        content = p.read_text(encoding="utf-8", errors="replace")
        for marker in spec.get("expect_contains") or []:
            if marker not in content:
                return False, f"file {ef} missing marker {marker!r}"
        return True, f"file {ef} verified ({len(content)} chars)"
    return True, f"result verified ({len(text)} chars)"


def _run_worker(ctx: SessionContext, run_id: str, wid: str, spec: dict,
                depth: int, worker_fn, budget_tokens: int) -> dict:
    _set_worker(wid, status="running", started_at=time.time())
    audit.audit(ctx.user_id, "orchestrator.worker.started",
                {"run_id": run_id, "worker_id": wid, "depth": depth,
                 "kind": spec.get("kind"), "brief": (spec.get("brief") or "")[:200],
                 "budget_tokens": budget_tokens})
    sub_ctx = SessionContext(user_id=ctx.user_id,
                             session_id=f"{ctx.session_id}:run{run_id}:{wid}")
    try:
        # Per-worker sub-budget: the worker's own session token guard.
        from .session_tokens import SessionTokenGuard, estimate_tokens
        guard = SessionTokenGuard(ctx.user_id, sub_ctx.session_id,
                                  budget=budget_tokens)
        gate = guard.check(estimate_tokens(spec.get("brief") or ""))
        if not gate["allowed"]:
            raise RuntimeError(f"worker sub-budget exhausted: {gate}")
        used_before = guard.status()["used"]
        result = worker_fn(sub_ctx, spec)
        # One nesting level: a worker may coordinate its own piece.
        children = spec.get("subtasks") or result.get("subtasks")
        if children:
            if depth >= MAX_DEPTH:
                result = {**result, "note": (result.get("note") or "")
                          + " [depth cap reached: sub-subtasks refused]"}
            else:
                child_specs = decompose("", children)
                child_results = _spawn_workers(
                    ctx, run_id, child_specs, depth + 1, worker_fn,
                    budget_tokens, parent_id=wid)
                merged_child = "\n".join(
                    f"- {r['brief'][:60]}: {r['status']}" for r in child_results)
                result = {**result,
                          "resultText": (result.get("resultText") or "")
                          + "\n[coordinated sub-workers]\n" + merged_child}
        usage = result.get("usage") or {}
        # Booked exactly once: delegate workers book into this same session
        # guard inside run_real; read the ledger delta instead of re-booking.
        tokens = max(0, guard.status()["used"] - used_before) \
            or int(usage.get("tokens") or 0)
        ok, note = _verify(sub_ctx, spec, result)
        status = "done" if ok else "failed"
        _set_worker(wid, status=status, tokens_used=tokens,
                    cost_usd=float(usage.get("cost_usd") or 0.0),
                    result=(result.get("resultText") or "")[:8000],
                    error=None if ok else note, verify_note=note,
                    finished_at=time.time())
        audit.audit(ctx.user_id, f"orchestrator.worker.{status}",
                    {"run_id": run_id, "worker_id": wid, "tokens": tokens,
                     "verify": note})
        return {"worker_id": wid, "brief": spec.get("brief") or "",
                "status": status, "result": result, "verify_note": note,
                "tokens": tokens}
    except Exception as exc:
        _set_worker(wid, status="failed", error=f"{type(exc).__name__}: {exc}",
                    finished_at=time.time())
        audit.audit(ctx.user_id, "orchestrator.worker.failed",
                    {"run_id": run_id, "worker_id": wid,
                     "error": f"{type(exc).__name__}: {exc}"})
        return {"worker_id": wid, "brief": spec.get("brief") or "",
                "status": "failed", "result": {}, "verify_note": str(exc),
                "tokens": 0}


def _spawn_workers(ctx: SessionContext, run_id: str, specs: list[dict],
                   depth: int, worker_fn, budget_tokens: int,
                   parent_id: str | None = None) -> list[dict]:
    per_worker = max(1000, budget_tokens // max(1, len(specs)))
    wids = []
    c = _conn()
    try:
        for spec in specs:
            wid = "w-" + uuid.uuid4().hex[:10]
            wids.append(wid)
            c.execute("INSERT INTO workers(id,run_id,parent_id,depth,kind,brief,"
                      "status,budget_tokens) VALUES(?,?,?,?,?,?,?,?)",
                      (wid, run_id, parent_id, depth, spec.get("kind", "delegate"),
                       spec.get("brief") or "", "pending", per_worker))
        c.commit()
    finally:
        c.close()
    futures = [_EXECUTOR.submit(_run_worker, ctx, run_id, wid, spec, depth,
                                worker_fn, per_worker)
               for wid, spec in zip(wids, specs)]
    return [f.result() for f in futures]


# --- coordinator -----------------------------------------------------------------

def run_task(ctx: SessionContext, task: str, subtasks: list | None = None,
             worker_fn=None, budget_tokens: int = 150000,
             output_file: str | None = None, sender=None,
             now: float | None = None) -> str:
    """Start a coordinated run; returns run_id immediately (non-blocking)."""
    isolation.check(ctx, ctx.user_id)
    worker_fn = worker_fn or _default_worker
    specs = decompose(task, subtasks)
    run_id = "run-" + uuid.uuid4().hex[:10]
    c = _conn()
    try:
        c.execute("INSERT INTO runs(id,user_id,session_id,task,status,created_at)"
                  " VALUES(?,?,?,?,?,?)",
                  (run_id, ctx.user_id, ctx.session_id, task, "running",
                   time.time()))
        c.commit()
    finally:
        c.close()
    audit.audit(ctx.user_id, "orchestrator.run.started",
                {"run_id": run_id, "task": task[:200], "workers": len(specs)})

    def _coordinate():
        results = _spawn_workers(ctx, run_id, specs, depth=1,
                                 worker_fn=worker_fn,
                                 budget_tokens=budget_tokens)
        done = [r for r in results if r["status"] == "done"]
        failed = [r for r in results if r["status"] != "done"]
        lines = []
        for r in results:
            mark = "✅" if r["status"] == "done" else "❌"
            lines.append(f"{mark} {(r['brief'] or '')[:80]} — {r['status']}"
                         f" ({r['verify_note']})")
        merged_parts = []
        for r in done:
            txt = (r["result"].get("resultText") or "").strip()
            if txt:
                merged_parts.append(f"## {(r['brief'] or '')[:80]}\n{txt}")
        merged = "\n\n".join(merged_parts)
        out_rel = output_file or f"orchestrator/{run_id}-summary.md"
        written = None
        if merged:
            from . import tools
            w = tools.call(ctx, "file_write", rel=out_rel, content=merged)
            if w.get("status") in ("ok", "written", "saved") or w.get("path"):
                written = out_rel
        run_status = "done" if not failed else "completed_with_failures"
        _set_run(run_id, status=run_status, finished_at=time.time(),
                 merged_summary=merged[:8000], output_file=written)
        audit.audit(ctx.user_id, "orchestrator.run.merged",
                    {"run_id": run_id, "done": len(done), "failed": len(failed),
                     "output_file": written})
        headline = (f"خلصت الشغل اللي وزعته ({len(done)}/{len(results)} عامل نجح)"
                    if not failed else
                    f"خلصت جزئيًا: {len(done)}/{len(results)} عامل نجح، "
                    f"وفيه {len(failed)} فشل هقولهولك بصراحة")
        body = headline + "\n\n" + "\n".join(lines)
        if failed:
            body += "\n\nاللي فشل:\n" + "\n".join(
                f"- {(r['brief'] or '')[:80]}: {r['verify_note']}" for r in failed)
        if written:
            body += f"\n\nالملخص المدمج اتكتب في: {written}"
        proactive.initiate(ctx, "completion", body, topic="orchestration",
                           sender=sender, now=now)
        return run_id

    threading.Thread(target=_coordinate, daemon=True,
                     name=f"wanees-coordinator-{run_id}").start()
    return run_id


def wait_run(run_id: str, timeout: float = 600.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = status(run_id=run_id)
        if st["runs"] and st["runs"][0]["status"] != "running":
            return st
        time.sleep(0.2)
    return status(run_id=run_id)


def status(ctx: SessionContext | None = None, run_id: str | None = None) -> dict:
    c = _conn()
    try:
        if run_id:
            runs = c.execute("SELECT id,user_id,task,status,output_file"
                             " FROM runs WHERE id=?", (run_id,)).fetchall()
        elif ctx is not None:
            runs = c.execute("SELECT id,user_id,task,status,output_file"
                             " FROM runs WHERE user_id=? ORDER BY created_at DESC"
                             " LIMIT 5", (ctx.user_id,)).fetchall()
        else:
            runs = c.execute("SELECT id,user_id,task,status,output_file"
                             " FROM runs ORDER BY created_at DESC LIMIT 5").fetchall()
        out = []
        for rid, uid, task, rstatus, ofile in runs:
            ws = c.execute("SELECT id,parent_id,depth,kind,brief,status,"
                           "budget_tokens,tokens_used,verify_note,error"
                           " FROM workers WHERE run_id=? ORDER BY started_at, id",
                           (rid,)).fetchall()
            out.append({"run_id": rid, "user_id": uid, "task": task,
                        "status": rstatus, "output_file": ofile,
                        "workers": [{"worker_id": w[0], "parent_id": w[1],
                                     "depth": w[2], "kind": w[3],
                                     "brief": w[4], "status": w[5],
                                     "budget_tokens": w[6],
                                     "tokens_used": w[7],
                                     "verify_note": w[8], "error": w[9]}
                                    for w in ws]})
    finally:
        c.close()
    return {"runs": out}


def active_workers(user_id: str | None = None) -> list[dict]:
    c = _conn()
    try:
        q = ("SELECT w.id,w.run_id,w.depth,w.brief,w.status,w.tokens_used"
             " FROM workers w JOIN runs r ON r.id=w.run_id"
             " WHERE w.status IN ('pending','running')")
        args: tuple = ()
        if user_id:
            q += " AND r.user_id=?"
            args = (user_id,)
        rows = c.execute(q, args).fetchall()
    finally:
        c.close()
    return [{"worker_id": r[0], "run_id": r[1], "depth": r[2], "brief": r[3],
             "status": r[4], "tokens_used": r[5]} for r in rows]


_STATUS_RE = re.compile(r"مين شغال|حالة الشغل|العمال|مين بيشتغل|وصلت لفين في الشغل")


def handle_status_query(ctx: SessionContext, text: str) -> str | None:
    if not _STATUS_RE.search(text or ""):
        return None
    st = status(ctx)
    if not st["runs"]:
        return "مفيش شغل موزع دلوقتي — كله هادي."
    lines = []
    for run in st["runs"][:3]:
        lines.append(f"📋 {run['task'][:70]} — {run['status']}")
        for w in run["workers"]:
            icon = {"done": "✅", "failed": "❌", "running": "⏳",
                    "pending": "🕐"}.get(w["status"], "•")
            lines.append(f"  {icon} {(w['brief'] or '')[:60]} — {w['status']}"
                         f" (tokens: {w['tokens_used']}/{w['budget_tokens']})")
    return "\n".join(lines)
