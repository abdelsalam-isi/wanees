"""Phone capability registry — the brain knows the app and can drive it
(Slice 3.5, 2026-12-02).

Owner order: «وعرف الAI بكل حاجة جوه يكون قادر يوصل ليها» — the brain
must know everything inside the phone app and be able to reach it.

The phone advertises, per the shared hub contract:

  capabilities: [{id, name_ar, description_ar,
                  params: [{name, type, required}],
                  permission, gated}]
  screens:      [{id, name_ar, deep_link, purpose_ar, main_actions}]

plus live permission states. The relay's hello handling keeps only
id/name/kind/os/version/actions, so the brain pulls the full map with
``call{capabilities}`` whenever a phone comes online (and ingests it
directly if a device frame ever carries it). This module persists the
map per (user, device) in ``data/capabilities.json`` — §36 isolation:
one user's phone map never leaks into another user's turns.

Execution bridge: kernel tools run in several processes (hub brain,
WhatsApp webhook, dashboard). Only the hub process owns the hub
socket. ``execute_device_tool`` therefore runs directly when this
process hosts the active HubBrain, and otherwise enqueues a request
in ``data/device-requests.json`` which the hub process's watcher
executes and answers — so a WhatsApp-originated «ابعت رسالة من
موبايلي» reaches the phone too, with the same gate rules.

Gating: a capability with ``gated: true`` never executes without an
approved gate card (900 s validity + action hash + exactly-once
claim, all in gate.py). The card's executor is
``card_execution._exec_device_tool``; this module only sends the hub
call after the claim.
"""
from __future__ import annotations

import difflib
import fcntl
import json
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import audit, config, gate
from .isolation import SessionContext

REGISTRY_FILE = "capabilities.json"
REQUESTS_FILE = "device-requests.json"
REQUESTS_KEEP = 200
DEVICE_CALL_TIMEOUT_S = 60
QUEUE_WAIT_TIMEOUT_S = 120

# permission id -> plain Arabic name for user-facing explanations
PERMISSION_AR = {
    "contacts": "جهات الاتصال",
    "android.permission.READ_CONTACTS": "جهات الاتصال",
    "android.permission.WRITE_CONTACTS": "جهات الاتصال",
    "sms": "الرسايل",
    "android.permission.SEND_SMS": "الرسايل",
    "android.permission.READ_SMS": "الرسايل",
    "android.permission.RECEIVE_SMS": "الرسايل",
    "calls": "المكالمات",
    "phone": "المكالمات",
    "android.permission.CALL_PHONE": "المكالمات",
    "android.permission.READ_CALL_LOG": "سجل المكالمات",
    "calendar": "التقويم",
    "android.permission.READ_CALENDAR": "التقويم",
    "android.permission.WRITE_CALENDAR": "التقويم",
    "alarms": "المنبهات",
    "android.permission.SCHEDULE_EXACT_ALARM": "المنبهات",
    "location": "الموقع",
    "android.permission.ACCESS_FINE_LOCATION": "الموقع",
    "android.permission.ACCESS_COARSE_LOCATION": "الموقع",
    "android.permission.ACCESS_BACKGROUND_LOCATION": "الموقع في الخلفية",
    "camera": "الكاميرا",
    "android.permission.CAMERA": "الكاميرا",
    "microphone": "المايك",
    "android.permission.RECORD_AUDIO": "المايك",
    "notifications": "الإشعارات",
    "android.permission.POST_NOTIFICATIONS": "الإشعارات",
    "storage": "الملفات",
    "media": "الصور والملفات",
    "sensors": "الحساسات",
    "bluetooth": "البلوتوث",
    "usage_stats": "إحصائيات الاستخدام",
    "android.permission.PACKAGE_USAGE_STATS": "إحصائيات الاستخدام",
}


def permission_ar(permission: str | None) -> str:
    if not permission:
        return "الإذن المطلوب"
    return PERMISSION_AR.get(str(permission), str(permission))


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _norm_permission_state(cap: dict, states: dict) -> str:
    """granted | denied | unknown | not_required for one capability."""
    perm = cap.get("permission")
    if not perm:
        return "not_required"
    raw = None
    for key in ("permission_state", "state", "permission_status"):
        if cap.get(key) is not None:
            raw = cap.get(key)
            break
    if raw is None and "granted" in cap:
        raw = cap.get("granted")
    if raw is None and isinstance(states, dict):
        raw = states.get(str(perm))
        if raw is None:
            raw = states.get(str(cap.get("id") or ""))
    if raw is None:
        return "unknown"
    if isinstance(raw, bool):
        return "granted" if raw else "denied"
    s = str(raw).strip().lower()
    if s in ("granted", "allow", "allowed", "yes", "true", "ok", "ممنوح"):
        return "granted"
    if s in ("denied", "deny", "blocked", "no", "false", "refused", "مرفوض"):
        return "denied"
    return "unknown"


def _norm_capability(cap) -> dict | None:
    if not isinstance(cap, dict):
        return None
    cid = str(cap.get("id") or "").strip()
    if not cid:
        return None
    params = []
    for p in cap.get("params") or []:
        if isinstance(p, dict) and p.get("name"):
            params.append({"name": str(p["name"]),
                           "type": str(p.get("type") or "string"),
                           "required": bool(p.get("required"))})
        elif isinstance(p, str):
            params.append({"name": p, "type": "string", "required": False})
    return {
        "id": cid,
        "name_ar": str(cap.get("name_ar") or cid),
        "description_ar": str(cap.get("description_ar") or ""),
        "params": params,
        "permission": (str(cap["permission"]) if cap.get("permission")
                       else None),
        "gated": bool(cap.get("gated")),
        "permission_state": "unknown",  # filled by caller with states
    }


def _norm_screen(screen) -> dict | None:
    if not isinstance(screen, dict):
        return None
    sid = str(screen.get("id") or "").strip()
    if not sid:
        return None
    actions = screen.get("main_actions") or []
    return {
        "id": sid,
        "name_ar": str(screen.get("name_ar") or sid),
        "deep_link": str(screen.get("deep_link") or ""),
        "purpose_ar": str(screen.get("purpose_ar") or ""),
        "main_actions": [str(a) for a in actions if isinstance(a, (str, int))],
    }


def normalize_payload(payload: dict) -> tuple[list[dict], list[dict], dict]:
    """(capabilities, screens, permission_states) from any phone payload.

    Accepts the contract shape {capabilities, screens, permission_states}
    and tolerant variants (permissions dict, per-capability states,
    screens nested under capabilities payload, etc.).
    """
    if not isinstance(payload, dict):
        return [], [], {}
    states: dict = {}
    for key in ("permission_states", "permissions", "permissionStates"):
        if isinstance(payload.get(key), dict):
            states.update(payload[key])
    caps = []
    for raw in payload.get("capabilities") or []:
        cap = _norm_capability(raw)
        if cap is None:
            continue
        cap["permission_state"] = _norm_permission_state(raw, states)
        caps.append(cap)
    screens = []
    for raw in payload.get("screens") or []:
        screen = _norm_screen(raw)
        if screen is not None:
            screens.append(screen)
    return caps, screens, states


# --------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------
class CapabilityRegistry:
    """Per-(user, device) phone map, persisted atomically."""

    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir else config.DATA_DIR
        self.path = self.data_dir / REGISTRY_FILE
        self._lock = threading.Lock()
        self._data: dict = {"users": {}}
        self._load()

    # -- persistence ---------------------------------------------------------
    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("users"), dict):
                self._data = data
        except Exception:  # noqa: BLE001 — fresh registry is fine
            self._data = {"users": {}}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False,
                                      indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except Exception:  # noqa: BLE001 — in-memory stays authoritative
            pass

    def _reload(self) -> None:
        """Other processes write the same file; re-read before reads that
        must be fresh (tool calls), keep writes under our lock."""
        self._load()

    # -- writes ---------------------------------------------------------------
    def update_from_payload(self, user_id: str, device_id: str,
                            payload: dict, *, name: str = "",
                            kind: str = "phone", online: bool = True,
                            source: str = "capabilities_call") -> dict:
        caps, screens, states = normalize_payload(payload)
        with self._lock:
            self._reload()
            user = self._data["users"].setdefault(user_id, {"devices": {}})
            rec = user["devices"].get(device_id) or {}
            rec.update({
                "device_id": device_id,
                "name": name or rec.get("name") or device_id,
                "kind": kind or rec.get("kind") or "phone",
                "online": bool(online),
                "stale": not online,
                "capabilities": caps,
                "screens": screens,
                "permission_states": states,
                "source": source,
                "updated_at": _now(),
                "last_seen_at": _now() if online else rec.get("last_seen_at", ""),
            })
            user["devices"][device_id] = rec
            self._save()
            return dict(rec)

    def note_device(self, user_id: str, device: dict) -> dict:
        """Record presence from a welcome/devices frame. Ingests an
        embedded capabilities/screens payload when one is present."""
        device_id = str(device.get("id") or "")
        if not device_id:
            return {}
        online = bool(device.get("online", True))
        embedded = {k: device[k] for k in
                    ("capabilities", "screens", "permission_states",
                     "permissions") if k in device}
        if embedded.get("capabilities") or embedded.get("screens"):
            return self.update_from_payload(
                user_id, device_id, embedded,
                name=str(device.get("name") or ""),
                kind=str(device.get("kind") or "phone"),
                online=online, source="hello")
        with self._lock:
            self._reload()
            user = self._data["users"].setdefault(user_id, {"devices": {}})
            rec = user["devices"].get(device_id) or {
                "device_id": device_id, "capabilities": [], "screens": [],
                "permission_states": {}, "source": "presence"}
            rec.update({
                "name": str(device.get("name") or rec.get("name") or device_id),
                "kind": str(device.get("kind") or rec.get("kind") or "phone"),
                "actions": [str(a) for a in (device.get("actions") or [])
                            if isinstance(a, str)],
                "online": online,
                "stale": not online,
                "updated_at": _now(),
            })
            if online:
                rec["last_seen_at"] = _now()
            user["devices"][device_id] = rec
            self._save()
            return dict(rec)

    def mark_offline(self, user_id: str, device_id: str) -> None:
        with self._lock:
            self._reload()
            rec = (self._data["users"].get(user_id, {})
                   .get("devices", {}).get(device_id))
            if rec is None:
                return
            rec["online"] = False
            rec["stale"] = True
            rec["updated_at"] = _now()
            self._save()

    def remove_device(self, user_id: str, device_id: str) -> None:
        with self._lock:
            self._reload()
            user = self._data["users"].get(user_id, {})
            if user.get("devices", {}).pop(device_id, None) is not None:
                self._save()

    # -- reads ------------------------------------------------------------------
    def devices(self, user_id: str) -> list[dict]:
        with self._lock:
            self._reload()
            rows = list(self._data["users"].get(user_id, {})
                        .get("devices", {}).values())
        rows.sort(key=lambda r: (not r.get("online"),
                                 r.get("kind") != "phone",
                                 r.get("updated_at", "")), reverse=False)
        # online phones first, then most recently updated
        rows.sort(key=lambda r: (bool(r.get("online")),
                                 r.get("kind") == "phone",
                                 r.get("updated_at", "")), reverse=True)
        return [dict(r) for r in rows]

    def device(self, user_id: str, device_id: str | None = None) -> dict | None:
        rows = self.devices(user_id)
        if device_id:
            for r in rows:
                if r.get("device_id") == device_id:
                    return r
            return None
        if not rows:
            return None
        # the "phone map" device: prefer a record that actually carries
        # capabilities/screens (an online cap-less device must not hide
        # the offline phone's last-known map)
        with_map = [r for r in rows
                    if r.get("capabilities") or r.get("screens")]
        return (with_map or rows)[0]

    def find_capability(self, user_id: str, tool_id: str,
                        device_id: str | None = None):
        """(device_record, capability) or (None, None). Prefers an online
        device that has the capability; falls back to a stale record so
        the caller can answer honestly about the offline phone."""
        rows = self.devices(user_id)
        if device_id:
            rows = [r for r in rows if r.get("device_id") == device_id]
        stale_hit = None
        for rec in rows:
            for cap in rec.get("capabilities") or []:
                if cap.get("id") == tool_id:
                    if rec.get("online"):
                        return rec, cap
                    stale_hit = stale_hit or (rec, cap)
        return stale_hit if stale_hit else (None, None)

    def close_matches(self, user_id: str, tool_id: str) -> list[str]:
        ids: list[str] = []
        for rec in self.devices(user_id):
            for cap in rec.get("capabilities") or []:
                if cap.get("id") not in ids:
                    ids.append(cap["id"])
        close = difflib.get_close_matches(tool_id, ids, n=3, cutoff=0.4)
        if not close:
            frag = tool_id.split(".")[0]
            close = [i for i in ids if frag and frag in i][:3]
        return close

    def find_screen(self, user_id: str, screen_id: str,
                    device_id: str | None = None):
        rows = self.devices(user_id)
        if device_id:
            rows = [r for r in rows if r.get("device_id") == device_id]
        stale_hit = None
        for rec in rows:
            for screen in rec.get("screens") or []:
                if screen.get("id") == screen_id:
                    if rec.get("online"):
                        return rec, screen
                    stale_hit = stale_hit or (rec, screen)
        return stale_hit if stale_hit else (None, None)

    def find_screen_by_text(self, user_id: str, text: str):
        """Match a screen by id or Arabic name inside free text."""
        t = (text or "").strip()
        for rec in self.devices(user_id):
            for screen in rec.get("screens") or []:
                if screen.get("id") and screen["id"] in t:
                    return rec, screen
                name = screen.get("name_ar") or ""
                if name and name in t:
                    return rec, screen
        return None, None

    def details(self, user_id: str, device_id: str | None = None) -> dict:
        rows = self.devices(user_id)
        if device_id:
            rows = [r for r in rows if r.get("device_id") == device_id]
        return {"devices": rows}

    # -- Arabic surfaces ---------------------------------------------------------
    def summary_ar(self, user_id: str) -> str:
        rec = self.device(user_id)
        if rec is None or not (rec.get("capabilities") or rec.get("screens")):
            return ("لسه معرفش قدرات موبايلك بالتفصيل — افتح تطبيق وانيس "
                    "على الموبايل وسجل دخولك، وأول ما يتصل هعرف كل حاجة "
                    "يقدر يعملها وأقدر أنفذها لك.")
        caps = rec.get("capabilities") or []
        direct = [c for c in caps if not c.get("gated")]
        gated = [c for c in caps if c.get("gated")]
        denied = [c for c in caps
                  if c.get("permission_state") == "denied"]
        lines = []
        if rec.get("online"):
            lines.append("أقدر أعمل على موبايلك:")
        else:
            lines.append("موبايلك مش متصل دلوقتي، ودي آخر قدرات عرفتها عنه:")
        if direct:
            lines.append("من غير موافقة إضافية:")
            for c in direct:
                lines.append(f"• {c['name_ar']} ({c['id']})"
                             + (f" — {c['description_ar']}"
                                if c.get("description_ar") else ""))
        if gated:
            lines.append("بحتاج موافقتك الأول قبل ما أنفذها:")
            for c in gated:
                lines.append(f"• {c['name_ar']} ({c['id']})"
                             + (f" — {c['description_ar']}"
                                if c.get("description_ar") else ""))
        screens = rec.get("screens") or []
        if screens:
            lines.append("وأقدر أفتح لك شاشات في التطبيق: "
                         + "، ".join(f"{s['name_ar']} ({s['id']})"
                                     for s in screens))
        if denied:
            names = "، ".join(sorted({permission_ar(c.get("permission"))
                                       for c in denied}))
            lines.append(f"ملحوظة: إذن {names} لسه مش ممنوح على الموبايل، "
                         "فالقدرات اللي محتاجاه مش هتشتغل غير لما تمنحه.")
        return "\n".join(lines)

    def context_block(self, user_id: str) -> str:
        """Compact capability context injected into model turns."""
        rec = self.device(user_id)
        if rec is None or not (rec.get("capabilities") or rec.get("screens")):
            return ("قدرات الموبايل: لسه مش معروفة (التطبيق لسه ما اتصلش "
                    "أو ما بعتش قدراته).")
        caps = rec.get("capabilities") or []
        parts = [f"قدرات موبايل المستخدم "
                 f"({'متصل' if rec.get('online') else 'غير متصل، آخر معرفة'}):"]
        for c in caps:
            gate = " (بموافقة)" if c.get("gated") else ""
            perm = (" [الإذن مرفوض]" if c.get("permission_state") == "denied"
                    else "")
            parts.append(f"- {c['id']}: {c['name_ar']}{gate}{perm}")
        screens = rec.get("screens") or []
        if screens:
            parts.append("شاشات يقدر يفتحها: "
                         + "، ".join(f"{s['id']}={s['name_ar']}"
                                     for s in screens))
        parts.append("إجراءات الموبايل بتتنفذ بأداة device_tool وفتح "
                     "الشاشات بـ open_screen؛ ما تدعيش تنفيذ أي إجراء "
                     "على الموبايل من غير ما الأداة ترجع بنتيجة.")
        return "\n".join(parts)


_REGISTRY: CapabilityRegistry | None = None
_REGISTRY_LOCK = threading.Lock()


def registry() -> CapabilityRegistry:
    global _REGISTRY
    with _REGISTRY_LOCK:
        if _REGISTRY is None:
            _REGISTRY = CapabilityRegistry()
        return _REGISTRY


# --------------------------------------------------------------------------
# previews + result formatting (plain Arabic)
# --------------------------------------------------------------------------
def _arg(args: dict, *names: str) -> str:
    for n in names:
        v = (args or {}).get(n)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def args_summary_ar(cap: dict, args: dict) -> str:
    args = args or {}
    tool_id = cap.get("id", "")
    if tool_id == "sms.send":
        to = _arg(args, "to", "recipient", "name", "phone", "number")
        text = _arg(args, "text", "body", "message", "content")
        return f"ل{to}: «{text}»" if to else f"«{text}»"
    if tool_id.startswith("alarm."):
        when = _arg(args, "time", "at", "when", "hour")
        label = _arg(args, "label", "title", "name")
        return (f"الساعة {when}" + (f" ({label})" if label else "")).strip()
    if tool_id == "app.launch":
        return _arg(args, "app", "name", "package", "target")
    parts = []
    for p in cap.get("params") or []:
        v = args.get(p["name"])
        if v is not None and str(v).strip():
            parts.append(f"{p['name']}: {str(v)[:80]}")
    if not parts:
        for k, v in list(args.items())[:3]:
            parts.append(f"{k}: {str(v)[:80]}")
    return "، ".join(parts)


def preview_ar(cap: dict, args: dict) -> tuple[str, str, str]:
    """(preview, risk, grant_key) for a gated device-tool card."""
    tool_id = cap.get("id", "")
    name = cap.get("name_ar") or tool_id
    summary = args_summary_ar(cap, args)
    if tool_id == "sms.send":
        to = _arg(args, "to", "recipient", "name", "phone", "number")
        text = _arg(args, "text", "body", "message", "content")
        preview = f"هبعت رسالة ل{to}: «{text}» من موبايلك. موافق؟"
        return preview, "high", f"device_tool:{tool_id}"
    if tool_id.startswith("alarm."):
        preview = f"هحط منبه على موبايلك {summary}. موافق؟"
        return preview, "medium", f"device_tool:{tool_id}"
    preview = f"هعمل على موبايلك: {name}"
    if summary:
        preview += f" ({summary})"
    preview += ". موافق؟"
    return preview[:400], "medium", f"device_tool:{tool_id}"


def format_result_ar(cap: dict, data) -> str:
    """Turn a phone result payload into a short Arabic reply."""
    name = cap.get("name_ar") or cap.get("id", "")
    if isinstance(data, dict):
        for key in ("reply", "text", "message_ar", "message"):
            v = data.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()[:1000]
        contacts = data.get("contacts")
        if isinstance(contacts, list):
            if not contacts:
                return "دوّرت في جهات الاتصال ومش لاقي حد بالاسم ده."
            lines = [f"لقيت {len(contacts)} من جهات الاتصال:"]
            for c in contacts[:10]:
                if isinstance(c, dict):
                    nm = c.get("name") or c.get("name_ar") or "من غير اسم"
                    ph = c.get("phone") or c.get("number") or ""
                    lines.append(f"• {nm}" + (f" — {ph}" if ph else ""))
                else:
                    lines.append(f"• {c}")
            return "\n".join(lines)
        if data.get("sent") is True or data.get("ok") is True and \
                cap.get("id") == "sms.send":
            return "بعت الرسالة من موبايلك ✔"
        if cap.get("id") == "alarm.set" and (
                data.get("set") is True or data.get("ok") is True):
            return "ظبطت المنبه على موبايلك ✔"
        if cap.get("id") == "app.launch" and (
                data.get("launched") or data.get("ok") is True):
            app = data.get("launched") or ""
            return f"فتحت {app} على موبايلك ✔" if app else \
                "فتحت التطبيق على موبايلك ✔"
        if data.get("opened") is True or data.get("ok") is True:
            return f"تمام ✔ نفذت: {name}"
        if data:
            # never dump raw JSON at the user: name the facts plainly
            facts = []
            for k, v in list(data.items())[:5]:
                if isinstance(v, (str, int, float)) and str(v).strip():
                    facts.append(f"{k}: {v}")
                elif v is True:
                    facts.append(str(k))
            if facts:
                return f"تمام ✔ {name} ({'، '.join(facts)})"
            return f"تمام ✔ نفذت: {name}"
        return f"تمام ✔ نفذت: {name}"
    if isinstance(data, list):
        return f"تمام ✔ {name}: {len(data)} نتيجة"
    if data is None:
        return f"تمام ✔ نفذت: {name}"
    return f"تمام ✔ {name}: {str(data)[:600]}"


# --------------------------------------------------------------------------
# cross-process device request queue
# --------------------------------------------------------------------------
@contextmanager
def _requests_locked(data_dir: Path):
    path = data_dir / REQUESTS_FILE
    lock_path = data_dir / (REQUESTS_FILE + ".lock")
    data_dir.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield path
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def _load_requests(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("requests"), dict):
            return data
    except Exception:  # noqa: BLE001
        pass
    return {"requests": {}}


def _save_requests(path: Path, data: dict) -> None:
    reqs = data.get("requests", {})
    if len(reqs) > REQUESTS_KEEP:
        terminal = [k for k, v in reqs.items()
                    if v.get("status") in ("done", "failed")]
        terminal.sort(key=lambda k: reqs[k].get("finished_at", ""))
        for k in terminal[:len(reqs) - REQUESTS_KEEP]:
            reqs.pop(k, None)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _queue_dir(data_dir: Path | None = None) -> Path:
    return Path(data_dir) if data_dir else registry().data_dir


def enqueue_request(req: dict, data_dir: Path | None = None) -> str:
    data_dir = _queue_dir(data_dir)
    req = dict(req)
    req.setdefault("id", "devreq-" + uuid.uuid4().hex[:12])
    req.setdefault("status", "pending")
    req.setdefault("created_at", _now())
    with _requests_locked(data_dir) as path:
        data = _load_requests(path)
        data["requests"][req["id"]] = req
        _save_requests(path, data)
    return req["id"]


def claim_next_request(data_dir: Path | None = None) -> dict | None:
    data_dir = _queue_dir(data_dir)
    with _requests_locked(data_dir) as path:
        data = _load_requests(path)
        pending = [r for r in data["requests"].values()
                   if r.get("status") == "pending"]
        if not pending:
            return None
        pending.sort(key=lambda r: r.get("created_at", ""))
        req = pending[0]
        req["status"] = "running"
        req["started_at"] = _now()
        _save_requests(path, data)
        return dict(req)


def finish_request(req_id: str, ok: bool, result: dict,
                   data_dir: Path | None = None) -> None:
    data_dir = _queue_dir(data_dir)
    with _requests_locked(data_dir) as path:
        data = _load_requests(path)
        req = data["requests"].get(req_id)
        if req is None:
            return
        req["status"] = "done" if ok else "failed"
        req["result"] = result
        req["finished_at"] = _now()
        _save_requests(path, data)


def wait_request(req_id: str, timeout: float = QUEUE_WAIT_TIMEOUT_S,
                 data_dir: Path | None = None) -> dict | None:
    data_dir = _queue_dir(data_dir)
    path = data_dir / REQUESTS_FILE
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            data = _load_requests(path)
            req = data["requests"].get(req_id)
            if req and req.get("status") in ("done", "failed"):
                return req
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.2)
    return None


# --------------------------------------------------------------------------
# execution bridge (tools + card executor call this)
# --------------------------------------------------------------------------
class DeviceError(Exception):
    def __init__(self, code: str, message_ar: str):
        super().__init__(message_ar)
        self.code = code
        self.message_ar = message_ar


def _active_brain():
    try:
        from . import hub_client
        return hub_client.get_active_brain()
    except Exception:  # noqa: BLE001
        return None


def _validate_args(cap: dict, args: dict) -> str | None:
    """Arabic error when a required param is missing, else None."""
    missing = [p["name"] for p in cap.get("params") or []
               if p.get("required")
               and not str((args or {}).get(p["name"]) or "").strip()]
    if missing:
        return ("ناقصني معلومات عشان أنفذ: "
                + "، ".join(missing) + ".")
    return None


def resolve_capability(ctx: SessionContext, tool_id: str,
                       device_id: str | None = None):
    """(device, cap) or raise DeviceError with an honest Arabic reason."""
    reg = registry()
    rec, cap = reg.find_capability(ctx.user_id, tool_id, device_id)
    if cap is None:
        close = reg.close_matches(ctx.user_id, tool_id)
        hint = (" اللي أعرفه وقريب منها: " + "، ".join(close) + "."
                if close else "")
        raise DeviceError(
            "unknown_capability",
            f"موبايلك ما أعلنش قدرة اسمها «{tool_id}».{hint}")
    return rec, cap


def check_runnable(rec: dict, cap: dict) -> None:
    """Raise DeviceError when the capability cannot run right now."""
    if not rec.get("online"):
        raise DeviceError(
            "phone_offline",
            "الموبايل مش متصل دلوقتي، فمش هقدر أنفذ ده. افتح تطبيق "
            "وانيس على الموبايل وحاول تاني.")
    if cap.get("permission_state") == "denied":
        raise DeviceError(
            "permission_denied",
            f"إذن {permission_ar(cap.get('permission'))} لسه مش ممنوح "
            "على الموبايل، فمش هقدر أنفذ ده. امنح الإذن من إعدادات "
            "التطبيق وحاول تاني.")


def execute_device_tool(ctx: SessionContext, tool_id: str, args: dict,
                        *, device_id: str | None = None,
                        approved_card_id: str = "") -> dict:
    """Run one phone capability now. Gated capabilities require an
    approved (and claimed by the caller) card id; ungated run direct.
    Returns {status, reply, data...}; never fakes success."""
    args = dict(args or {})
    try:
        rec, cap = resolve_capability(ctx, tool_id, device_id)
        err = _validate_args(cap, args)
        if err:
            return {"status": "error", "error": "missing_args",
                    "reply": err}
        check_runnable(rec, cap)
        if cap.get("gated") and not approved_card_id:
            return {"status": "needs_approval", "capability": cap,
                    "device_id": rec["device_id"],
                    "reply": "الإجراء ده محتاج موافقتك الأول."}
        target = rec["device_id"]
        brain = _active_brain()
        if brain is not None:
            data = brain.invoke_device_tool(
                ctx, target, tool_id, args,
                approved_card_id=approved_card_id)
        else:
            data = _execute_via_queue(ctx, target, tool_id, args,
                                      approved_card_id)
        audit.audit(ctx.user_id, "device_tool.executed",
                    {"tool": tool_id, "device": target,
                     "card": approved_card_id})
        return {"status": "ok", "tool_id": tool_id, "device_id": target,
                "data": data, "reply": format_result_ar(cap, data)}
    except DeviceError as exc:
        return {"status": "error", "error": exc.code,
                "reply": exc.message_ar}
    except Exception as exc:  # noqa: BLE001 — honest failure, never fake
        return {"status": "error", "error": "device_tool_failed",
                "reply": f"حصلت مشكلة وأنا بنفذ على الموبايل: "
                         f"{type(exc).__name__}"}


def _execute_via_queue(ctx: SessionContext, target: str, tool_id: str,
                       args: dict, approved_card_id: str) -> dict:
    req_id = enqueue_request({
        "kind": "device_tool", "user_id": ctx.user_id,
        "session_id": ctx.session_id, "device_id": target,
        "tool_id": tool_id, "args": args, "card_id": approved_card_id})
    req = wait_request(req_id)
    if req is None:
        raise DeviceError(
            "hub_unavailable",
            "الموبايل مش متصل دلوقتي (خدمة الربط ما ردتش)، فمش هقدر "
            "أنفذ ده دلوقتي.")
    result = req.get("result") or {}
    if req.get("status") != "done":
        raise DeviceError(str(result.get("error") or "device_tool_failed"),
                          str(result.get("reply")
                              or "التنفيذ على الموبايل فشل."))
    return result.get("data")


def execute_open_screen(ctx: SessionContext, screen_id: str,
                        device_id: str | None = None) -> dict:
    reg = registry()
    rec, screen = reg.find_screen(ctx.user_id, screen_id, device_id)
    if screen is None:
        rec2, screen2 = reg.find_screen_by_text(ctx.user_id, screen_id)
        rec, screen = rec2, screen2
    if screen is None:
        rows = reg.devices(ctx.user_id)
        known = [f"{s['name_ar']} ({s['id']})"
                 for r in rows for s in (r.get("screens") or [])]
        hint = (" الشاشات اللي أعرفها: " + "، ".join(known) + "."
                if known else "")
        return {"status": "error", "error": "unknown_screen",
                "reply": f"مش عارف شاشة اسمها «{screen_id}».{hint}"}
    if not rec.get("online"):
        return {"status": "error", "error": "phone_offline",
                "reply": "الموبايل مش متصل دلوقتي، فمش هقدر أفتح الشاشة. "
                         "افتح تطبيق وانيس وحاول تاني."}
    target = rec["device_id"]
    brain = _active_brain()
    try:
        if brain is not None:
            data = brain.invoke_open_screen(ctx, target, screen)
        else:
            req_id = enqueue_request({
                "kind": "open_screen", "user_id": ctx.user_id,
                "session_id": ctx.session_id, "device_id": target,
                "screen": screen})
            req = wait_request(req_id)
            if req is None or req.get("status") != "done":
                result = (req or {}).get("result") or {}
                raise DeviceError(
                    str(result.get("error") or "hub_unavailable"),
                    str(result.get("reply")
                        or "الموبايل مش متصل دلوقتي، فمش هقدر أفتح الشاشة."))
            data = (req.get("result") or {}).get("data")
    except DeviceError as exc:
        return {"status": "error", "error": exc.code,
                "reply": exc.message_ar}
    audit.audit(ctx.user_id, "device.open_screen",
                {"screen": screen["id"], "device": target})
    return {"status": "ok", "screen_id": screen["id"],
            "device_id": target, "data": data,
            "reply": f"فتحت شاشة {screen['name_ar']} على موبايلك ✔"}


def park_device_tool(ctx: SessionContext, tool_id: str, args: dict,
                     rec: dict, cap: dict) -> dict:
    """Park a gated device tool on an approval card (tools funnel)."""
    preview, _risk, _gk = preview_ar(cap, args)
    card = gate.request_approval(
        ctx, "device_tool",
        {"tool_id": tool_id, "args": dict(args or {}),
         "device_id": rec["device_id"], "preview_ar": preview},
        preview)
    audit.audit(ctx.user_id, "gate.parked",
                {"action": "device_tool", "tool": tool_id,
                 "card": card["id"], "device": rec["device_id"]})
    return {"status": "parked", "approval_id": card["id"],
            "reply": f"مستني موافقتك: {preview} "
                     f"(كارت رقم {card['id']}). قول «موافق» أو «لأ» "
                     "ومش هنفذ حاجة من غير موافقتك."}
