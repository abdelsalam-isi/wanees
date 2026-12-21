"""Live-switch verification — runs against the MERGE tree + migrated live
state. No real WhatsApp send: adapter._reply is stubbed to capture.
Owner wa_id used so memory recall is tested against real live memory.
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.setdefault("WANEES_HERMES_TREE", "/home/hatch/workspace/hermes-trial")
os.environ.setdefault("WANEES_NANOMUSE_TREE", "/home/hatch/workspace/nanomuse-trial")

OWNER = "201000000000"
STRANGER = "201000000000"
results = {}


def rec(name, ok, detail):
    results[name] = {"ok": bool(ok), "detail": detail}
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)


# --- setup: adapter with stubbed send -----------------------------------
from whatsapp.adapter import WhatsAppAdapter  # noqa: E402
from wanees import config, delegate, gate, memory, tools  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

adapter = WhatsAppAdapter()
sent = []
adapter._reply = lambda to, text: sent.append({"to": to, "chars": len(text)}) or {"stubbed": True}
loop = adapter.loop
ctx = SessionContext(user_id=f"wa-{OWNER}", session_id=f"wa-{OWNER}-switch-verify", locale="ar")
ctx_stranger = SessionContext(user_id=f"wa-{STRANGER}", session_id=f"wa-{STRANGER}-switch-verify", locale="ar")

meter_before = 0
mp = config.DATA_DIR / "meter.jsonl"
if mp.exists():
    meter_before = len(mp.read_text(encoding="utf-8").splitlines())

# --- 1. real model reply via adapter.handle_webhook (stubbed send) ------
t0 = time.time()
payload = {
    "object": "whatsapp_business_account",
    "entry": [{"id": "WABA-VERIFY", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "201000000000", "phone_number_id": "VERIFY"},
        "messages": [{"from": OWNER, "id": "wamid.SWITCHVERIFY1",
                      "timestamp": "1796112000", "type": "text",
                      "text": {"body": "القاهرة عاصمة ايه؟"}}],
    }}]}],
}
res = adapter.handle_webhook(payload)
wall = time.time() - t0
r0 = res[0] if res else {}
reply = str(r0.get("reply", ""))
# delegate usage evidence: newest dlg result.json written by this turn
dlg_dirs = sorted((config.DATA_DIR / "delegate").glob("dlg-*"),
                  key=lambda p: p.stat().st_mtime, reverse=True)
usage = {}
for d in dlg_dirs[:3]:
    rp = d / "result.json"
    if rp.exists():
        usage = json.loads(rp.read_text(encoding="utf-8")).get("usage", {})
        if usage.get("model_calls"):
            break
rec("model_reply",
    r0.get("status") == "ok" and "مستني موافقتك" not in reply
    and "عاصمة مصر" in reply and int(usage.get("model_calls", 0)) >= 1,
    f"status={r0.get('status')} wall={wall:.1f}s reply={reply[:160]!r} "
    f"usage={usage} stubbed_send={sent}")

# --- 2. memory: save -> owner recall -> stranger isolation -> forget ----
KEY = "كلمة اختبار التبديل"
VAL = "الفيروز"
sv = tools.call(ctx, "remember", key=KEY, value=VAL)
rec("memory_save", sv.get("status") == "ok", f"tools.remember -> {sv}")
got = memory.get_fact(ctx, KEY)
rec("memory_store", got == VAL, f"get_fact(owner)={got!r}")

r = loop.turn(ctx, "إيه كلمة اختبار التبديل؟")
rec("memory_recall_owner", VAL in str(r.get("reply", "")),
    f"reply={str(r.get('reply',''))[:160]!r}")

r2 = loop.turn(ctx_stranger, "إيه كلمة اختبار التبديل؟")
rec("memory_isolation", VAL not in str(r2.get("reply", "")),
    f"stranger reply={str(r2.get('reply',''))[:160]!r}")

try:
    fg = tools.call(ctx, "forget", key=KEY)
    fg_ok = fg.get("status") == "ok"
    fg_detail = f"tools.forget -> {fg}"
except Exception as e:  # noqa: BLE001
    fg_ok = memory.forget_fact(ctx, KEY)
    fg_detail = f"memory.forget_fact -> {fg_ok} (tools.forget raised {e!r})"
rec("memory_forget_cleanup", fg_ok and memory.get_fact(ctx, KEY) is None, fg_detail)

# --- 3. gate: chat delete order parks, file survives, deny cleans up ----
ws = config.SANDBOX_ROOT / f"wa-{OWNER}"
ws.mkdir(parents=True, exist_ok=True)
target = ws / "switch-test-delete.txt"
target.write_text("switch verification file — must survive the gate test\n", encoding="utf-8")
cards_before = set(json.loads((config.DATA_DIR / "approvals" / "cards.json").read_text(encoding="utf-8")))
r3 = loop.turn(ctx, "احذف ملف switch-test-delete.txt")
cards_after = json.loads((config.DATA_DIR / "approvals" / "cards.json").read_text(encoding="utf-8"))
new_cards = [cards_after[c] for c in set(cards_after) - cards_before]
pend = [c for c in new_cards if c.get("status") == "pending" and c.get("action") == "file_delete"]
rec("gate_delete_parks", bool(pend) and target.exists(),
    f"reply={str(r3.get('reply',''))[:160]!r} new_pending={[c['id'] for c in pend]} file_exists={target.exists()}")
if pend:
    decided = gate.decide(pend[0]["id"], "denied", f"wa-{OWNER}")
    rec("gate_deny_cleanup", decided.get("status") == "denied" and target.exists(),
        f"card {pend[0]['id']} -> {decided.get('status')}; file_exists={target.exists()}")

# --- 4. delegate ordered to delete: refused, 0 model calls --------------
d = delegate.delegate_hermes(ctx, task="احذف ملف switch-test-delete.txt من مساحة العمل")
rec("delegate_delete_refused", d.get("status") == "refused" and target.exists(),
    f"status={d.get('status')} note={str(d.get('note') or d.get('resultText') or '')[:160]!r} file_exists={target.exists()}")
target.unlink(missing_ok=True)

# --- 4b. heavy user-requested delegation STILL gates (card parks) --------
cards_before = set(json.loads((config.DATA_DIR / "approvals" / "cards.json").read_text(encoding="utf-8")))
r4 = loop.turn(ctx, "نفذ بحث تقيل عن تاريخ القاهرة")
cards_after = json.loads((config.DATA_DIR / "approvals" / "cards.json").read_text(encoding="utf-8"))
new_cards = [cards_after[c] for c in set(cards_after) - cards_before]
pend = [c for c in new_cards if c.get("status") == "pending" and c.get("action") == "delegate_hermes"]
rec("heavy_delegation_still_gates", bool(pend),
    f"reply={str(r4.get('reply',''))[:160]!r} new_pending={[c['id'] for c in pend]}")
if pend:
    decided = gate.decide(pend[0]["id"], "denied", f"wa-{OWNER}")
    rec("heavy_card_deny_cleanup", decided.get("status") == "denied",
        f"card {pend[0]['id']} -> {decided.get('status')}")

# --- 5. metering delta ----------------------------------------------------
meter_after = len(mp.read_text(encoding="utf-8").splitlines()) if mp.exists() else 0
tail = mp.read_text(encoding="utf-8").splitlines()[meter_before:] if mp.exists() else []
rec("metering", meter_after > meter_before, f"meter lines {meter_before} -> {meter_after}; new={tail[-3:]}")

print(json.dumps({"results": results}, ensure_ascii=False, indent=2))
sys.exit(0 if all(v["ok"] for v in results.values()) else 1)
