#!/usr/bin/env bash
# Orphan-rule check (slice 1, plan §10 Q8 recommendation): kill the kernel
# mid-delegation and verify the Hermes peer host cancels the driver turn
# instead of leaving an orphan running.
#
# Usage: bash merge/proofs/run-slice1-orphan-check.sh
# Staging only. Exit 0 when the driver is killed after the socket closes.
set -u
ROOT="$HOME/workspace/wanees-backend-kernel"
MERGE="$ROOT/merge"
DATA_DIR="$MERGE/data/kernel-slice1-orphan"
LOGDIR="/dev/shm/wanees-slice1-orphan"
mkdir -p "$LOGDIR" "$DATA_DIR"
HERMES_PY="$HOME/workspace/hermes-trial/.venv/bin/python"

cleanup() {
  kill $HERMES_PID $KERNEL_PID 2>/dev/null
  wait $HERMES_PID $KERNEL_PID 2>/dev/null
}
trap cleanup EXIT

set -a; . "$MERGE/.env" 2>/dev/null; set +a
TOKEN=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
export WANEES_DATA_DIR="$DATA_DIR" WANEES_KERNEL_TOKEN="$TOKEN"
rm -f "$DATA_DIR/ipc.sock" "$DATA_DIR/events.jsonl"
cd "$ROOT"
node kernel/run.ts >"$LOGDIR/kernel.log" 2>&1 &
KERNEL_PID=$!
for i in $(seq 1 30); do [ -S "$DATA_DIR/ipc.sock" ] && break; sleep 0.5; done

cd "$MERGE"
"$HERMES_PY" -m wanees.ipc_host --role hermes --socket "$DATA_DIR/ipc.sock" --duration 300 >"$LOGDIR/host-hermes.log" 2>&1 &
HERMES_PID=$!
for i in $(seq 1 30); do grep -q "REGISTERED module=wanees-hermes" "$LOGDIR/host-hermes.log" 2>/dev/null && break; sleep 1; done
grep -q "REGISTERED module=wanees-hermes" "$LOGDIR/host-hermes.log" || { echo "ORPHAN-CHECK: hermes host did not register"; exit 2; }
echo "ORPHAN-CHECK: hermes host registered"

# Publish one long delegation directly on the bus (no main host needed).
python3 - "$DATA_DIR/ipc.sock" <<'PYEOF'
import sys
sys.path.insert(0, "/home/hatch/workspace/wanees-backend-kernel/merge")
from wanees.ipc_client import IpcClient
client = IpcClient(socket_path=sys.argv[1])
client.connect()
client.register("slice1-orphan-probe", ["probe"], ["hermes.delegate-requested"],
                ["hermes.delegate-done"], [])
client.publish("hermes.delegate-requested", {
    "delegationId": "dlg-orphan-1",
    "task": "Research the history of the bicycle in depth, reading at least 5 web pages, and write a long detailed report in Egyptian Arabic.",
    "contextFiles": [], "toolAllowlist": ["file_find", "file_read", "file_write", "shell_readonly"],
    "budget_steps": 90, "timeout_seconds": 600, "result_cap_chars": 8000,
    "sessionId": "slice1", "userId": "slice1-user",
})
print("ORPHAN-CHECK: delegation published")
client.close()
PYEOF

# Wait until the driver is actually running a model turn.
for i in $(seq 1 60); do pgrep -f "_hermes_driver.py" >/dev/null 2>&1 && break; sleep 1; done
pgrep -f "_hermes_driver.py" >/dev/null 2>&1 || { echo "ORPHAN-CHECK: driver never started"; exit 2; }
echo "ORPHAN-CHECK: driver running, killing the kernel now"
kill $KERNEL_PID 2>/dev/null
sleep 8
if pgrep -f "_hermes_driver.py" >/dev/null 2>&1; then
  echo "ORPHAN-CHECK FAIL: driver still running 8s after the kernel died"
  pgrep -af "_hermes_driver.py"
  exit 1
fi
echo "ORPHAN-CHECK: driver process gone after kernel death"
grep -o "DELEGATE-RUN delegationId=dlg-orphan-1.*" "$LOGDIR/host-hermes.log" || true
RESULT="$MERGE/data/delegate/dlg-orphan-1/result.json"
if [ -f "$RESULT" ]; then
  python3 - "$RESULT" <<'PYEOF'
import json, sys
r = json.load(open(sys.argv[1]))
print(f"ORPHAN-RESULT status={r.get('status')} error_kind={r.get('error_kind')}")
assert r.get("status") == "blocked" and r.get("error_kind") == "orphan", \
    "result is not the orphan-cancelled shape"
print("ORPHAN-ASSERTIONS-OK")
PYEOF
else
  echo "ORPHAN-CHECK: no result.json (driver killed before writing one)"
fi
echo "ORPHAN-CHECK DONE"
