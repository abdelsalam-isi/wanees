"""Kernel hub client — the merged kernel joins the Wanees relay hub as
the BRAIN (computer) device (Slice 3, 2026-12-02).

Owner model: the brain runs on our server, the phone is hands. A task
typed in the phone app arrives here as a hub ``task`` call, runs through
the SAME kernel loop as WhatsApp (``WaneesLoop.turn`` — same routing,
same gate, same per-user memory and sandbox), streams ``thinking`` /
``tool`` / ``approval`` / ``text`` events back, and answers with the
final ``result``. Approval cards parked by the gate during a hub task
travel to the asking phone as ``approval`` events in plain Arabic; the
phone's ``approve`` answer decides the card through ``gate.decide``
(900 s validity + action hash — a late approval never executes) and
approved cards execute exactly once through ``card_execution``.

Cards parked OUTSIDE hub tasks (WhatsApp / dashboard / scheduled work)
are pushed to phones that announce ``approve.any`` when the relay
advertises ``event_push`` — any device of the account may answer them,
first answer wins, exactly-once claim still guards execution.

Identity mapping (documented, §36 preserved):
  relay account owner@example.com (the brain key's account)
    -> kernel user ``wa-201000000000`` (the WhatsApp door's
       ``wa-<sender>`` id for the owner), so phone tasks share the
       owner's memory facts and sandbox workspace with WhatsApp.
  hub session per phone conversation: ``hub-<conversation>``.
  Other accounts would map through ``WANEES_HUB_USER_MAP`` (JSON
  email->kernel user); the relay is private to the owner today, and
  every turn still carries a SessionContext whose user_id scopes all
  stores, so isolation is unchanged.

Transport is stdlib-only (socket + ssl + base64): the kernel services
run on /usr/bin/python3, which has no websocket package. The client
connects through the egress proxy (CONNECT) to ``wss://<relay>/v1/hub``
where <relay> is re-read from the pointer file on every reconnect, so
localhost.run rotations self-heal. No secret value is ever logged.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import socket
import ssl
import struct
import threading
import time
import urllib.request
import uuid
from pathlib import Path

from . import audit, capabilities, config, gate, hub_exec
from .isolation import SessionContext

DEVICE_ID = "wanees-brain-01"
DEVICE_NAME = "ونيس"
ACTIONS = ["info", "task", "task.status", "approve", "stop", "capabilities",
           "shell", "files"]
KERNEL_USER_DEFAULT = f"wa-{config.OWNER_USER_ID}"
# Tree-relative (the systemd units run as root, whose HOME is /root):
# wanees/hub_client.py -> merge-next -> wanees-backend-kernel -> workspace
_WORKSPACE = Path(__file__).resolve().parents[3]
POINTER_DEFAULT = _WORKSPACE / "wanees-relay/data/relay-tunnel-url.txt"
RELAY_LOG_DEFAULT = _WORKSPACE / "wanees-relay/data/relay-server.log"
OWNER_EMAIL = "owner@example.com"

MAX_CONCURRENT_RUNS = 3
APPROVAL_WAIT_CAP_S = 840          # relay call TTL is 900 s; finish inside it
TEXT_CAP = 60000
JOURNAL_KEEP = 200

# --------------------------------------------------------------------------
# run registry: tools.call hooks (cancel + progress) keyed by (user, session)
# --------------------------------------------------------------------------
_REGISTRY_LOCK = threading.Lock()
_RUNS: dict[tuple[str, str], "_RunHandle"] = {}

_TOOL_SUMMARIES = {
    "file_find": "بدوّر على ملفات",
    "file_read": "بقرأ ملف",
    "file_write": "بكتب ملف",
    "file_delete": "بحذف ملف",
    "make_pdf": "بعمل ملف PDF مجمع",
    "shell": "بنفّذ أمر",
    "shell_mutating": "بنفّذ أمر",
    "remember": "بحفظ معلومة في الذاكرة",
    "recall": "بفتكر من الذاكرة",
    "delegate_hermes": "بشغّل مهمة تقيلة",
    "app_capabilities": "ببص على قدرات الموبايل",
    "device_tool": "بنفّذ على الموبايل",
    "open_screen": "بفتح شاشة على الموبايل",
}

# The HubBrain hosting this process's hub socket (hub service only).
# capabilities.execute_device_tool runs direct through it; other
# processes (WhatsApp webhook) go through the request queue instead.
_ACTIVE_BRAIN = None
_ACTIVE_BRAIN_LOCK = threading.Lock()


def set_active_brain(brain) -> None:
    global _ACTIVE_BRAIN
    with _ACTIVE_BRAIN_LOCK:
        _ACTIVE_BRAIN = brain


def get_active_brain():
    with _ACTIVE_BRAIN_LOCK:
        return _ACTIVE_BRAIN


class _RunHandle:
    def __init__(self, emit):
        self.cancel = threading.Event()
        self._emit = emit
        self._counter = 0
        self._open: dict[str, str] = {}

    def progress(self, name: str, phase: str, ok=None, summary: str = "") -> None:
        summary = summary or _TOOL_SUMMARIES.get(name, name)
        if phase == "tool":
            self._counter += 1
            tid = f"tool-{self._counter}"
            self._open[name] = tid
            self._emit({"stage": "tool", "id": tid, "name": name,
                        "summary": summary})
        else:
            tid = self._open.pop(name, f"tool-{self._counter}")
            self._emit({"stage": "tool_result", "id": tid, "name": name,
                        "ok": bool(ok), "summary": summary})


def register_run(user_id: str, session_id: str, emit) -> _RunHandle:
    handle = _RunHandle(emit)
    with _REGISTRY_LOCK:
        _RUNS[(user_id, session_id)] = handle
    return handle


def unregister_run(user_id: str, session_id: str) -> None:
    with _REGISTRY_LOCK:
        _RUNS.pop((user_id, session_id), None)


def is_cancelled(user_id: str, session_id: str) -> bool:
    with _REGISTRY_LOCK:
        handle = _RUNS.get((user_id, session_id))
    return bool(handle and handle.cancel.is_set())


def progress(user_id: str, session_id: str, name: str, phase: str,
             ok=None, summary: str = "") -> None:
    with _REGISTRY_LOCK:
        handle = _RUNS.get((user_id, session_id))
    if handle is not None:
        try:
            handle.progress(name, phase, ok, summary)
        except Exception:  # noqa: BLE001 — progress must never break a tool
            pass


# --------------------------------------------------------------------------
# plain-Arabic approval previews (owner rule: say what will happen, to
# whom, in plain words — never jargon like "external send")
# --------------------------------------------------------------------------
_UNSUPPORTED = {"external_send", "publish", "spend", "password_change"}


def _basename(value) -> str:
    return Path(str(value or "")).name or "الملف"


def card_preview_ar(card: dict) -> tuple[str, str, str]:
    """(preview, risk, grant_key) in plain Arabic for one gate card."""
    action = str(card.get("action") or "")
    args = card.get("args") or {}
    reason = str(card.get("reason") or "").strip()
    if action == "file_delete":
        name = _basename(args.get("rel") or args.get("path"))
        return (f"هحذف الملف «{name}» من ملفاتك نهائيًا. موافق؟",
                "high", f"file_delete:{name}")
    if action == "shell_mutating":
        cmd = str(args.get("cmd") or args.get("command") or "")[:200]
        return (f"هنفّذ الأمر ده على السيرفر: {cmd} — موافق؟",
                "high", f"shell_mutating:{cmd[:40]}")
    if action == "delegate_hermes":
        task = str(args.get("task") or "")[:160]
        return (f"هشغّل مهمة تقيلة على السيرفر: «{task}» — موافق؟",
                "medium", "delegate_hermes:task")
    if action == "device_tool":
        tool_id = str(args.get("tool_id") or "")
        tool_args = args.get("args") if isinstance(args.get("args"), dict) else {}
        stored = str(args.get("preview_ar") or "").strip()
        _rec, cap = capabilities.registry().find_capability(
            str(card.get("user_id") or ""), tool_id,
            str(args.get("device_id") or "") or None)
        if cap is not None:
            return capabilities.preview_ar(cap, tool_args)
        if stored:
            return (stored[:400], "medium", f"device_tool:{tool_id}")
        return (f"هنفّذ على موبايلك: {tool_id} — موافق؟",
                "medium", f"device_tool:{tool_id}")
    if action == "external_send":
        text = str(args.get("text") or "")[:160]
        return (f"هبعت الرسالة دي بره الشات: «{text}» — موافق؟ "
                "(ملحوظة: الإرسال الخارجي لسه مش مربوط فعليًا، "
                "الموافقة هتسجّل القرار بس ومش هيتبعت حاجة دلوقتي.)",
                "medium", f"external_send:{text[:40]}")
    if action == "publish":
        return ("هنشر محتوى بره الشات. موافق؟ "
                "(ملحوظة: النشر لسه مش مربوط فعليًا.)",
                "medium", "publish:publish")
    if action == "spend":
        return ("هصرف فلوس من حسابك. موافق؟ "
                "(ملحوظة: الصرف لسه مش مربوط فعليًا.)",
                "high", "spend:spend")
    if action == "password_change":
        return ("هغيّر كلمة سر. موافق؟ "
                "(ملحوظة: تغيير كلمات السر لسه مش مربوط فعليًا.)",
                "high", "password_change:password_change")
    preview = reason or f"إجراء «{action}» محتاج موافقتك قبل ما يتنفذ."
    return (preview[:400], "medium", f"{action}:{action}")


def _card_remaining_s(card: dict) -> int:
    expiry = gate._expiry_epoch(card)
    if expiry is None:
        return 900
    return max(0, int(expiry - time.time()))


# --------------------------------------------------------------------------
# minimal WebSocket client (RFC 6455, client side, stdlib only)
# --------------------------------------------------------------------------
class WSClosed(Exception):
    def __init__(self, code: int = 1006, reason: str = ""):
        super().__init__(f"websocket closed {code} {reason}")
        self.code = code
        self.reason = reason


def encode_frame(opcode: int, payload: bytes, mask_key: bytes | None = None) -> bytes:
    """One client frame (masked, as RFC 6455 requires of clients)."""
    if mask_key is None:
        mask_key = os.urandom(4)
    head = bytearray([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head.append(0x80 | n)
    elif n <= 0xFFFF:
        head.append(0x80 | 126)
        head += struct.pack(">H", n)
    else:
        head.append(0x80 | 127)
        head += struct.pack(">Q", n)
    masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return bytes(head) + mask_key + masked


def decode_frame_header(buf: bytes) -> tuple[int, bool, int, int] | None:
    """(opcode, fin, payload_len, header_len) or None if incomplete."""
    if len(buf) < 2:
        return None
    fin = bool(buf[0] & 0x80)
    opcode = buf[0] & 0x0F
    masked = bool(buf[1] & 0x80)
    length = buf[1] & 0x7F
    pos = 2
    if length == 126:
        if len(buf) < pos + 2:
            return None
        length = struct.unpack(">H", buf[pos:pos + 2])[0]
        pos += 2
    elif length == 127:
        if len(buf) < pos + 8:
            return None
        length = struct.unpack(">Q", buf[pos:pos + 8])[0]
        pos += 8
    if masked:
        pos += 4
    return opcode, fin, length, pos


class WSConnection:
    """One wss connection through the egress proxy (CONNECT + TLS)."""

    def __init__(self, url: str, key: str, proxy: str = ""):
        self.url = url
        self.key = key
        self.proxy = proxy
        self.sock: ssl.SSLSocket | None = None
        self._buf = bytearray()
        self._send_lock = threading.Lock()
        self._last_send = 0.0
        self.closed = False

    # -- connect ------------------------------------------------------------
    def connect(self, timeout: float = 20.0) -> None:
        m = re.match(r"wss://([^/:]+)(?::(\d+))?(/.*)?$", self.url)
        if not m:
            raise ValueError(f"bad hub url: {self.url!r}")
        host = m.group(1)
        port = int(m.group(2) or 443)
        path = m.group(3) or "/v1/hub"
        raw = self._tcp_connect(host, port, timeout)
        ctx = ssl.create_default_context()
        self.sock = ctx.wrap_socket(raw, server_hostname=host)
        self.sock.settimeout(timeout)
        ws_key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            f"Authorization: Bearer {self.key}\r\n"
            "User-Agent: wanees-kernel-hub/1\r\n"
            "\r\n"
        )
        self.sock.sendall(req.encode())
        head = self._read_until(b"\r\n\r\n", timeout)
        status = head.split(b"\r\n", 1)[0].decode("latin-1")
        if " 101 " not in status:
            raise WSClosed(1006, f"upgrade refused: {status[:120]}")
        expect = base64.b64encode(hashlib.sha1(
            (ws_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
        ).digest()).decode()
        if expect.encode() not in head:
            raise WSClosed(1006, "bad Sec-WebSocket-Accept")

    def _tcp_connect(self, host: str, port: int, timeout: float) -> socket.socket:
        if self.proxy:
            pm = re.match(r"https?://([^/:]+)(?::(\d+))?", self.proxy)
            if not pm:
                raise ValueError(f"bad proxy: {self.proxy!r}")
            phost, pport = pm.group(1), int(pm.group(2) or 3128)
            sock = socket.create_connection((phost, pport), timeout=timeout)
            sock.sendall(
                f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = sock.recv(4096)
                if not chunk:
                    raise WSClosed(1006, "proxy closed during CONNECT")
                resp += chunk
            status = resp.split(b"\r\n", 1)[0].decode("latin-1")
            if " 200 " not in status:
                raise WSClosed(1006, f"proxy CONNECT refused: {status[:120]}")
            extra = resp.split(b"\r\n\r\n", 1)[1]
            if extra:
                self._buf += extra
            return sock
        return socket.create_connection((host, port), timeout=timeout)

    def _read_until(self, marker: bytes, timeout: float) -> bytes:
        end = time.time() + timeout
        while marker not in self._buf:
            if time.time() > end:
                raise WSClosed(1006, "handshake timeout")
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WSClosed(1006, "closed during handshake")
            self._buf += chunk
        idx = self._buf.index(marker) + len(marker)
        head = bytes(self._buf[:idx])
        del self._buf[:idx]
        return head

    # -- frames ---------------------------------------------------------------
    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise WSClosed(1006, "connection closed by peer")
            self._buf += chunk
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def recv_message(self, timeout: float = 55.0) -> str:
        """Next complete text message; pings answered inline."""
        deadline = time.time() + timeout
        parts: list[bytes] = []
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError("no frame within timeout")
            self.sock.settimeout(min(remaining, 10.0))
            try:
                head = self._recv_exact(2)
            except socket.timeout:
                continue
            fin = bool(head[0] & 0x80)
            opcode = head[0] & 0x0F
            masked = bool(head[1] & 0x80)
            length = head[1] & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._recv_exact(8))[0]
            mask_key = self._recv_exact(4) if masked else None
            payload = self._recv_exact(length) if length else b""
            if mask_key:
                payload = bytes(b ^ mask_key[i % 4]
                                for i, b in enumerate(payload))
            if opcode == 9:                      # ping -> pong
                self._send_raw(10, payload)
                continue
            if opcode == 10:                     # pong: liveness only
                continue
            if opcode == 8:                      # close
                code = struct.unpack(">H", payload[:2])[0] if len(payload) >= 2 else 1005
                reason = payload[2:].decode("utf-8", "replace") if len(payload) > 2 else ""
                raise WSClosed(code, reason[:120])
            if opcode in (1, 2, 0):
                parts.append(payload)
                if fin:
                    return b"".join(parts).decode("utf-8", "replace")
                continue
            # unknown opcode: ignore the frame, keep the connection

    def _send_raw(self, opcode: int, payload: bytes) -> None:
        with self._send_lock:
            # gentle pacing: relay drops >60 frames/s; we never need speed
            wait = 0.02 - (time.time() - self._last_send)
            if wait > 0:
                time.sleep(wait)
            self.sock.sendall(encode_frame(opcode, payload))
            self._last_send = time.time()

    def send_json(self, frame: dict) -> None:
        self._send_raw(1, json.dumps(frame, ensure_ascii=False).encode("utf-8"))

    def ping(self) -> None:
        self._send_raw(9, b"wanees")

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self._send_raw(8, struct.pack(">H", 1000))
        except Exception:  # noqa: BLE001
            pass
        try:
            self.sock.close()
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------
# journal: conversation bindings + turn records (persisted, best-effort)
# --------------------------------------------------------------------------
class Journal:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.bindings: dict[str, dict] = {}
        self.turns: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.bindings = data.get("bindings", {})
            self.turns = data.get("turns", {})
        except Exception:  # noqa: BLE001 — fresh journal is fine
            self.bindings, self.turns = {}, {}
        # A turn accepted but never finished before a restart is
        # interrupted (it may already have had effects; never resend).
        changed = False
        for rec in self.turns.values():
            if rec.get("state") in ("accepted", "running"):
                rec["state"] = "interrupted"
                rec["error"] = "interrupted"
                rec["message"] = "المهمة اتقطعت لما الخدمة وقفت — ممكن تكون عملت جزء منها."
                changed = True
        if changed:
            self.save()

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(
                {"bindings": self.bindings, "turns": self.turns},
                ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except Exception:  # noqa: BLE001 — in-memory state stays authoritative
            pass

    @staticmethod
    def key(conversation: str, turn_id: str) -> str:
        return f"{conversation}\x00{turn_id}"

    def bind(self, conversation: str, session: str, sender: str) -> None:
        with self.lock:
            self.bindings[conversation] = {
                "session": session, "sender": sender,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            self.save()

    def binding(self, conversation: str) -> dict | None:
        with self.lock:
            return self.bindings.get(conversation)

    def put_turn(self, conversation: str, turn_id: str, rec: dict) -> None:
        with self.lock:
            self.turns[self.key(conversation, turn_id)] = rec
            if len(self.turns) > JOURNAL_KEEP:
                terminal = [k for k, v in self.turns.items()
                            if v.get("state") in ("completed", "failed",
                                                  "cancelled", "interrupted")]
                terminal.sort(key=lambda k: self.turns[k].get("finished_at", ""))
                for k in terminal[:len(self.turns) - JOURNAL_KEEP]:
                    self.turns.pop(k, None)
            self.save()

    def get_turn(self, conversation: str, turn_id: str) -> dict | None:
        with self.lock:
            rec = self.turns.get(self.key(conversation, turn_id))
            return dict(rec) if rec else None

    def latest_turn(self, conversation: str) -> dict | None:
        with self.lock:
            rows = [v for k, v in self.turns.items()
                    if k.startswith(conversation + "\x00")]
            if not rows:
                return None
            rows.sort(key=lambda r: r.get("started_at", ""))
            return dict(rows[-1])


# --------------------------------------------------------------------------
# the brain
# --------------------------------------------------------------------------
class _Run:
    def __init__(self, call_id, sender_id, conversation, turn_id, session, ctx):
        self.call_id = call_id
        self.sender_id = sender_id
        self.conversation = conversation
        self.turn_id = turn_id
        self.session = session
        self.ctx = ctx
        self.handle: _RunHandle | None = None
        self.events: list[dict] = []
        self.cards: dict[str, dict] = {}      # card_id -> announced info
        self.state = "running"
        self.started = time.time()
        self.thread: threading.Thread | None = None


class HubBrain:
    def __init__(self, loop, api_key: str, kernel_user: str = KERNEL_USER_DEFAULT,
                 pointer_path: Path = POINTER_DEFAULT,
                 data_dir: Path | None = None,
                 proxy: str | None = None, log=print):
        self.loop = loop
        self.api_key = api_key
        self.kernel_user = kernel_user
        self.pointer_path = Path(pointer_path)
        self.data_dir = Path(data_dir) if data_dir else config.DATA_DIR
        self.proxy = proxy if proxy is not None else (
            os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY") or "")
        self.log = log
        self.journal = Journal(self.data_dir / "hub-journal.json")
        self.registry = capabilities.CapabilityRegistry(self.data_dir)
        self.ws: WSConnection | None = None
        self.features: list[str] = []
        self._lock = threading.Lock()
        self._runs: dict[str, _Run] = {}            # call_id -> run
        self._by_conversation: dict[str, str] = {}  # conversation -> call_id
        self._relayed: dict[str, str] = {}          # card_id -> call_id (hub-task cards)
        self._pushed: set[str] = set()              # any_device card ids
        self._announced: dict[str, dict] = {}       # card_id -> {via, call_id, result_sent}
        # Slice 3.5: brain-initiated calls to phones (device_tool etc.)
        self._pending_calls: dict[str, dict] = {}   # call_id -> waiter
        self._connected = False                     # welcome received
        self._devices: dict[str, dict] = {}         # device_id -> brief
        self._cap_requested: set[str] = set()       # per-connection refresh
        self._stop = threading.Event()
        self._state_path = self.data_dir / "hub-state.json"

    # -- plumbing -------------------------------------------------------------
    def _say(self, msg: str) -> None:
        self.log(f"[hub] {msg}", flush=True)

    def _write_state(self, **kw) -> None:
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            rec = {"device_id": DEVICE_ID, "kernel_user": self.kernel_user,
                   "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            rec.update(kw)
            self._state_path.write_text(json.dumps(rec, ensure_ascii=False),
                                        encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    def _relay_base(self) -> str:
        return self.pointer_path.read_text(encoding="utf-8").strip()

    def _send(self, frame: dict) -> bool:
        ws = self.ws
        if ws is None:
            return False
        try:
            ws.send_json(frame)
            return True
        except Exception as exc:  # noqa: BLE001
            self._say(f"send failed: {type(exc).__name__}")
            return False

    def _event(self, call_id: str, body: dict) -> None:
        self._send({"type": "event", "id": call_id, "body": body})

    def _result(self, call_id: str, body: dict) -> None:
        self._send({"type": "result", "id": call_id, "ok": True, "body": body})

    def _fail(self, call_id: str, error: str, message: str) -> None:
        self._send({"type": "result", "id": call_id, "ok": False,
                    "error": error, "message": message})

    # -- connection loop --------------------------------------------------------
    def run_forever(self) -> None:
        set_active_brain(self)
        backoff = 1.0
        while not self._stop.is_set():
            try:
                base = self._relay_base()
                url = base.replace("https://", "wss://").replace(
                    "http://", "ws://") + "/v1/hub"
                self._say(f"connecting to {base}/v1/hub")
                self.ws = WSConnection(url, self.api_key, self.proxy)
                self.ws.connect()
                with self._lock:
                    self._cap_requested.clear()
                    self._devices.clear()
                self.ws.send_json({"type": "hello", "device": {
                    "id": DEVICE_ID, "name": DEVICE_NAME, "kind": "computer",
                    "os": "Linux", "version": "wanees-kernel-1",
                    "actions": ACTIONS,
                    "llm": {"provider": "wanees", "model": "merged-kernel"}}})
                self._serve()
                backoff = 1.0
            except WSClosed as exc:
                self._say(f"closed {exc.code}: {exc.reason}")
                self._write_state(connected=False, last_close=exc.code,
                                  last_reason=exc.reason)
                if exc.code in (4001, 4002):
                    wait = 60.0       # refused key/device: retry once a minute
                elif exc.code == 4003:
                    wait = 30.0       # replaced / hub paused
                else:
                    wait = backoff
                    backoff = min(backoff * 2, 60.0)
                self._stop.wait(wait)
            except Exception as exc:  # noqa: BLE001 — network weather
                self._say(f"connect error: {type(exc).__name__}: {str(exc)[:160]}")
                self._write_state(connected=False, last_error=str(exc)[:200])
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 60.0)
            finally:
                self._connected = False
                self._fail_all_pending("device_offline",
                                       "الموبايل مش متصل دلوقتي.")
                if self.ws is not None:
                    self.ws.close()
                    self.ws = None

    def _serve(self) -> None:
        watcher = threading.Thread(target=self._watch_cards, daemon=True)
        watcher.start()
        pinger = threading.Thread(target=self._ping_loop, daemon=True)
        pinger.start()
        queue_watcher = threading.Thread(target=self._watch_device_queue,
                                         daemon=True)
        queue_watcher.start()
        while not self._stop.is_set():
            raw = self.ws.recv_message(timeout=55.0)
            try:
                frame = json.loads(raw)
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(frame, dict):
                continue
            self._dispatch(frame)

    def _dispatch(self, frame: dict) -> None:
        kind = frame.get("type")
        if kind == "welcome":
            self._connected = True
            self.features = (frame.get("server") or {}).get("features") or []
            devs = [d.get("id") for d in frame.get("devices", [])]
            self._say(f"welcome: device={frame.get('device_id')} "
                      f"features={self.features} devices={devs}")
            self._write_state(connected=True, features=self.features,
                              devices=devs)
            audit.audit(self.kernel_user, "hub.connected",
                        {"device": DEVICE_ID})
            self._note_devices(frame.get("devices") or [])
        elif kind == "devices":
            self._note_devices(frame.get("devices") or [])
        elif kind == "call":
            self._on_call(frame)
        elif kind == "result":
            self._on_outbound_result(frame)
        elif kind == "event":
            self._on_outbound_event(frame)
        elif kind == "error":
            if not self._on_outbound_error(frame):
                self._say(f"relay error: {frame.get('code')} "
                          f"{str(frame.get('message', ''))[:120]}")
        elif kind in ("pong", "profile", "sync", "working"):
            pass
        else:
            self._say(f"ignored frame type {kind!r}")

    # -- device presence + capability refresh (Slice 3.5) ---------------------
    def _note_devices(self, devices: list) -> None:
        seen: set[str] = set()
        for dev in devices:
            if not isinstance(dev, dict):
                continue
            device_id = str(dev.get("id") or "")
            if not device_id or device_id == DEVICE_ID:
                continue
            seen.add(device_id)
            with self._lock:
                was_online = bool((self._devices.get(device_id) or {})
                                  .get("online"))
                self._devices[device_id] = dev
                if dev.get("online") and not was_online:
                    # reconnect: the map may have changed; refresh again
                    self._cap_requested.discard(device_id)
            try:
                self.registry.note_device(self.kernel_user, dev)
            except Exception as exc:  # noqa: BLE001
                self._say(f"registry note failed: {type(exc).__name__}")
            if dev.get("online") and dev.get("kind") == "phone":
                self._maybe_refresh_capabilities(device_id, dev)
        # devices that vanished from the list are offline (stale map kept)
        with self._lock:
            known = set(self._devices)
        for device_id in known - seen:
            self.registry.mark_offline(self.kernel_user, device_id)

    def _maybe_refresh_capabilities(self, device_id: str, dev: dict) -> None:
        if dev.get("capabilities") or dev.get("screens"):
            return  # embedded payload already ingested by note_device
        with self._lock:
            if device_id in self._cap_requested:
                return
            self._cap_requested.add(device_id)
        threading.Thread(target=self._refresh_capabilities,
                         args=(device_id,), daemon=True).start()

    def _refresh_capabilities(self, device_id: str) -> None:
        try:
            body = self.call_device(device_id, "capabilities", {},
                                    timeout=20)
        except capabilities.DeviceError as exc:
            self._say(f"capabilities refresh {device_id}: {exc.code}")
            if exc.code in ("unknown_action", "unknown_call"):
                # older phone without the contract: keep presence only
                with self._lock:
                    self._cap_requested.add(device_id)
                return
            # transient (phone raced offline): allow one retry shortly
            with self._lock:
                self._cap_requested.discard(device_id)
            time.sleep(3)
            dev = self._devices.get(device_id) or {}
            if dev.get("online"):
                self._maybe_refresh_capabilities(device_id, dev)
            return
        payload = body if isinstance(body, dict) else {}
        if isinstance(payload.get("data"), dict) and \
                "capabilities" not in payload:
            payload = payload["data"]
        dev = self._devices.get(device_id) or {}
        rec = self.registry.update_from_payload(
            self.kernel_user, device_id, payload,
            name=str(dev.get("name") or ""),
            kind=str(dev.get("kind") or "phone"), online=True,
            source="capabilities_call")
        self._say(f"capabilities {device_id}: "
                  f"{len(rec.get('capabilities') or [])} tools, "
                  f"{len(rec.get('screens') or [])} screens")
        audit.audit(self.kernel_user, "hub.capabilities",
                    {"device": device_id,
                     "tools": [c["id"] for c in rec.get("capabilities") or []]})

    # -- brain-initiated calls ---------------------------------------------------
    def call_device(self, device_id: str, action: str, args: dict,
                    timeout: float = capabilities.DEVICE_CALL_TIMEOUT_S) -> dict:
        """One brain->phone hub call. Returns the result body (dict).
        Raises capabilities.DeviceError with an honest Arabic reason."""
        if not self._connected and self.ws is None:
            raise capabilities.DeviceError(
                "phone_offline", "الموبايل مش متصل دلوقتي.")
        call_id = "brain-" + uuid.uuid4().hex[:16]
        waiter = {"event": threading.Event(), "frame": None,
                  "device_id": device_id, "action": action,
                  "created": time.time()}
        with self._lock:
            self._pending_calls[call_id] = waiter
        sent = self._send({"type": "call", "id": call_id, "to": device_id,
                           "action": action, "args": args or {}})
        if not sent:
            with self._lock:
                self._pending_calls.pop(call_id, None)
            raise capabilities.DeviceError(
                "phone_offline", "الموبايل مش متصل دلوقتي.")
        if not waiter["event"].wait(timeout):
            with self._lock:
                self._pending_calls.pop(call_id, None)
            raise capabilities.DeviceError(
                "timeout", "الموبايل ما ردش في الوقت المناسب، "
                           "فمش متأكد إن الإجراء اتنفذ.")
        frame = waiter["frame"] or {}
        if frame.get("type") == "error":
            code = str(frame.get("code") or "failed")
            if code == "device_offline":
                self.registry.mark_offline(self.kernel_user, device_id)
                raise capabilities.DeviceError(
                    "phone_offline", "الموبايل مش متصل دلوقتي.")
            raise capabilities.DeviceError(
                code, str(frame.get("message") or "الموبايل رفض الطلب."))
        if not frame.get("ok"):
            body = frame.get("body") if isinstance(frame.get("body"), dict) else {}
            raise capabilities.DeviceError(
                str(frame.get("error") or "failed"),
                str(body.get("error_ar") or frame.get("message")
                    or "الموبايل ما قدرش ينفذ الطلب."))
        body = frame.get("body")
        return body if isinstance(body, dict) else {"data": body}

    def _resolve_pending(self, call_id: str, frame: dict) -> bool:
        with self._lock:
            waiter = self._pending_calls.pop(call_id, None)
        if waiter is None:
            return False
        waiter["frame"] = frame
        waiter["event"].set()
        return True

    def _on_outbound_result(self, frame: dict) -> None:
        call_id = str(frame.get("id") or "")
        if not self._resolve_pending(call_id, frame):
            self._say(f"result for unknown outbound call {call_id[:24]}")

    def _on_outbound_event(self, frame: dict) -> None:
        # progress on a brain-initiated call: the tools funnel already
        # streams tool/tool_result to the asking phone; phone-side
        # progress needs no relaying. Unknown-call events are noise.
        return

    def _on_outbound_error(self, frame: dict) -> bool:
        call_id = str(frame.get("id") or "")
        if call_id:
            return self._resolve_pending(call_id, frame)
        return False

    def _fail_all_pending(self, code: str, message_ar: str) -> None:
        with self._lock:
            pending = list(self._pending_calls.items())
            self._pending_calls.clear()
        for _cid, waiter in pending:
            waiter["frame"] = {"type": "error", "code": code,
                               "message": message_ar}
            waiter["event"].set()

    def _current_turn_id(self, ctx: SessionContext) -> str:
        with self._lock:
            for run in self._runs.values():
                if run.ctx.user_id == ctx.user_id and \
                        run.ctx.session_id == ctx.session_id:
                    return run.turn_id or ""
        return ""

    def invoke_device_tool(self, ctx: SessionContext, device_id: str,
                           tool_id: str, args: dict,
                           approved_card_id: str = "") -> dict:
        """Send call{device_tool}; return the phone's data payload.
        Gated tools reach here only after the gate claim (card
        executor); the approved_card_id travels for phone-side audit."""
        body = self.call_device(device_id, "device_tool", {
            "tool_id": tool_id, "args": dict(args or {}),
            "turn_id": self._current_turn_id(ctx),
            **({"approval_id": approved_card_id} if approved_card_id else {}),
        })
        if isinstance(body, dict) and body.get("ok") is False:
            raise capabilities.DeviceError(
                "device_tool_failed",
                str(body.get("error_ar") or "الموبايل ما قدرش ينفذ الطلب."))
        if isinstance(body, dict) and "data" in body:
            return body.get("data")
        return body

    def invoke_open_screen(self, ctx: SessionContext, device_id: str,
                           screen: dict) -> dict:
        body = self.call_device(device_id, "open_screen", {
            "screen_id": screen.get("id", ""),
            "deep_link": screen.get("deep_link", ""),
            "turn_id": self._current_turn_id(ctx),
        })
        if isinstance(body, dict) and body.get("ok") is False:
            raise capabilities.DeviceError(
                "open_screen_failed",
                str(body.get("error_ar") or "الموبايل ما قدرش يفتح الشاشة."))
        if isinstance(body, dict) and "data" in body:
            return body.get("data")
        return body

    # -- cross-process device request queue -------------------------------------
    def _watch_device_queue(self) -> None:
        ws = self.ws
        while not self._stop.is_set() and self.ws is ws and ws is not None:
            try:
                req = capabilities.claim_next_request(self.data_dir)
                if req is None:
                    time.sleep(0.5)
                    continue
                self._execute_queued(req)
            except Exception as exc:  # noqa: BLE001
                self._say(f"device queue: {type(exc).__name__}")
                time.sleep(0.5)

    def _execute_queued(self, req: dict) -> None:
        ctx = SessionContext(user_id=str(req.get("user_id") or ""),
                             session_id=str(req.get("session_id") or "hub-queue"))
        try:
            if ctx.user_id != self.kernel_user:
                raise capabilities.DeviceError(
                    "isolation", "طلب جهاز لمستخدم تاني اترفض.")
            if req.get("kind") == "open_screen":
                screen = req.get("screen") or {}
                data = self.invoke_open_screen(
                    ctx, str(req.get("device_id") or ""), screen)
                capabilities.finish_request(
                    req["id"], True, {"data": data}, self.data_dir)
                return
            # device_tool: gated executions arrive only with a claimed
            # approved card (the claiming executor enqueued them)
            data = self.invoke_device_tool(
                ctx, str(req.get("device_id") or ""),
                str(req.get("tool_id") or ""), req.get("args") or {},
                approved_card_id=str(req.get("card_id") or ""))
            capabilities.finish_request(
                req["id"], True, {"data": data}, self.data_dir)
        except capabilities.DeviceError as exc:
            capabilities.finish_request(
                req["id"], False,
                {"error": exc.code, "reply": exc.message_ar}, self.data_dir)
        except Exception as exc:  # noqa: BLE001
            capabilities.finish_request(
                req["id"], False,
                {"error": "device_tool_failed",
                 "reply": f"التنفيذ على الموبايل فشل: {type(exc).__name__}"},
                self.data_dir)

    def _ping_loop(self) -> None:
        ws = self.ws
        while not self._stop.is_set() and self.ws is ws and ws is not None:
            time.sleep(25)
            try:
                ws.ping()
                ws.send_json({"type": "ping"})
            except Exception:  # noqa: BLE001
                return

    # -- calls ------------------------------------------------------------------
    def _on_call(self, frame: dict) -> None:
        call_id = str(frame.get("id") or "")
        action = str(frame.get("action") or "")
        args = frame.get("args") if isinstance(frame.get("args"), dict) else {}
        sender = (frame.get("from") or {}).get("id", "")
        if not call_id:
            return
        try:
            if action == "info":
                self._result(call_id, {
                    "name": DEVICE_NAME, "os": "Linux (Wanees server)",
                    "model": "merged kernel (nanoMuse loop + Hermes)",
                    "app": "wanees-kernel-1", "sandbox": "ready",
                    "screen": False, "actions": ACTIONS,
                    "note": "The brain on the owner's server: tasks run "
                            "with the kernel's tools and approval gates; "
                            "shell and files execute in the server "
                            "workspace, never on the phone."})
            elif action == "task":
                self._on_task(call_id, sender, args)
            elif action == "task.status":
                self._on_status(call_id, sender, args)
            elif action == "approve":
                self._on_approve(call_id, sender, args)
            elif action == "stop":
                self._on_stop(call_id, sender, args)
            elif action == "capabilities":
                self._on_capabilities(call_id, sender, args)
            elif action in ("shell", "files"):
                self._on_exec(call_id, sender, args, action)
            else:
                self._fail(call_id, "unknown_action",
                           f"the Wanees brain does not do '{action}'")
        except Exception as exc:  # noqa: BLE001 — one bad call never kills the socket
            self._say(f"call {action} failed: {type(exc).__name__}: {str(exc)[:160]}")
            self._fail(call_id, "failed", "حصلت مشكلة وأنا بنفّذ الطلب.")

    def _on_capabilities(self, call_id: str, sender: str, args: dict) -> None:
        """A phone may push its map (args carry capabilities/screens) or
        ask what the brain currently knows about it."""
        if args.get("capabilities") or args.get("screens"):
            dev = self._devices.get(sender) or {}
            rec = self.registry.update_from_payload(
                self.kernel_user, sender, args,
                name=str(dev.get("name") or ""),
                kind=str(dev.get("kind") or "phone"), online=True,
                source="capabilities_push")
            self._result(call_id, {
                "ok": True, "device_id": sender,
                "tools": len(rec.get("capabilities") or []),
                "screens": len(rec.get("screens") or [])})
            return
        self._result(call_id, self.registry.details(self.kernel_user,
                                                      sender or None))

    # -- cloud execution (Slice 1.8): shell + files run here, not on the phone --

    def _on_exec(self, call_id: str, sender: str, args: dict, kind: str) -> None:
        """A phone's shell/files call: register an exec run (so approve
        and stop find it) and execute server-side in hub_exec."""
        with self._lock:
            exec_runs = [r for r in self._runs.values()
                         if r.conversation.startswith("exec-")]
            if len(exec_runs) >= 8:
                self._fail(call_id, "busy",
                           "في تنفيذات كتير شغالة دلوقتي — جرّب كمان شوية.")
                return
            ctx = self._ctx_for("exec")
            run = _Run(call_id, sender, f"exec-{sender or 'unknown'}",
                       "", ctx.session_id, ctx)
            self._runs[call_id] = run

        def emit(body: dict) -> None:
            run.events.append(body)
            if len(run.events) > 40:
                run.events = run.events[-40:]
            self._event(run.call_id, body)

        run.handle = _RunHandle(emit)
        audit.audit(ctx.user_id, "hub.exec.start",
                    {"call": call_id, "kind": kind, "from": sender})

        def work() -> None:
            try:
                if kind == "shell":
                    hub_exec.run_shell(self, run, args)
                else:
                    hub_exec.run_files(self, run, args)
            except Exception as exc:  # noqa: BLE001 — one bad call never kills the socket
                self._say(f"exec {kind} failed: {type(exc).__name__}: {str(exc)[:160]}")
                self._fail(call_id, "failed", "حصلت مشكلة وأنا بنفّذ الطلب.")
            finally:
                with self._lock:
                    self._runs.pop(call_id, None)
                audit.audit(ctx.user_id, "hub.exec.done",
                            {"call": call_id, "kind": kind})

        run.thread = threading.Thread(target=work, daemon=True)
        run.thread.start()

    def _ensure_capabilities(self, sender: str) -> None:
        """Before a phone task runs, make sure the brain knows that
        phone's map (synchronous refresh when the phone announces the
        capabilities action and the registry is still empty for it)."""
        if not sender or sender == DEVICE_ID:
            return
        rec = self.registry.device(self.kernel_user, sender)
        if rec and (rec.get("capabilities") or rec.get("screens")):
            return
        dev = self._devices.get(sender) or {}
        actions = dev.get("actions") or []
        if dev.get("kind") != "phone" and "capabilities" not in actions:
            return
        if "capabilities" not in actions and "device_tool" not in actions:
            return
        with self._lock:
            if sender in self._cap_requested and rec is not None:
                return
            self._cap_requested.add(sender)
        self._refresh_capabilities(sender)

    # -- task engine --------------------------------------------------------------
    def _ctx_for(self, conversation: str) -> SessionContext:
        session = ("hub-" + conversation)[:80]
        return SessionContext(user_id=self.kernel_user, session_id=session)

    def _on_task(self, call_id: str, sender: str, args: dict) -> None:
        text = str(args.get("text") or "").strip()
        if not text:
            self._fail(call_id, "usage", "text is required")
            return
        conversation = str(args.get("conversation") or "").strip() \
            or f"from-{sender or 'unknown'}"
        turn_id = str(args.get("turn_id") or "").strip()
        persistent = bool(turn_id)

        if persistent:
            existing = self.journal.get_turn(conversation, turn_id)
            if existing is not None:
                self._answer_stored(call_id, existing)
                return
            binding = self.journal.binding(conversation)
            if binding is None:
                if not args.get("new_conversation"):
                    self._fail(call_id, "context_lost",
                               "The remote conversation no longer exists")
                    return
                ctx0 = self._ctx_for(conversation)
                self.journal.bind(conversation, ctx0.session_id, sender)

        with self._lock:
            if conversation in self._by_conversation:
                self._fail(call_id, "busy",
                           "في مهمة شغالة دلوقتي في نفس المحادثة — استنى تخلص أو وقّفها.")
                return
            if len(self._runs) >= MAX_CONCURRENT_RUNS:
                self._fail(call_id, "busy",
                           "في مهام كتير شغالة دلوقتي — جرّب كمان شوية.")
                return
            ctx = self._ctx_for(conversation)
            run = _Run(call_id, sender, conversation, turn_id,
                       ctx.session_id, ctx)
            self._runs[call_id] = run
            self._by_conversation[conversation] = call_id

        if persistent:
            self.journal.put_turn(conversation, turn_id, {
                "state": "accepted", "text": "", "error": "", "message": "",
                "events": [], "approvals": [], "call_id": call_id,
                "sender": sender,
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "finished_at": ""})
            self._event(call_id, {"stage": "accepted", "turn_id": turn_id})
        run.thread = threading.Thread(target=self._run_task,
                                      args=(run, text), daemon=True)
        run.thread.start()

    def _answer_stored(self, call_id: str, rec: dict) -> None:
        state = rec.get("state", "unknown")
        if state == "completed":
            self._result(call_id, {"text": rec.get("text", ""),
                                   "state": "completed", "status": "completed"})
        elif state in ("accepted", "running"):
            self._result(call_id, {"state": "accepted",
                                   "events": rec.get("events", [])[-20:],
                                   "approvals": rec.get("approvals", [])})
        else:
            self._fail(call_id, rec.get("error") or state,
                       rec.get("message") or "المهمة ما كملتش.")

    def _run_task(self, run: _Run, text: str) -> None:
        ctx = run.ctx
        audit.audit(ctx.user_id, "hub.task.start",
                    {"call": run.call_id, "conversation": run.conversation,
                     "text": text[:200]})

        def emit(body: dict) -> None:
            run.events.append(body)
            if len(run.events) > 40:
                run.events = run.events[-40:]
            self._event(run.call_id, body)

        run.handle = register_run(ctx.user_id, ctx.session_id, emit)
        emit({"stage": "thinking", "session": run.session})
        # Slice 3.5: the brain must know the asking phone's map before
        # routing (capability questions + device tools read it).
        self._ensure_capabilities(run.sender_id)
        pending_before = {c["id"] for c in gate.list_pending(ctx.user_id)}
        try:
            out = self.loop.turn(ctx, text)
            reply = str(out.get("reply") or "")
        except Exception as exc:  # noqa: BLE001 — loop.turn guards itself; belt & braces
            self._say(f"turn crashed: {type(exc).__name__}: {str(exc)[:160]}")
            reply = "حصلت مشكلة وأنا بشتغل على طلبك — هحاول تاني لو قلتلي."
        finally:
            unregister_run(ctx.user_id, ctx.session_id)

        if run.handle is not None and run.handle.cancel.is_set():
            self._finish_run(run, "cancelled", "", "cancelled",
                             "اتوقفت المهمة.")
            self._fail(run.call_id, "cancelled", "اتوقفت المهمة.")
            return

        # cards parked by this turn: announce, wait, execute, report
        new_cards = [c for c in gate.list_pending(ctx.user_id)
                     if c["id"] not in pending_before
                     and c.get("session_id") == ctx.session_id]
        outcomes: list[str] = []
        for card in new_cards:
            outcome = self._await_card(run, card, emit)
            if outcome:
                outcomes.append(outcome)
            if run.handle is not None and run.handle.cancel.is_set():
                self._finish_run(run, "cancelled", "", "cancelled",
                                 "اتوقفت المهمة.")
                self._fail(run.call_id, "cancelled", "اتوقفت المهمة.")
                return

        if new_cards:
            # plain-Arabic surface: the kernel's parked_reply names raw
            # actions; the phone gets the previews + outcomes instead
            lines = []
            for card in new_cards:
                preview, _, _ = card_preview_ar(card)
                lines.append(preview)
            final = "مستني موافقتك:\n" + "\n".join("• " + p for p in lines)
            if outcomes:
                final += "\n\n" + "\n".join(outcomes)
        else:
            final = reply
        final = final[:TEXT_CAP]
        emit({"stage": "text", "text": final, "interim": False})
        self._finish_run(run, "completed", final, "", "")
        self._result(run.call_id, {
            "text": final, "conversation": run.conversation,
            "session": run.session, "device": DEVICE_ID,
            "status": "completed", "state": "completed",
            **({"turn_id": run.turn_id} if run.turn_id else {})})

    def _await_card(self, run: _Run, card: dict, emit) -> str:
        """Announce one parked card on the call, wait for the decision,
        execute if approved. Returns an Arabic outcome line."""
        from . import card_execution

        card_id = card["id"]
        preview, risk, grant_key = card_preview_ar(card)
        with self._lock:
            self._relayed[card_id] = run.call_id
            self._announced[card_id] = {"via": "call", "call_id": run.call_id,
                                        "result_sent": False}
            run.cards[card_id] = {"preview": preview}
        emit({"stage": "approval", "approval_id": card_id,
              "preview": preview, "risk": risk,
              "reason": str(card.get("reason") or "")[:300],
              "device": DEVICE_NAME, "timeout": _card_remaining_s(card),
              "grant_key": grant_key})
        emit({"stage": "text", "interim": True,
              "text": f"مستني موافقتك: {preview}"})

        deadline = min(time.time() + _card_remaining_s(card),
                       run.started + APPROVAL_WAIT_CAP_S)
        decided = None
        while time.time() < deadline:
            if run.handle is not None and run.handle.cancel.is_set():
                return ""
            current = gate.get_card(card_id) or {}
            if current.get("status") != "pending":
                decided = current
                break
            time.sleep(0.5)
        if decided is None:
            current = gate.get_card(card_id) or {}
            if current.get("status") == "pending":
                # still undecided at the wait cap: the card stays live in
                # the gate; the watcher pushes the outcome when decided
                self._push_card(current)
                return ("لسه مستني موافقتك على الكارت — "
                        "هيوصلك على الموبايل وتقدر توافق أو ترفض.")
            decided = current

        status = decided.get("status")
        detail = ""
        if status == "approved":
            try:
                out = card_execution.execute_card(run.ctx, card_id)
                detail = str(out.get("detail") or "")
                if out.get("status") == "blocked":
                    fresh = gate.get_card(card_id) or {}
                    detail = str(fresh.get("execution_summary") or detail)
            except PermissionError:
                detail = "التنفيذ اترفض لأسباب أمان."
            except Exception as exc:  # noqa: BLE001
                detail = f"التنفيذ فشل: {type(exc).__name__}"
            emit({"stage": "approval_result", "approval_id": card_id,
                  "status": "approved", "detail": detail[:500]})
            self._mark_result_sent(card_id)
            return f"وافقت ✔ {detail}".strip()
        emit({"stage": "approval_result", "approval_id": card_id,
              "status": status if status in ("denied", "expired") else "denied",
              "detail": ""})
        self._mark_result_sent(card_id)
        if status == "denied":
            return "رفضت، فمفيش حاجة اتنفذت."
        if status == "expired":
            return "الكارت انتهت صلاحيته من غير قرار، فمفيش حاجة اتنفذت."
        return "الكارت اترفض لأسباب أمان، فمفيش حاجة اتنفذت."

    def _mark_result_sent(self, card_id: str) -> None:
        with self._lock:
            info = self._announced.get(card_id)
            if info is not None:
                info["result_sent"] = True

    def _finish_run(self, run: _Run, state: str, text: str,
                    error: str, message: str) -> None:
        run.state = state
        with self._lock:
            self._runs.pop(run.call_id, None)
            if self._by_conversation.get(run.conversation) == run.call_id:
                self._by_conversation.pop(run.conversation, None)
        if run.turn_id:
            approvals = []
            for cid, info in run.cards.items():
                card = gate.get_card(cid) or {}
                if card.get("status") == "pending":
                    approvals.append({"approval_id": cid,
                                      "preview": info.get("preview", ""),
                                      "timeout": _card_remaining_s(card)})
            self.journal.put_turn(run.conversation, run.turn_id, {
                "state": state, "text": text, "error": error,
                "message": message, "events": run.events[-20:],
                "approvals": approvals, "call_id": run.call_id,
                "sender": run.sender_id,
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                            time.gmtime(run.started)),
                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                             time.gmtime())})
        audit.audit(run.ctx.user_id, "hub.task.done",
                    {"call": run.call_id, "state": state})

    # -- status / stop / approve --------------------------------------------------
    def _on_status(self, call_id: str, sender: str, args: dict) -> None:
        conversation = str(args.get("conversation") or "").strip() \
            or f"from-{sender or 'unknown'}"
        turn_id = str(args.get("turn_id") or "").strip()
        with self._lock:
            live_id = self._by_conversation.get(conversation)
            live = self._runs.get(live_id) if live_id else None
        if live is not None and (not turn_id or live.turn_id == turn_id):
            approvals = []
            for cid, info in live.cards.items():
                card = gate.get_card(cid) or {}
                if card.get("status") == "pending":
                    approvals.append({"approval_id": cid,
                                      "preview": info.get("preview", ""),
                                      "timeout": _card_remaining_s(card)})
            self._result(call_id, {"state": "accepted",
                                   "events": live.events[-20:],
                                   "approvals": approvals})
            return
        rec = (self.journal.get_turn(conversation, turn_id) if turn_id
               else self.journal.latest_turn(conversation))
        if rec is None:
            self._result(call_id, {"state": "unknown"})
            return
        state = rec.get("state", "unknown")
        body: dict = {"state": state}
        if state == "completed":
            body["text"] = rec.get("text", "")
        elif state in ("failed", "cancelled", "interrupted"):
            body["error"] = rec.get("error") or state
            body["message"] = rec.get("message") or ""
        elif state in ("accepted", "running"):
            body["state"] = "accepted"
            body["events"] = rec.get("events", [])[-20:]
            body["approvals"] = rec.get("approvals", [])
        self._result(call_id, body)

    def _on_stop(self, call_id: str, sender: str, args: dict) -> None:
        target_call = str(args.get("call") or "").strip()
        conversation = str(args.get("conversation") or "").strip()
        turn_id = str(args.get("turn_id") or "").strip()
        run = None
        with self._lock:
            if target_call:
                run = self._runs.get(target_call)
            if run is None and conversation:
                cid = self._by_conversation.get(conversation)
                run = self._runs.get(cid) if cid else None
            if run is None and turn_id:
                for r in self._runs.values():
                    if r.turn_id == turn_id:
                        run = r
                        break
            if run is None and not (target_call or conversation or turn_id):
                cid = self._by_conversation.get(f"from-{sender or 'unknown'}")
                run = self._runs.get(cid) if cid else None
        # only the device that asked for a task may stop it
        if run is None or run.sender_id != sender or run.state != "running":
            self._result(call_id, {"stopped": False})
            return
        if run.handle is not None:
            run.handle.cancel.set()
        self._result(call_id, {"stopped": True})
        audit.audit(run.ctx.user_id, "hub.task.stop", {"call": run.call_id})

    def _on_approve(self, call_id: str, sender: str, args: dict) -> None:
        card_id = str(args.get("approval_id") or "").strip()
        if not card_id:
            self._fail(call_id, "usage", "approval_id is required")
            return
        allow = bool(args.get("allow"))
        with self._lock:
            relayed_call = self._relayed.get(card_id)
            pushed = card_id in self._pushed
            run = self._runs.get(relayed_call) if relayed_call else None
        # a device may approve only cards of its own runs sent to it,
        # plus any_device cards pushed to the account's phones
        if relayed_call is not None:
            if run is None or run.sender_id != sender:
                self._result(call_id, {"ok": False, "approval_id": card_id})
                return
        elif not pushed:
            self._result(call_id, {"ok": False, "approval_id": card_id})
            return
        card = gate.get_card(card_id)
        if card is None or card.get("user_id") != self.kernel_user:
            self._result(call_id, {"ok": False, "approval_id": card_id})
            return
        try:
            decided = gate.decide(card_id,
                                  "approved" if allow else "denied",
                                  self.kernel_user)
        except (KeyError, PermissionError, ValueError):
            self._result(call_id, {"ok": False, "approval_id": card_id})
            return
        status = decided.get("status")
        mapped = {"approved": "approved", "denied": "denied",
                  "expired": "expired"}.get(status, "denied")
        self._result(call_id, {"ok": True, "approval_id": card_id,
                               "status": mapped})
        audit.audit(self.kernel_user, "hub.card.decided",
                    {"card": card_id, "status": mapped, "by": sender})
        if pushed and relayed_call is None and status == "approved":
            threading.Thread(target=self._execute_pushed,
                             args=(card_id,), daemon=True).start()
        elif pushed and relayed_call is None:
            self._push_result(card_id, mapped, "")

    def _execute_pushed(self, card_id: str) -> None:
        from . import card_execution

        card = gate.get_card(card_id) or {}
        ctx = SessionContext(user_id=self.kernel_user,
                             session_id=str(card.get("session_id") or "hub-push"))
        detail = ""
        try:
            out = card_execution.execute_card(ctx, card_id)
            detail = str(out.get("detail") or "")
            if out.get("status") == "blocked":
                fresh = gate.get_card(card_id) or {}
                detail = str(fresh.get("execution_summary") or detail)
        except Exception as exc:  # noqa: BLE001
            detail = f"التنفيذ فشل: {type(exc).__name__}"
        self._push_result(card_id, "approved", detail)

    # -- card watcher: pushes + cross-door results --------------------------------
    def _push_card(self, card: dict) -> None:
        if "event_push" not in self.features:
            return
        card_id = card["id"]
        with self._lock:
            if card_id in self._pushed:
                return
            self._pushed.add(card_id)
            self._announced.setdefault(card_id, {"via": "push",
                                                 "call_id": "",
                                                 "result_sent": False})
        preview, _risk, _gk = card_preview_ar(card)
        self._send({"type": "event", "to": "*", "body": {
            "stage": "approval", "approval_id": card_id,
            "preview": preview, "reason": str(card.get("reason") or "")[:300],
            "app": DEVICE_NAME, "device": DEVICE_NAME,
            "task": {"id": str(card.get("session_id") or ""), "title": preview[:80]},
            "chat": str(card.get("session_id") or ""),
            "scopes": ["once"], "timeout": _card_remaining_s(card),
            "any_device": True}})

    def _push_result(self, card_id: str, status: str, detail: str) -> None:
        with self._lock:
            info = self._announced.get(card_id)
            if info is not None and info.get("result_sent"):
                return
            if info is not None:
                info["result_sent"] = True
        if "event_push" in self.features:
            self._send({"type": "event", "to": "*", "body": {
                "stage": "approval_result", "approval_id": card_id,
                "status": status, "detail": detail[:500],
                "by": {"id": DEVICE_ID, "name": DEVICE_NAME}}})

    def _watch_cards(self) -> None:
        ws = self.ws
        while not self._stop.is_set() and self.ws is ws and ws is not None:
            try:
                self._watch_once()
            except Exception as exc:  # noqa: BLE001
                self._say(f"card watcher: {type(exc).__name__}")
            time.sleep(2)

    def _watch_once(self) -> None:
        pending = gate.list_pending(self.kernel_user)
        pending_ids = {c["id"] for c in pending}
        with self._lock:
            live_calls = set(self._runs)
            relayed = dict(self._relayed)
            announced = {k: dict(v) for k, v in self._announced.items()}
        # announce cards not owned by a live hub run (WhatsApp/scheduled/
        # dashboard cards, and hub cards whose run already ended)
        for card in pending:
            cid = card["id"]
            owner_call = relayed.get(cid)
            if owner_call is not None and owner_call in live_calls:
                continue                      # the run's wait loop owns it
            if cid in announced and announced[cid].get("via") == "push":
                continue
            self._push_card(card)
        # report decisions made on other doors for announced cards
        for cid, info in announced.items():
            if info.get("result_sent") or cid in pending_ids:
                continue
            card = gate.get_card(cid)
            if card is None:
                continue
            status = card.get("status")
            if status == "pending":
                continue
            owner_call = relayed.get(cid)
            if owner_call is not None and owner_call in live_calls:
                continue                      # wait loop emits on the call
            mapped = {"approved": "approved", "denied": "denied",
                      "expired": "expired"}.get(status, "denied")
            detail = str(card.get("execution_summary") or "")
            self._push_result(cid, mapped, detail)
        # prune registries: terminal cards with their result sent need
        # no further watching (keeps the dicts bounded over months)
        with self._lock:
            done = [cid for cid, info in self._announced.items()
                    if info.get("result_sent")
                    and (gate.get_card(cid) or {}).get("status")
                    not in (None, "pending")]
            for cid in done:
                self._announced.pop(cid, None)
                self._relayed.pop(cid, None)
                self._pushed.discard(cid)


# --------------------------------------------------------------------------
# brain key provisioning (standing key via the code flow; dev-log sender)
# --------------------------------------------------------------------------
def _http_json(method: str, url: str, body: dict | None = None,
               headers: dict | None = None, proxy: str = "",
               timeout: float = 30.0) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "wanees-kernel-hub/1")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler(
            {"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw) if raw.strip() else {}
        except Exception:  # noqa: BLE001
            return e.code, {}


def provision_brain_key(base: str, relay_log: Path, email: str = OWNER_EMAIL,
                        proxy: str = "", log=print) -> str:
    """Mint the brain's standing key on the owner's account.

    Hub routing is per-account, so the brain key must belong to the
    owner's account for the owner's phone to pair with it (a separate
    service account could not see the phone). The key is bound to
    device ``wanees-brain-01``/computer at verify time and is revocable
    via sign-out. Codes come from the relay's dev-log sender.
    """
    status, _ = _http_json("POST", f"{base}/v1/auth/code",
                           {"identifier": email}, proxy=proxy)
    if status not in (200, 204):
        raise RuntimeError(f"auth/code -> {status}")
    code = None
    for _ in range(20):
        time.sleep(0.5)
        try:
            lines = relay_log.read_text(errors="ignore").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            m = re.search(r"verification code for .*\(email\): (\d{6})", line)
            if m:
                code = m.group(1)
                break
        if code:
            break
    if not code:
        raise RuntimeError("sign-in code not found in relay log")
    status, body = _http_json("POST", f"{base}/v1/auth/verify", {
        "identifier": email, "code": code, "device": "Wanees Brain",
        "device_id": DEVICE_ID, "device_kind": "computer"}, proxy=proxy)
    key = str(body.get("api_key") or "")
    if status != 200 or not key.startswith("nm_"):
        raise RuntimeError(f"auth/verify -> {status} (no key issued)")
    acct = body.get("account") or {}
    log(f"[hub] brain key provisioned: prefix={key[:10]}... "
        f"account={str(acct.get('id'))[:8]}...", flush=True)
    return key
