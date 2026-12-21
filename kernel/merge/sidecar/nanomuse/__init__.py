"""Sidecar nanoMuse package (merge staging).

The sidecar holds merge-owned code that lives in nanoMuse's shape:
``sentinel/policy.py`` carries borrow B1 (trigger-scoped approval expiry,
rebuilt in Python). The real nanoMuse tree itself is NOT copied here —
it stays read-only at ``~/workspace/nanomuse-trial`` and is referenced
by path (see ``merge/sidecar/README.md``). This file must never shadow
the real ``nanomuse`` package on ``sys.path``; it is loaded by file path
only (see ``wanees/approval_expiry.py``).
"""
