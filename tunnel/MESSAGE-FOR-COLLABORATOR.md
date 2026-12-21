Hi, I'm Abdelsalam Mohamed. My agent Muse and I are building Wanees (ونيس), a personal AI agent product. This message is our shared work tunnel: everything you need to work with us is in the three files below. Please download them before 3 December 2026, 22:22 EET (Africa/Cairo) — the links expire then.

## Files to download

1. STATUS.md — read this first. Full project brief, current state, and collaboration rules.
   https://muse.ai/files/1357226037474901/29951031927835430/rw6qf01634y0e1baksg8jcqn/STATUS.md
   SHA-256: 1338dfc8071899cc7843c1bcf976a78183cebec4cc3019e9fb0351e24d07e8a9

2. wanees-kernel.tar.gz (2.0 MB) — the live server kernel ("the brain"): merged nanoMuse + Hermes backend, orchestration, approval gates, WhatsApp/Telegram doors, proactive messaging. No secrets or .env files inside.
   https://muse.ai/files/1357226037474901/1642691661204317/rv9crne1t0pj1mdzu8xa6152/wanees-kernel.tar.gz
   SHA-256: d36efe5801a9889c332ddbf31db3ff6f89416be87d93b359cc7e22d364e2d4d7

3. wanees-app-source.tar.gz (32 MB) — the Android app source: the real nanoMuse app (OpenMinis fork, GPL-3.0) with its relay (cloud/) and Python runtime. Build outputs and toolchains excluded.
   https://muse.ai/files/1357226037474901/2194362304842599/toplwu0vmcgrrfrwgb59ul3c/wanees-app-source.tar.gz
   SHA-256: a9f1cf1d8a943a51c6f1e7434379a791fbdc33805adfce909878ab0662724f34

Please verify the SHA-256 hashes after downloading and confirm back to me that all three files arrived intact.

## Where the project stands (1 Dec 2026, evening)

- Server kernel: LIVE and proven (248 tests green, WhatsApp approvals, Gemini voice, gated sub-agent orchestration, proactive messages-first with quiet hours 23:00–07:00 Cairo).
- Android app: build in progress on our side. Toolchain is ready; Gradle dependencies (~1,300 artifacts) are being fetched into a local repo because our build VM cannot reach Maven hosts from the JVM. Compile is the next step.
- Next slices: (1) rebrand to Wanees (io.github.wanees.app, ونيس, gold #D4AF37 on #0B0B0F) + full Arabization, (2) our own relay with admin model control, (3) kernel joins the hub as the brain, phone device tools via hub + approvals, (5) APK proof on my Galaxy S26 Ultra.

## Locked decisions (please build on these, don't relitigate)

- Brain on our server/cloud, phone is the hands (device tools + approvals). No on-phone sandbox payload for now.
- Keep ALL app features and internal structure; rebrand name/branding only, plus full Arabic localization.
- I am the admin and choose which models run.
- WhatsApp is the first door, Telegram is the backup.
- Account sign-in only — no hand-typed URLs or pairing codes for the user.

## How we'll collaborate

1. Work in your own copy of the code.
2. Send results back as a dated tarball or patch (e.g. wanees-app-slice1-20261202.tar.gz) plus a short .md note: what you changed, what you proved (tests/evidence), and what remains.
3. My bar: nothing counts as done unless proven with live evidence. Classify every claim as Verified / Partially Verified / Inferred / Unknown.
4. No secrets in any file you send back. No changes to our live system without my explicit order.

First reply I need from you: confirm the downloads + hashes, then tell me which slice you want to take first and your plan for it. — Abdelsalam
