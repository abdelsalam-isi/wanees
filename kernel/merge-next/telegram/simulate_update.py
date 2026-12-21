"""Simulated incoming Telegram update — verifies the adapter locally.

Feeds a fake update (same shape as Bot API getUpdates) through
TelegramAdapter.handle_update() with NO token and NO network. Proves the
message loop end to end: update -> loop.turn() -> Arabic reply recorded.
Run:  python3 -m telegram.simulate_update   (from v1/)
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 2)[0])

from telegram.adapter import TelegramAdapter  # noqa: E402

FAKE_UPDATE = {
    "update_id": 90001,
    "message": {
        "message_id": 1,
        "chat": {"id": 111222333, "type": "private",
                 "first_name": "Test"},
        "text": "دور على merge-plan",
    },
}

if __name__ == "__main__":
    adapter = TelegramAdapter(token="")  # simulated: no token, no network
    result = adapter.handle_update(FAKE_UPDATE)
    print(json.dumps(result, ensure_ascii=False, indent=2))
