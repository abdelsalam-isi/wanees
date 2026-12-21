"""Slice-1 proof approver — decides the pending delegate_hermes card.

Usage (run in the background while the main IPC host waits on its card):
    python3 proofs/slice1-approver.py --mode approve|deny --user slice1-user

Polls merge/data/approvals/cards.json for the first pending
``delegate_hermes`` card for the user and decides it. Prints the card
id and decision. This simulates the user tapping Approve/Deny on the
card; it never touches a provider key.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import gate  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("approve", "deny"), required=True)
    parser.add_argument("--user", default="slice1-user")
    parser.add_argument("--timeout", type=float, default=150)
    args = parser.parse_args()

    decision = "approved" if args.mode == "approve" else "denied"
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        for card in gate.list_pending(args.user):
            if card.get("action") == "delegate_hermes":
                gate.decide(card["id"], decision, args.user)
                print(f"APPROVER decided card={card['id']} decision={decision}",
                      flush=True)
                return 0
        time.sleep(1.0)
    print("APPROVER timed out: no pending delegate_hermes card appeared",
          flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
