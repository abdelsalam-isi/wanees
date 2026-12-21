"""Provider liveness probe — the Python side of gap 6 (plan §3d).

Each process probes its providers at startup and reports health: key
presence (by env-var NAME only) + whether the provider answers. A silent
dead key is a bug, not a state.

No credentials are sent anywhere: the probe is a plain unauthenticated
GET of the provider base URL. Any HTTP response (even 401/404) proves the
provider answers. Key values are never read into a logged/stored string —
only non-emptiness of the named env var is checked.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

PROVIDERS = (
    ("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    ("nvidia", "https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY"),
    ("zhipu", "https://open.bigmodel.cn/api/paas/v4", "ZHIPU_API_KEY"),
)


def probe_provider(provider: str, base_url: str, api_key_env: str,
                   timeout: float = 5.0) -> dict:
    """Probe one provider. Returns names + booleans only, never a value."""
    key_set = bool(os.environ.get(api_key_env))
    try:
        req = urllib.request.Request(base_url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"provider": provider, "api_key_env": api_key_env,
                    "key_set": key_set, "reachable": True,
                    "http_status": resp.status}
    except urllib.error.HTTPError as err:
        # An HTTP error IS an answer: the provider is up.
        return {"provider": provider, "api_key_env": api_key_env,
                "key_set": key_set, "reachable": True,
                "http_status": err.code}
    except Exception as err:  # timeout / DNS / connection refused
        return {"provider": provider, "api_key_env": api_key_env,
                "key_set": key_set, "reachable": False,
                "error": type(err).__name__}


def probe_providers() -> list[dict]:
    return [probe_provider(*p) for p in PROVIDERS]


if __name__ == "__main__":
    print(json.dumps(probe_providers(), ensure_ascii=False))
