"""Telegram long-poll server — the inbound half of the Telegram door.

The bot's webhook points at the dead old Selena host
(https://selena.ddnsking.com/...), so polling is the working path:
deleteWebhook first, then this loop long-polls getUpdates, handles each
update through TelegramAdapter.handle_update() (same WaneesLoop.turn()
path as live mode: isolation + approval gate), and persists the offset
in data/telegram-offset.json so restarts don't replay.

Run from v1/:  nohup python3 telegram/poll_server.py > data/telegram-poll.log 2>&1 &
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

V1_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OFFSET_FILE = os.path.join(V1_ROOT, "data", "telegram-offset.json")
INBOX_LOG = os.path.join(V1_ROOT, "data", "telegram-inbox.log")


def load_env() -> list[str]:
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


def utcnow() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load_offset() -> int | None:
    try:
        with open(OFFSET_FILE, encoding="utf-8") as f:
            return int(json.load(f).get("offset") or 0) or None
    except Exception:
        return None


def save_offset(offset: int) -> None:
    with open(OFFSET_FILE, "w", encoding="utf-8") as f:
        json.dump({"offset": offset, "updated_at": utcnow()}, f)


def log_event(event: dict) -> None:
    event["ts"] = utcnow()
    try:
        with open(INBOX_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"[tg-poll] log write failed: {exc}", flush=True)


def main() -> int:
    names = load_env()
    print(f"[tg-poll] env names loaded: {sorted(set(names))}", flush=True)
    from telegram.adapter import TelegramAdapter
    tg = TelegramAdapter()
    print(f"[tg-poll] adapter mode={tg.mode}", flush=True)
    if tg.mode != "live":
        print("[tg-poll] no token — refusing to run in simulated mode",
              flush=True)
        return 1
    offset = load_offset()
    print(f"[tg-poll] starting, offset={offset}", flush=True)
    while True:
        try:
            import urllib.request
            url = (f"https://api.telegram.org/bot{tg.token}/getUpdates"
                   f"?timeout=30" + (f"&offset={offset}" if offset else ""))
            with urllib.request.urlopen(url, timeout=45) as r:
                updates = json.loads(r.read().decode("utf-8")).get("result", [])
            for upd in updates:
                offset = int(upd.get("update_id", 0)) + 1
                save_offset(offset)
                msg = upd.get("message") or upd.get("edited_message") or {}
                text = str(msg.get("text", ""))[:200]
                chat_id = str((msg.get("chat") or {}).get("id", ""))
                log_event({"kind": "received", "chat_id": chat_id,
                           "text_preview": text})
                print(f"[{utcnow()}] update {upd.get('update_id')} "
                      f"chat={chat_id} text={text!r}", flush=True)
                try:
                    res = tg.handle_update(upd)
                    log_event({"kind": "replied", "chat_id": chat_id,
                               "status": res.get("status"),
                               "mode": res.get("mode"),
                               "reply_preview": str(res.get("reply", ""))[:200]})
                    print(f"[{utcnow()}] replied chat={chat_id} "
                          f"status={res.get('status')}", flush=True)
                except Exception as exc:  # noqa: BLE001
                    log_event({"kind": "error", "chat_id": chat_id,
                               "error": str(exc)[:300]})
                    print(f"[{utcnow()}] handle_update FAILED: {exc!r}",
                          flush=True)
        except urllib.error.HTTPError as exc:
            print(f"[{utcnow()}] getUpdates HTTP {exc.code}; retry in 5s",
                  flush=True)
            time.sleep(5)
        except Exception as exc:  # noqa: BLE001
            print(f"[{utcnow()}] poll error {exc!r}; retry in 5s", flush=True)
            time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
