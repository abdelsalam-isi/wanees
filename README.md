# Wanees (ونيس)

Arabic-first proactive AI assistant: a cloud brain with phone/tablet
"hands" — the device app is a thin client, the intelligence and memory
live on the server.

## Layout

| Folder | What it is |
|---|---|
| `kernel/` | Backend kernel: agent core, memory, hub, channels (WhatsApp Business API + Telegram doors), dashboard, contracts, tests and proofs. Contains `v1/`, `merge/` and `merge-next/` generations plus the TypeScript `kernel/` and `contracts/`. |
| `app/` | Client app (Android/iOS/web), cloud console, harness, docs and tests. |
| `relay/` | Relay service: supervisor/watchdog scripts, systemd units, tunnel setup (zrok/ngrok) and proof scripts. |
| `tunnel/` | Collaboration/status notes for the tunnel bundles (archives and APKs are not committed). |
| `tablet-robot/` | Wanees tablet-robot: plan, protocol, test checklist, native Android skeleton and web prototype. |

## Configuration

No secrets are committed. Copy the `config.env.example` /
`config.example.toml` templates in each component to a local `.env` /
config file and fill in your own provider keys, WhatsApp/Meta
credentials and phone numbers. Runtime data, databases, logs and
build artifacts are git-ignored.

## License

See `app/LICENSE` and the third-party notices in each component
(`THIRD_PARTY_NOTICES.md`, `LICENSE-NOTICE.md`).
