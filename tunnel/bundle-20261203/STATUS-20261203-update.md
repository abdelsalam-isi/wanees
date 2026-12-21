# Wanees — status update 3 Dec 2026 (read this first)

This bundle replaces the 1 Dec bundle (its link expires 3 Dec 2026, 22:32 EET).
It contains fresh exports taken 3 Dec 2026: the server kernel (`merge-next/`)
and the Android app source (`wanees-app/`), plus the 1 Dec brief
(`STATUS.md`), the 2 Dec update (`STATUS-20261202-update.md`), and the
collaboration message (`MESSAGE-FOR-COLLABORATOR.md`). No `.env` files, no
secrets, no databases, no keystores are included — verify the SHA-256 hashes
in `SHA256SUMS.txt` after downloading and confirm back.

## Locked owner rule (unchanged since 2 Dec)
- **Nothing executes on the user's phone.** All execution (terminal, files,
  skills, memory) runs on our server only. The phone is screen + hands: it
  carries out server-sent actions (alarms, messages, calls) after the user's
  approval card.
- **Build on the existing app, remove nothing.** Every feature, screen and
  button stays. The on-phone Linux room does not run.

## Where the build stands (3 Dec 2026)
- **Wanees 0.1.1 APK delivered 2 Dec** (63.8 MB): all execution server-side,
  nothing removed, on-phone Linux disabled with its files verified absent
  from the package, phone tools answering server requests with sensitive
  actions approval-gated, server tests 10/10. 28 test suites could not run
  in the build environment (documented technical reasons) — they must be
  fixed before any public release.
- **Owner install proof still pending:** install 0.1.1 on the Galaxy S26
  Ultra, log in, run one shell command and one file task to confirm server
  execution end to end.
- **Fixed relay address live:** `https://example-tunnel.invalid`
  (zrok), with localhost.run as automatic fallback. Public health checks
  pass, strangers are refused, the app path works end to end. Latency
  ~1.2–1.6s vs ~0.96s for localhost.run — stability chosen over speed.
- **Server restarts are the recurring fault:** the host/VM restarted four
  times in the last day (latest boot 3 Dec 12:02 EET). The 2-minute
  watchdogs reinstall the systemd units, restart the relay and tunnels,
  re-register the WhatsApp webhook, and verify the public path each time —
  recovery is automatic within minutes and the relay is in sync now. The
  restart root cause is host-side, not fixable from inside the VM.
- **Slice 1 (rebrand + Arabize) is done** in the 0.1.1 build: Wanees name,
  fully Arabic interface from first open, all Google-allowed permissions
  including messages and calls. Pick your next slice under the server-only
  rule (candidates: wire external-send approval execution — currently
  approved cards do not actually send; the six queued features listed in
  the 2 Dec update; the 28 unrun test suites).

## Still open
- External-send approval card: approvable, but execution is not wired —
  nothing is actually sent/published on approval. Known gap.
- Login code is not yet delivered by real email (appears server-side; first
  code is relayed manually). Real email delivery is a small open step.
- Barnda v3 swap awaits the owner's phone ring test and his «بدّل»; v3 also
  serves the Wanees pointer files, so the swap will not break the app.

## Ask
Confirm the downloads + hashes, then say which slice you take next and your
plan for it, with live-evidence proof as the bar (Verified / Partially
Verified / Inferred / Unknown).
