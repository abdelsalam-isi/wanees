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
# WANEES_DATA_DIR lets staging proofs/tests run against an isolated data
# dir without touching live state; unset in production (units set nothing).
DATA_DIR = Path(os.environ.get("WANEES_DATA_DIR", str(V1_ROOT / "data")))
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
# Gemini voice (owner decision 1 Dec 2026): key NAMES only.
GEMINI_KEY_ENV_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_API_KEY")
GEMINI_LIVE_MODEL = os.environ.get("WANEES_GEMINI_LIVE_MODEL", "gemini-3.8-live")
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
GATE_CARD_TTL_SECONDS = 3600  # legacy flat TTL; B1 (per-trigger expiry) now governs — see below
DELEGATE_TIMEOUT_SECONDS = 600  # 10 min default task timeout (merge plan §2, §10 Q8)
DELEGATE_BUDGET_STEPS = 90  # per-task step budget (merge plan §3a)
DELEGATE_RESULT_CAP_CHARS = 8000  # delegate result cap (merge plan §10 Q8)

# --- Borrow B1 (slice 1): trigger-scoped approval expiry ----------------
# Unattended cards (routine / webhook / bot_message / spawn / tickets)
# expire unanswered after this long (default 30 min, configurable
# 1 min–30 days); user-chat cards stay open until answered. The clamp
# lives in wanees/approval_expiry.py (sidecar policy); this value is the
# raw configured span. Env: WANEES_UNATTENDED_APPROVAL_EXPIRE_MS.
UNATTENDED_APPROVAL_EXPIRE_MS = int(
    os.environ.get("WANEES_UNATTENDED_APPROVAL_EXPIRE_MS", "1800000"))

# --- Slice 2 decisions (owner full delegation, 1 Dec 2026) ---------------
# §10 Q1 — CONFIRMED: 3600 s server-side card wait (the server is the
# authority; a parked turn waits this long), 180 s phone-card UI timeout
# (the card is a UI timeout — the phone re-presents, it does not deny
# the server card). §10 Q8 — CONFIRMED: 10-min delegation timeout
# (DELEGATE_TIMEOUT_SECONDS above), socket-close cancels the turn
# (orphan rule, ipc_host.py), 8,000-char result cap
# (DELEGATE_RESULT_CAP_CHARS above). §10 Q6 — DECIDED: ask for chat,
# auto for background passes; taint + warnings still ask in auto, money
# always asks, unattended consequential = deny-with-note (see
# wanees/sentinel_gate.py MODE_CHAT / MODE_BACKGROUND).
CARD_WAIT_SERVER_SECONDS = 3600  # Q1 server wait; F4 card validity (<=900s) is enforced at decide/claim
OWNER_USER_ID = os.environ.get("WANEES_OWNER_USER_ID", "201000000000")
CARD_UI_PHONE_SECONDS = 180
# F4 (expert verification 1 Dec): user/chat cards expire after <=900 s and
# carry an action hash; a late approval never executes.
USER_CARD_VALIDITY_SECONDS = max(60, min(900, int(
    os.environ.get("WANEES_USER_CARD_VALIDITY_SECONDS", "900"))))

# --- Slice 4: feed + quiet hours ----------------------------------------
# Feed batch generates at 08:00 local (server time) by default; quiet
# hours 23:00–07:00: non-urgent proactive deliveries wait until morning.
FEED_BATCH_HOUR = int(os.environ.get("WANEES_FEED_BATCH_HOUR", "8"))
QUIET_START_HOUR = int(os.environ.get("WANEES_QUIET_START_HOUR", "23"))
QUIET_END_HOUR = int(os.environ.get("WANEES_QUIET_END_HOUR", "7"))

# --- Slice 6 / phase-2: voice -------------------------------------------
# Voice decision LANDED 1 Dec 2026: Gemini Live (owner choice). The
# Gemini provider is enabled when a Gemini key env name is configured
# (or WANEES_VOICE_ENABLED=1); without a key it fail-closes with the
# owner instruction (free key from Google AI Studio).
VOICE_ENABLED = os.environ.get("WANEES_VOICE_ENABLED", "") == "1"
VOICE_PROVIDER = os.environ.get("WANEES_VOICE_PROVIDER", "gemini-live")

# --- §D-f: cost-USD budget caps (enforced beside the token guard) -------
SESSION_COST_CAP_USD = float(os.environ.get("WANEES_SESSION_COST_CAP_USD", "1.00"))
DAILY_COST_CAP_USD = float(os.environ.get("WANEES_DAILY_COST_CAP_USD", "5.00"))

# Web-read token budget per delegated task (defect fix 2, 2026-12-01).
# R1 burned 93,715 tokens for ONE research task; ordinary live tasks used
# 15,185 / 15,883 tokens. Default 30,000 = ~2x a normal task, ~1/3 of the
# R1 burn: room for a real research answer, runaway web reading stops
# well before it can repeat R1. Override with WANEES_WEB_READ_TOKEN_BUDGET
# or a per-task envelope value (web_read_token_budget). The driver enforces
# it on web_search + web_extract output (chars/4 ~= tokens); Hermes
# exposes no per-tool token split, so session_total_tokens is NOT the
# capped quantity — the capped quantity is the web-read output itself.
WEB_READ_TOKEN_BUDGET = int(os.environ.get("WANEES_WEB_READ_TOKEN_BUDGET", "30000"))
WEB_READ_CAP_NOTE = ("[web-read budget exhausted: the per-task web-read "
                     "token budget was reached, so no further web content "
                     "will be fetched — finish from what was already read]")


def provider_configured() -> str | None:
    """Return the NAME of a set provider-key env var, or None. Value never read."""
    for name in PROVIDER_KEY_ENV_NAMES:
        if os.environ.get(name):
            return name
    return None


def gemini_key_configured() -> str | None:
    """Return the NAME of a set Gemini key env var, or None. Value never read."""
    for name in GEMINI_KEY_ENV_NAMES:
        if os.environ.get(name):
            return name
    return None


def telegram_token_configured() -> bool:
    return bool(os.environ.get(TELEGRAM_TOKEN_ENV))
