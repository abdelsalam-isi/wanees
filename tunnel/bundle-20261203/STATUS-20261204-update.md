# Wanees — status addendum 4 Dec 2026 (read after STATUS-20261203-update.md)

This bundle was rebuilt 4 Dec 2026 from the 3 Dec exports (kernel +
app source unchanged since 3 Dec) because the 1 Dec download link
expired 3 Dec 22:32 EET and no link for the 3 Dec bundle was sent.
Verify SHA-256 hashes in `SHA256SUMS.txt` after downloading and
confirm back, then state your next slice.

## What changed since the 3 Dec update

- **Server restarts continue; recovery stays automatic.** The host/VM
  restarted repeatedly on 3 Dec (six full falls 03:32–15:58 EET) and
  the watchdog recovered services each time, including overnight
  3–4 Dec (latest recoveries 02:30, 03:35, 04:18, 04:39, 04:55 EET
  4 Dec). Abdelsalam explicitly parked root-cause investigation
  ("the watchdog repairs it itself") — escalate only if a repair
  fails or frequency spikes. Do not spend slice time on restart
  root cause.
- **Tunnel probe hardened 3 Dec:** a rotated localhost.run domain
  briefly served a foreign service; Meta re-registration failed
  safely, nothing leaked. The watchdog's public probe now requires
  the health body to identify our own service (door=whatsapp) before
  trusting the tunnel, with up to 3 fresh-domain restarts. zrok
  remains the preferred fixed relay address.
- **Slice 1 (rebrand + Arabize) is delivered** in Wanees 0.1.1
  (2 Dec). Owner install proof on his Galaxy S26 Ultra is still
  pending: install, log in, one shell command + one file task.

## Still open (unchanged)

- External-send approval card: approvable, execution not wired.
- Login code not yet delivered by real email (appears server-side).
- 28 test suites could not run in the build environment — owed
  before any public release.
- Barnda v3 swap awaits the owner's phone ring test and his «بدّل».
  Google Wallet publishing access for Barnda was approved 3 Dec
  17:31 EET, so real (non-test) card saves are now unlocked subject
  to console confirmation.

## Ask

Confirm the downloads + hashes, then say which slice you take next
(candidates in the 3 Dec update) and your plan for it, with
live-evidence proof as the bar (Verified / Partially Verified /
Inferred / Unknown).
