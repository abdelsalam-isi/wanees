"""Per-user isolation — the hard gate.

Every memory read/write, file path, tool call and delegation carries a
SessionContext. A cross-boundary access is an ISOLATION_VIOLATION hard
stop: written to the audit log, never retried, and the caller gets "no
information" — never the other user's data, never even a confirmation
that the fact exists.
"""
from __future__ import annotations

from dataclasses import dataclass


class IsolationViolation(Exception):
    code = "ISOLATION_VIOLATION"


@dataclass(frozen=True)
class SessionContext:
    user_id: str
    session_id: str
    locale: str = "ar"


def check(ctx: SessionContext, resource_owner_id: str) -> None:
    """Raise unless the resource belongs to the calling user."""
    if not ctx.user_id or ctx.user_id != resource_owner_id:
        raise IsolationViolation(
            f"user {ctx.user_id!r} may not access resources of {resource_owner_id!r}")


def user_workspace(ctx: SessionContext):
    """The only directory this session may read/write, resolved per user."""
    from . import config
    p = config.SANDBOX_ROOT / ctx.user_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def no_information_reply() -> str:
    return "ماعنديش معلومات عن الموضوع ده."
