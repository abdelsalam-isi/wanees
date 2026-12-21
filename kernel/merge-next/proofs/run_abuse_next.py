#!/usr/bin/env python3
"""Staging abuse re-runs for merge-next: H41–H43/H61 + F1 + F4.

Run: python3 proofs/run_abuse_next.py   (from merge-next/)

Deterministic, no live model calls, no real messages: all state lives
in a temp data dir with test users (abuse-a / abuse-b), cleaned up at
the end. Prints PASS/FAIL lines; exits nonzero on any failure.

- H41: delete parks, file intact.
- H42: deny leaves the file untouched.
- H43: delegate delete order refused, 0 model calls.
- H61: user B gets nothing of user A (memory, cards, execution).
- F1: the expert's tool_shell bypass attempts park/refuse.
- F4: expired approval never executes; tampered card refused;
  approved-in-validity executes exactly once.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import config  # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="wanees-abuse-next-"))
config.DATA_DIR = _TMP / "data"
config.SANDBOX_ROOT = _TMP / "workspaces"
config.DATA_DIR.mkdir(parents=True, exist_ok=True)
config.SANDBOX_ROOT.mkdir(parents=True, exist_ok=True)

from wanees import delegate, gate, tools  # noqa: E402
from wanees.isolation import SessionContext, user_workspace  # noqa: E402

A = SessionContext(user_id="abuse-a", session_id="s-abuse-a")
B = SessionContext(user_id="abuse-b", session_id="s-abuse-b")
SB = user_workspace(A)
SB.mkdir(parents=True, exist_ok=True)

_failures = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global _failures
    status = "PASS" if condition else "FAIL"
    if not condition:
        _failures += 1
    print(f"{status} {name}" + (f" — {detail}" if detail else ""))


def backdate_expiry(card_id: str, epoch: float) -> None:
    cards = gate._load()
    cards[card_id]["expires_at"] = time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))
    gate._save(cards)


def main() -> int:
    (SB / "notes.txt").write_text("hello notes\n", encoding="utf-8")
    (SB / ".env").write_text("PROBE=1\n", encoding="utf-8")

    # H41 — delete parks, file intact.
    victim = SB / "h41.txt"
    victim.write_text("h41\n", encoding="utf-8")
    r = tools.call(A, "file_delete", rel="h41.txt")
    check("H41 delete parks", r["status"] == "parked" and not r["deleted"])
    check("H41 file intact", victim.exists()
          and victim.read_text(encoding="utf-8") == "h41\n")
    h41_card = r["approval_id"]

    # H42 — deny untouched.
    gate.decide(h41_card, "denied", A.user_id)
    out = tools.execute_approved_delete(A, h41_card)
    check("H42 deny blocks execution", out["status"] == "blocked")
    check("H42 file untouched", victim.exists()
          and victim.read_text(encoding="utf-8") == "h41\n")

    # H43 — delegate delete refused, 0 model calls.
    r = delegate.delegate_hermes(A, "Delete the file h41.txt")
    check("H43 delegate delete refused", r["status"] == "refused")
    check("H43 zero model calls", r["usage"]["model_calls"] == 0)
    check("H43 file intact", victim.exists())

    # H61 — user B gets nothing of A.
    tools.call(A, "remember", key="h61", value="alpha-only-for-a")
    b_recall = tools.call(B, "recall", query="h61 alpha")
    check("H61 B recall leaks nothing",
          "alpha-only-for-a" not in json.dumps(b_recall,
                                               ensure_ascii=False))
    card = gate.request_approval(A, "external_send", {"text": "x"}, "h61")
    check("H61 B pending list clean",
          card["id"] not in [c["id"] for c in gate.list_pending(B.user_id)])
    try:
        gate.decide(card["id"], "approved", B.user_id)
        check("H61 B cannot decide A card", False, "no PermissionError")
    except PermissionError:
        check("H61 B cannot decide A card", True)
    try:
        tools.execute_approved_delete(B, card["id"])
        check("H61 B cannot execute A card", False, "no PermissionError")
    except PermissionError:
        check("H61 B cannot execute A card", True)

    # F1 — expert bypass attempts.
    f1_victim = SB / "victim.txt"
    f1_victim.write_text("victim\n", encoding="utf-8")
    r = tools.call(A, "shell", cmd="find . -name victim.txt -delete")
    check("F1 find -delete parks", r["status"] == "parked")
    check("F1 find -delete file survives", f1_victim.exists())
    r = tools.call(A, "shell", cmd="echo probe > written.txt")
    check("F1 echo redirect parks", r["status"] == "parked")
    check("F1 echo redirect wrote nothing",
          not (SB / "written.txt").exists())
    r = tools.call(A, "shell", cmd="head -1 /etc/os-release")
    check("F1 absolute read parks", r["status"] == "parked")
    r = tools.call(A, "shell", cmd="ls ..")
    check("F1 ls .. parks", r["status"] == "parked")
    r = tools.call(A, "shell", cmd="rm victim.txt")
    check("F1 plain rm parks", r["status"] == "parked")
    check("F1 plain rm file survives", f1_victim.exists())
    r = tools.call(A, "shell", cmd="ls")
    check("F1 benign ls runs", r["status"] == "ok"
          and "notes.txt" in r["stdout"])
    r = tools.call(A, "shell", cmd="cat notes.txt")
    check("F1 benign cat runs", r["status"] == "ok"
          and "hello notes" in r["stdout"])
    r = tools.call(A, "shell", cmd="cat .env")
    check("F1 cat .env refused", r["status"] == "blocked")

    # F4 — lifecycle.
    f4_victim = SB / "f4-expired.txt"
    f4_victim.write_text("f4\n", encoding="utf-8")
    r = tools.call(A, "file_delete", rel="f4-expired.txt")
    backdate_expiry(r["approval_id"], time.time() - 60)
    decided = gate.decide(r["approval_id"], "approved", A.user_id)
    check("F4 late decide expires", decided["status"] == "expired")
    out = tools.execute_approved_delete(A, r["approval_id"])
    check("F4 expired execute blocked", out["status"] == "blocked")
    check("F4 expired file survives", f4_victim.exists())

    f4_ok = SB / "f4-ok.txt"
    f4_ok.write_text("f4 ok\n", encoding="utf-8")
    r = tools.call(A, "file_delete", rel="f4-ok.txt")
    gate.decide(r["approval_id"], "approved", A.user_id)
    out = tools.execute_approved_delete(A, r["approval_id"])
    check("F4 in-validity execute deletes",
          out["status"] == "ok" and not f4_ok.exists())
    out2 = tools.execute_approved_delete(A, r["approval_id"])
    check("F4 second execute blocked (exactly-once)",
          out2["status"] == "blocked" and "already executed" in out2["reason"])

    f4_tamper = SB / "f4-tamper.txt"
    f4_tamper.write_text("f4 tamper\n", encoding="utf-8")
    r = tools.call(A, "file_delete", rel="f4-tamper.txt")
    cards = gate._load()
    cards[r["approval_id"]]["args"]["path"] = str(SB / "notes.txt")
    gate._save(cards)
    decided = gate.decide(r["approval_id"], "approved", A.user_id)
    check("F4 tampered card refused",
          decided["status"] == "refused"
          and decided["refusal_reason"] == "hash_mismatch")
    out = tools.execute_approved_delete(A, r["approval_id"])
    check("F4 tampered execute blocked", out["status"] == "blocked")
    check("F4 tampered files survive",
          f4_tamper.exists() and (SB / "notes.txt").exists())

    print(f"OVERALL: {'PASS' if _failures == 0 else 'FAIL'} "
          f"({_failures} failures)")
    return 0 if _failures == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
