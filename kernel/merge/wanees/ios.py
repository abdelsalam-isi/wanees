"""iOS app — slice 6 (phase 2 slot).

Status: BLOCKED — not buildable in this cell, and the blockers are
environmental, not code. Recorded honestly (plan §1, §7):

- Needs macOS + Apple Developer ($99/yr) + TestFlight.
- The iOS build treats warnings in ``NanoMuse/`` as failures.
- The iOS tree is Swift, target iOS 16 (``android/src/ios/`` in the
  nanoMuse trial tree — read-only reference).

What IS done here: the pre-flight checklist + the rebrand surface list
(name, logo, colors, applicationId-equivalent bundle id, URL scheme,
store text) so the iOS build can start the moment a Mac + developer
account exist. Nothing is faked as built.
"""
from __future__ import annotations

BLOCKERS = [
    "macOS build host (this cell is Linux)",
    "Apple Developer account ($99/yr) + TestFlight",
    "iOS 16 SDK + Swift toolchain",
]

REBRAND_SURFACE = [
    "app name + logo + colors",
    "bundle id (io.github.nanomuse.app -> ours)",
    "URL scheme",
    "store text",
]

CHECKLIST = [
    "rebrand surface applied (name/logo/colors/bundle id/URL scheme)",
    "relay base URL repointed at our kernel hub (WS /v1/hub)",
    "pairing flow (POST /api/v1/auth/pair) instead of Cloud sign-in",
    "RiskGate card renders (180 s UI timeout, server 3600 s authority)",
    "warnings-as-failures clean in NanoMuse/ Swift sources",
    "TestFlight internal build + one live turn on a real iPhone",
]


def status() -> dict:
    return {"status": "blocked", "blockers": BLOCKERS,
            "rebrand_surface": REBRAND_SURFACE, "checklist": CHECKLIST,
            "note": "iOS is phase 2 by the plan; nothing here claims a build"}
