# Wanees v1 — thin slice

Working code, not stubs. Stdlib-only Python, no dependencies, no secrets.

## Run

```bash
cd ~/workspace/wanees-backend-kernel/v1
python3 -m wanees.run turn --user user-a --text "دور على خطة الدمج"
python3 -m wanees.run tick
python3 -m wanees.run status --user user-a
python3 -m wanees.run approve --card appr-XXXX --user user-a --decision approved
python3 -m telegram.simulate_update     # no token, no network
python3 -m dashboard.server             # http://127.0.0.1:3101/
python3 -m unittest discover -s tests -v
python3 -m proofs.run_proofs            # live proofs + 3 real tasks
```

## Layout

- `wanees/` — the loop: main_loop, bus, audit/meter, isolation, memory,
  gate, tools, delegate (Hermes), scheduler, outbox, study, arabic, run
- `telegram/` — fallback chat door (Bot API adapter; token from env)
- `whatsapp/` — PRIMARY chat door (Business Cloud API webhook adapter;
  design + go-live checklist in BUSINESS-API-DESIGN.md)
- `tests/` — unit tests; `proofs/` — live-proof runner + evidence
- `data/` — runtime state (SQLite, JSONL audit, meter). Not shipped.

## Notes

- nanoMuse is GPL-3.0: Wanees must be open-source if its code ships in
  it. This slice copies no upstream code — see BUILD-NOTES.md.
- No live LLM in this slice (no provider key configured): the engine is
  local-deterministic, cost $0.00. WhatsApp live needs the owner's
  Business API credentials; Telegram live needs his BotFather token.
