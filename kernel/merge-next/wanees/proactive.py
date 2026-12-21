"""Proactive initiation — Wanees messages FIRST (owner rule, 1 Dec 2026).

«وهو اللي بيبعت الأول»: completions, reminders, ideas, follow-ups and
check-ins are delivered through the outbox to the user's door without
waiting to be asked. Long content goes as several short bubbles in a row,
not one giant block. Guardrails: quiet hours 23:00–07:00 hold everything
except explicit reminders and urgent items (slice-4 rule); per-user topic
mutes; proactive content must carry a completed result, a real change, or
a genuinely useful idea — callers name the kind, this module enforces the
delivery rules and keeps the audit trail.
"""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime

from . import audit, config, outbox
from .isolation import SessionContext

QUIET_EXEMPT_KINDS = {"reminder", "urgent"}
KINDS = {"completion", "reminder", "idea", "followup", "checkin", "urgent"}


def _db_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "proactive.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()), timeout=5.0)
    c.execute("CREATE TABLE IF NOT EXISTS mutes ("
              "user_id TEXT, topic TEXT, muted INTEGER DEFAULT 1,"
              " updated_at REAL, PRIMARY KEY(user_id, topic))")
    c.commit()
    return c


def _outbox_conn() -> sqlite3.Connection:
    c = outbox._conn()
    cols = {r[1] for r in c.execute("PRAGMA table_info(deliveries)")}
    if "kind" not in cols:
        c.execute("ALTER TABLE deliveries ADD COLUMN kind TEXT DEFAULT 'proactive'")
    if "topic" not in cols:
        c.execute("ALTER TABLE deliveries ADD COLUMN topic TEXT DEFAULT ''")
    c.commit()
    return c


# --- preferences -----------------------------------------------------------

def mute(ctx: SessionContext, topic: str) -> dict:
    c = _conn()
    try:
        c.execute("INSERT INTO mutes(user_id,topic,muted,updated_at) VALUES(?,?,1,?)"
                  " ON CONFLICT(user_id,topic) DO UPDATE SET muted=1, updated_at=excluded.updated_at",
                  (ctx.user_id, topic, time.time()))
        c.commit()
    finally:
        c.close()
    audit.audit(ctx.user_id, "proactive.muted", {"topic": topic})
    return {"status": "muted", "topic": topic}


def unmute(ctx: SessionContext, topic: str) -> dict:
    c = _conn()
    try:
        c.execute("UPDATE mutes SET muted=0, updated_at=? WHERE user_id=? AND topic=?",
                  (time.time(), ctx.user_id, topic))
        c.commit()
    finally:
        c.close()
    audit.audit(ctx.user_id, "proactive.unmuted", {"topic": topic})
    return {"status": "unmuted", "topic": topic}


def muted_topics(user_id: str) -> list[str]:
    c = _conn()
    try:
        rows = c.execute("SELECT topic FROM mutes WHERE user_id=? AND muted=1"
                         " ORDER BY topic", (user_id,)).fetchall()
    finally:
        c.close()
    return [r[0] for r in rows]


def is_muted(user_id: str, topic: str | None) -> bool:
    if not topic:
        return False
    return topic in muted_topics(user_id)


# --- bubbles + quiet hours ---------------------------------------------------

def split_bubbles(text: str, max_len: int = 900) -> list[str]:
    """Split on paragraph boundaries; oversized paragraphs split by line."""
    paras = [p.strip() for p in (text or "").split("\n\n") if p.strip()]
    bubbles: list[str] = []
    for p in paras:
        if len(p) <= max_len:
            bubbles.append(p)
            continue
        buf = ""
        for line in p.split("\n"):
            if buf and len(buf) + len(line) + 1 > max_len:
                bubbles.append(buf.strip())
                buf = line
            else:
                buf = f"{buf}\n{line}" if buf else line
            while len(buf) > max_len:
                bubbles.append(buf[:max_len].strip())
                buf = buf[max_len:]
        if buf.strip():
            bubbles.append(buf.strip())
    return bubbles or ([text.strip()] if (text or "").strip() else [])


def _in_quiet_hours(now: float | None = None) -> bool:
    dt = datetime.fromtimestamp(now or time.time())
    start = int(getattr(config, "QUIET_START_HOUR", 23))
    end = int(getattr(config, "QUIET_END_HOUR", 7))
    h = dt.hour
    return h >= start or h < end if start > end else start <= h < end


# --- delivery ----------------------------------------------------------------

def _default_sender(user_id: str, text: str) -> bool:
    """Real door: WhatsApp live send for wa users when configured; else the
    delivered log (the app/device outbox path). Never raises.

    A failed WhatsApp send returns False so the delivery stays pending and
    the ticker retries — it must never degrade silently into the delivered
    log (owner bug 1 Dec 2026: a Graph success has no "ok" key, only
    messages[0].id, so real sends read as failures)."""
    import os as _os
    wa_id = user_id[3:] if user_id.startswith("wa-") else (
        user_id if user_id.isdigit() and len(user_id) >= 10 else None)
    if wa_id and _os.environ.get("WHATSAPP_CLOUD_ACCESS_TOKEN"):
        try:
            from whatsapp.adapter import WhatsAppAdapter
            res = WhatsAppAdapter().send_text(wa_id, text)
        except Exception:
            return False  # stays pending; the ticker retries
        msgs = res.get("messages") or []
        return bool(res.get("ok") or res.get("status") in ("sent", "ok")
                    or (msgs and msgs[0].get("id")))
    outbox.deliver_all(user_id)
    return True


def drain(user_id: str, sender=None, now: float | None = None) -> list[dict]:
    """Send pending (not held) bubbles in order via sender; mark complete."""
    sender = sender or _default_sender
    c = _outbox_conn()
    sent = []
    try:
        rows = c.execute(
            "SELECT id,text,kind,topic FROM deliveries"
            " WHERE user_id=? AND status='pending' ORDER BY created_at, id",
            (user_id,)).fetchall()
        for did, text, kind, topic in rows:
            ok = False
            try:
                ok = bool(sender(user_id, text))
            except Exception:
                ok = False
            if ok:
                c.execute("UPDATE deliveries SET status='complete', delivered_at=?"
                          " WHERE id=?", (time.time(), did))
                sent.append({"id": did, "kind": kind, "topic": topic,
                             "text": text})
        c.commit()
    finally:
        c.close()
    if sent:
        audit.audit(user_id, "proactive.delivered",
                    {"count": len(sent), "ids": [s["id"] for s in sent]})
    return sent


def release_held(now: float | None = None, sender=None) -> int:
    """Outside quiet hours: held bubbles become pending and drain."""
    if _in_quiet_hours(now):
        return 0
    c = _outbox_conn()
    try:
        users = [r[0] for r in c.execute(
            "SELECT DISTINCT user_id FROM deliveries WHERE status='held'")]
        c.execute("UPDATE deliveries SET status='pending' WHERE status='held'")
        c.commit()
    finally:
        c.close()
    n = 0
    for u in users:
        n += len(drain(u, sender=sender, now=now))
    return n


def initiate(ctx: SessionContext, kind: str, text: str,
             topic: str | None = None, now: float | None = None,
             sender=None) -> dict:
    """Wanees speaks first: enqueue bubbles and deliver them unprompted.

    Returns {status: sent|held_quiet|muted, bubbles: n, ids: [...]}.
    Reminders/urgent bypass quiet hours; muted topics never send.
    """
    kind = kind if kind in KINDS else "followup"
    if is_muted(ctx.user_id, topic):
        audit.audit(ctx.user_id, "proactive.suppressed_muted",
                    {"kind": kind, "topic": topic})
        return {"status": "muted", "bubbles": 0, "ids": []}
    bubbles = split_bubbles(text)
    if not bubbles:
        return {"status": "empty", "bubbles": 0, "ids": []}
    held = _in_quiet_hours(now) and kind not in QUIET_EXEMPT_KINDS
    status = "held" if held else "pending"
    c = _outbox_conn()
    ids = []
    try:
        for b in bubbles:
            cur = c.execute(
                "INSERT INTO deliveries(user_id,text,status,created_at,kind,topic)"
                " VALUES(?,?,?,?,?,?)",
                (ctx.user_id, b, status, time.time(), kind, topic or ""))
            ids.append(cur.lastrowid)
        c.commit()
    finally:
        c.close()
    audit.audit(ctx.user_id, "proactive.initiated",
                {"kind": kind, "topic": topic, "bubbles": len(bubbles),
                 "held": held})
    if held:
        return {"status": "held_quiet", "bubbles": len(bubbles), "ids": ids}
    sent = drain(ctx.user_id, sender=sender, now=now)
    return {"status": "sent", "bubbles": len(bubbles),
            "ids": ids, "delivered": len(sent)}


def status(user_id: str) -> dict:
    c = _outbox_conn()
    try:
        held = c.execute("SELECT COUNT(*) FROM deliveries"
                         " WHERE user_id=? AND status='held'",
                         (user_id,)).fetchone()[0]
        pending = c.execute("SELECT COUNT(*) FROM deliveries"
                            " WHERE user_id=? AND status='pending'",
                            (user_id,)).fetchone()[0]
    finally:
        c.close()
    return {"muted_topics": muted_topics(user_id), "held": held,
            "pending": pending}
