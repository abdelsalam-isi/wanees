"""OpenHands §10 Q9 live test (run: python3 merge/proofs/run_openhands_live.py).

Question: is the OpenHands take still needed now that the Hermes
delegate does bounded code work?

Method: verify the conversation grant (stored by the slice-2 §4f approve
step) covers delegate_hermes:code for this user/session — the gate is
satisfied first — then run code_loop.openhands_test: a real bounded
code task (write calc.py + test_calc.py, run the test, report) through
the delegate's own build -> test -> fix -> re-test loop.

Verdict rule (recorded before running): if the delegate completes the
task and reports the test passing, the OpenHands loop adds nothing the
delegate does not already do -> NOT NEEDED, take not taken. Otherwise
INCONCLUSIVE -> re-run before deciding; never take on a guess.
Writes merge/proofs/evidence-OPENHANDS-*.json.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import code_loop, grants  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

USER = "slice2-live-user"
CTX = SessionContext(user_id=USER, session_id="s-slice2-live")


def main():
    covered = grants.covers(USER, "delegate_hermes:code", CTX.session_id)
    print(f"grant covers delegate_hermes:code: {bool(covered)}")
    out = code_loop.openhands_test(CTX)
    print(f"turns={out['turns']} status={out['status']} "
          f"reported_pass={out['delegate_reported_pass']}")
    print(f"verdict: {out['verdict']}")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = Path(__file__).resolve().parent / f"evidence-OPENHANDS-{stamp}.json"
    path.write_text(json.dumps(
        {"question": out["question"], "grant_covering": bool(covered),
         "turns": out["turns"], "status": out["status"],
         "delegate_reported_pass": out["delegate_reported_pass"],
         "verdict": out["verdict"],
         "result_excerpt": out["result_excerpt"]},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Evidence: {path}")
    return 0 if out["delegate_reported_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
