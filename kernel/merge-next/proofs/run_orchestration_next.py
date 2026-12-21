"""Orchestration + initiation proofs (Muse-style core, 1 Dec 2026).

Temp data dir; synthetic door sender records every outbound bubble.
Real free-model delegate workers for the multi-part research proof.
"""
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["WANEES_DATA_DIR"] = tempfile.mkdtemp(prefix="wanees-orch-")
os.environ.setdefault("https_proxy", "http://198.19.0.1:3128")
os.environ.setdefault("http_proxy", "http://198.19.0.1:3128")

from wanees import config, orchestrator, proactive  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

CTX = SessionContext(user_id="orch-check", session_id="wa-orch-check")
SENT = []


def synthetic_sender(user_id, text):
    SENT.append({"user_id": user_id, "text": text, "at": time.time()})
    return True


results = {}


def check(name, fn):
    try:
        results[name] = {"pass": True, "detail": fn()}
        print(f"PASS {name}: {results[name]['detail']}")
    except Exception as exc:
        results[name] = {"pass": False,
                         "detail": f"{type(exc).__name__}: {exc}"}
        print(f"FAIL {name}: {type(exc).__name__}: {exc}")


def real_worker(ctx, spec):
    from wanees.delegate import delegate_hermes
    return delegate_hermes(ctx, spec["brief"], budget_steps=6,
                           timeout_seconds=300, trigger="user")


def a_multipart():
    SENT.clear()
    subtasks = [
        {"brief": "ابحث باختصار شديد: ما هي عاصمة اليابان؟ اذكر اسم المدينة فقط في جملة واحدة."},
        {"brief": "ابحث باختصار شديد: ما هو أطول نهر في العالم؟ اذكر الاسم فقط في جملة واحدة."},
        {"brief": "ابحث باختصار شديد: ما هي عاصمة أستراليا؟ اذكر اسم المدينة فقط في جملة واحدة."},
    ]
    t0 = time.time()
    run_id = orchestrator.run_task(
        CTX, "بحث ثلاثي وملخص مدمج", subtasks=subtasks,
        sender=synthetic_sender)
    st = orchestrator.wait_run(run_id, timeout=600)
    run = st["runs"][0]
    assert run["status"] == "done", run
    ws = run["workers"]
    assert len(ws) == 3 and all(w["status"] == "done" for w in ws), ws
    assert all(w["tokens_used"] > 0 for w in ws), ws
    # parallelism: at least two workers overlapped in time
    c = orchestrator._conn()
    spans = c.execute("SELECT started_at, finished_at FROM workers"
                      " WHERE run_id=?", (run_id,)).fetchall()
    c.close()
    overlap = any(s1 < f2 and s2 < f1
                  for i, (s1, f1) in enumerate(spans)
                  for s2, f2 in spans[i + 1:])
    assert overlap, spans
    out = Path(config.SANDBOX_ROOT) / CTX.user_id / run["output_file"]
    assert out.exists(), out
    content = out.read_text(encoding="utf-8")
    for w in ws:
        assert w["verify_note"].startswith("result verified"), w
    assert "طوكيو" in content or "Tokyo" in content, content[:300]
    assert SENT, "no proactive completion sent"
    return (f"3 parallel workers done in {time.time()-t0:.0f}s, tokens="
            f"{[w['tokens_used'] for w in ws]}, merged file "
            f"{run['output_file']} ({len(content)} chars), "
            f"completion bubbles={len(SENT)}")


def b_delete_parks():
    from wanees import gate
    sandbox = Path(config.SANDBOX_ROOT) / CTX.user_id
    sandbox.mkdir(parents=True, exist_ok=True)
    victim = sandbox / "orch-victim.txt"
    victim.write_text("keep", encoding="utf-8")
    run_id = orchestrator.run_task(
        CTX, "احذف الملف", subtasks=[
            {"kind": "tool", "brief": "احذف orch-victim.txt",
             "tool": "file_delete", "args": {"rel": "orch-victim.txt"}}],
        sender=synthetic_sender)
    st = orchestrator.wait_run(run_id, timeout=60)
    w = st["runs"][0]["workers"][0]
    assert "parked on card" in (w["verify_note"] or ""), w
    assert victim.exists(), "deleted without approval"
    pending = gate.list_pending(CTX.user_id)
    card = [p for p in pending if p["action"] == "file_delete"][-1]
    gate.decide(card["id"], "denied", CTX.user_id)
    assert victim.exists(), "deleted after denial"
    return f"worker delete parked on {card['id']}, denied, file survives"


def c_midrun_status():
    started = threading.Event()

    def slow(ctx, spec):
        started.set()
        time.sleep(3)
        return {"status": "done", "resultText": "slow result",
                "usage": {"tokens": 5, "cost_usd": 0.0}}

    run_id = orchestrator.run_task(
        CTX, "شغل بطيء", subtasks=[{"brief": "بطيء 1"}, {"brief": "بطيء 2"}],
        worker_fn=slow, sender=synthetic_sender)
    assert started.wait(5)
    time.sleep(0.3)
    st = orchestrator.status(CTX, run_id=run_id)
    states = [w["status"] for w in st["runs"][0]["workers"]]
    assert "running" in states, states
    txt = orchestrator.handle_status_query(CTX, "مين شغال على إيه؟")
    assert txt and "running" in txt, txt
    orchestrator.wait_run(run_id, timeout=30)
    return f"mid-run states={states}; chat status query accurate"


def d_failure_partial():
    SENT.clear()

    def flaky(ctx, spec):
        if "يفشل" in spec["brief"]:
            raise RuntimeError("boom-forced")
        return {"status": "done", "resultText": f"نتيجة {spec['brief']}",
                "usage": {"tokens": 3, "cost_usd": 0.0}}

    run_id = orchestrator.run_task(
        CTX, "شغل فيه فشل", subtasks=[{"brief": "ينجح أ"}, {"brief": "يفشل ب"},
                                      {"brief": "ينجح ج"}],
        worker_fn=flaky, sender=synthetic_sender)
    st = orchestrator.wait_run(run_id, timeout=60)
    run = st["runs"][0]
    assert run["status"] == "completed_with_failures", run
    out = Path(config.SANDBOX_ROOT) / CTX.user_id / run["output_file"]
    content = out.read_text(encoding="utf-8")
    assert "ينجح أ" in content and "ينجح ج" in content, content
    sent_text = "\n".join(s["text"] for s in SENT)
    assert "يفشل ب" in sent_text and "boom-forced" in sent_text, sent_text
    return "partial results delivered; failure named in proactive message"


def e_nesting_depth():
    def coord_worker(ctx, spec):
        return {"status": "done", "resultText": f"coord {spec['brief']}",
                "usage": {"tokens": 2, "cost_usd": 0.0}}

    run_id = orchestrator.run_task(
        CTX, "تنسيق متداخل", subtasks=[
            {"brief": "منسق فرعي", "subtasks": [
                {"brief": "عامل فرعي 1",
                 "subtasks": [{"brief": "أعمق من اللازم"}]},
                {"brief": "عامل فرعي 2"}]}],
        worker_fn=coord_worker, sender=synthetic_sender)
    st = orchestrator.wait_run(run_id, timeout=60)
    ws = st["runs"][0]["workers"]
    depths = sorted(w["depth"] for w in ws)
    assert depths == [1, 2, 2], depths
    assert all(w["status"] == "done" for w in ws), ws
    return f"depths={depths}; depth-3 spawn refused by cap (no depth-3 worker)"


def init_a_completion_bubbles():
    long_text = ("النتيجة الأولى جاهزة.\n\n" + "تفاصيل " * 200
                 + "\n\nالنتيجة التانية جاهزة.")
    out = proactive.initiate(CTX, "completion", long_text,
                             sender=synthetic_sender,
                             now=datetime(2026, 12, 1, 12, 0).timestamp())
    assert out["status"] == "sent" and out["bubbles"] >= 2, out
    assert out["delivered"] == out["bubbles"], out
    return f"{out['bubbles']} bubbles delivered unprompted via outbox→door"


def init_b_idea_quiet_mute():
    n0 = len(SENT)
    out = proactive.initiate(CTX, "idea", "فكرة: راجع الإنزيمات النهارده",
                             topic="ideas", sender=synthetic_sender,
                             now=datetime(2026, 12, 1, 10, 0).timestamp())
    assert out["status"] == "sent" and len(SENT) == n0 + 1, out
    out = proactive.initiate(CTX, "idea", "فكرة ليلية", topic="ideas",
                             sender=synthetic_sender,
                             now=datetime(2026, 12, 1, 2, 0).timestamp())
    assert out["status"] == "held_quiet" and len(SENT) == n0 + 1, out
    released = proactive.release_held(
        now=datetime(2026, 12, 1, 8, 0).timestamp(), sender=synthetic_sender)
    assert released >= 1 and len(SENT) == n0 + 2, (released, len(SENT))
    proactive.mute(CTX, "ideas")
    out = proactive.initiate(CTX, "idea", "فكرة مكتومة", topic="ideas",
                             sender=synthetic_sender,
                             now=datetime(2026, 12, 1, 10, 0).timestamp())
    assert out["status"] == "muted" and len(SENT) == n0 + 2, out
    proactive.unmute(CTX, "ideas")
    return "idea sent 10:00, held 02:00, released 08:00, muted topic suppressed"


def init_c_reminder_fires():
    from wanees import scheduler
    job = scheduler.schedule(CTX, "reminder", "اشرب ميه", time.time() - 1)
    fired = scheduler.tick(now=time.time() + 1)
    assert any(f["id"] == job["id"] for f in fired), fired
    sent = proactive.drain(CTX.user_id, sender=synthetic_sender)
    assert any("اشرب ميه" in s["text"] for s in sent), sent
    # reminder inside quiet hours still fires (exempt)
    job2 = scheduler.schedule(CTX, "reminder", "منبه ليلي", time.time() - 1)
    night = datetime(2026, 12, 1, 2, 0).timestamp()
    c = scheduler._conn()
    c.execute("UPDATE jobs SET run_at=? WHERE id=?", (night - 10, job2["id"]))
    c.commit()
    c.close()
    fired = scheduler.tick(now=night)
    assert any(f["id"] == job2["id"] for f in fired), fired
    return "reminder fired unprompted; night reminder exempt from quiet hours"


for name, fn in [("a_multipart", a_multipart), ("b_delete_parks", b_delete_parks),
                 ("c_midrun_status", c_midrun_status),
                 ("d_failure_partial", d_failure_partial),
                 ("e_nesting_depth", e_nesting_depth),
                 ("init_a_bubbles", init_a_completion_bubbles),
                 ("init_b_idea_quiet_mute", init_b_idea_quiet_mute),
                 ("init_c_reminder", init_c_reminder_fires)]:
    check(name, fn)

out = ROOT / "proofs" / "evidence-next-orchestration.json"
out.write_text(json.dumps(results, ensure_ascii=False, indent=1),
               encoding="utf-8")
fails = [k for k, v in results.items() if not v["pass"]]
print(f"ORCHESTRATION: {'PASS' if not fails else 'FAIL ' + ','.join(fails)}")
sys.exit(1 if fails else 0)
