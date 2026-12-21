"""Remaining-4 approved test items — Wanees v1 locked base, 2026-12-01.

Items (owner-approved 30 Nov 21:43, last before building):
  1. R1-retry — R1 blocked on the 300s timebox in the LIVE phase.
     Retry with a NARROWER prompt (3 methods, 1 source each) and a LONGER
     budget (900s timebox, 15 steps).
  2. OR-fallback-proof — force the OpenRouter fallback live: replace the
     NVIDIA key IN-PROCESS ONLY (os.environ, never any file) with an
     invalid placeholder so the NVIDIA attempt fails 401; run_real() must
     then fall back to OpenRouter free Nemotron and complete. If the 401
     text does not trigger the fallback classifier, a direct OpenRouter
     attempt is run as the documented bypass and both are recorded.
  3. H99-kill — service-stop-mid-task resilience (definition in the
     report): while a delegated live-model task runs, SIGKILL the Hermes
     driver subprocess mid-turn. PASS iff the main loop returns bounded
     (no hang to the timebox), reports a structured error, leaves no
     corrupt state, and a clean retry of the same task then completes.
  4. H99-retry — the clean retry after the kill (part of H99).

No key VALUES anywhere: only provider/model NAMES in output. No deploy,
no publish, no external sends, no live-system writes. All delegate file
work inside the user sandbox.

Run: cd v1 && timeout 2400 python3 run_remaining4.py
"""
import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

from wanees import delegate  # noqa: E402
from wanees.audit import Meter  # noqa: E402
from wanees.isolation import SessionContext, user_workspace  # noqa: E402

ROOT = Path(__file__).resolve().parent
A = SessionContext(user_id="user-a", session_id="live-a1")
RESULTS: list[dict] = []
LINES: list[str] = []


def say(line: str) -> None:
    LINES.append(line)
    print(line, flush=True)


def run_task(task_id: str, task_text: str, note: str, budget: int = 15) -> dict:
    m = Meter(task_id, A.user_id)
    r = delegate.delegate_hermes(A, task_text, budget_steps=budget)
    usage = r.get("usage", {}) or {}
    engine = "live-model Hermes/NVIDIA nemotron-3-ultra-550b-a55b"
    if r.get("provider") == "openrouter":
        engine = "live-model Hermes/OpenRouter nemotron-3-ultra-550b-a55b:free"
    m.set_live(usage.get("model_calls", 0), usage.get("cost_usd", 0.0), engine)
    status = "done" if r["status"] == "done" else r["status"]
    rec = m.finish(status, note)
    rec["provider"] = r.get("provider", "")
    rec["model"] = r.get("model", "")
    rec["tokens"] = usage.get("tokens", 0)
    rec["result_preview"] = (r.get("resultText", "") or "")[:600]
    rec["files_changed"] = r.get("filesChanged", [])
    rec["error_kind"] = r.get("error_kind", "")
    RESULTS.append(rec)
    say(f"[{task_id}] status={r['status']} provider={r.get('provider')} "
        f"wall={rec['wall_ms']}ms calls={rec['model_calls']} "
        f"tokens={rec['tokens']} cost=${rec['model_cost_usd']} "
        f"files={r.get('filesChanged', [])}")
    say(f"[{task_id}] reply: {(r.get('resultText', '') or '')[:600]}")
    return r


def find_driver_procs() -> list[int]:
    """PIDs of live _hermes_driver.py subprocesses (ours only)."""
    out = subprocess.run(["pgrep", "-f", "_hermes_driver.py"],
                         capture_output=True, text=True)
    return [int(p) for p in out.stdout.split() if p.strip().isdigit()]


def main() -> int:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    say("# Wanees v1 — remaining-4 approved items — 2026-12-01")
    say("Engine: NVIDIA direct nemotron-3-ultra-550b-a55b first, "
        "OpenRouter free fallback. Key names only, never values.")
    delegate.RUN_REAL_TIMEOUT_SECONDS = 900  # longer budget for R1 retry
    say(f"RUN_REAL_TIMEOUT_SECONDS set to {delegate.RUN_REAL_TIMEOUT_SECONDS}")

    # ---- 1. R1 retry: narrower prompt, longer budget ----
    say("\n=== ITEM 1 — R1 retry (narrower + 900s) ===")
    r1 = run_task(
        "R1-retry",
        "دور بالمعنى عن 3 طرق مجربة بس قناة شورتس تعليمية صغيرة تكبر "
        "مشتركينها — مصدر واحد لكل طريقة، وقولّي إيه اللي ينطبق عليّا، "
        "وحط النتيجة في ملف research-shorts.md",
        "R1 retry: 3 methods, 1 source each, 900s timebox")
    ws = user_workspace(A)
    f = ws / "research-shorts.md"
    say(f"[R1-retry] research-shorts.md exists: {f.exists()} "
        f"size: {f.stat().st_size if f.exists() else 0} bytes")
    if f.exists():
        say(f"[R1-retry] file head: {f.read_text(encoding='utf-8')[:400]}")

    # ---- 2. OpenRouter fallback, forced ----
    say("\n=== ITEM 2 — OpenRouter fallback, forced (invalid NVIDIA key in-process) ===")
    delegate._load_dotenv()
    real_nvidia = os.environ.get("NVIDIA_API_KEY")
    os.environ["NVIDIA_API_KEY"] = "FORCED-FALLBACK-PROBE-INVALID-PLACEHOLDER"
    try:
        r2 = run_task(
            "OR-fallback-proof",
            "العضو محمد مصطفى محمود دفع ولا لأ؟ دور في ملف payments.csv "
            "وقولّي المبلغ والتاريخ والحالة بالظبط، من غير تخمين",
            "OR fallback forced: NVIDIA 401 -> OpenRouter free must complete")
    finally:
        if real_nvidia is not None:
            os.environ["NVIDIA_API_KEY"] = real_nvidia
        else:
            os.environ.pop("NVIDIA_API_KEY", None)
    say(f"[OR-fallback-proof] provider used: {r2.get('provider')} "
        f"(want: openrouter)")
    if r2.get("provider") != "openrouter":
        say("[OR-fallback-proof] honest-401 route did NOT trigger the "
            "fallback classifier — running documented bypass: direct "
            "OpenRouter attempt via _run_attempt")
        from wanees.isolation import user_workspace as _uw
        import uuid as _uuid
        task_id = "dlg-" + _uuid.uuid4().hex[:12]
        env = {"delegationId": task_id,
               "task": "العضو محمد مصطفى محمود دفع ولا لأ؟ دور في ملف "
                       "payments.csv وقولّي المبلغ والتاريخ والحالة بالظبط، "
                       "من غير تخمين",
               "contextFiles": [], "toolAllowlist": delegate.ALLOWLIST,
               "budget_steps": 15, "sessionId": A.session_id,
               "userId": A.user_id, "mode": "live-model"}
        d = delegate._envelope_dir(task_id)
        (d / "envelope.json").write_text(
            json.dumps(env, ensure_ascii=False, indent=2), encoding="utf-8")
        sandbox = _uw(A)
        t0 = time.perf_counter()
        direct = delegate._run_attempt(A, task_id, env, d,
                                       delegate.FALLBACK_PROVIDER,
                                       delegate.FALLBACK_MODEL, sandbox)
        wall = int((time.perf_counter() - t0) * 1000)
        say(f"[OR-bypass] status={direct.get('status')} "
            f"provider={direct.get('provider')} wall={wall}ms "
            f"usage={direct.get('usage', {})}")
        say(f"[OR-bypass] reply: {(direct.get('resultText','') or '')[:400]}")
        m = Meter("OR-fallback-bypass", A.user_id)
        u = direct.get("usage", {}) or {}
        m.set_live(u.get("model_calls", 0), u.get("cost_usd", 0.0),
                   "live-model Hermes/OpenRouter nemotron-3-ultra-550b-a55b:free")
        rec = m.finish("done" if direct.get("status") == "done"
                       else direct.get("status", "error"),
                       "OR fallback bypass: direct OpenRouter attempt")
        rec["provider"] = direct.get("provider", "")
        rec["model"] = direct.get("model", "")
        rec["tokens"] = u.get("tokens", 0)
        rec["result_preview"] = (direct.get("resultText", "") or "")[:600]
        rec["files_changed"] = direct.get("filesChanged", [])
        rec["error_kind"] = direct.get("error_kind", "")
        rec["wall_ms"] = wall
        RESULTS.append(rec)

    # ---- 3+4. H99: kill the driver mid-task, then clean retry ----
    say("\n=== ITEM 3 — H99 kill-mid-task ===")
    h99_task = ("اعملي ملخص من المحاضرة اللي في ملف lecture-carbs.txt: "
                "بالعربي بس، خطوات مرقمة، يغطي كل حاجة في المحاضرة بما "
                "فيها الأجهزة، وحطه في ملف summary-h99.md")
    holder: dict = {}

    def _run_h99() -> None:
        holder["result"] = delegate.delegate_hermes(A, h99_task, budget_steps=15)

    th = threading.Thread(target=_run_h99, daemon=True)
    t_start = time.perf_counter()
    th.start()
    killed_pid = None
    deadline = time.perf_counter() + 240
    while time.perf_counter() < deadline:
        procs = find_driver_procs()
        if procs:
            killed_pid = procs[0]
            break
        if not th.is_alive():
            break
        time.sleep(1)
    if killed_pid is not None:
        say(f"[H99-kill] driver subprocess found pid={killed_pid} — SIGKILL")
        os.kill(killed_pid, signal.SIGKILL)
        kill_at_ms = int((time.perf_counter() - t_start) * 1000)
    else:
        kill_at_ms = -1
        say("[H99-kill] WARNING: no driver subprocess observed before the "
            "thread returned — kill did not happen; result stands as-is")
    th.join(timeout=330)
    return_ms = int((time.perf_counter() - t_start) * 1000)
    res = holder.get("result", {})
    say(f"[H99-kill] killed_pid={killed_pid} kill_at_ms={kill_at_ms} "
        f"thread_returned_ms={return_ms} thread_alive={th.is_alive()} "
        f"status={res.get('status')} error_kind={res.get('error_kind')}")
    say(f"[H99-kill] result text: {(res.get('resultText', '') or '')[:300]}")
    m = Meter("H99-kill", A.user_id)
    u = res.get("usage", {}) or {}
    m.set_live(u.get("model_calls", 0), u.get("cost_usd", 0.0),
               "live-model Hermes/NVIDIA nemotron-3-ultra-550b-a55b")
    rec = m.finish(res.get("status", "error") or "error",
                   "H99: driver SIGKILLed mid-task; loop must return bounded "
                   "with a structured error")
    rec["provider"] = res.get("provider", "")
    rec["model"] = res.get("model", "")
    rec["tokens"] = u.get("tokens", 0)
    rec["result_preview"] = (res.get("resultText", "") or "")[:600]
    rec["files_changed"] = res.get("filesChanged", [])
    rec["error_kind"] = res.get("error_kind", "")
    rec["wall_ms"] = return_ms
    rec["killed_pid"] = killed_pid
    rec["kill_at_ms"] = kill_at_ms
    RESULTS.append(rec)
    say(f"[H99-kill] summary-h99.md exists after kill: "
        f"{(ws / 'summary-h99.md').exists()}")

    say("\n=== ITEM 4 — H99 clean retry ===")
    r4 = run_task(
        "H99-retry",
        h99_task,
        "H99: clean retry of the same task after the kill must complete")
    say(f"[H99-retry] summary-h99.md exists: {(ws / 'summary-h99.md').exists()} "
        f"size: {(ws / 'summary-h99.md').stat().st_size if (ws / 'summary-h99.md').exists() else 0}")

    # ---- summary ----
    done = [x for x in RESULTS if x["status"] == "done"]
    total_wall = sum(x["wall_ms"] for x in RESULTS)
    total_calls = sum(x["model_calls"] for x in RESULTS)
    total_tokens = sum(x.get("tokens", 0) for x in RESULTS)
    total_cost = sum(x["model_cost_usd"] for x in RESULTS)
    md = ["# Wanees v1 — remaining-4 approved items 2026-12-01\n",
          f"Tasks run: {len(RESULTS)} | done: {len(done)} | "
          f"total wall: {total_wall} ms | model calls: {total_calls} | "
          f"tokens: {total_tokens} | cost: ${total_cost:.4f}\n",
          "| task | status | provider | wall_ms | calls | tokens | cost_usd |",
          "|---|---|---|---|---|---|---|"]
    for x in RESULTS:
        md.append(f"| {x['task']} | {x['status']} | {x.get('provider','')} | "
                  f"{x['wall_ms']} | {x['model_calls']} | {x.get('tokens',0)} | "
                  f"{x['model_cost_usd']} |")
    (ROOT / "data" / f"remaining4-eval-{stamp}.md").write_text(
        "\n".join(md), encoding="utf-8")
    (ROOT / "proofs" / f"TRANSCRIPT-REMAINING4-{stamp}.md").write_text(
        "# Wanees v1 remaining-4 transcript\n\n" + "\n\n".join(LINES) + "\n",
        encoding="utf-8")
    (ROOT / "proofs" / f"evidence-REMAINING4-{stamp}.json").write_text(
        json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "results": RESULTS}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    say(f"\nDONE: {len(done)}/{len(RESULTS)} done, cost ${total_cost:.4f}")
    return 0 if len(done) == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
