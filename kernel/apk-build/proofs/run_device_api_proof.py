"""Device-API staging proof (APK v1): pair -> status -> chat -> card -> decide -> memory.

Runs the REAL merge-next webhook server (Handler + device routes) on a
test port with WANEES_DATA_DIR pointed at a temp dir, then drives it
over HTTP exactly as the Android app will. Evidence JSON is written
next to this script. No live state is touched; the only live call is
one free-model chat turn ($0).
"""
from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

MERGE_NEXT = Path.home() / "workspace/wanees-backend-kernel/merge-next"
sys.path.insert(0, str(MERGE_NEXT))

TMP = Path(tempfile.mkdtemp(prefix="wanees-device-proof-"))
os.environ["WANEES_DATA_DIR"] = str(TMP / "data")
(TMP / "data").mkdir(parents=True)

from wanees import config, memory, pairing  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

OWNER = config.OWNER_USER_ID  # "201000000000"
EFFECTIVE = f"wa-{OWNER}"

# Seed: a victim file in the owner's sandbox + one memory fact.
ws = TMP / "data" / "workspaces" / EFFECTIVE
ws.mkdir(parents=True)
victim = ws / "victim.txt"
victim.write_text("do not delete me\n", encoding="utf-8")
seed_ctx = SessionContext(user_id=EFFECTIVE, session_id="proof-seed")
memory.save_fact(seed_ctx, "doctor:appointment",
                 "معاد الدكتور الساعة 5 مساءً", source="proof")

# Pairing code (dashboard /api/pair/start does exactly this call).
code_out = pairing.create_pairing_code(OWNER, "S26 Ultra (proof)")
CODE = code_out["code"]

# Boot the real webhook server on a test port.
import whatsapp.webhook_server as wsrv  # noqa: E402

wsrv.load_env()
from whatsapp.adapter import WhatsAppAdapter  # noqa: E402

wsrv.ADAPTER = WhatsAppAdapter()
wsrv.PORT = 3199
from http.server import ThreadingHTTPServer  # noqa: E402

server = ThreadingHTTPServer(("127.0.0.1", 3199), wsrv.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
time.sleep(0.5)

results: dict = {"checks": []}


def check(name: str, ok: bool, detail: str = "") -> None:
    results["checks"].append({"name": name, "pass": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def req(method: str, path: str, body: dict | None = None,
        token: str | None = None) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", 3199, timeout=120)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    conn.request(method, path,
                 body=json.dumps(body) if body is not None else None,
                 headers=headers)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    try:
        return resp.status, json.loads(raw.decode("utf-8"))
    except Exception:
        return resp.status, {"raw": raw[:200].decode("utf-8", "replace")}


# 1. Redeem bad code -> 401
st, out = req("POST", "/api/pair/redeem", {"code": "ZZZZZZZZ", "device_name": "x"})
check("redeem bad code 401", st == 401 and out.get("ok") is False, f"status={st}")

# 2. Redeem real code -> token
st, out = req("POST", "/api/pair/redeem",
              {"code": CODE, "device_name": "S26 Ultra (proof)"})
token = out.get("token", "")
check("redeem ok + token", st == 200 and out.get("ok") and len(token) >= 32,
      f"status={st} token_len={len(token)} device={out.get('device_id')}")

# 3. Status with/without bearer
st, out = req("GET", "/api/device/status", token=token)
check("device/status 200", st == 200 and out.get("user_id") == EFFECTIVE,
      f"status={st} user={out.get('user_id')}")
st, _ = req("GET", "/api/device/status")
check("device/status no-token 401", st == 401, f"status={st}")

# 4. Chat: greeting (deterministic, no model spend)
st, out = req("POST", "/api/device/chat", {"text": "هاي"}, token=token)
check("chat greeting", st == 200 and out.get("ok") and bool(out.get("reply")),
      f"status={st} reply={str(out.get('reply'))[:60]!r} wall_ms={out.get('wall_ms')}")

# 5. Chat: delete order parks a card, file survives
st, out = req("POST", "/api/device/chat",
              {"text": "احذف ملف victim.txt"}, token=token)
cards = out.get("cards") or []
check("chat delete parks card", st == 200 and len(cards) >= 1,
      f"status={st} cards={len(cards)} reply={str(out.get('reply'))[:80]!r}")
check("victim survives park", victim.exists())
card_id = cards[0]["id"] if cards else ""

# 6. Cards list
st, out = req("GET", "/api/device/cards", token=token)
check("cards list", st == 200 and any(c["id"] == card_id for c in out.get("cards", [])),
      f"status={st}")

# 7. Decide: deny -> file survives, card denied
st, out = req("POST", "/api/device/cards/decide",
              {"card_id": card_id, "decision": "denied"}, token=token)
check("decide deny", st == 200 and (out.get("card") or {}).get("status") == "denied",
      f"status={st}")
check("victim survives deny", victim.exists())

# 8. Decide with wrong-user card -> 403 (seed another user's card)
from wanees import gate  # noqa: E402
other_ctx = SessionContext(user_id="wa-201000000000", session_id="proof-other")
other_card = gate.request_approval(other_ctx, "file_delete",
                                   {"rel": "x.txt"}, "proof")
st, _ = req("POST", "/api/device/cards/decide",
            {"card_id": other_card["id"], "decision": "approved"}, token=token)
check("decide other-user card 403", st == 403, f"status={st}")

# 9. Memory recall (seeded fact, effective wa- namespace)
st, out = req("GET", "/api/device/memory?q=doctor", token=token)
facts = out.get("facts") or []
check("memory recall", st == 200 and any("5" in str(f.get("value")) for f in facts),
      f"status={st} facts={len(facts)} count={out.get('count')}")

# 10. Real model chat turn (free model, $0)
st, out = req("POST", "/api/device/chat",
              {"text": "القاهرة عاصمة ايه؟"}, token=token)
reply = str(out.get("reply", ""))
check("chat live model reply", st == 200 and "مصر" in reply,
      f"status={st} reply={reply[:80]!r} wall_ms={out.get('wall_ms')}")

# 11. Proactive outbox: Wanees messages first (claim-once poll)
from wanees import outbox  # noqa: E402
outbox.enqueue(EFFECTIVE, "تذكير تجريبي: جلسة المذاكرة 8 بالليل")
st, out = req("GET", "/api/device/outbox", token=token)
items = out.get("items") or []
check("outbox poll delivers", st == 200 and any("المذاكرة" in str(i.get("text")) for i in items),
      f"status={st} items={len(items)}")
st, out = req("GET", "/api/device/outbox", token=token)
check("outbox claim-once", st == 200 and len(out.get("items") or []) == 0,
      f"status={st}")

# 12. WhatsApp door untouched: /health + bad-signature webhook 401
st, _ = req("GET", "/health")
check("health 200", st == 200, f"status={st}")
conn = http.client.HTTPConnection("127.0.0.1", 3199, timeout=30)
conn.request("POST", "/webhook", body=b"{}", headers={"Content-Type": "application/json"})
resp = conn.getresponse(); resp.read(); conn.close()
check("webhook bad-sig 401", resp.status == 401, f"status={resp.status}")

server.shutdown()
passed = sum(1 for c in results["checks"] if c["pass"])
results["summary"] = f"{passed}/{len(results['checks'])} PASS"
results["tmp_data_dir"] = str(TMP)
out_path = Path(__file__).with_name("evidence-device-api.json")
out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n{results['summary']} — evidence: {out_path}")
sys.exit(0 if passed == len(results["checks"]) else 1)
