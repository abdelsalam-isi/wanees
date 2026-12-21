"""Wanees hub service — the kernel as the relay hub's brain device.

Run: python3 -m wanees.hub_service   (systemd: wanees-hub)

Loads merge-next/.env (provider keys for the chat/delegate paths,
same loader pattern as the WhatsApp webhook) plus data/hub.env (the
brain's relay key + identity mapping, 600). When no brain key exists
yet, provisions one through the relay code flow (dev-log sender) and
stores it — so a VM replacement recovers without manual steps. The
WaneesLoop is constructed ONCE here (its __init__ expires pending
cards; constructing per task would nuke live cards).

Env (names only; values never printed):
  WANEES_HUB_KEY            brain relay key (else data/hub.env)
  WANEES_HUB_KERNEL_USER    kernel user for the brain account
                            (default wa-<owner number>)
  WANEES_HUB_POINTER        relay URL pointer file
  WANEES_RELAY_LOG          relay log path (code provisioning)
  WANEES_HUB_EMAIL          account email for provisioning
"""
from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import config  # noqa: E402
from wanees.hub_client import (  # noqa: E402
    HubBrain, KERNEL_USER_DEFAULT, OWNER_EMAIL, POINTER_DEFAULT,
    RELAY_LOG_DEFAULT, provision_brain_key)
from wanees.main_loop import WaneesLoop  # noqa: E402


def _load_env_file(path: Path) -> list[str]:
    names = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            if key and key not in os.environ:
                os.environ[key] = value.strip().strip("\"'")
            names.append(key)
    except FileNotFoundError:
        pass
    return names


def _hub_env_path() -> Path:
    return config.DATA_DIR / "hub.env"


def _store_key(key: str, email: str, kernel_user: str) -> None:
    path = _hub_env_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    body = (f"WANEES_HUB_KEY={key}\n"
            f"WANEES_HUB_EMAIL={email}\n"
            f"WANEES_HUB_KERNEL_USER={kernel_user}\n")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)
    os.chmod(path, 0o600)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    names = _load_env_file(root / ".env")
    names += _load_env_file(_hub_env_path())
    print(f"[hub] env names loaded: {sorted(set(names))}", flush=True)

    pointer = Path(os.environ.get("WANEES_HUB_POINTER", str(POINTER_DEFAULT)))
    relay_log = Path(os.environ.get("WANEES_RELAY_LOG", str(RELAY_LOG_DEFAULT)))
    email = os.environ.get("WANEES_HUB_EMAIL", OWNER_EMAIL)
    kernel_user = os.environ.get("WANEES_HUB_KERNEL_USER", KERNEL_USER_DEFAULT)
    proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY") or ""

    key = os.environ.get("WANEES_HUB_KEY", "")
    if not key:
        print("[hub] no brain key stored — provisioning via relay code flow",
              flush=True)
        for attempt in range(30):
            try:
                base = pointer.read_text(encoding="utf-8").strip()
                key = provision_brain_key(base, relay_log, email, proxy)
                _store_key(key, email, kernel_user)
                os.environ["WANEES_HUB_KEY"] = key
                print("[hub] brain key stored in data/hub.env (600)",
                      flush=True)
                break
            except Exception as exc:  # noqa: BLE001 — retry until relay is up
                print(f"[hub] provisioning attempt {attempt + 1} failed: "
                      f"{type(exc).__name__}: {str(exc)[:160]}", flush=True)
                time.sleep(10)
        if not key:
            print("[hub] could not provision a brain key; exiting for "
                  "systemd restart", flush=True)
            return 1

    loop = WaneesLoop()  # once: __init__ expires pending cards
    brain = HubBrain(loop, key, kernel_user=kernel_user,
                     pointer_path=pointer, proxy=proxy)

    def _term(_sig, _frame):
        brain._stop.set()
        if brain.ws is not None:
            brain.ws.close()

    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGINT, _term)
    print(f"[hub] brain service up: user={kernel_user} pointer={pointer}",
          flush=True)
    brain.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
