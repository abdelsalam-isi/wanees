"""CLI entry for the v1 thin slice.

Usage (from v1/):
  python3 -m wanees.run turn --user user-a --text "دور على خطة الدمج"
  python3 -m wanees.run tick                 # fire due jobs into the outbox
  python3 -m wanees.run deliver --user X     # drain the proactive outbox
  python3 -m wanees.run status --user X      # pending approvals + jobs + facts
  python3 -m wanees.run approve --card ID --user X --decision approved|denied
No secrets are read or printed. No network is used.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid

sys.path.insert(0, __file__.rsplit("/", 2)[0])

from wanees import gate, memory, outbox, scheduler, study  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402
from wanees.main_loop import WaneesLoop  # noqa: E402


def _ctx(user: str) -> SessionContext:
    return SessionContext(user_id=user, session_id="sess-" + uuid.uuid4().hex[:8])


def main() -> int:
    p = argparse.ArgumentParser(prog="wanees")
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("turn"); t.add_argument("--user", required=True)
    t.add_argument("--text", required=True)
    sub.add_parser("tick")
    d = sub.add_parser("deliver"); d.add_argument("--user", required=True)
    s = sub.add_parser("status"); s.add_argument("--user", required=True)
    a = sub.add_parser("approve"); a.add_argument("--card", required=True)
    a.add_argument("--user", required=True)
    a.add_argument("--decision", choices=["approved", "denied"], required=True)
    sub.add_parser("seed-study-rules")

    args = p.parse_args()
    loop = WaneesLoop()

    if args.cmd == "turn":
        r = loop.turn(_ctx(args.user), args.text)
        print(r["reply"])
        return 0
    if args.cmd == "tick":
        fired = scheduler.tick()
        print(json.dumps({"fired": fired}, ensure_ascii=False))
        return 0
    if args.cmd == "deliver":
        done = outbox.deliver_all(args.user)
        print(json.dumps({"delivered": len(done)}, ensure_ascii=False))
        return 0
    if args.cmd == "status":
        ctx = _ctx(args.user)
        print(json.dumps({
            "pending_approvals": gate.list_pending(args.user),
            "jobs": scheduler.list_jobs(ctx),
            "facts": memory.count_facts(ctx),
            "outbox_pending": outbox.pending(args.user),
        }, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "approve":
        try:
            card = gate.decide(args.card, args.decision, args.user)
        except (KeyError, PermissionError, ValueError) as e:
            print(f"approve failed: {e}")
            return 1
        print(json.dumps(card, ensure_ascii=False))
        return 0
    if args.cmd == "seed-study-rules":
        ctx = _ctx("user-a")
        for key, value in study.STUDY_RULES:
            memory.save_fact(ctx, key, value, source="owner-rule")
        print("study rules seeded for user-a")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
