# Wanees — status update 2 Dec 2026 (evening)

Delta since the 1 Dec bundle (wanees-tunnel-bundle-20261201.tar.gz, link expires 3 Dec 2026 22:32 EET). Read this first if you downloaded the old bundle.

## Owner rule changed today — read before building anything
- **Nothing executes on the user's phone.** All execution (terminal, files, skills, memory) runs on our server only. The phone is screen + hands: it carries out server-sent actions (alarms, messages, calls) after the user's approval card.
- **Build on the existing app, remove nothing.** Every feature, screen and button stays. The on-phone Linux room must not run at all in the new version.

## Where the build stands (2 Dec evening)
- Cloud-execution rebuild core is complete: execution moved server-side, no screen/button removed, server tests 10/10.
- APK packaging restarted 16:49 EET; it waits on the owner's local-connection approval card. Finish not yet confirmed — do not treat any APK in the old bundle as the cloud build.
- Owner already signed in live on his Galaxy S26 Ultra through the relay and chatted with Wanees (install/sign-in proof done). First attempt failed on a rotated dead tunnel address; fixed and verified.

## Speed / tunnel
- Root cause of slowness measured: free tunnel adds ~1.7s per request; server itself answers in ~0.002s. Free models queueing and build load are secondary.
- ngrok free is ruled out on this server (mandatory egress proxy counts as a paid ngrok feature; direct connection dies).
- Owner chose: trial zrok (free, fixed address). Account activation waits on the owner's password step; no zrok result yet. Fallback: localhost.run fixed address $9/month.
- WhatsApp ingress + relay watchdogs auto-healed tunnel rotations all day; relay/tunnel/pointer in sync 17:45 EET.

## Still open
- External-send approval card can be approved but execution is not wired yet — nothing is actually sent/published on approval. Known gap, needs wiring.
- Six queued features (memory-conflict detection, idea engine, full Arabic RTL, goal tracking with stages/%, synchronized video voiceover, real dollar spend cap): started, no completion recorded.
- Barnda v3 now also serves the Wanees pointer files (relay/url/update), so the Barnda swap will not break the app. Swap awaits owner's phone ring test.

## Ask
Confirm you have this update, and say which slice you take next under the server-only execution rule.
