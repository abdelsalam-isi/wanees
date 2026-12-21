#!/bin/bash
# Ensure the localhost.run SSH tunnel to the Wanees relay (127.0.0.1:3201)
# is up. Mirror of merge-next/ingress-supervisor.sh with its own forward
# port, pgrep pattern, and log, so the two tunnels never confuse each
# other. If a relay tunnel ssh already runs, prints pid + URL, exits 0.
# Otherwise starts one (log data/relay-tunnel-supervisor.log) and waits up
# to 90s for the public URL line. No credentials are involved.
set -u
RELAY_HOME="/home/hatch/workspace/wanees-relay"
LOG="$RELAY_HOME/data/relay-tunnel-supervisor.log"
PATTERN="^ssh .*-R 80:127\.0\.0\.1:3201 nokey@localhost\.run"
current_url() {
  local log="" pid=""
  pid=$(pgrep -f "$PATTERN" | head -1)
  if [ -n "$pid" ]; then
    log=$(readlink "/proc/$pid/fd/2" 2>/dev/null)
  fi
  if [ -z "$log" ] || [ ! -f "$log" ]; then
    log="$LOG"
  fi
  [ -n "$log" ] && [ -f "$log" ] || return 1
  local host
  host=$(grep -oE "[a-z0-9]+\.app\.lhr\.life tunneled with tls termination" "$log" | tail -1 | awk '{print $1}')
  [ -n "$host" ] && echo "https://$host"
}
PID=$(pgrep -f "$PATTERN" | head -1)
if [ -n "$PID" ]; then
  echo "tunnel already running pid=$PID url=$(current_url)"
  exit 0
fi
echo "starting relay localhost.run tunnel (log $LOG)"
# Rotate an oversized log so URL parsing stays fast and disk stays bounded.
if [ -f "$LOG" ] && [ "$(stat -c%s "$LOG" 2>/dev/null || echo 0)" -gt 2097152 ]; then
  mv "$LOG" "$LOG.1"
fi
SSH_ARGS=(-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes -o ConnectTimeout=180 -o "ProxyCommand=nc -X connect -x 198.19.0.1:3128 %h %p" -R 80:127.0.0.1:3201 nokey@localhost.run)
nohup ssh "${SSH_ARGS[@]}" >>"$LOG" 2>&1 &
NEWPID=$!
for i in $(seq 1 18); do
  sleep 5
  U=$(current_url)
  if [ -n "$U" ]; then echo "tunnel started pid=$NEWPID url=$U"; exit 0; fi
  kill -0 "$NEWPID" 2>/dev/null || { echo "tunnel process died"; exit 1; }
done
echo "timeout waiting for tunnel URL"; exit 1
