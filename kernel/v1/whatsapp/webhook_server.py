"""WhatsApp webhook listener — the inbound half of the WhatsApp door.

Meta POSTs inbound messages to https://wanees.onegym.dpdns.org/webhook
(Cloudflare tunnel `wanees` -> this server on 127.0.0.1:3102).

GET  /webhook -> Meta verification (hub.mode=subscribe), answers the
                  challenge via WhatsAppAdapter.verify_webhook().
POST /webhook -> X-Hub-Signature-256 check (when the app secret is set),
                  200 immediately, then handle_webhook() in a background
                  thread: one WaneesLoop.turn() per text message through the
                  existing approval gate + isolation, reply via Cloud API.
GET  /health  -> 200 {"ok": true} (tunnel / smoke checks).

Receipts are appended to data/webhook.log (JSONL: ts, from, message id,
text preview, reply status). No credential value is ever logged.

Run from v1/:  nohup python3 whatsapp/webhook_server.py > data/webhook-server.log 2>&1 &
Port 3102 (dashboard loopback is :3101, kernel shell :3100).
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

V1_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_FILE = os.path.join(V1_ROOT, "data", "webhook.log")
PORT = 3102


def load_env() -> list[str]:
    """Load v1/.env into os.environ (setdefault). Returns NAMES loaded."""
    names = []
    try:
        with open(os.path.join(V1_ROOT, ".env"), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip("\"'")
                if key and key not in os.environ:
                    os.environ[key] = value
                names.append(key)
    except FileNotFoundError:
        pass
    return names


def log_event(event: dict) -> None:
    event["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"[webhook] log write failed: {exc}", flush=True)


def utcnow() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# The adapter is built once at startup (after env load) and shared.
ADAPTER = None


def process_payload(payload: dict) -> None:
    """Background thread: run the real loop + reply. Errors are logged,
    never crash the listener."""
    try:
        results = ADAPTER.handle_webhook(payload)
        for r in results:
            log_event({"kind": "replied", "from": r.get("from"),
                       "status": r.get("status"), "mode": r.get("mode"),
                       "send": r.get("send"),
                       "reply_preview": str(r.get("reply", ""))[:200]})
            print(f"[{utcnow()}] replied to {r.get('from')} "
                  f"status={r.get('status')} mode={r.get('mode')}", flush=True)
    except Exception as exc:  # noqa: BLE001
        log_event({"kind": "error", "error": str(exc)[:300]})
        print(f"[{utcnow()}] handle_webhook FAILED: {exc!r}", flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep stdout clean; we log ourselves
        pass

    def _send(self, status: int, body: bytes,
              ctype: str = "text/plain") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send(200, b'{"ok": true, "door": "whatsapp"}',
                       "application/json")
            return
        if parsed.path == "/webhook":
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            status, body = ADAPTER.verify_webhook(query)
            print(f"[{utcnow()}] webhook verify -> {status}", flush=True)
            self._send(status, body.encode("utf-8"))
            return
        self._send(200, b"wanees whatsapp webhook listener")

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/webhook":
            self._send(404, b"not found")
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        sig = self.headers.get("X-Hub-Signature-256")
        if not ADAPTER.signature_valid(raw, sig):
            print(f"[{utcnow()}] POST /webhook bad signature", flush=True)
            log_event({"kind": "bad_signature"})
            self._send(401, b"bad signature")
            return
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send(400, b"bad json")
            return
        # Receipt log (ids + sender + text preview only).
        try:
            for entry in payload.get("entry", []):
                for change in entry.get("changes", []):
                    value = change.get("value", {})
                    for msg in value.get("messages", []):
                        log_event({"kind": "received",
                                   "from": str(msg.get("from", "")),
                                   "message_id": str(msg.get("id", "")),
                                   "type": msg.get("type"),
                                   "text_preview": str(
                                       (msg.get("text") or {}).get("body", ""))[:200]})
                        print(f"[{utcnow()}] received {msg.get('type')} "
                              f"from {msg.get('from')} id={msg.get('id')}",
                              flush=True)
        except Exception:
            pass
        # 200 NOW (Meta retries on slow answers); work in background.
        threading.Thread(target=process_payload, args=(payload,),
                         daemon=True).start()
        self._send(200, b"")


def main() -> int:
    names = load_env()
    print(f"[webhook] env names loaded: {sorted(set(names))}", flush=True)
    global ADAPTER
    from whatsapp.adapter import WhatsAppAdapter
    ADAPTER = WhatsAppAdapter()
    print(f"[webhook] adapter mode={ADAPTER.mode} "
          f"webhook_host={ADAPTER.webhook_host}", flush=True)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"[webhook] listening on 127.0.0.1:{PORT} "
          f"(public: https://wanees.onegym.dpdns.org/webhook)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
