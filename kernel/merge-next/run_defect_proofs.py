"""Defect-fix re-proofs — Wanees merge staging, 2026-12-01.

Fix 1 — auto-fallback trigger: with a deliberately invalid NVIDIA key
(in-process only, never any file), a task must end up served by OpenRouter
free; with the valid key the normal NVIDIA path works and no fallback fires.
Fix 2 — web-read token cap: a heavy web-read task with a TINY budget
(2,000 tokens, to force the cap quickly) must stop fetching at the cap,
with the cap note in the result — while the delegate's full turn loop
keeps running and finishes from what was already read.

Live models only, $0.00 target (NVIDIA direct + OpenRouter free).
No key VALUES anywhere (names only). No live v1 / Barnda / Selena touched.
Evidence: proofs/evidence-DEFECTFIX-<stamp>.json + defectfix-20261201.md.

Run: cd merge && timeout 1800 python3 run_defect_proofs.py
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wanees import delegate  # noqa: E402
from wanees.audit import Meter  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

ROOT = Path(__file__).resolve().parent
A = SessionContext(user_id="user-a", session_id="live-a1")
RESULTS: list[dict] = []
LINES: list[str] = []


def say(line: str) -> None:
    LINES.append(line)
    print(line, flush=True)


def record(task_id: str, r: dict, note: str) -> dict:
    m = Meter(task_id, A.user_id)
    usage = r.get("usage", {}) or {}
    engine = ("live-model Hermes/OpenRouter nemotron-3-ultra-550b-a55b:free"
              if r.get("provider") == "openrouter" else
              "live-model Hermes/NVIDIA nemotron-3-ultra-550b-a55b")
    m.set_live(usage.get("model_calls", 0), usage.get("cost_usd", 0.0), engine)
    rec = m.finish(r["status"], note)
    rec["provider"] = r.get("provider", "")
    rec["model"] = r.get("model", "")
    rec["tokens"] = usage.get("tokens", 0)
    rec["web_read_tokens_est"] = usage.get("web_read_tokens_est", 0)
    rec["web_read_capped"] = r.get("web_read_capped", False)
    rec["web_read_token_budget"] = r.get("web_read_token_budget")
    rec["result_preview"] = (r.get("resultText", "") or "")[:600]
    rec["files_changed"] = r.get("filesChanged", [])
    rec["error_kind"] = r.get("error_kind", "")
    RESULTS.append(rec)
    say(f"[{task_id}] status={r['status']} provider={r.get('provider')} "
        f"wall={rec['wall_ms']}ms calls={rec['model_calls']} "
        f"tokens={rec['tokens']} web_read_est={rec['web_read_tokens_est']} "
        f"capped={rec['web_read_capped']} cost=${rec['model_cost_usd']}")
    say(f"[{task_id}] reply: {(r.get('resultText', '') or '')[:600]}")
    return rec


def main() -> int:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    say("# Wanees merge — defect-fix re-proofs — 2026-12-01 (staging)")
    say(f"hermes_present: {delegate.hermes_present()}")
    delegate.RUN_REAL_TIMEOUT_SECONDS = 600
    payments_task = ("العضو محمد مصطفى محمود دفع ولا لأ؟ دور في ملف "
                     "payments.csv وقولّي المبلغ والتاريخ والحالة بالظبط، "
                     "من غير تخمين")

    # ---- (a) Fix 1, forced: invalid NVIDIA key -> OpenRouter free ----
    say("\n=== (a) auto-fallback, forced (invalid NVIDIA key in-process) ===")
    delegate._load_dotenv()
    real_nvidia = os.environ.get("NVIDIA_API_KEY")
    os.environ["NVIDIA_API_KEY"] = "FORCED-FALLBACK-PROBE-INVALID-PLACEHOLDER"
    try:
        r_a = delegate.delegate_hermes(A, payments_task, budget_steps=15)
    finally:
        if real_nvidia is not None:
            os.environ["NVIDIA_API_KEY"] = real_nvidia
        else:
            os.environ.pop("NVIDIA_API_KEY", None)
    rec_a = record("OR-auto-fallback", r_a,
                   "Fix 1: invalid NVIDIA key must auto-fall-back to OpenRouter free")
    ok_a = (r_a.get("provider") == "openrouter" and r_a.get("status") == "done"
            and "50" in (r_a.get("resultText") or "")
            and "2026-11-13" in (r_a.get("resultText") or ""))
    say(f"[OR-auto-fallback] PASS={ok_a} (want provider=openrouter, done, "
        f"50 EGP 2026-11-13 in reply)")

    # ---- (b) Fix 1, control: valid key -> NVIDIA, no fallback ----
    say("\n=== (b) normal NVIDIA path (valid key), no fallback ===")
    r_b = delegate.delegate_hermes(A, payments_task, budget_steps=15)
    rec_b = record("NVIDIA-normal", r_b,
                   "Fix 1 control: valid NVIDIA key serves the task, no fallback")
    ok_b = (r_b.get("provider") == "nvidia" and r_b.get("status") == "done"
            and "50" in (r_b.get("resultText") or ""))
    say(f"[NVIDIA-normal] PASS={ok_b} (want provider=nvidia, done)")

    # ---- (c) Fix 2: heavy web-read task, tiny 2,000-token cap ----
    say("\n=== (c) web-read cap (budget 2,000 tokens) ===")
    cap_task = ("دور بالمعنى عن 5 طرق مجربة قناة شورتس تعليمية صغيرة تكبر "
                "مشتركينها — اقرأ صفحات كتير من النت، مصدر لكل طريقة، "
                "وحط النتيجة في ملف research-cap.md")
    r_c = delegate.delegate_hermes(A, cap_task, budget_steps=15,
                                   web_read_token_budget=2000)
    rec_c = record("WEBREAD-cap-2000", r_c,
                   "Fix 2: heavy web task must stop fetching at the 2,000-token cap")
    note_present = "budget exhausted" in (r_c.get("resultText") or "")
    say(f"[WEBREAD-cap-2000] capped={r_c.get('web_read_capped')} "
        f"note_in_result={note_present} "
        f"web_read_est={r_c.get('usage', {}).get('web_read_tokens_est')} "
        f"budget={r_c.get('web_read_token_budget')}")
    ok_c = bool(r_c.get("web_read_capped")) and note_present
    say(f"[WEBREAD-cap-2000] PASS={ok_c} (want capped=True + note present; "
        f"task itself may still finish done from what was read)")

    evidence = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "run": "defect-fix re-proofs (merge staging)",
                "verdicts": {"OR-auto-fallback": ok_a, "NVIDIA-normal": ok_b,
                             "WEBREAD-cap-2000": ok_c},
                "results": RESULTS}
    ev_path = ROOT / "proofs" / f"evidence-DEFECTFIX-{stamp}.json"
    ev_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    md = ROOT / "proofs" / "defectfix-20261201.md"
    md.write_text("# Defect-fix re-proofs (merge staging) — 2026-12-01\n\n"
                  f"Evidence: proofs/{ev_path.name}\n\n"
                  f"- (a) OR-auto-fallback: PASS={ok_a} "
                  f"provider={rec_a['provider']} status={rec_a['status']} "
                  f"wall={rec_a['wall_ms']}ms calls={rec_a['model_calls']} "
                  f"tokens={rec_a['tokens']} cost=${rec_a['model_cost_usd']}\n"
                  f"- (b) NVIDIA-normal: PASS={ok_b} "
                  f"provider={rec_b['provider']} status={rec_b['status']} "
                  f"wall={rec_b['wall_ms']}ms calls={rec_b['model_calls']} "
                  f"tokens={rec_b['tokens']} cost=${rec_b['model_cost_usd']}\n"
                  f"- (c) WEBREAD-cap-2000: PASS={ok_c} "
                  f"status={rec_c['status']} provider={rec_c['provider']} "
                  f"wall={rec_c['wall_ms']}ms calls={rec_c['model_calls']} "
                  f"tokens={rec_c['tokens']} "
                  f"web_read_est={rec_c['web_read_tokens_est']} "
                  f"capped={rec_c['web_read_capped']} "
                  f"budget={rec_c['web_read_token_budget']} "
                  f"cost=${rec_c['model_cost_usd']}\n",
                  encoding="utf-8")
    say(f"\nEvidence: {ev_path}\nNote: {md}")
    say(f"ALL PASS: {ok_a and ok_b and ok_c}")
    return 0 if (ok_a and ok_b and ok_c) else 1


if __name__ == "__main__":
    raise SystemExit(main())
