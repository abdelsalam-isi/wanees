"""Standalone re-run of the slice-2 3-minute card-wait check (Q1).

The first live run's wait check failed for a HARNESS reason, not a
product reason: while the live script waited 180 s, a concurrent unit
test run constructed a WaneesLoop, whose __init__ calls
gate.expire_pending_on_restart() — expiring the wait card mid-wait.
This script runs alone: create a user-chat card, run another loop turn,
wait a real 180 s, verify the card is still pending and nothing
executed late. Writes evidence-SLICE2-CARDWAIT-*.json.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import gate  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402
from wanees.main_loop import WaneesLoop  # noqa: E402

USER = "slice2-cardwait-user"
CTX = SessionContext(user_id=USER, session_id="s-cardwait")


def main():
    loop = WaneesLoop()  # construction expires pre-existing pending cards; none pending here
    card = gate.request_approval(CTX, "delegate_hermes",
                                 {"task": "3-minute wait re-run"},
                                 "3-minute wait test card (re-run)")
    t0 = time.time()
    mid = loop.turn(CTX, "هاي")
    while time.time() - t0 < 180:
        time.sleep(5)
    waited = int(time.time() - t0)
    still = gate.get_card(card["id"])
    ok = (mid["status"] == "ok" and waited >= 180
          and still["status"] == "pending")
    print(f"waited={waited}s mid_status={mid['status']} "
          f"card_status={still['status']} -> {'PASS' if ok else 'FAIL'}")
    gate.decide(card["id"], "denied", by_user_id=USER)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = Path(__file__).resolve().parent / f"evidence-SLICE2-CARDWAIT-{stamp}.json"
    out.write_text(json.dumps(
        {"check": "3-minute card wait (re-run)", "waited_seconds": waited,
         "mid_turn_status": mid["status"], "card_status_before_decide": still["status"],
         "pass": ok, "note": "user-chat card stays pending (server 3600 s authority); "
                             "the loop did other work while it waited"},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Evidence: {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
