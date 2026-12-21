#!/usr/bin/env bash
# Finish-proof runner — re-runs every merge proof that does not need a
# live model call, and reports the live evidence files that do.
#
# Usage: bash merge/proofs/run-finish-proofs.sh
# Exit 0 only when every non-live check passes.
#
#   1. Python unit suite (system python): 128 tests (1 pre-existing skip)
#   2. Office tests (.venv-office): 10 tests (python-pptx/openpyxl)
#   3. Kernel smoke (node): base + slice-0 gaps 1-6
#   4. Kernel approval-gate (node, slice 2): 5 checks
#   5. Live evidence files (checked present, not re-run here):
#      - evidence-SLICE2-*.json (H41-H43, §4f, H4 live, B2+guard live,
#        restart, 3-min wait, propose-don't-do, orphans)
#      - evidence-SLICE2-MUSE-TURN-*.json (full MuseAgent.run() turns)
#      - evidence-SLICE2-CARDWAIT-*.json (3-min wait re-run)
#      - evidence-OPENHANDS-*.json (§10 Q9 live test)
set -u
ROOT="$HOME/workspace/wanees-backend-kernel"
MERGE="$(cd "$(dirname "$0")/.." && pwd)"
pass=0; fail=0
say() { if [ "$2" = "0" ]; then echo "PASS: $1"; pass=$((pass+1)); else echo "FAIL: $1"; fail=$((fail+1)); fi; }

cd "$MERGE"
python3 -m unittest discover -s tests > /tmp/finish-unittest.log 2>&1
say "python unit suite (128 tests)" "$?"
.venv-office/bin/python -m unittest tests.test_borrows_b4_b5 > /tmp/finish-office.log 2>&1
say "office tests (.venv-office, 10 tests)" "$?"
node "$ROOT/kernel/test/smoke.ts" > /tmp/finish-smoke.log 2>&1
say "kernel smoke (slice-0 gaps 1-6)" "$?"
node "$ROOT/kernel/test/approval-gate.ts" > /tmp/finish-gate.log 2>&1
say "kernel approval-gate TS module (5 checks)" "$?"

for pat in "evidence-SLICE2-*.json" "evidence-SLICE2-MUSE-TURN-*.json" "evidence-SLICE2-CARDWAIT-*.json" "evidence-OPENHANDS-*.json"; do
  # shellcheck disable=SC2086
  if ls "$MERGE/proofs"/$pat >/dev/null 2>&1; then
    say "live evidence present: $pat" 0
  else
    say "live evidence present: $pat" 1
  fi
done

echo
echo "finish-proofs: $pass passed, $fail failed"
[ "$fail" = "0" ]
