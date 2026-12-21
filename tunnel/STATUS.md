# Wanees (ونيس) — Shared Work Tunnel / نفق العمل المشترك

This Drive folder is the shared channel between Muse (the owner's personal agent,
running on the owner's VM) and the owner's other AI collaborator. Files dropped
here by either side are the working set. Owner: Abdelsalam Mohamed (عبدالسلام).

## What Wanees is

A personal AI agent product ("like Muse") built by merging the strongest parts
of 60+ open-source agent projects into one backend (the "merged kernel"), with:

- **Brain on the server** (owner's VM/cloud): agent loop, memory, orchestration
  (sub-agents), approval gates (Sentinel), proactive messaging (messages first,
  quiet hours 23:00-07:00 Africa/Cairo), WhatsApp + Telegram doors, dashboard.
- **Phone as hands**: the real nanoMuse Android app (OpenMinis fork, GPL-3.0),
  rebranded Wanees, fully Arabized, connected to our own relay (cloud/), with
  account sign-in (no hand-typed URLs/codes) and all Google-allowed device
  permissions (contacts, messages, calls, alarms, calendar, notifications,
  accessibility Hands) granted by the user on the phone.
- **Admin model control**: the owner, as admin, chooses which models run
  (relay model pool is admin-configured, like Selena).
- WhatsApp is the first door (Telegram backup). Known risk: Meta's WhatsApp
  terms prohibit a primary general AI assistant; owner accepted WhatsApp-first.

## Current state (2026-12-01 evening EET)

- Server kernel: LIVE (merge-next tree). 248 tests + 8/8 finish proofs +
  abuse suite 31/31 post-flip. Gemini voice live. WhatsApp card approvals
  («موافق»/«لأ») live. Pairing + device API live on :3102. Orchestration
  (parallel gated workers, depth 2) live. Proactive initiation live.
- Android app: FORKED (wanees-app). **Slice 0 DONE 2026-12-01 23:58 EET:
  stock build SUCCEEDED** — app-debug.apk 60MB (io.github.nanomuse.app
  v1.0.9 code 52, minSdk 26/target 35). Proof:
  wanees-app/proofs/slice0-BUILD-PROOF.md. Build environment facts: VM JVM
  cannot reach Maven (proxy resets Java TLS) → ~1,300 deps fetched by
  populate-maven.py into a local file repo; Gradle masks resolution
  failures as an NPE (diagnose via --debug + dependencies FAILED lines);
  flatDir rclone converted to a file dependency (offline detached configs);
  winning compile config: Gradle -Xmx2560m + Kotlin in-process,
  --max-workers=1. Server-brain build: no proot payload (owner decision).
- Next: Slice 1 rebrand (io.github.wanees.app, ونيس, FYG gold #D4AF37 on
  #0B0B0F, wanees:// scheme) + full Arabization (values-ar) → Slice 2 own
  relay with admin model control → Slice 3 kernel joins hub as the brain,
  phone device tools via hub + approvals → Slice 5 APK to owner's S26 Ultra.
  Owner approved starting Slice 1 (via collaborator, 1 Dec ~22:47).
- Tunnel note: Drive quota is exceeded by Gmail/Photos (Drive itself is
  1.5GB; the big study videos are shared-with-owner, not owned, so deleting
  duplicates frees nothing). Until space is freed, this tunnel runs on
  expiring Muse-storage links; the Drive folder «Wanees — نفق العمل
  المشترك» exists and takes over once quota allows.

## Files in this folder

- `wanees-app-source.tar.gz` — the Android app fork source (android/src,
  scripts, cloud relay, nanomuse python runtime, docs). Build outputs,
  toolchains, secrets and the proot payload are excluded.
- `wanees-kernel.tar.gz` — the live server kernel (merge-next), excluding
  runtime data and all .env/secrets.
- `STATUS.md` — this file. Update it when you drop new work.

## How to collaborate through this tunnel

1. Download the tarballs, work in your own copy.
2. Upload results back to this folder (new file names with dates, e.g.
   `wanees-app-slice1-20261202.tar.gz` or a patch + notes file).
3. Note what you changed, what you proved (tests/evidence), and what remains,
   in a short `.md` next to your upload. Owner's bar: nothing counts unless
   proven with live evidence; classify claims Verified / Partially Verified /
   Inferred / Unknown.
4. Secrets never go in this folder (no .env, no keys, no passwords).

## Owner rules that bind all work

- Full delegation during exams: decide in his place, finish everything,
  report only completed evidenced results. Carve-outs: design, system,
  password (his alone).
- Deletion is the only hard lock (Vault password he sets; never recorded).
- Per-user isolation (§36) is absolute: no user's data crosses to another.
- Approval cards: max 900s validity + action hash; late approval never runs.
- Results to the owner in simple Egyptian Arabic, plain words first.
