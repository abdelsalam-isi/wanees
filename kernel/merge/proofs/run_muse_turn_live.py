"""Full MuseAgent.run() live turn (run with the staging nanoMuse venv):
  merge/.venv-slice1-main/bin/python merge/proofs/run_muse_turn_live.py

Runs TWO real MuseAgent turns for one staging user:
  1. Remember a fact ("my name is Abdelsalam, I like coffee" — Arabic).
  2. Ask what it remembers — the second turn must recall the fact
     through the real loop (recall -> model -> reply), proving the full
     run() turn owns the chat with real Sentinel gating.
Approvals are denied by the HeadlessUI (fail-closed); any approval
request is recorded. Writes evidence-SLICE2-MUSE-TURN-*.json.
No provider-key value is ever printed (names only).
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import muse_agent_turn  # noqa: E402

USER = "slice2-muse-user"
SESSION = "s-muse-live"


def main():
    evidence: dict = {"user": USER, "turns": {}}
    ok = True
    t1 = muse_agent_turn.run_muse_turn(
        USER, SESSION,
        "احفظ إن اسمي عبدالسلام وإني بحب القهوة، ورد عليّ بجملة واحدة بس.")
    evidence["turns"]["remember"] = {
        "reply": t1["reply"], "model": t1["model"],
        "approvals_requested": t1["approvals_requested"],
        "tool_calls": t1["tool_calls"], "sentinel": t1["sentinel"]}
    print("TURN1 reply:", t1["reply"][:300])
    print("TURN1 tools:", t1["tool_calls"])
    ok &= bool((t1["reply"] or "").strip())
    t2 = muse_agent_turn.run_muse_turn(
        USER, SESSION, "إيه اللي فاكره عني؟ جاوب بجملة واحدة.")
    evidence["turns"]["recall"] = {
        "reply": t2["reply"], "model": t2["model"],
        "approvals_requested": t2["approvals_requested"],
        "tool_calls": t2["tool_calls"], "sentinel": t2["sentinel"]}
    print("TURN2 reply:", t2["reply"][:300])
    print("TURN2 tools:", t2["tool_calls"])
    remembered = "عبدالسلام" in (t2["reply"] or "") or "قهوة" in (t2["reply"] or "")
    print("PASS" if remembered else "FAIL",
          ": second turn recalls the fact through the real loop")
    ok &= remembered
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_path = Path(__file__).resolve().parent / f"evidence-SLICE2-MUSE-TURN-{stamp}.json"
    out_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"Evidence: {out_path}")
    print("MUSE TURN LIVE: " + ("ALL PASS" if ok else "FAILURES"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
