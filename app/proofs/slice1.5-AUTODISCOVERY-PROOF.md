# Slice 1.5 proof: relay auto-discovery

Build: `~/workspace/wanees-app/apk/wanees-0.1.0.apk` (io.github.wanees.app 0.1.0/1).
On-device install and sign-in proof is Slice 5 (owner phone) and is NOT claimed here.

## What changed

- New file `app/src/main/java/io/github/nanomuse/cloud/WaneesRelayDiscovery.kt`:
  - `ensureBase()` (mutex-serialized): health-checks the stored cloud base with
    `GET <base>/healthz`; on a miss or failure it fetches the pointer
    `https://barnda.onegym.dpdns.org/wanees-relay.txt`, takes the first non-blank
    line, validates it with `RelayAddress.problem/normalize`, health-checks it,
    then stores it through `NanoMuseCloud.adoptDiscoveredBase()`.
  - `ensureBaseSoon()` runs the same check in the background at app start.
  - Outcome is `Ready(base, discovered)` or `Unreachable`. There is no fallback
    to any nanoMuse cloud.
- Marked edits in `NanoMuseCloud.kt`: `DEFAULT_BASE` is the pointer URL;
  `storedBase()`, `isOurs()`, `adoptDiscoveredBase()` (stores the base plus a
  discovered flag, updates the cloud provider instance, restarts the hub on
  change); manual `setBaseUrl()` clears the discovered flag so a person's own
  server choice is never overwritten. `PRIVACY_URL` points at
  `https://barnda.onegym.dpdns.org/wanees-privacy.html` (published, HTTP 200).
  Auth calls send `SignInIdentifier.normalizeForRelay()` so an Egyptian local
  number (01xxxxxxxxx) reaches the relay as +20… and gets its code.
- Marked edits in `CloudSignInScreen.kt`: discovery runs on open and on retry;
  the sign-in form stays gated until the relay answers; failure shows
  «مش قادر أوصل للسيرفر دلوقتي، جرب تاني» with a «حاول تاني» button; the
  "Use a different server" form stays available and its reset rediscovers ours.
- Marked edit in `MinisApp.kt`: `WaneesRelayDiscovery.ensureBaseSoon(this)`
  runs before the hub auto-starts.
- `scripts/rebrand.py` carries the pointer and privacy constants in its
  idempotent stage; `python3 scripts/rebrand.py --check` prints `clean`.
- New strings in all 18 locales: `nm_relay_connecting` («بنوصل بالسيرفر»),
  `nm_relay_unreachable`, `nm_relay_retry`; the identifier label now reads
  «رقم موبايل أو بريد إلكتروني».

## Code-path proof (call sites)

- App start: `MinisApp.kt` calls `WaneesRelayDiscovery.ensureBaseSoon(this)`.
- Sign-in open: `CloudSignInScreen.kt` runs discovery in `LaunchedEffect(Unit)`
  and on the retry button; submit is enabled only in the READY state.
- Stored-base retry: `ensureBase()` health-checks the stored base first; a
  failed check falls through to the pointer fetch in the same call.
- Adoption: `NanoMuseCloud.adoptDiscoveredBase()` persists the base and
  restarts the hub when it changed, so an already-open app follows a rotated
  tunnel without a restart.

## Live check (from this VM)

- Pointer: `curl https://barnda.onegym.dpdns.org/wanees-relay.txt` returns the
  current relay URL.
- Health: `curl <pointer-url>/healthz` returns HTTP 200 with
  `{"ok":true,"version":"0.31.1", ...}` and the four free models.
- Privacy and download pages: HTTP 200 on the same host.
- The relay itself now serves `privacy_url` =
  `https://barnda.onegym.dpdns.org/wanees-privacy.html` (PRIVACY_URL set in
  relay.env, service restarted, healthz 200 after restart).

## Build proof

- aapt2 badging: package `io.github.wanees.app`, versionCode 1, versionName
  `0.1.0`, application label (ar) «ونيس» — unchanged from Slice 1.
- Permissions: 73 lines — unchanged from Slice 1.
- Grep of the built config and sources: no `wanees-relay.invalid`, no
  nanoMuse cloud host in defaults; the pointer URL is present in code.
- Unit tests: `WaneesRelayDiscoveryTest` (7 tests: pointer parsing, stored
  base accepted when healthy, rediscovery on failure, unreachable outcome,
  no nanoMuse fallback) — all pass, inside the 66-test edited-area run
  recorded in the Slice 1.6 proof.
- APK: `~/workspace/wanees-app/apk/wanees-0.1.0.apk`, 63,080,907 bytes,
  sha256 `34ce23061578de31c6807aeafd7ab01b1a776904aab95dfe8366aa84fb8e67ef`
  (the final build carries Slices 1.5, 1.6, and 1.7 together).

## Unverified here

- On-device install, first-launch discovery, and code sign-in on the owner's
  phone: Slice 5.
- Real email delivery of the sign-in code: the relay code sender is still
  log-only; the first code is relayed to the owner by hand (Slice 2 gap).
- Durable ingress: the free tunnel rotates; the watchdog plus pointer absorb
  rotation. A paid stable domain remains an owner decision.
