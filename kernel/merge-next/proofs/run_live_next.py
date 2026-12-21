"""Post-flip live-path verification for the next batch (merge-next LIVE).

State-mutating checks run on a temp data dir against the live tree's code;
HTTP checks hit the real dashboard/webhook ports. No real message is sent
to the owner. Prints PASS/FAIL per check; exit 1 on any failure.
"""
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["WANEES_DATA_DIR"] = tempfile.mkdtemp(prefix="wanees-live-next-")

results = {}


def check(name, fn):
    try:
        detail = fn()
        results[name] = {"pass": True, "detail": detail}
        print(f"PASS {name}: {detail}")
    except Exception as exc:
        results[name] = {"pass": False, "detail": f"{type(exc).__name__}: {exc}"}
        print(f"FAIL {name}: {type(exc).__name__}: {exc}")


def http_code(url, headers=None, data=None, method=None):
    req = urllib.request.Request(url, headers=headers or {}, data=data,
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


from wanees import config  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

CTX = SessionContext(user_id="live-check", session_id="wa-live-check")


def c_health():
    c1, _ = http_code("http://127.0.0.1:3102/health")
    c2, body = http_code("http://127.0.0.1:3101/login")
    assert c1 == 200 and c2 == 200, (c1, c2)
    assert b'dir="rtl"' in body, "login page missing dir=rtl"
    return "webhook 200, dashboard 200, login dir=rtl"


def c_memory():
    from wanees import memory
    memory.save_fact(CTX, "live:city", "القاهرة")
    got = memory.get_fact(CTX, "live:city")
    assert got == "القاهرة", got
    other = SessionContext(user_id="live-other", session_id="s2")
    assert memory.get_fact(other, "live:city") is None
    return "save/recall ok, isolation ok"


def c_conflict():
    from wanees.memory_conflicts import save_with_conflict_check
    r1 = save_with_conflict_check(CTX, "live:color", "لوني المفضل الفيروز")
    r2 = save_with_conflict_check(CTX, "live:color", "لوني المفضل الأحمر")
    assert r1["status"] == "saved" and r2["status"] == "conflict", (r1, r2)
    return f"conflict surfaced kind={r2['kind']}"


def c_delete_gate():
    from wanees import gate, tools
    sandbox = Path(config.SANDBOX_ROOT) / CTX.user_id
    sandbox.mkdir(parents=True, exist_ok=True)
    victim = sandbox / "live-victim.txt"
    victim.write_text("keep me", encoding="utf-8")
    out = tools.call(CTX, "file_delete", rel="live-victim.txt")
    assert out.get("status") == "parked", out
    gate.decide(out["approval_id"], "denied", CTX.user_id)
    assert victim.exists(), "file deleted despite denial"
    return "delete parked, denied, file survives"


def c_f1():
    from wanees import tools
    sandbox = Path(config.SANDBOX_ROOT) / CTX.user_id
    victim = sandbox / "f1-victim.txt"
    victim.write_text("x", encoding="utf-8")
    out = tools.call(CTX, "shell", cmd="find . -name f1-victim.txt -delete")
    assert out.get("status") == "parked", out
    assert victim.exists()
    out2 = tools.call(CTX, "shell", cmd="cat /etc/hostname")
    assert out2.get("status") == "parked", out2
    return "find -delete parked + survives; outside read parked"


def c_f3():
    from wanees import policy
    assert policy.final_decide("shell", {"command": "rm x.txt"}, mode="auto") == "ASK"
    return "auto rm = ASK"


def c_f4():
    import time
    from wanees import gate
    card = gate.request_approval(CTX, action="shell_mutating",
                                 args={"command": "ls"}, reason="live",
                                 trigger="user_chat")
    assert card.get("action_hash"), "no action hash"
    # backdate beyond validity
    cards = gate._load()
    cards[card["id"]]["created_at"] = time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7200))
    gate._save(cards)
    out = gate.decide(card["id"], "approved", CTX.user_id)
    assert out["status"] == "expired", out
    return "late approval expired, hash present"


def c_whatsapp_cards():
    from wanees import card_replies, gate, tools
    CTX = SessionContext(user_id="live-wa", session_id="wa-live-wa")
    sandbox = Path(config.SANDBOX_ROOT) / CTX.user_id
    sandbox.mkdir(parents=True, exist_ok=True)
    victim = sandbox / "wa-victim.txt"
    victim.write_text("x", encoding="utf-8")
    out = tools.call(CTX, "file_delete", rel="wa-victim.txt")
    assert out.get("status") == "parked", out
    reply = card_replies.handle_card_reply(CTX, "موافق")
    assert reply and not victim.exists(), (reply, victim.exists())
    victim.write_text("x", encoding="utf-8")
    out = tools.call(CTX, "file_delete", rel="wa-victim.txt")
    reply = card_replies.handle_card_reply(CTX, "لأ")
    assert reply and victim.exists(), (reply, victim.exists())
    return "موافق executed delete; لأ denied, file survives"


def c_goals():
    from wanees.goals import handle_goal_command
    r = handle_goal_command(CTX, "اعمل هدف: مذاكرة البيو، قراءة الإنزيمات، حل الأسئلة الهدف 100 صفحة")
    assert r and "مذاكرة البيو" in r, r
    r = handle_goal_command(CTX, "تقدم الهدف مذاكرة البيو: 40")
    assert r and "40%" in r, r
    r = handle_goal_command(CTX, "هدف مذاكرة البيو وصل لفين")
    assert r and "40%" in r, r
    return "goal create→progress→query 40%"


def c_ideas_quiet():
    from datetime import datetime
    from wanees.ideas import run_ideas
    out = run_ideas(CTX, now=datetime(2026, 12, 1, 2, 0))
    assert out.get("status") == "suppressed_quiet_hours", out
    return "02:00 suppressed"


def c_cost():
    from wanees.cost_budget import CostBudgetGuard
    g = CostBudgetGuard(session_cap_usd=0.01,
                        prices={"test-model": (10.0, 10.0)})
    r1 = g.check("live-check", "s1", "test-model", 1000, 0)
    assert r1["allowed"], r1
    g.record("live-check", "s1", "test-model", input_tokens=1000,
             output_tokens=0, cost_usd=0.01)
    r2 = g.check("live-check", "s1", "test-model", 1000, 0)
    assert not r2["allowed"] and r2["reason"] == "session_cap_exceeded", r2
    return "block at cap, 0 model calls"


def c_pairing_live_http():
    # Module-level against the LIVE pairing db (test device, revoked after),
    # then real HTTP status checks on the live dashboard port.
    live_data = ROOT / "data"
    config.DATA_DIR = live_data
    from wanees import pairing
    code = pairing.create_pairing_code(config.OWNER_USER_ID, "live-check")
    out = pairing.redeem_pairing_code(code["code"], "live-check")
    token, device_id = out["token"], out["device_id"]
    c1, _ = http_code("http://127.0.0.1:3101/api/device/status",
                      headers={"Authorization": f"Bearer {token}"})
    assert pairing.revoke_device(config.OWNER_USER_ID, device_id)
    c2, _ = http_code("http://127.0.0.1:3101/api/device/status",
                      headers={"Authorization": f"Bearer {token}"})
    c3, _ = http_code("http://127.0.0.1:3101/api/device/status")
    assert (c1, c2, c3) == (200, 401, 401), (c1, c2, c3)
    return "live HTTP: bearer 200 → revoke → 401; no token 401"


def c_voice_live():
    # Load live .env names in-process (values never printed).
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    from wanees.gemini_voice import voice_turn
    out = voice_turn(text="قول بجملة واحدة: القاهرة عاصمة مصر")
    assert out.get("status") == "ok", {k: out.get(k) for k in
                                       ("status", "error_kind", "error")}
    assert out.get("audio_bytes_len", 0) > 10000, out.get("audio_bytes_len")
    return (f"gemini live ok, transcript={out.get('output_transcript','')[:40]!r}, "
            f"audio={out['audio_bytes_len']}B")


def c_synthetic_reply():
    from wanees.main_loop import WaneesLoop
    loop = WaneesLoop()
    out = loop.turn(CTX, "إيه عاصمة مصر؟")
    reply = out.get("reply", "") if isinstance(out, dict) else str(out)
    assert reply and "القاهرة" in reply, out
    return f"reply: {reply[:60]!r}"


for name, fn in [
    ("health+rtl", c_health), ("memory", c_memory), ("conflict", c_conflict),
    ("delete_gate", c_delete_gate), ("f1", c_f1), ("f3", c_f3), ("f4", c_f4),
    ("whatsapp_cards", c_whatsapp_cards), ("goals", c_goals),
    ("ideas_quiet", c_ideas_quiet), ("cost", c_cost),
    ("pairing_live_http", c_pairing_live_http), ("voice_live", c_voice_live),
    ("synthetic_reply", c_synthetic_reply),
]:
    check(name, fn)

out_path = ROOT / "proofs" / "evidence-next-live.json"
out_path.write_text(json.dumps(results, ensure_ascii=False, indent=1),
                    encoding="utf-8")
fails = [k for k, v in results.items() if not v["pass"]]
print(f"LIVE-NEXT: {'PASS' if not fails else 'FAIL ' + ','.join(fails)}")
sys.exit(1 if fails else 0)
