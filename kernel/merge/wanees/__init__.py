"""Wanees v1 thin slice — clean-room implementation in the kernel workspace.

No nanoMuse or Hermes source code is copied into this tree. The upstream
trees are referenced by path only (see config.py) and reached, when a live
model is configured, through the delegate adapter's subprocess bridge.
All mechanisms here (gate, memory, isolation, scheduler, study mode) are
written fresh for Wanees, stdlib-only, no dependencies.
"""
