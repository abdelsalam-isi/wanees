#!/bin/bash
# Ensure the localhost.run SSH tunnel to the WhatsApp webhook server is up.
# Usage: ingress-supervisor.sh
# If a tunnel ssh process is already running, prints its pid + current URL
# (from the tunnel logs) and exits 0 WITHOUT touching it.
# Otherwise starts one in the background (log
# data/localhost-run-tunnel-supervisor.log) and waits up to 90s for the
# public URL line, then prints it. No credentials are involved here.
set -u
V1="$HOME/workspace/wanees-backend-kernel/merge-next"
LOG="$V1/data/localhost-run-tunnel-supervisor.log"
current_url() {
  # URL of the LIVE tunnel: read the log file the running ssh process writes
  # its stderr to (via /proc/<pid>/fd/2); fall back to the newest tunnel log.
  # Take the last "tunneled with tls termination" line — NOT the last bare
  # URL mention (stale logs hold removed/rotated URLs).
  local log="" pid=""
  pid=$(pgrep -f "^ssh .*-R 80:127\.0\.0\.1:3102 nokey@localhost\.run" | head -1)
  if [ -n "$pid" ]; then
    log=$(readlink "/proc/$pid/fd/2" 2>/dev/null)
  fi
  if [ -z "$log" ] || [ ! -f "$log" ]; then
    log=$(ls -t "$V1"/data/localhost-run-tunnel*.log 2>/dev/null | head -1)
  fi
  [ -n "$log" ] && [ -f "$log" ] || return 1
  local host
  host=$(grep -oE "[a-z0-9]+\.app\.lhr\.life tunneled with tls termination" "$log" | tail -1 | awk '{print $1}')
  [ -n "$host" ] && echo "https://$host"
}
PID=$(pgrep -f "^ssh .*-R 80:127\.0\.0\.1:3102 nokey@localhost\.run" | head -1)
if [ -n "$PID" ]; then
  echo "tunnel already running pid=$PID url=$(current_url)"
  exit 0
fi
echo "starting localhost.run tunnel (log $LOG)"
SSH_ARGS=(-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes -o ConnectTimeout=180 -o "ProxyCommand=nc -X connect -x 198.19.0.1:3128 %h %p" -R 80:127.0.0.1:3102 nokey@localhost.run)
nohup ssh "${SSH_ARGS[@]}" >>"$LOG" 2>&1 &
NEWPID=$!
for i in $(seq 1 18); do
  sleep 5
  U=$(current_url)
  if [ -n "$U" ]; then echo "tunnel started pid=$NEWPID url=$U"; exit 0; fi
  kill -0 "$NEWPID" 2>/dev/null || { echo "tunnel process died"; exit 1; }
done
echo "timeout waiting for tunnel URL"; exit 1
