"""Config for the Wanees v1 thin slice.

Rules: env-var NAMES only, never secret values. No key is read here at all
in the thin slice — the local engine runs with no model calls, so there is
nothing to leak. When a provider is configured later, only the env-var name
is recorded; the value stays in the environment.
"""
from __future__ import annotations

import os
from pathlib import Path

V1_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = V1_ROOT / "data"
SANDBOX_ROOT = DATA_DIR / "workspaces"  # one dir per user: workspaces/<user_id>/

# Upstream sources, referenced by path only — never copied into this tree.
NANOMUSE_TREE = Path(os.environ.get(
    "WANEES_NANOMUSE_TREE", str(Path.home() / "workspace" / "nanomuse-trial")))
HERMES_TREE = Path(os.environ.get(
    "WANEES_HERMES_TREE", str(Path.home() / "workspace" / "hermes-trial")))
HERMES_VENV_PYTHON = HERMES_TREE / ".venv" / "bin" / "python"

# Licence facts (verified on disk 2026-11-30):
#   nanoMuse 1.0.9 — GPL-3.0-or-later. Hermes v0.23.4 — MIT (Nous Research).
# If nanoMuse code ever ships inside Wanees, Wanees must be open-source
# under GPL-3.0. This thin slice ships no nanoMuse code, so that duty does
# not trigger yet — but the decision is recorded in BUILD-NOTES.md.
NANOMUSE_LICENSE = "GPL-3.0-or-later"
NANOMUSE_VERSION = "1.0.9"
HERMES_LICENSE = "MIT"
HERMES_VERSION = "v0.23.4"

# Provider env-var NAMES only (values never read, never printed).
PROVIDER_KEY_ENV_NAMES = ("OPENROUTER_API_KEY", "NVIDIA_API_KEY", "ANTHROPIC_API_KEY")
TELEGRAM_TOKEN_ENV = "TELEGRAM_BOT_TOKEN"

# WhatsApp Cloud API env-var names. The 2026-11-20 host env backup uses
# the WHATSAPP_CLOUD_* names; the older short names still work as fallback.
WHATSAPP_PHONE_NUMBER_ID_ENVS = ("WHATSAPP_CLOUD_PHONE_NUMBER_ID",
                                 "WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_ACCESS_TOKEN_ENVS = ("WHATSAPP_CLOUD_ACCESS_TOKEN",
                              "WHATSAPP_ACCESS_TOKEN")
WHATSAPP_VERIFY_TOKEN_ENVS = ("WHATSAPP_CLOUD_VERIFY_TOKEN",
                              "WHATSAPP_VERIFY_TOKEN")
WHATSAPP_APP_SECRET_ENVS = ("WHATSAPP_CLOUD_APP_SECRET",
                            "WHATSAPP_APP_SECRET")
WHATSAPP_WABA_ID_ENVS = ("WHATSAPP_CLOUD_WABA_ID", "WHATSAPP_WABA_ID")
WHATSAPP_WEBHOOK_HOST_ENVS = ("WHATSAPP_CLOUD_WEBHOOK_HOST",
                              "WHATSAPP_WEBHOOK_HOST")


def first_env(names: tuple[str, ...]) -> str:
    """First set env var among the names, else ''. Value never printed."""
    for name in names:
        v = os.environ.get(name)
        if v:
            return v
    return ""

DASHBOARD_HOST = "127.0.0.1"
DASHBOARD_PORT = 3101  # kernel shell is :3100; v1 dashboard takes :3101
GATE_CARD_TTL_SECONDS = 3600  # approval cards expire after 1h, never execute late
DELEGATE_TIMEOUT_SECONDS = 600  # 10 min default task timeout (merge plan §2)
DELEGATE_BUDGET_STEPS = 90  # per-task step budget (merge plan §3a)


def provider_configured() -> str | None:
    """Return the NAME of a set provider-key env var, or None. Value never read."""
    for name in PROVIDER_KEY_ENV_NAMES:
        if os.environ.get(name):
            return name
    return None


def telegram_token_configured() -> bool:
    return bool(os.environ.get(TELEGRAM_TOKEN_ENV))
