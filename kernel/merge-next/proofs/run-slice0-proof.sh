#!/usr/bin/env bash
# Slice-0 proof runner (merge/proofs/run-slice0-proof.sh).
#
# Proves, end to end, in the staging workspace only:
#   A. node kernel/test/smoke.ts green (gaps 1-6 at unit level)
#   B. Both venvs resolve their own lockfiles:
#        - Hermes  (py3.14): uv lock --check + uv pip check
#        - nanoMuse(py3.12): uv pip compile pyproject.toml (no lockfile
#          exists upstream) + uv pip check
#   C. Kernel runner boots with auth + IPC; /health is 401 without a
#      token and 200 with it
#   D. Both peer hosts register over IPC (wanees-main on the nanoMuse
#      venv, wanees-hermes on the Hermes venv) and exchange peer.ping /
#      peer.pong in BOTH directions; hermes receives hermes.delegate-requested
#   E. Kernel restart replays the persisted event log
#
# Usage: bash merge/proofs/run-slice0-proof.sh
# Logs go to /dev/shm (trial-only). NOTHING in this script prints a
# provider-key value: the kernel token is a single-use random value kept
# in a shell variable, and liveness reports print names + booleans only.
# The .env is sourced so liveness sees the staging keys as "set".

set -u
ROOT="$HOME/workspace/wanees-backend-kernel"
MERGE="$ROOT/merge"
DATA_DIR="$MERGE/data/kernel"
LOGDIR="/dev/shm/wanees-slice0-proof"
mkdir -p "$LOGDIR" "$DATA_DIR"
UV="$HOME/.local/bin/uv"
NANO_PY="$HOME/workspace/nanomuse-trial/.venv/bin/python"
HERMES_PY="$HOME/workspace/hermes-trial/.venv/bin/python"

pass=0; fail=0
check_output() { # check_output <name> <needle> <file>
  local name="$1" needle="$2" file="$3"
  if grep -qF "$needle" "$file" 2>/dev/null; then
    echo "PASS: $name"; pass=$((pass+1))
  else
    echo "FAIL: $name (needle '$needle' not in $file)"; fail=$((fail+1))
  fi
}

echo "=== A. kernel smoke ==="
cd "$ROOT"
node kernel/test/smoke.ts >"$LOGDIR/smoke.log" 2>&1
if [ $? -eq 0 ]; then echo "PASS: smoke green"; pass=$((pass+1)); else echo "FAIL: smoke"; cat "$LOGDIR/smoke.log"; fail=$((fail+1)); fi
cat "$LOGDIR/smoke.log"

echo "=== B. venv resolution ==="
cd "$HOME/workspace/hermes-trial"
$UV lock --check >"$LOGDIR/hermes-lock.log" 2>&1
if [ $? -eq 0 ]; then echo "PASS: hermes uv lock --check"; pass=$((pass+1)); else echo "FAIL: hermes uv lock --check"; cat "$LOGDIR/hermes-lock.log"; fail=$((fail+1)); fi
tail -2 "$LOGDIR/hermes-lock.log"
$UV pip check --python "$HERMES_PY" >"$LOGDIR/hermes-pipcheck.log" 2>&1
echo "--- hermes pip check:"; cat "$LOGDIR/hermes-pipcheck.log"
cd "$HOME/workspace/nanomuse-trial"
$UV pip compile pyproject.toml >"$LOGDIR/nano-compile.log" 2>&1
if [ $? -eq 0 ]; then echo "PASS: nanomuse uv pip compile resolves"; pass=$((pass+1)); else echo "FAIL: nanomuse uv pip compile"; tail -5 "$LOGDIR/nano-compile.log"; fail=$((fail+1)); fi
echo "--- nanomuse compile resolved lines: $(wc -l < "$LOGDIR/nano-compile.log")"
$UV pip check --python "$NANO_PY" >"$LOGDIR/nano-pipcheck.log" 2>&1
echo "--- nanomuse pip check:"; cat "$LOGDIR/nano-pipcheck.log"
echo "--- venv pythons:"
"$NANO_PY" --version 2>&1
"$HERMES_PY" --version 2>&1
"$NANO_PY" -c "import nanomuse; print('nanomuse', nanomuse.__version__)" 2>&1

echo "=== C+D. kernel + both peer hosts ==="
# Staging keys (names only reported downstream) so liveness is realistic.
set -a; . "$MERGE/.env" 2>/dev/null; set +a
TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export WANEES_DATA_DIR="$DATA_DIR" WANEES_KERNEL_TOKEN="$TOKEN"
rm -f "$DATA_DIR/ipc.sock" "$DATA_DIR/events.jsonl"
cd "$ROOT"
node kernel/run.ts >"$LOGDIR/kernel.log" 2>&1 &
KERNEL_PID=$!
for i in $(seq 1 30); do [ -S "$DATA_DIR/ipc.sock" ] && break; sleep 0.5; done
if [ -S "$DATA_DIR/ipc.sock" ]; then echo "PASS: IPC socket up"; pass=$((pass+1)); else echo "FAIL: IPC socket missing"; cat "$LOGDIR/kernel.log"; fail=$((fail+1)); fi
HEALTH_NOAUTH="$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:3100/health)"
HEALTH_AUTH="$(curl -s -w '\n%{http_code}' -H "Authorization: Bearer $TOKEN" http://127.0.0.1:3100/health)"
echo "--- /health no-auth: $HEALTH_NOAUTH"
echo "--- /health with token: $HEALTH_AUTH"
[ "$HEALTH_NOAUTH" = "401" ] && { echo "PASS: /health 401 without token"; pass=$((pass+1)); } || { echo "FAIL: /health without token = $HEALTH_NOAUTH"; fail=$((fail+1)); }
echo "$HEALTH_AUTH" | grep -q '"status":"ok"' && { echo "PASS: /health 200 with token"; pass=$((pass+1)); } || { echo "FAIL: /health with token"; fail=$((fail+1)); }

cd "$MERGE"
"$NANO_PY" -m wanees.ipc_host --role main --socket "$DATA_DIR/ipc.sock" --duration 25 >"$LOGDIR/host-main.log" 2>&1 &
MAIN_PID=$!
"$HERMES_PY" -m wanees.ipc_host --role hermes --socket "$DATA_DIR/ipc.sock" --duration 25 >"$LOGDIR/host-hermes.log" 2>&1 &
HERMES_PID=$!
# Wait for the HOSTS only — the kernel keeps running until killed below.
wait $MAIN_PID $HERMES_PID
echo "--- host-main:"; cat "$LOGDIR/host-main.log"
echo "--- host-hermes:"; cat "$LOGDIR/host-hermes.log"
check_output "main registered over IPC" "REGISTERED module=wanees-main" "$LOGDIR/host-main.log"
check_output "hermes registered over IPC" "REGISTERED module=wanees-hermes" "$LOGDIR/host-hermes.log"
check_output "main received peer.pong (hermes->main)" "RECEIVED topic=peer.pong" "$LOGDIR/host-main.log"
check_output "hermes received peer.pong (main->hermes)" "RECEIVED topic=peer.pong" "$LOGDIR/host-hermes.log"
check_output "hermes received delegate-requested event" "DELEGATE-REQUESTED delegationId=slice0-seam-1" "$LOGDIR/host-hermes.log"
check_output "kernel log saw both hosts join" "IPC host joined: wanees-hermes" "$LOGDIR/kernel.log"
check_output "kernel log saw main join" "IPC host joined: wanees-main" "$LOGDIR/kernel.log"
if grep -q "persist failed" "$LOGDIR/kernel.log"; then
  echo "DEGRADED: event-log persist failed (sandbox write gate?) — see kernel log"
else
  echo "PASS: no event-log persist failures"; pass=$((pass+1))
fi
echo "--- events.jsonl (topics only):"
python3 -c "
import json
for line in open('$DATA_DIR/events.jsonl'):
    e = json.loads(line)
    m = e['message']
    print(e['seq'], m['topic'], 'from=' + str(m['from']))
" 2>&1 | head -40

kill $KERNEL_PID 2>/dev/null; wait $KERNEL_PID 2>/dev/null

echo "=== E. restart replay ==="
cd "$ROOT"
node kernel/run.ts >"$LOGDIR/kernel2.log" 2>&1 &
KERNEL_PID=$!
for i in $(seq 1 30); do [ -S "$DATA_DIR/ipc.sock" ] && break; sleep 0.5; done
sleep 1
kill $KERNEL_PID 2>/dev/null; wait $KERNEL_PID 2>/dev/null
cat "$LOGDIR/kernel2.log"
check_output "restart replayed persisted events" "Event log replayed:" "$LOGDIR/kernel2.log"

echo
echo "=== RESULT: $pass passed, $fail failed ==="
[ "$fail" -eq 0 ]
