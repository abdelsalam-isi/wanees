# Sidecar layout — merge staging (`merge/sidecar/`)

Per merge plan §3a/§3b. The two engines stay whole in their own trees
(read-only, never edited, never copied wholesale):

- nanoMuse main loop — `~/workspace/nanomuse-trial/` (runtime 1.0.9,
  GPL-3.0-or-later), Python 3.12 venv. Peer host `wanees-main`.
- Hermes delegated engine — `~/workspace/hermes-trial/` (v0.23.4, MIT),
  Python 3.14 venv. Peer host `wanees-hermes`.

What lives in THIS directory is merge-owned adapter code only, in the
shape of the destination it belongs to:

- `nanomuse/sentinel/policy.py` — borrow B1: trigger-scoped approval
  expiry, rebuilt in Python (Rakazo Apache-2.0 mechanism, no code copy).
  Loaded by file path from `wanees/approval_expiry.py`; it must never
  shadow the real `nanomuse` package on `sys.path`.
- `hermes/` — reserved for the delegate task adapter (plan §3a). Slice 1
  does not need a file here yet: the delegate runs the real Hermes tree
  read-only through `wanees/_hermes_driver.py` (full `run_conversation()`
  turn loop, allowlisted toolsets), and the IPC peer host is
  `wanees/ipc_host.py --role hermes`.

Why no vendored copies (plan §8 R3): lifting Hermes by package boundary
means running it as-is behind the task adapter and changing nothing
inside its files in slice 1 except the `HERMES_HOME` re-rooting. Copying
either tree into the sidecar now would create a second copy to drift;
vendoring, if ever wanted, is a slice-6 decision, not a slice-1 one.

Licences: nanoMuse GPL-3.0-or-later, Hermes MIT, B1 Rakazo Apache-2.0
(attribution: `merge/proofs/THIRD-PARTY-B1.md`). The merged backend
stays GPL-3.0-or-later.
