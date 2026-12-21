#!/bin/bash
# Wanees relay launcher (Slice 2). Loads relay.env (600, never printed),
# builds CLOUD_MODELS from models.json (the admin-editable model menu),
# sets PUBLIC_BASE from the last known tunnel URL when present, and execs
# the upstream relay package (nanomuse_cloud) on 127.0.0.1:3201.
# Model menu change: edit models.json, then `systemctl restart wanees-relay`.
set -u
RELAY_HOME="/home/hatch/workspace/wanees-relay"
cd "$RELAY_HOME"
set -a
. "$RELAY_HOME/relay.env"
set +a
# httpx (used by the relay for upstream calls) cannot parse "::1" in
# NO_PROXY and crashes at startup; keep the loopback list IPv4-only.
export NO_PROXY=localhost,127.0.0.1
export no_proxy=localhost,127.0.0.1
CLOUD_MODELS=$(python3 -c "import json,sys; print(json.dumps(json.load(open('$RELAY_HOME/models.json'))))") || { echo "models.json invalid"; exit 1; }
export CLOUD_MODELS
if [ -s "$RELAY_HOME/data/relay-tunnel-url.txt" ]; then
  PUBLIC_BASE=$(cat "$RELAY_HOME/data/relay-tunnel-url.txt")
  export PUBLIC_BASE
fi
exec "$RELAY_HOME/venv/bin/python" -m nanomuse_cloud --host 127.0.0.1 --port 3201
