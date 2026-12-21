"""Simulated incoming WhatsApp webhook — verifies the door locally.

Feeds a fake Cloud API webhook payload (same shape Meta POSTs) plus a
fake verification GET through WhatsAppAdapter with NO credentials and
NO network. Proves: verification handshake + message loop end to end.
Run:  python3 -m whatsapp.simulate_webhook   (from v1/)
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 2)[0])

from whatsapp.adapter import WhatsAppAdapter  # noqa: E402

FAKE_VERIFY_QUERY = {"hub.mode": "subscribe", "hub.verify_token": "test-verify",
                     "hub.challenge": "CHALLENGE-12345"}

FAKE_WEBHOOK = {
    "object": "whatsapp_business_account",
    "entry": [{
        "id": "WABA-TEST",
        "changes": [{
            "field": "messages",
            "value": {
                "messaging_product": "whatsapp",
                "metadata": {"display_phone_number": "201000000000",
                             "phone_number_id": "TEST-PNID"},
                "messages": [{
                    "from": "201000000000",
                    "id": "wamid.TEST1",
                    "timestamp": "1796000000",
                    "type": "text",
                    "text": {"body": "دور على merge-plan"},
                }],
            },
        }],
    }],
}

if __name__ == "__main__":
    adapter = WhatsAppAdapter(verify_token="test-verify")  # simulated
    status, challenge = adapter.verify_webhook(FAKE_VERIFY_QUERY)
    print(json.dumps({"verify": {"status": status, "challenge": challenge}},
                   ensure_ascii=False))
    results = adapter.handle_webhook(FAKE_WEBHOOK)
    print(json.dumps(results, ensure_ascii=False, indent=2))
