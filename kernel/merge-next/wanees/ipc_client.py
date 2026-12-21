"""Sidecar IPC client — the Python half of the kernel MessageBus seam.

Stdlib only. Connects to the kernel IPC transport (Unix socket, or
loopback TCP) and speaks the NDJSON frame protocol (see
kernel/src/ipc.ts):

  client -> server: {"type": "register", ...}
                    {"type": "publish", "message": {KernelMessage}}
  server -> client: {"type": "registered", "moduleId": ...}
                    {"type": "message", "message": {KernelMessage}}
                    {"type": "error", "code": ..., "message": ...}

Both engines are PEER remote module hosts (wanees-main, wanees-hermes):
each registers with its provides/emits/subscribes, each emits events.
Request/response is for SHORT calls only (default timeout 5 s, the bus
default); turns, approvals and delegations are EVENTS, never requests.

No secrets here: frames carry only topic/payload data, never key values.
"""

from __future__ import annotations

import json
import socket
import threading
import time
import uuid

DEFAULT_REQUEST_TIMEOUT = 5.0


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class IpcError(Exception):
    """The kernel rejected a frame (validation / duplicate tool / ...)."""


class IpcClient:
    def __init__(self, socket_path: str | None = None,
                 tcp_host: str = "127.0.0.1", tcp_port: int = 3102) -> None:
        self.socket_path = socket_path
        self.tcp_host = tcp_host
        self.tcp_port = tcp_port
        self.module_id = ""
        self._sock: socket.socket | None = None
        self._send_lock = threading.Lock()
        self._handlers: dict[str, list] = {}
        self._pending: dict[str, dict] = {}  # correlationId -> {"event": Event, "result": ...}
        self._pending_lock = threading.Lock()
        self._reader: threading.Thread | None = None
        self._closed = False
        self._recv_buffer = ""
        self._registered = False
        self.last_error: dict | None = None

    # -- connection ----------------------------------------------------
    def connect(self) -> None:
        if self.socket_path:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.connect(self.socket_path)
        else:
            sock = socket.create_connection((self.tcp_host, self.tcp_port), timeout=10)
        self._sock = sock
        self._reader = threading.Thread(target=self._read_loop, daemon=True,
                                        name=f"ipc-reader-{self.module_id or 'unregistered'}")
        self._reader.start()

    def is_connected(self) -> bool:
        """True while the IPC socket is still open (reader thread alive).

        The reader sets ``_closed`` when the socket drops (peer closed /
        recv error), so this is the orphan signal the Hermes peer host
        watches: socket close while a delegation runs cancels the turn.
        """
        return (not self._closed and self._sock is not None
                and self._reader is not None and self._reader.is_alive())

    def close(self) -> None:
        self._closed = True
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    # -- registration --------------------------------------------------
    def register(self, module_id: str, provides: list, emits: list,
                 subscribes: list, tools: list | None = None,
                 timeout: float = 10.0) -> dict:
        """Register as a remote module host. Raises IpcError on rejection."""
        self.module_id = module_id
        self._send({
            "type": "register",
            "moduleId": module_id,
            "provides": provides,
            "emits": emits,
            "subscribes": subscribes,
            "tools": tools or [],
        })
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for frame in self._drain_frames():
                if frame.get("type") == "registered":
                    self._registered = True
                    return frame
                if frame.get("type") == "error":
                    raise IpcError(f"{frame.get('code')}: {frame.get('message')}")
            time.sleep(0.01)
        raise IpcError("register timed out waiting for 'registered'")

    # -- pub/sub -------------------------------------------------------
    def subscribe(self, topic: str, handler) -> None:
        self._handlers.setdefault(topic, []).append(handler)

    def publish(self, topic: str, payload, kind: str = "event",
                to: str | None = None, correlation_id: str | None = None,
                reply_to: str | None = None) -> dict:
        msg = {
            "id": str(uuid.uuid4()),
            "topic": topic,
            "from": self.module_id,
            "to": to,
            "kind": kind,
            "correlationId": correlation_id,
            "replyTo": reply_to,
            "at": _now_iso(),
            "payload": payload,
        }
        self._send({"type": "publish", "message": msg})
        return msg

    def respond(self, message: dict, payload) -> dict:
        """Answer a request message on its replyTo topic."""
        return self.publish(
            message["replyTo"], payload, kind="response",
            correlation_id=message.get("correlationId"),
        )

    def request(self, topic: str, payload, timeout: float = DEFAULT_REQUEST_TIMEOUT) -> object:
        """Short call only (default 5 s). Turns/delegations are events."""
        correlation_id = str(uuid.uuid4())
        reply_to = f"__reply__/{correlation_id}"
        waiter: dict = {"event": threading.Event(), "result": None, "error": None}
        with self._pending_lock:
            self._pending[correlation_id] = waiter
        try:
            self.publish(topic, payload, kind="request",
                         correlation_id=correlation_id, reply_to=reply_to)
            if not waiter["event"].wait(timeout):
                raise TimeoutError(
                    f"No response on '{topic}' within {timeout}s")
            if waiter["error"] is not None:
                raise waiter["error"]
            return waiter["result"]
        finally:
            with self._pending_lock:
                self._pending.pop(correlation_id, None)

    # -- internals -----------------------------------------------------
    def _send(self, frame: dict) -> None:
        if self._sock is None:
            raise IpcError("not connected")
        data = (json.dumps(frame, ensure_ascii=False) + "\n").encode("utf-8")
        with self._send_lock:
            self._sock.sendall(data)

    def _drain_frames(self) -> list:
        # Frames queued by the reader thread before register() returns.
        # The reader dispatches straight to handlers; register-ack frames
        # are stashed here because no handler exists for them yet.
        with self._pending_lock:
            frames = getattr(self, "_early_frames", [])
            self._early_frames = []
            return frames

    def _read_loop(self) -> None:
        assert self._sock is not None
        try:
            while not self._closed:
                try:
                    chunk = self._sock.recv(65536)
                except OSError:
                    break
                if not chunk:
                    break
                self._recv_buffer += chunk.decode("utf-8", errors="replace")
                while "\n" in self._recv_buffer:
                    line, self._recv_buffer = self._recv_buffer.split("\n", 1)
                    line = line.strip()
                    if line:
                        self._handle_line(line)
        finally:
            self._closed = True

    def _handle_line(self, line: str) -> None:
        try:
            frame = json.loads(line)
        except json.JSONDecodeError:
            return
        if not isinstance(frame, dict):
            return
        if frame.get("type") in ("registered", "error"):
            # Before registration completes, the ack/error belongs to the
            # register() waiter. After that, an error is a publish
            # rejection — keep the latest visible instead of stashing it.
            if self._registered and frame.get("type") == "error":
                self.last_error = frame
                return
            with self._pending_lock:
                if not hasattr(self, "_early_frames"):
                    self._early_frames = []
                self._early_frames.append(frame)
            return
        if frame.get("type") != "message":
            return
        message = frame.get("message") or {}
        topic = message.get("topic", "")
        correlation_id = message.get("correlationId")
        # Response to one of our requests?
        if message.get("kind") == "response" and correlation_id:
            with self._pending_lock:
                waiter = self._pending.get(correlation_id)
            if waiter is not None:
                waiter["result"] = message.get("payload")
                waiter["event"].set()
                return
        for handler in list(self._handlers.get(topic, [])):
            try:
                handler(message)
            except Exception:
                # A failing handler must not kill the reader thread.
                continue
