"""Wanees operations dashboard — full control panel, stdlib only.

One screen (Arabic RTL, dark/gold): module status, doors, provider/key
status by NAME ONLY, live runs, costs + per-task latency, per-user
activity, pending approval cards with approve/deny.

Auth (mandatory): first run has no password — a random one-time password
is generated in memory and printed ONCE to stdout. The owner logs in
with it, then sets a permanent password at /setup; only a salted hash
is stored (data/auth.json — hash + salt, never plaintext). Sessions are
secure random cookies (HttpOnly, SameSite). Every route except /login
and /setup requires auth, including /api/*.

Approve/deny use the EXISTING gate module (gate.decide) and audit the
decision (audit.audit). No parallel store.

Serves on 127.0.0.1:3101. Run:  python3 -m dashboard.server  (from v1/)
"""
from __future__ import annotations

import hashlib
import hmac
import html
import importlib
import json
import os
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

sys.path.insert(0, __file__.rsplit("/", 2)[0])

from wanees import audit, config, gate  # noqa: E402
from wanees.delegate import hermes_present  # noqa: E402

DATA = config.DATA_DIR
AUTH_FILE = DATA / "auth.json"
SESSION_TTL_SECONDS = 12 * 3600
SESSIONS: dict[str, dict] = {}

# One-time first-run password: in memory only, printed ONCE at startup,
# never written to any file. Valid until a permanent password is set
# (then it stops working). None once auth.json exists.
# WANEES_DASHBOARD_OTP (env) lets a detached launcher supply the OTP so
# the server can run fully detached (stdout to /dev/null) without the
# OTP ever touching a file; otherwise a random one is generated.
OTP: str | None = None
if not AUTH_FILE.exists():
    OTP = os.environ.get("WANEES_DASHBOARD_OTP") or secrets.token_urlsafe(12)

WANEES_MODULES = ["arabic", "audit", "bus", "config", "delegate", "gate",
                  "isolation", "main_loop", "memory", "outbox", "run",
                  "scheduler", "study", "tools"]


# ---------------------------------------------------------------- auth
def _load_auth() -> dict | None:
    if not AUTH_FILE.exists():
        return None
    try:
        return json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def _hash_password(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                               200_000).hex()


def _set_password(password: str) -> None:
    global OTP
    salt = secrets.token_bytes(16)
    rec = {"algo": "pbkdf2-sha256", "iterations": 200_000,
           "salt_hex": salt.hex(), "hash_hex": _hash_password(password, salt),
           "set_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    AUTH_FILE.write_text(json.dumps(rec, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    OTP = None  # one-time password dies the moment a permanent one is set


def _check_password(password: str) -> bool:
    rec = _load_auth()
    if not rec:
        return False
    try:
        want = _hash_password(password, bytes.fromhex(rec["salt_hex"]))
    except Exception:
        return False
    return hmac.compare_digest(want, rec["hash_hex"])


def _new_session(needs_setup: bool) -> str:
    token = secrets.token_hex(32)
    SESSIONS[token] = {"created": time.time(), "needs_setup": needs_setup}
    return token


def _session_from_headers(handler: BaseHTTPRequestHandler) -> dict | None:
    cookie = handler.headers.get("Cookie", "")
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("wanees_session="):
            token = part.split("=", 1)[1].strip()
            sess = SESSIONS.get(token)
            if sess and time.time() - sess["created"] < SESSION_TTL_SECONDS:
                return sess
            SESSIONS.pop(token, None)
    return None


# ---------------------------------------------------------------- data
def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def _module_status() -> dict:
    out = {}
    for name in WANEES_MODULES:
        try:
            importlib.import_module(f"wanees.{name}")
            out[name] = "ok"
        except Exception as exc:  # noqa: BLE001
            out[name] = f"error: {exc}"
    return out


def _door_status() -> dict:
    # Live validation results are recorded in data/doors.json by the
    # door-wiring run (validate_doors.py). The file is read fresh on every
    # request, so the Space (which reads the v1 data files) and a
    # long-running loopback server both show the real status without a
    # restart. No credential values live in that file — status + public
    # evidence (bot username, verified business name) only.
    validated: dict = {}
    doors_file = DATA / "doors.json"
    if doors_file.exists():
        try:
            validated = json.loads(doors_file.read_text(encoding="utf-8"))
        except Exception:
            validated = {}
    doors: dict = {}
    try:
        from whatsapp.adapter import WhatsAppAdapter
        wa = WhatsAppAdapter()
        v = validated.get("whatsapp", {}) if isinstance(validated, dict) else {}
        mode = v.get("mode") or wa.mode
        doors["whatsapp"] = {
            "role": "primary",
            "mode": mode,
            "phone_number_id_configured": bool(config.first_env(
                config.WHATSAPP_PHONE_NUMBER_ID_ENVS)),
            "access_token_configured": bool(config.first_env(
                config.WHATSAPP_ACCESS_TOKEN_ENVS)),
            "validated_at": v.get("validated_at"),
            "verified_name": v.get("verified_name"),
            "display_phone_number": v.get("display_phone_number"),
            "note": v.get("note") or ("live" if wa.mode == "live" else
                    "simulated — no real WhatsApp account connected"),
        }
    except Exception as exc:  # noqa: BLE001
        doors["whatsapp"] = {"role": "primary", "mode": "error", "error": str(exc)}
    try:
        from telegram.adapter import TelegramAdapter
        tg = TelegramAdapter()
        v = validated.get("telegram", {}) if isinstance(validated, dict) else {}
        mode = v.get("mode") or tg.mode
        doors["telegram"] = {
            "role": "fallback",
            "mode": mode,
            "token_configured": bool(os.environ.get(config.TELEGRAM_TOKEN_ENV)),
            "validated_at": v.get("validated_at"),
            "bot_username": v.get("bot_username"),
            "note": v.get("note") or ("live" if tg.mode == "live" else
                    "simulated — no real Telegram bot connected"),
        }
    except Exception as exc:  # noqa: BLE001
        doors["telegram"] = {"role": "fallback", "mode": "error", "error": str(exc)}
    return doors


def _provider_status() -> dict:
    # NAMES ONLY — values are never read, never printed.
    out = {name: bool(os.environ.get(name))
           for name in config.PROVIDER_KEY_ENV_NAMES}
    out[config.TELEGRAM_TOKEN_ENV] = bool(os.environ.get(config.TELEGRAM_TOKEN_ENV))
    return out


def status() -> dict:
    """Original thin-slice shape, unchanged keys, plus control-panel keys."""
    meter = _read_jsonl(DATA / "meter.jsonl")
    users = {}
    audit_dir = DATA / "audit"
    if audit_dir.exists():
        for f in sorted(audit_dir.glob("*.jsonl")):
            users[f.stem] = len(_read_jsonl(f))
    pending = []
    all_cards: list[dict] = []
    cards_path = DATA / "approvals" / "cards.json"
    if cards_path.exists():
        try:
            cards = json.loads(cards_path.read_text(encoding="utf-8"))
            all_cards = sorted(cards.values(),
                               key=lambda c: c.get("created_at", ""), reverse=True)
            pending = [c for c in all_cards if c["status"] == "pending"]
        except Exception:
            pass
    total_cost = sum(m.get("model_cost_usd", 0) for m in meter)
    lat = [m["wall_ms"] for m in meter if "wall_ms" in m]
    live_runs = [m for m in meter
                 if m.get("model_calls", 0) > 0 or m.get("model_cost_usd", 0) > 0
                 or "local-deterministic" not in str(m.get("engine", ""))]
    cost_by_user: dict[str, float] = {}
    for m in meter:
        cost_by_user[m.get("user_id", "?")] = round(
            cost_by_user.get(m.get("user_id", "?"), 0.0) + m.get("model_cost_usd", 0), 4)
    recent_audit: list[dict] = []
    if audit_dir.exists():
        for f in sorted(audit_dir.glob("*.jsonl")):
            recent_audit.extend(_read_jsonl(f)[-10:])
    recent_audit.sort(key=lambda e: e.get("at", ""), reverse=True)
    return {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tasks_run": len(meter),
        "tasks": meter[-20:],
        "pending_approvals": pending,
        "total_model_cost_usd": round(total_cost, 4),
        "latency_ms": {"n": len(lat), "avg": round(sum(lat) / len(lat)) if lat else 0,
                       "max": max(lat) if lat else 0},
        "per_user_activity": users,
        "engine": "local-deterministic (no live LLM — no provider key configured)"
                  if not live_runs else "live-model runs present",
        # --- control-panel additions (original keys above untouched) ---
        "modules": _module_status(),
        "hermes": hermes_present(),
        "doors": _door_status(),
        "providers": _provider_status(),
        "provider_configured": config.provider_configured(),
        "live_runs": len(live_runs),
        "live_runs_note": ("no live runs yet — all runs are local-deterministic"
                           if not live_runs else
                           f"{len(live_runs)} live-model run(s) recorded"),
        "latency_per_task": [{"task": m.get("task"), "user_id": m.get("user_id"),
                              "wall_ms": m.get("wall_ms"), "at": m.get("at")}
                             for m in meter[-20:]],
        "cost_by_user": cost_by_user,
        "all_cards": all_cards[:20],
        "recent_audit": recent_audit[:15],
        "auth": {"setup_required": _load_auth() is None},
    }


# ---------------------------------------------------------------- html
STYLE = """<style>body{font-family:system-ui,sans-serif;margin:2em;background:#111;color:#eee}
h1,h2{color:#e8c15a}a{color:#e8c15a}table{border-collapse:collapse;width:100%;margin-bottom:1em}
td,th{border:1px solid #444;padding:6px;text-align:right}th{background:#222}
.ok{color:#7dd87d}.bad{color:#e06c6c}.warn{color:#e8c15a}
button{background:#e8c15a;color:#111;border:0;padding:6px 14px;margin:2px;cursor:pointer;font-weight:bold}
button.deny{background:#5a2b2b;color:#eee}
input{padding:8px;margin:4px;background:#222;color:#eee;border:1px solid #444}
.card{background:#1a1a1a;border:1px solid #444;padding:1em;margin-bottom:1em}</style>"""


def _login_page(error: str = "") -> bytes:
    err = f'<p class="bad">{html.escape(error)}</p>' if error else ""
    return f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>ونيس — تسجيل الدخول</title>{STYLE}</head><body><h1>ونيس — تسجيل الدخول</h1>
{err}<form method="post" action="/login">
<input type="password" name="password" placeholder="كلمة المرور" required autofocus>
<button type="submit">دخول</button></form>
<p>أول تشغيل: استخدم كلمة المرور لمرة واحدة، ثم عيّن كلمة مرور دائمة من صفحة الإعداد.</p>
</body></html>""".encode("utf-8")


def _setup_page(sess: dict, msg: str = "") -> bytes:
    note = ('<p class="warn">أنت داخل بكلمة المرور لمرة واحدة — عيّن كلمة مرور دائمة الآن.</p>'
            if sess.get("needs_setup") else "")
    m = f'<p class="ok">{html.escape(msg)}</p>' if msg else ""
    return f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>ونيس — تعيين كلمة المرور</title>{STYLE}</head><body><h1>تعيين كلمة المرور الدائمة</h1>
{note}{m}<form method="post" action="/setup">
<input type="password" name="password" placeholder="كلمة المرور الجديدة (8 أحرف فأكثر)" required>
<input type="password" name="confirm" placeholder="تأكيد كلمة المرور" required>
<button type="submit">حفظ</button></form>
<p><a href="/">رجوع للوحة</a></p></body></html>""".encode("utf-8")


def _panel_page(s: dict, needs_setup: bool = False) -> bytes:
    def esc(v) -> str:
        return html.escape(str(v))
    mods = "".join(
        f"<tr><td>wanees.{esc(k)}</td><td class=\"{'ok' if v == 'ok' else 'bad'}\">{esc(v)}</td></tr>"
        for k, v in s["modules"].items())
    h = s["hermes"]
    hermes_row = (f"<tr><td>Hermes tree</td><td>{esc(h['tree'])}</td>"
                  f"<td class=\"{'ok' if h['run_agent_exists'] else 'bad'}\">"
                  f"{'موجود' if h['run_agent_exists'] else 'غير موجود'}</td></tr>"
                  f"<tr><td>Hermes venv</td><td>{esc(h['venv_python'])}</td>"
                  f"<td class=\"{'ok' if h['venv_exists'] else 'bad'}\">"
                  f"{'موجود' if h['venv_exists'] else 'غير موجود'}</td></tr>"
                  f"<tr><td>الإصدار / الرخصة</td><td>{esc(h['version'])} / {esc(h['license'])}</td><td></td></tr>")
    doors = "".join(
        f"<tr><td>{esc(k)} ({esc(v.get('role', ''))})</td>"
        f"<td class=\"{'ok' if v.get('mode') == 'live' else 'warn'}\">{esc(v.get('mode', ''))}</td>"
        f"<td>{esc(v.get('note', v.get('error', '')))}</td></tr>"
        for k, v in s["doors"].items())
    prov = "".join(
        f"<tr><td>{esc(k)}</td><td class=\"{'ok' if v else 'bad'}\">"
        f"{'configured' if v else 'not configured'}</td></tr>"
        for k, v in s["providers"].items())
    appr = "".join(
        f"<tr><td>{esc(c['id'])}</td><td>{esc(c['user_id'])}</td>"
        f"<td>{esc(c['action'])}</td><td>{esc(c['reason'])}</td>"
        f"<td><button onclick=\"decide('{esc(c['id'])}','approve')\">موافق</button> "
        f"<button class=\"deny\" onclick=\"decide('{esc(c['id'])}','deny')\">رفض</button></td></tr>"
        for c in s["pending_approvals"]) or \
        "<tr><td colspan=5>لا توجد كروت معلقة</td></tr>"
    decided = "".join(
        f"<tr><td>{esc(c['id'])}</td><td>{esc(c['user_id'])}</td>"
        f"<td>{esc(c['action'])}</td><td>{esc(c['status'])}</td>"
        f"<td>{esc(c.get('decided_at', ''))}</td></tr>"
        for c in s["all_cards"] if c["status"] != "pending") or \
        "<tr><td colspan=5>لا توجد قرارات سابقة</td></tr>"
    tasks = "".join(
        f"<tr><td>{esc(m.get('at', ''))}</td><td>{esc(m.get('task', ''))}</td>"
        f"<td>{esc(m.get('user_id', ''))}</td><td>{esc(m.get('status', ''))}</td>"
        f"<td>{esc(m.get('wall_ms', ''))}</td><td>{esc(m.get('model_cost_usd', ''))}</td></tr>"
        for m in reversed(s["tasks"])) or "<tr><td colspan=6>لا توجد مهام بعد</td></tr>"
    users = "".join(
        f"<tr><td>{esc(u)}</td><td>{n}</td><td>${s['cost_by_user'].get(u, 0)}</td></tr>"
        for u, n in s["per_user_activity"].items()) or \
        "<tr><td colspan=3>لا يوجد نشاط بعد</td></tr>"
    audit_rows = "".join(
        f"<tr><td>{esc(e.get('at', ''))}</td><td>{esc(e.get('user_id', ''))}</td>"
        f"<td>{esc(e.get('event', ''))}</td></tr>"
        for e in s["recent_audit"]) or "<tr><td colspan=3>لا يوجد تدقيق بعد</td></tr>"
    live_banner = (f"<p class=\"warn\">{esc(s['live_runs_note'])}</p>"
                   if s["live_runs"] == 0 else
                   f"<p class=\"ok\">{esc(s['live_runs_note'])}</p>")
    setup_link = ("<p class=\"warn\">أنت داخل بكلمة المرور لمرة واحدة — "
                  "<a href=\"/setup\">عيّن كلمة المرور الدائمة الآن</a> "
                  "(كلمة لمرة واحدة تتوقف فور تعيين الدائمة).</p>"
                  if needs_setup else
                  "<p><a href=\"/setup\">تعيين / تغيير كلمة المرور الدائمة</a> | "
                  "<a href=\"/logout\">تسجيل الخروج</a></p>")
    return f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>ونيس — لوحة التحكم</title>{STYLE}
<script>
async function decide(id, what) {{
  const r = await fetch('/api/' + what, {{method:'POST',
    headers:{{'Content-Type':'application/json'}}, body: JSON.stringify({{card_id: id}})}});
  const j = await r.json();
  if (!r.ok) {{ alert('خطأ: ' + (j.error || r.status)); return; }}
  location.reload();
}}
</script></head><body>
<h1>ونيس — لوحة التحكم (v1)</h1>{setup_link}
<p>المهام: {s["tasks_run"]} | التكلفة الإجمالية: ${s["total_model_cost_usd"]} |
متوسط زمن الاستجابة: {s["latency_ms"]["avg"]}ms | الأقصى: {s["latency_ms"]["max"]}ms</p>
<p>المحرك: {esc(s["engine"])}</p>{live_banner}
<h2>الموديولات</h2><table><tr><th>الموديول</th><th>الحالة</th></tr>{mods}</table>
<h2>Hermes (المحرك المفوَّض)</h2><table><tr><th>البند</th><th>المسار</th><th>الحالة</th></tr>{hermes_row}</table>
<h2>الأبواب</h2><table><tr><th>الباب</th><th>الوضع</th><th>ملاحظة</th></tr>{doors}</table>
<h2>المزوّدون / المفاتيح (بالاسم فقط — القيم لا تُقرأ ولا تُعرض أبدًا)</h2>
<table><tr><th>اسم متغير البيئة</th><th>الحالة</th></tr>{prov}</table>
<p>المزوّد النشط: {esc(s["provider_configured"] or "لا يوجد — محرك محلي فقط")}</p>
<h2>كروت الموافقة المعلقة</h2>
<table><tr><th>الكارت</th><th>المستخدم</th><th>الإجراء</th><th>السبب</th><th>قرار</th></tr>{appr}</table>
<h2>قرارات سابقة</h2>
<table><tr><th>الكارت</th><th>المستخدم</th><th>الإجراء</th><th>القرار</th><th>وقت القرار</th></tr>{decided}</table>
<h2>المهام (كل مهمة + زمنها + تكلفتها)</h2>
<table><tr><th>الوقت</th><th>المهمة</th><th>المستخدم</th><th>الحالة</th><th>ms</th><th>التكلفة $</th></tr>{tasks}</table>
<h2>النشاط لكل مستخدم</h2>
<table><tr><th>المستخدم</th><th>أحداث التدقيق</th><th>التكلفة $</th></tr>{users}</table>
<h2>أحدث أحداث التدقيق</h2>
<table><tr><th>الوقت</th><th>المستخدم</th><th>الحدث</th></tr>{audit_rows}</table>
<p><a href="/api/status">/api/status (JSON)</a></p></body></html>""".encode("utf-8")


# ---------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # keep stdout clean
        pass

    def _send(self, code: int, body: bytes, ctype: str,
              extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, obj: dict) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False, indent=2).encode(),
                   "application/json; charset=utf-8")

    def _redirect(self, where: str, cookie: str | None = None) -> None:
        extra = {}
        if cookie:
            extra["Set-Cookie"] = cookie
        self._send(303, b"", "text/plain", {**extra, "Location": where})

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _form(self) -> dict:
        return {k: v[0] for k, v in parse_qs(self._body().decode("utf-8", "replace")).items()}

    def _json_body(self) -> dict:
        try:
            return json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            return {}

    def _auth_or_401(self, want_json: bool) -> dict | None:
        sess = _session_from_headers(self)
        if sess is None:
            if want_json:
                self._send_json(401, {"ok": False, "error": "unauthorized — login required"})
            else:
                self._redirect("/login")
            return None
        return sess

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/login":
            if _session_from_headers(self):
                self._redirect("/")
                return
            self._send(200, _login_page(), "text/html; charset=utf-8")
            return
        if path == "/logout":
            token = None
            for part in self.headers.get("Cookie", "").split(";"):
                part = part.strip()
                if part.startswith("wanees_session="):
                    token = part.split("=", 1)[1].strip()
            if token:
                SESSIONS.pop(token, None)
            self._redirect("/login")
            return
        sess = self._auth_or_401(want_json=path.startswith("/api/"))
        if sess is None:
            return
        if path == "/setup":
            self._send(200, _setup_page(sess), "text/html; charset=utf-8")
            return
        if path in ("/api/status", "/api/status/"):
            self._send_json(200, status())
            return
        if path in ("/", "/index.html"):
            # OTP sessions see the panel with a setup banner (setup link at
            # top); the OTP dies once a permanent password is set.
            self._send(200, _panel_page(status(), sess.get("needs_setup", False)),
                       "text/html; charset=utf-8")
            return
        self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/login":
            form = self._form()
            pw = form.get("password", "")
            if _load_auth() is None and OTP and hmac.compare_digest(pw, OTP):
                token = _new_session(needs_setup=True)
                cookie = (f"wanees_session={token}; HttpOnly; SameSite=Lax; Path=/")
                self._redirect("/setup", cookie=cookie)
                return
            if _load_auth() is not None and _check_password(pw):
                token = _new_session(needs_setup=False)
                cookie = (f"wanees_session={token}; HttpOnly; SameSite=Lax; Path=/")
                self._redirect("/", cookie=cookie)
                return
            self._send(401, _login_page("كلمة المرور غير صحيحة"),
                       "text/html; charset=utf-8")
            return
        sess = self._auth_or_401(want_json=True)
        if sess is None:
            return
        if path == "/setup":
            form = self._form()
            pw, confirm = form.get("password", ""), form.get("confirm", "")
            if pw != confirm:
                self._send(400, _setup_page(sess, "كلمتا المرور غير متطابقتين"),
                           "text/html; charset=utf-8")
                return
            if len(pw) < 8:
                self._send(400, _setup_page(sess, "كلمة المرور قصيرة — 8 أحرف فأكثر"),
                           "text/html; charset=utf-8")
                return
            _set_password(pw)
            sess["needs_setup"] = False
            self._send(200, _setup_page(sess, "تم حفظ كلمة المرور الدائمة. "
                                              "كلمة المرور لمرة واحدة لم تعد صالحة."),
                       "text/html; charset=utf-8")
            return
        if path in ("/api/approve", "/api/deny"):
            body = self._json_body()
            card_id = body.get("card_id", "")
            card = gate.get_card(card_id) if card_id else None
            if not card:
                self._send_json(404, {"ok": False, "error": f"no such card: {card_id}"})
                return
            decision = "approved" if path == "/api/approve" else "denied"
            try:
                # Dashboard acts as the owner; decide as the card's owner
                # (gate.decide enforces owner-only decisions).
                updated = gate.decide(card_id, decision, card["user_id"])
            except (KeyError, PermissionError, ValueError) as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
                return
            audit.audit(card["user_id"], "gate.decision",
                        {"card_id": card_id, "decision": decision,
                         "action": card["action"], "by": "dashboard-owner"})
            self._send_json(200, {"ok": True, "card": updated})
            return
        self._send_json(404, {"ok": False, "error": "not found"})


def main() -> None:
    server = ThreadingHTTPServer((config.DASHBOARD_HOST, config.DASHBOARD_PORT), Handler)
    print(f"dashboard: http://{config.DASHBOARD_HOST}:{config.DASHBOARD_PORT}/", flush=True)
    if OTP:
        # Printed ONCE to stdout only — never written to any file.
        print(f"ONE-TIME dashboard password (first run only, printed once): {OTP}",
              flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
