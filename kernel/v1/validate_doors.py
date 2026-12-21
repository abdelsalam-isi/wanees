"""Live door validation + one test message per door (owner only).

Loads v1/.env (values NEVER printed), validates both doors WITHOUT
sending (Telegram getMe / getWebhookInfo / getUpdates; WhatsApp Graph
phone-number check), then with --send sends ONE test message per door
to the owner only and records receipts in data/doors.json.

The doors.json content is also printed to stdout (it holds no secrets)
so a failed exec-spawned write can be spotted and redone by hand.

Run from v1/:  python3 validate_doors.py [--send]
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error

sys.path.insert(0, __file__.rsplit("/", 2)[0])

from telegram.adapter import TelegramAdapter  # noqa: E402
from whatsapp.adapter import WhatsAppAdapter  # noqa: E402

V1_ROOT = __file__.rsplit("/", 1)[0]
DOORS_FILE = f"{V1_ROOT}/data/doors.json"

OWNER_WHATSAPP_TO = "201000000000"  # owner phone 01000000000, international
TEST_TEXT = ("ونيس v1 — اختبار حي: الباب ده شغال. "
             "دي رسالة اختبار واحدة من لوحة التحكم.")


def utcnow() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load_env() -> list[str]:
    """Load v1/.env into os.environ (setdefault). Returns the NAMES loaded."""
    import os
    names = []
    try:
        with open(f"{V1_ROOT}/.env", encoding="utf-8") as f:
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


def http_err_text(exc: urllib.error.HTTPError) -> str:
    try:
        body = exc.read().decode("utf-8", "replace")[:300]
    except Exception:
        body = ""
    return f"HTTP {exc.code}: {body}"


def main() -> int:
    send = "--send" in sys.argv
    names = load_env()
    print(f"env names loaded from .env: {sorted(set(names))}")
    doors: dict = {"updated_at": utcnow()}

    # ---- Telegram (validate, no send) ----
    tg = TelegramAdapter()
    tg_rec: dict = {"mode": tg.mode, "validated_at": utcnow()}
    owner_chat_id = None
    try:
        me = tg.get_me()
        bot = me.get("result", {})
        tg_rec["get_me_ok"] = True
        tg_rec["bot_username"] = bot.get("username")
        tg_rec["bot_first_name"] = bot.get("first_name")
        print(f"telegram getMe ok: @{bot.get('username')} "
              f"({bot.get('first_name')})")
    except Exception as exc:  # noqa: BLE001
        tg_rec["get_me_ok"] = False
        tg_rec["get_me_error"] = (http_err_text(exc) if isinstance(
            exc, urllib.error.HTTPError) else str(exc))[:300]
        print(f"telegram getMe FAILED: {tg_rec['get_me_error']}")
    try:
        wh = tg.get_webhook_info()
        res = wh.get("result", {})
        tg_rec["webhook_url_set"] = bool(res.get("url"))
        tg_rec["pending_update_count"] = res.get("pending_update_count")
        print(f"telegram webhook set: {tg_rec['webhook_url_set']}, "
              f"pending updates: {tg_rec['pending_update_count']}")
    except Exception as exc:  # noqa: BLE001
        print(f"telegram getWebhookInfo FAILED: {str(exc)[:200]}")
    if tg_rec.get("get_me_ok"):
        try:
            updates = tg.poll_once(timeout=0)
            private = [u for u in updates
                       if (u.get("message") or {}).get("chat", {}).get("type") == "private"]
            tg_rec["private_chats_seen"] = len(private)
            print(f"telegram getUpdates: {len(updates)} update(s), "
                  f"{len(private)} private chat(s)")
            if private:
                # Most recent private chat — the owner's. ID kept in
                # memory only, never printed.
                owner_chat_id = str(private[-1]["message"]["chat"]["id"])
                tg_rec["owner_chat_found"] = True
            else:
                tg_rec["owner_chat_found"] = False
        except Exception as exc:  # noqa: BLE001
            tg_rec["owner_chat_found"] = False
            print(f"telegram getUpdates FAILED: {str(exc)[:200]}")
    tg_rec["note"] = ("live — getMe ok"
                      if tg_rec.get("get_me_ok") else
                      "FAILED validation — see get_me_error")
    doors["telegram"] = tg_rec

    # ---- WhatsApp (validate, no send) ----
    wa = WhatsAppAdapter()
    wa_rec: dict = {"mode": wa.mode, "validated_at": utcnow(),
                    "webhook_host": wa.webhook_host or None}
    try:
        info = wa.check_phone_number()
        wa_rec["check_ok"] = True
        wa_rec["verified_name"] = info.get("verified_name")
        wa_rec["display_phone_number"] = info.get("display_phone_number")
        print(f"whatsapp check ok: verified_name={info.get('verified_name')!r} "
              f"display={info.get('display_phone_number')!r}")
    except Exception as exc:  # noqa: BLE001
        wa_rec["check_ok"] = False
        wa_rec["check_error"] = (http_err_text(exc) if isinstance(
            exc, urllib.error.HTTPError) else str(exc))[:300]
        print(f"whatsapp check FAILED: {wa_rec['check_error']}")
    wa_rec["note"] = ("live — token + phone-number check ok"
                      if wa_rec.get("check_ok") else
                      "FAILED validation — see check_error")
    doors["whatsapp"] = wa_rec

    # ---- one test message per door (owner only) ----
    if send:
        if tg_rec.get("get_me_ok") and owner_chat_id:
            try:
                resp = tg.send_message(owner_chat_id, TEST_TEXT)
                mid = (resp.get("result") or {}).get("message_id")
                tg_rec["test_message"] = {"message_id": mid, "at": utcnow()}
                print(f"telegram test message sent, message_id={mid}")
            except Exception as exc:  # noqa: BLE001
                err = (http_err_text(exc) if isinstance(
                    exc, urllib.error.HTTPError) else str(exc))[:300]
                tg_rec["test_message"] = {"error": err, "at": utcnow()}
                print(f"telegram test message FAILED: {err}")
        else:
            reason = ("no owner chat found via getUpdates — owner must "
                      "/start the bot first" if not owner_chat_id
                      else "getMe failed")
            tg_rec["test_message"] = {"error": reason, "at": utcnow()}
            print(f"telegram test message SKIPPED: {reason}")
        if wa_rec.get("check_ok"):
            try:
                resp = wa.send_text(OWNER_WHATSAPP_TO, TEST_TEXT)
                wamid = ((resp.get("messages") or [{}])[0] or {}).get("id")
                wa_rec["test_message"] = {"wamid": wamid, "at": utcnow()}
                print(f"whatsapp test message sent, wamid={wamid}")
            except Exception as exc:  # noqa: BLE001
                err = (http_err_text(exc) if isinstance(
                    exc, urllib.error.HTTPError) else str(exc))[:300]
                wa_rec["test_message"] = {"error": err, "at": utcnow()}
                print(f"whatsapp test message FAILED: {err}")
        else:
            wa_rec["test_message"] = {"error": "check failed", "at": utcnow()}
            print("whatsapp test message SKIPPED: check failed")

    with open(DOORS_FILE, "w", encoding="utf-8") as f:
        json.dump(doors, f, ensure_ascii=False, indent=2)
    print("--- doors.json ---")
    print(json.dumps(doors, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
