"""Tiny in-process event bus for the v1 thin slice.

Mirrors the kernel bus contract (topics, publish/subscribe) at small scale:
modules talk only through the bus, never by import of each other. The TS
kernel's InProcessBus remains the product bus; this is the Python sidecar's
local equivalent for the thin slice.
"""
from __future__ import annotations

import time
import uuid


class Bus:
    def __init__(self) -> None:
        self._handlers: dict[str, list] = {}
        self.log: list[dict] = []

    def subscribe(self, topic: str, handler) -> None:
        self._handlers.setdefault(topic, []).append(handler)

    def publish(self, topic: str, payload: dict, from_: str = "wanees-main") -> dict:
        msg = {
            "id": str(uuid.uuid4()),
            "topic": topic,
            "from": from_,
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "payload": payload,
        }
        self.log.append(msg)
        for handler in list(self._handlers.get(topic, [])):
            handler(msg)
        return msg
