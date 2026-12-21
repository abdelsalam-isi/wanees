"""Gemini Live voice provider (§D-e wiring, owner chose Gemini 1 Dec 2026).

Stdlib-only WebSocket client for the Gemini Live API
(``BidiGenerateContent``): HTTP Upgrade over TLS, masked client frames,
frame parsing with fragmentation / ping / pong / close, and HTTP-proxy
CONNECT when ``https_proxy`` is set (the VM egress path). No third-party
packages, no pip installs.

Key handling (hard rules):
- The key is read from the environment only — ``GEMINI_API_KEY`` first,
  then ``GOOGLE_API_KEY``, then ``GOOGLE_GENAI_API_KEY`` (first set wins).
- The key VALUE is never printed, logged, returned, or written anywhere.
  Only the env-var NAME is ever reported. The WebSocket URL (which carries
  the key as a query parameter) is never included in errors or logs; every
  error string is scrubbed of the key value before it leaves this module.
- Fail closed: with no key configured every call returns
  ``status="unavailable"`` with the owner instruction below, and no network
  connection is attempted.

Wire shapes (Gemini Live docs, verified 2026-12-01):
- First message: ``{"setup": {"model": "models/<model>",
  "responseModalities": ["AUDIO"], "systemInstruction": {...},
  "inputAudioTranscription": {}, "outputAudioTranscription": {}}}``;
  the server replies ``{"setupComplete": {}}``. Some deployments nest
  ``responseModalities`` under ``generationConfig`` instead — ``connect``
  tries the flat shape first and retries once with the nested shape only
  when the server explicitly rejects the setup (never on auth /
  model-not-found / timeout, which are reported as-is).
- Text input: ``{"realtimeInput": {"text": ...}}`` (with a one-time
  ``clientContent`` retry if a text turn comes back empty).
- Audio input: ``{"realtimeInput": {"audio": {"data": <b64>,
  "mimeType": "audio/pcm;rate=16000"}}}`` in ~200 ms chunks, followed by
  trailing silence + ``audioStreamEnd`` so the server VAD endpoints.
- Audio output: ``serverContent.modelTurn.parts[].inlineData.data``
  (PCM 24 kHz mono 16-bit); transcripts in
  ``serverContent.inputTranscription`` / ``outputTranscription``;
  ``serverContent.turnComplete`` ends the turn.

Model: env ``WANEES_GEMINI_LIVE_MODEL``, default ``gemini-3.8-live``.
``voice_turn`` falls back to ``gemini-live-2.5-flash-preview`` then
``gemini-2.0-flash-live-001`` ONLY when the server reports the model as
not found; the model that actually answered is recorded in the result.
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
import time
import wave
from pathlib import Path
from urllib.parse import unquote, urlparse

KEY_ENV_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_API_KEY")
MODEL_ENV = "WANEES_GEMINI_LIVE_MODEL"
DEFAULT_MODEL = "gemini-3.8-live"
FALLBACK_MODELS = ("gemini-live-2.5-flash-preview", "gemini-2.0-flash-live-001")

OWNER_KEY_INSTRUCTION = (
    "Gemini voice was chosen by the owner (1 Dec 2026) but no Gemini API "
    "key is configured. Owner action: open Google AI Studio "
    "(aistudio.google.com) -> Get API key -> create a free API key, then "
    "set GEMINI_API_KEY=<that key> in merge-next/.env (the coordinator "
    "wires it into the service environment). Never paste the key into "
    "chat or logs.")

DEFAULT_SYSTEM_INSTRUCTION = (
    "انت ونيس، مساعد صوتي ذكي. رد بالعربية المصرية بجمل قصيرة وواضحة "
    "ومفيدة، من غير إطالة.")

INPUT_SAMPLE_RATE = 16000   # PCM16 mono in
OUTPUT_SAMPLE_RATE = 24000  # PCM16 mono out

_HOST = "generativelanguage.googleapis.com"
_PATH = ("/ws/google.ai.generativelanguage.v1beta."
         "GenerativeService.BidiGenerateContent")
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BIN = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA

_MAX_FRAME_PAYLOAD = 65536  # fragment larger sends into continuation frames


# --------------------------------------------------------------------------
# Key / model resolution (names only ever leave this section)
# --------------------------------------------------------------------------

def _key() -> tuple[str | None, str]:
    """(env_name, value) of the first set key env var, else (None, '')."""
    for name in KEY_ENV_NAMES:
        value = os.environ.get(name)
        if value:
            return name, value
    return None, ""


def resolve_model(model: str | None = None) -> str:
    return model or os.environ.get(MODEL_ENV) or DEFAULT_MODEL


def key_status() -> dict:
    """{"configured": bool, "env_name": name|None, "model": str}.

    Never includes the key value."""
    name, _ = _key()
    return {"configured": name is not None, "env_name": name,
            "model": resolve_model()}


def _scrub(text: str, key: str = "") -> str:
    """Strip any key material from an error/log string."""
    out = text or ""
    if key:
        out = out.replace(key, "<redacted>")
    out = re.sub(r"key=[^&\s\"']+", "key=<redacted>", out)
    return out


# --------------------------------------------------------------------------
# WebSocket frame codec (pure functions — unit-tested without network)
# --------------------------------------------------------------------------

def encode_frame(opcode: int, payload: bytes = b"", *, fin: bool = True,
                 mask_key: bytes | None = None) -> bytes:
    """Encode one WebSocket frame.

    ``mask_key=None`` -> random 4-byte mask (client behaviour, required
    for client->server frames). ``mask_key=b""`` -> unmasked frame
    (used by tests to build server-side frames). An explicit 4-byte
    ``mask_key`` gives deterministic output for tests."""
    payload = bytes(payload)
    b0 = (0x80 if fin else 0x00) | (opcode & 0x0F)
    if mask_key is None:
        mask_key = os.urandom(4)
    masked = len(mask_key) == 4
    mask_bit = 0x80 if masked else 0x00
    n = len(payload)
    if n < 126:
        header = struct.pack("!BB", b0, mask_bit | n)
    elif n <= 0xFFFF:
        header = struct.pack("!BBH", b0, mask_bit | 126, n)
    else:
        header = struct.pack("!BBQ", b0, mask_bit | 127, n)
    if not masked:
        return header + payload
    masked_payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return header + mask_key + masked_payload


class FrameParser:
    """Incremental WebSocket frame parser.

    ``feed(data)`` returns a list of complete items:
    ``{"opcode": int, "payload": bytes}`` — data messages (text/binary)
    are reassembled across continuation frames; control frames
    (close/ping/pong) are emitted immediately, even mid-message.
    Partial frames stay buffered until the rest arrives."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._frag_op: int | None = None
        self._frag = bytearray()

    def feed(self, data: bytes) -> list[dict]:
        self._buf.extend(data)
        out: list[dict] = []
        while True:
            frame = self._try_parse_one()
            if frame is None:
                break
            fin, opcode, payload = frame
            if opcode in (OP_CLOSE, OP_PING, OP_PONG):
                out.append({"opcode": opcode, "payload": payload})
            elif opcode == OP_CONT:
                self._frag.extend(payload)
                if fin:
                    out.append({"opcode": self._frag_op or OP_BIN,
                                "payload": bytes(self._frag)})
                    self._frag_op = None
                    self._frag = bytearray()
            else:  # OP_TEXT / OP_BIN
                if fin:
                    out.append({"opcode": opcode, "payload": payload})
                else:
                    self._frag_op = opcode
                    self._frag = bytearray(payload)
        return out

    def _try_parse_one(self) -> tuple[bool, int, bytes] | None:
        buf = self._buf
        if len(buf) < 2:
            return None
        b0, b1 = buf[0], buf[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        pos = 2
        if length == 126:
            if len(buf) < pos + 2:
                return None
            length = struct.unpack("!H", bytes(buf[pos:pos + 2]))[0]
            pos += 2
        elif length == 127:
            if len(buf) < pos + 8:
                return None
            length = struct.unpack("!Q", bytes(buf[pos:pos + 8]))[0]
            pos += 8
        mask_key = b""
        if masked:
            if len(buf) < pos + 4:
                return None
            mask_key = bytes(buf[pos:pos + 4])
            pos += 4
        if len(buf) < pos + length:
            return None
        payload = bytes(buf[pos:pos + length])
        del buf[:pos + length]
        if masked:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        return fin, opcode, payload


# --------------------------------------------------------------------------
# Error mapping
# --------------------------------------------------------------------------

class _WsError(Exception):
    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


def _map_error(text: str, code: int | None = None,
               status_str: str = "") -> str:
    low = (text or "").lower()
    st = (status_str or "").upper()
    if (code == 404 or st == "NOT_FOUND" or "not found" in low
            or "not_found" in low
            or ("model" in low and ("not supported" in low
                                    or "does not exist" in low
                                    or "unknown model" in low))):
        return "model_not_found"
    if (code in (401, 403) or st in ("UNAUTHENTICATED", "PERMISSION_DENIED")
            or "api key" in low or "unauthenticated" in low
            or "permission denied" in low or "unauthorized" in low):
        return "auth_error"
    if (code == 429 or st == "RESOURCE_EXHAUSTED" or "quota" in low
            or "rate limit" in low or "resource_exhausted" in low):
        return "rate_limited"
    if code == 400 or st == "INVALID_ARGUMENT" or "invalid_argument" in low:
        return "invalid_argument"
    return "server_error"


def _error_dict(kind: str, message: str, key: str = "",
                model: str = "") -> dict:
    return {"status": "error", "error_kind": kind,
            "error": _scrub(message, key)[:600], "model": model}


# --------------------------------------------------------------------------
# WAV helpers
# --------------------------------------------------------------------------

def write_wav_pcm24k(path: str | Path, pcm: bytes) -> str:
    """Write raw PCM16 mono 24 kHz bytes as a WAV file. Returns the path."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(OUTPUT_SAMPLE_RATE)
        w.writeframes(pcm)
    return str(p)


def pcm_duration_s(pcm: bytes, rate: int = OUTPUT_SAMPLE_RATE) -> float:
    return len(pcm) / float(rate * 2) if pcm else 0.0


# --------------------------------------------------------------------------
# Gemini Live session
# --------------------------------------------------------------------------

class GeminiLiveSession:
    """One Gemini Live WebSocket session.

    Every public method returns a dict; failures are error dicts with a
    scrubbed message and an ``error_kind`` — exceptions never leak the
    key or the keyed URL."""

    def __init__(self, model: str | None = None,
                 connect_timeout: float = 20.0) -> None:
        self.model = resolve_model(model)
        self.connect_timeout = float(connect_timeout)
        self._sock: ssl.SSLSocket | socket.socket | None = None
        self._parser = FrameParser()
        self._pending: list[dict] = []  # parsed JSON messages waiting
        self._key_name: str | None = None
        self._key = ""
        self.setup_shape: str | None = None
        self._closed = True

    # -- connection ------------------------------------------------------

    def connect(self, system_instruction: str | None = None) -> dict:
        name, key = _key()
        if not key:
            return {"status": "unavailable", "error_kind": "no_key",
                    "error": OWNER_KEY_INSTRUCTION, "model": self.model}
        self._key_name, self._key = name, key
        instruction = system_instruction or DEFAULT_SYSTEM_INSTRUCTION
        last: dict | None = None
        for shape in ("flat", "generationConfig"):
            result = self._connect_once(shape, instruction)
            if result["status"] == "ok":
                self.setup_shape = shape
                return result
            last = result
            # Only an explicit setup rejection earns the alternate shape;
            # auth / model / network failures are reported as-is.
            if result.get("error_kind") not in ("invalid_argument",
                                                "setup_rejected"):
                return result
            self.close()
        return last or _error_dict("server_error", "connect failed",
                                   key, self.model)

    def _connect_once(self, shape: str, instruction: str) -> dict:
        try:
            self._open_socket()
        except _WsError as exc:
            return _error_dict(exc.kind, exc.message, self._key, self.model)
        except (OSError, ssl.SSLError) as exc:
            return _error_dict("network_error",
                               f"{type(exc).__name__}: {exc}",
                               self._key, self.model)
        setup: dict = {
            "model": f"models/{self.model}",
            "systemInstruction": {"parts": [{"text": instruction}]},
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
        }
        if shape == "flat":
            setup["responseModalities"] = ["AUDIO"]
        else:
            setup["generationConfig"] = {"responseModalities": ["AUDIO"]}
        try:
            self._send_json({"setup": setup})
        except (OSError, _WsError) as exc:
            kind = exc.kind if isinstance(exc, _WsError) else "network_error"
            return _error_dict(kind, f"setup send failed: {exc}",
                               self._key, self.model)
        return self._wait_setup()

    def _wait_setup(self, timeout: float = 20.0) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            kind, data = self._next_message(deadline)
            if kind == "timeout":
                return _error_dict("setup_timeout",
                                   "no setupComplete within timeout",
                                   self._key, self.model)
            if kind == "close":
                code, reason = data
                mapped = _map_error(reason, code if code >= 400 else None)
                if mapped == "server_error":
                    mapped = "setup_rejected"
                return _error_dict(
                    mapped,
                    f"connection closed during setup (code {code}): {reason}",
                    self._key, self.model)
            if kind == "error":
                return _error_dict(data[0], data[1], self._key, self.model)
            msg = data
            if "setupComplete" in msg:
                self._closed = False
                return {"status": "ok", "model": self.model,
                        "key_env_name": self._key_name}
            err = msg.get("error")
            if err:
                text = str(err.get("message", err))
                mapped = _map_error(text, err.get("code"),
                                    str(err.get("status", "")))
                if mapped == "server_error":
                    mapped = "setup_rejected"
                return _error_dict(mapped, f"setup error: {text}",
                                   self._key, self.model)
            # Any other pre-setup message: keep waiting until deadline.

    def _open_socket(self) -> None:
        proxy_raw = (os.environ.get("https_proxy")
                     or os.environ.get("HTTPS_PROXY") or "")
        if proxy_raw:
            raw = self._proxy_connect(proxy_raw)
        else:
            raw = socket.create_connection((_HOST, 443),
                                           timeout=self.connect_timeout)
        try:
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(raw, server_hostname=_HOST)
        except Exception:
            raw.close()
            raise
        sock.settimeout(self.connect_timeout)
        ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
        # The request line carries the key — it is never logged.
        request = (
            f"GET {_PATH}?key={self._key} HTTP/1.1\r\n"
            f"Host: {_HOST}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "User-Agent: wanees-gemini-voice/1.0\r\n"
            "\r\n")
        sock.sendall(request.encode("ascii"))
        status, headers, leftover = self._read_http_head(sock)
        if status != 101:
            body = leftover
            try:
                sock.settimeout(2.0)
                while len(body) < 4096:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    body += chunk
            except OSError:
                pass
            sock.close()
            text = body.decode("utf-8", "replace")
            kind = _map_error(text, status)
            raise _WsError(kind, f"websocket upgrade failed HTTP "
                                 f"{status}: {text[:300]}")
        expected = base64.b64encode(
            hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        if headers.get("sec-websocket-accept", "") != expected:
            sock.close()
            raise _WsError("protocol_error",
                           "Sec-WebSocket-Accept mismatch")
        self._sock = sock
        self._parser = FrameParser()
        self._pending = []
        if leftover:
            self._ingest(leftover)

    def _proxy_connect(self, proxy_raw: str) -> socket.socket:
        parsed = urlparse(proxy_raw if "://" in proxy_raw
                          else "http://" + proxy_raw)
        if not parsed.hostname or not parsed.port:
            raise _WsError("proxy_error", "https_proxy is malformed")
        sock = socket.create_connection((parsed.hostname, parsed.port),
                                        timeout=self.connect_timeout)
        lines = [f"CONNECT {_HOST}:443 HTTP/1.1",
                 f"Host: {_HOST}:443",
                 "Proxy-Connection: Keep-Alive"]
        if parsed.username:
            cred = f"{unquote(parsed.username)}:{unquote(parsed.password or '')}"
            token = base64.b64encode(cred.encode("utf-8")).decode("ascii")
            lines.append(f"Proxy-Authorization: Basic {token}")
        sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("ascii"))
        status, _headers, leftover = self._read_http_head(sock)
        if status != 200:
            sock.close()
            raise _WsError("proxy_error",
                           f"proxy CONNECT failed HTTP {status}")
        if leftover:
            # Bytes after the CONNECT head belong to the TLS stream; a
            # well-behaved proxy sends none before the ClientHello.
            sock.close()
            raise _WsError("proxy_error",
                           "unexpected bytes after proxy CONNECT")
        return sock

    @staticmethod
    def _read_http_head(sock: socket.socket) -> tuple[int, dict, bytes]:
        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise _WsError("network_error",
                               "connection closed during handshake")
            buf.extend(chunk)
            if len(buf) > 65536:
                raise _WsError("protocol_error", "handshake head too large")
        head, _, leftover = bytes(buf).partition(b"\r\n\r\n")
        lines = head.decode("iso-8859-1").split("\r\n")
        parts = lines[0].split(" ", 2)
        try:
            status = int(parts[1])
        except (IndexError, ValueError):
            raise _WsError("protocol_error",
                           f"bad handshake status line: {lines[0][:120]}")
        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, _, v = line.partition(":")
                headers[k.strip().lower()] = v.strip()
        return status, headers, leftover

    # -- sending ----------------------------------------------------------

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self._sock is None:
            raise _WsError("not_connected", "session is not connected")
        if len(payload) <= _MAX_FRAME_PAYLOAD:
            self._sock.sendall(encode_frame(opcode, payload))
            return
        chunks = [payload[i:i + _MAX_FRAME_PAYLOAD]
                  for i in range(0, len(payload), _MAX_FRAME_PAYLOAD)]
        for i, chunk in enumerate(chunks):
            last = i == len(chunks) - 1
            self._sock.sendall(encode_frame(
                opcode if i == 0 else OP_CONT, chunk, fin=last))

    def _send_json(self, obj: dict) -> None:
        self._send_frame(OP_TEXT,
                         json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _guarded_send(self, obj: dict) -> dict:
        if self._sock is None or self._closed:
            return _error_dict("not_connected", "session is not connected",
                               self._key, self.model)
        try:
            self._send_json(obj)
        except _WsError as exc:
            return _error_dict(exc.kind, exc.message, self._key, self.model)
        except OSError as exc:
            return _error_dict("network_error", f"{type(exc).__name__}: {exc}",
                               self._key, self.model)
        return {"status": "ok", "model": self.model}

    def send_text(self, text: str, shape: str = "realtime") -> dict:
        if shape == "clientContent":
            return self._guarded_send({"clientContent": {
                "turns": [{"role": "user",
                           "parts": [{"text": text}]}],
                "turnComplete": True}})
        return self._guarded_send({"realtimeInput": {"text": text}})

    def send_audio_pcm16k(self, pcm_bytes: bytes) -> dict:
        """Send PCM16 mono 16 kHz audio in ~200 ms chunks, then trailing
        silence + audioStreamEnd so the server endpoints the turn."""
        if self._sock is None or self._closed:
            return _error_dict("not_connected", "session is not connected",
                               self._key, self.model)
        chunk_size = INPUT_SAMPLE_RATE * 2 // 5  # 200 ms
        silence = b"\x00\x00" * (INPUT_SAMPLE_RATE // 2)  # 0.5 s
        payload = bytes(pcm_bytes) + silence
        try:
            for i in range(0, len(payload), chunk_size):
                chunk = payload[i:i + chunk_size]
                self._send_json({"realtimeInput": {"audio": {
                    "data": base64.b64encode(chunk).decode("ascii"),
                    "mimeType": f"audio/pcm;rate={INPUT_SAMPLE_RATE}"}}})
            self._send_json({"realtimeInput": {"audioStreamEnd": True}})
        except _WsError as exc:
            return _error_dict(exc.kind, exc.message, self._key, self.model)
        except OSError as exc:
            return _error_dict("network_error", f"{type(exc).__name__}: {exc}",
                               self._key, self.model)
        return {"status": "ok", "model": self.model,
                "audio_bytes_sent": len(pcm_bytes)}

    # -- receiving --------------------------------------------------------

    def _ingest(self, data: bytes) -> tuple[str, object] | None:
        """Feed raw bytes to the parser; queue JSON messages, answer
        pings. Returns a terminal (kind, data) on close/error, else None."""
        for item in self._parser.feed(data):
            opcode, payload = item["opcode"], item["payload"]
            if opcode == OP_PING:
                try:
                    self._send_frame(OP_PONG, payload)
                except (OSError, _WsError):
                    pass
            elif opcode == OP_PONG:
                continue
            elif opcode == OP_CLOSE:
                code = 1005
                reason = ""
                if len(payload) >= 2:
                    code = struct.unpack("!H", payload[:2])[0]
                    reason = payload[2:].decode("utf-8", "replace")
                return ("close", (code, _scrub(reason, self._key)))
            else:
                try:
                    msg = json.loads(payload.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return ("error", ("protocol_error",
                                      "unparseable server message"))
                if isinstance(msg, dict):
                    self._pending.append(msg)
        return None

    def _next_message(self, deadline: float) -> tuple[str, object]:
        """Next JSON message: ("json", dict) | ("close", (code, reason)) |
        ("timeout", None) | ("error", (kind, message))."""
        while True:
            if self._pending:
                return ("json", self._pending.pop(0))
            if self._sock is None:
                return ("error", ("not_connected", "session is not connected"))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return ("timeout", None)
            try:
                self._sock.settimeout(remaining)
                data = self._sock.recv(65536)
            except (socket.timeout, TimeoutError):
                return ("timeout", None)
            except OSError as exc:
                return ("error", ("network_error",
                                  f"{type(exc).__name__}: {exc}"))
            if not data:
                return ("close", (1006, "peer closed the connection"))
            terminal = self._ingest(data)
            if terminal is not None:
                return terminal

    def receive_turn(self, timeout: float = 45.0) -> dict:
        """Collect one model turn: audio PCM24k + transcripts until
        turnComplete, close, or timeout."""
        base = {"model": self.model, "audio_pcm24k": b"",
                "audio_bytes_len": 0, "duration_s_est": 0.0,
                "input_transcript": "", "output_transcript": "",
                "turn_complete": False, "generation_complete": False,
                "interrupted": False, "usage": None}
        if self._sock is None or self._closed:
            return {**base, **_error_dict("not_connected",
                                          "session is not connected",
                                          self._key, self.model)}
        deadline = time.monotonic() + float(timeout)
        audio = bytearray()
        in_parts: list[str] = []
        out_parts: list[str] = []
        text_parts: list[str] = []
        usage = None
        interrupted = False
        generation_complete = False
        turn_complete = False
        closed_early = False
        error: dict | None = None
        while True:
            kind, data = self._next_message(deadline)
            if kind == "timeout":
                break
            if kind == "close":
                code, reason = data  # type: ignore[misc]
                closed_early = True
                if reason and not audio and not out_parts:
                    mapped = _map_error(str(reason),
                                        code if isinstance(code, int)
                                        and code >= 400 else None)
                    error = _error_dict(
                        mapped,
                        f"connection closed mid-turn (code {code}): {reason}",
                        self._key, self.model)
                break
            if kind == "error":
                error = _error_dict(data[0], data[1], self._key,  # type: ignore[index]
                                    self.model)
                break
            msg = data  # type: ignore[assignment]
            err = msg.get("error")
            if err:
                text = str(err.get("message", err))
                error = _error_dict(
                    _map_error(text, err.get("code"),
                               str(err.get("status", ""))),
                    f"server error: {text}", self._key, self.model)
                break
            if msg.get("usageMetadata"):
                usage = msg["usageMetadata"]
            sc = msg.get("serverContent") or {}
            model_turn = sc.get("modelTurn") or {}
            for part in model_turn.get("parts", []) or []:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    try:
                        audio.extend(base64.b64decode(inline["data"]))
                    except (ValueError, TypeError):
                        pass
                if part.get("text"):
                    text_parts.append(str(part["text"]))
            in_tr = sc.get("inputTranscription") or {}
            if in_tr.get("text"):
                in_parts.append(str(in_tr["text"]))
            out_tr = sc.get("outputTranscription") or {}
            if out_tr.get("text"):
                out_parts.append(str(out_tr["text"]))
            if sc.get("interrupted"):
                interrupted = True
            if sc.get("generationComplete"):
                generation_complete = True
            if sc.get("turnComplete") and not turn_complete:
                turn_complete = True
                # Transcription/usage messages can trail turnComplete;
                # drain briefly so transcripts are not lost.
                deadline = min(deadline, time.monotonic() + 1.5)
        input_transcript = "".join(in_parts).strip()
        output_transcript = ("".join(out_parts).strip()
                             or "".join(text_parts).strip())
        result = {**base, "audio_pcm24k": bytes(audio),
                  "audio_bytes_len": len(audio),
                  "duration_s_est": round(pcm_duration_s(bytes(audio)), 3),
                  "input_transcript": input_transcript,
                  "output_transcript": output_transcript,
                  "turn_complete": turn_complete,
                  "generation_complete": generation_complete,
                  "interrupted": interrupted, "usage": usage}
        if error is not None and not audio and not output_transcript:
            return {**result, **error}
        if audio:
            result["status"] = "ok"
        elif output_transcript or input_transcript:
            result["status"] = "partial"
            result["error_kind"] = "no_audio"
            result["error"] = "turn produced a transcript but no audio"
        else:
            result["status"] = "error"
            if closed_early:
                result["error_kind"] = "closed_early"
                result["error"] = "connection closed before any reply"
            elif turn_complete:
                result["error_kind"] = "empty_turn"
                result["error"] = "turn completed with no audio or transcript"
            else:
                result["error_kind"] = "timeout"
                result["error"] = "no reply within the turn timeout"
        if error is not None:
            result["server_error"] = error.get("error", "")
        return result

    def close(self) -> dict:
        sock, self._sock = self._sock, None
        self._closed = True
        if sock is not None:
            try:
                sock.sendall(encode_frame(OP_CLOSE,
                                          struct.pack("!H", 1000)))
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        return {"status": "ok"}


# --------------------------------------------------------------------------
# One-shot voice turn
# --------------------------------------------------------------------------

def _voice_turn_once(model: str, text: str | None,
                     audio_pcm16k: bytes | None,
                     system_instruction: str | None,
                     timeout: float) -> dict:
    session = GeminiLiveSession(model=model)
    connected = session.connect(system_instruction)
    if connected["status"] != "ok":
        return {**connected, "audio_pcm24k": b"", "audio_bytes_len": 0,
                "duration_s_est": 0.0, "input_transcript": "",
                "output_transcript": "", "turn_complete": False,
                "usage": None}
    try:
        if audio_pcm16k:
            sent = session.send_audio_pcm16k(audio_pcm16k)
            input_shape = "audio"
        else:
            sent = session.send_text(text or "", shape="realtime")
            input_shape = "realtime-text"
        if sent["status"] != "ok":
            return {**sent, "audio_pcm24k": b"", "audio_bytes_len": 0,
                    "duration_s_est": 0.0, "input_transcript": "",
                    "output_transcript": "", "turn_complete": False,
                    "usage": None, "setup_shape": session.setup_shape,
                    "input_shape": input_shape}
        result = session.receive_turn(timeout=timeout)
        # A text turn that produced nothing at all earns one retry with
        # the classic clientContent shape on the same live session.
        if (not audio_pcm16k and result["status"] == "error"
                and result.get("error_kind") in ("timeout", "empty_turn",
                                                 "no_response")):
            retry = session.send_text(text or "", shape="clientContent")
            if retry["status"] == "ok":
                second = session.receive_turn(timeout=timeout)
                if second["status"] in ("ok", "partial"):
                    result = second
                    input_shape = "clientContent-text"
        result["setup_shape"] = session.setup_shape
        result["input_shape"] = input_shape
        return result
    finally:
        session.close()


def voice_turn(text: str | None = None,
               audio_pcm16k: bytes | None = None,
               system_instruction: str | None = None,
               out_path: str | Path | None = None,
               timeout: float = 60.0,
               model: str | None = None) -> dict:
    """One-shot Gemini Live turn: connect, send text OR PCM16k audio,
    receive the spoken reply.

    Returns {status, model, audio_bytes_len, duration_s_est,
    input_transcript, output_transcript, turn_complete, usage,
    audio_pcm24k, audio_path (when out_path given and audio arrived),
    error_kind/error on failure}. With no key configured: status
    "unavailable", error_kind "no_key", owner instruction, no network.
    Model fallback fires ONLY on model_not_found."""
    primary = resolve_model(model)
    if not text and not audio_pcm16k:
        return {"status": "error", "error_kind": "no_input",
                "error": "voice_turn needs text or audio_pcm16k",
                "model": primary, "audio_pcm24k": b"",
                "audio_bytes_len": 0, "duration_s_est": 0.0,
                "input_transcript": "", "output_transcript": "",
                "turn_complete": False, "usage": None}
    _name, key = _key()
    if not key:
        return {"status": "unavailable", "error_kind": "no_key",
                "error": OWNER_KEY_INSTRUCTION, "model": primary,
                "audio_pcm24k": b"", "audio_bytes_len": 0,
                "duration_s_est": 0.0, "input_transcript": "",
                "output_transcript": "", "turn_complete": False,
                "usage": None}
    models = [primary] + [m for m in FALLBACK_MODELS if m != primary]
    result: dict = {}
    tried: list[str] = []
    for candidate in models:
        tried.append(candidate)
        result = _voice_turn_once(candidate, text, audio_pcm16k,
                                  system_instruction, timeout)
        if result["status"] in ("ok", "partial"):
            break
        if result.get("error_kind") != "model_not_found":
            break
    result["models_tried"] = tried
    result.setdefault("audio_pcm24k", b"")
    result["audio_bytes_len"] = len(result["audio_pcm24k"])
    result["duration_s_est"] = round(
        pcm_duration_s(result["audio_pcm24k"]), 3)
    if out_path is not None and result["audio_pcm24k"]:
        result["audio_path"] = write_wav_pcm24k(out_path,
                                                result["audio_pcm24k"])
    return result
