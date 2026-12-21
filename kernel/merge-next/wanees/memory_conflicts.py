"""Semantic memory-conflict detection — §D-a (build-new).

The memory store (``memory.save_fact``) replaces a fact silently when the
same key is saved again, and happily stores two contradictory facts under
different keys («بيحب القهوة» + «مش بيحب القهوة»). This module is the
guard in front of that store:

- ``detect_conflict(ctx, key, value)`` — same-key/different-value, plus a
  semantic scan over the user's other facts: TF-IDF cosine similarity
  (tokenization reused from ``memory_core._tokens``; the persisted vector
  index is consulted when present, direct computation otherwise — the
  store is never mutated by detection) combined with contradiction
  signals: sentiment flips (negation asymmetry مش/ليس/لا/not… and
  antonym pairs بيحب/بيكره, likes/hates…), and differing numbers on the
  same subject. A contradiction needs a SHARED subject token, so
  «بيحب القهوة» vs «مش بيحب الشاي» is not a conflict.
- ``save_with_conflict_check(...)`` — the save path the coordinator wires
  into ``tools.tool_remember`` (replacing the direct ``memory.save_fact``
  call). On conflict it stores a PENDING row and returns an Arabic
  question WITHOUT overwriting; the old value stays authoritative until
  the user decides.
- ``resolve_conflict(ctx, conflict_id, keep)`` — applies the chosen
  value through ``memory.save_fact`` (via ``memory_core.capture`` so the
  vector index stays fresh) and marks the row resolved. keep="new" on a
  semantic conflict also forgets the contradicted old fact, otherwise
  the contradiction would live on and re-trigger forever.
- ``handle_conflict_reply(ctx, text)`` — chat hook (wired in
  ``main_loop._route``): «خلي الجديد» / «خلي القديم» resolves the
  oldest pending conflict; anything else returns None.

Pending rows live in ``data/memory_conflicts.db``. All access is
user-scoped and isolation-checked, exactly like the memory store.
"""
from __future__ import annotations

import math
import re
import sqlite3
import time
from pathlib import Path

from . import config, isolation, memory, memory_core
from .isolation import SessionContext

# ---------------------------------------------------------------- lexicon
_NEGATION_WORDS = {
    "مش", "مو", "ليس", "ليست", "لا", "لأ", "ما", "مفيش", "مافيش", "أبدا",
    "never", "not", "no", "cannot",
}
_POS_VERBS = {"بيحب", "يحب", "بحب", "بيفضل", "يفضل", "بفضل",
              "likes", "like", "loves", "love", "prefers", "prefer"}
_NEG_VERBS = {"بيكره", "يكره", "بكره", "hates", "hate", "dislikes", "dislike"}
_DESIRE_VERBS = {"عايز", "عاوز", "عايزة", "عاوزة", "wants", "want"}
# Tokens that carry polarity, not subject matter — excluded when looking
# for the shared subject of two statements.
_POLARITY_TOKENS = _NEGATION_WORDS | _POS_VERBS | _NEG_VERBS | _DESIRE_VERBS
_ANTONYM_PAIRS = [
    ("بيحب", "بيكره"), ("يحب", "يكره"), ("بحب", "بكره"),
    ("بيفضل", "بيكره"), ("عايز", "رافض"), ("عاوز", "رافض"),
    ("موافق", "رافض"), ("مبسوط", "زعلان"), ("likes", "hates"),
    ("loves", "hates"), ("wants", "refuses"), ("happy", "sad"),
]
_SIMILARITY_FLOOR = 0.30


# ---------------------------------------------------------------- storage
def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "memory_conflicts.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS conflicts(
        id INTEGER PRIMARY KEY, user_id TEXT NOT NULL,
        key TEXT NOT NULL, old_key TEXT,
        old_value TEXT, new_value TEXT NOT NULL,
        kind TEXT, status TEXT NOT NULL DEFAULT 'pending',
        resolution TEXT, created_at REAL, resolved_at REAL)""")
    return c


def _row_to_dict(r) -> dict:
    return {"id": r[0], "user_id": r[1], "key": r[2], "old_key": r[3],
            "old_value": r[4], "new_value": r[5], "kind": r[6],
            "status": r[7], "resolution": r[8], "created_at": r[9],
            "resolved_at": r[10]}


_COLS = "id,user_id,key,old_key,old_value,new_value,kind,status,resolution,created_at,resolved_at"


# ---------------------------------------------------------------- text utils
def _normalize(text: str) -> str:
    t = (text or "").lower().strip()
    t = re.sub(r"[\u064b-\u0652]", "", t)  # Arabic diacritics
    t = t.replace("إ", "ا").replace("أ", "ا").replace("آ", "ا")
    t = t.replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", t)


def _raw_tokens(text: str) -> list[str]:
    return re.findall(r"[\w\u0600-\u06FF]+", (text or "").lower())


def _has_negation(text: str) -> bool:
    low = (text or "").lower()
    if "n't" in low:  # don't / doesn't / isn't …
        return True
    for tok in _raw_tokens(text):
        if tok in _NEGATION_WORDS:
            return True
        # Arabic circumfix negation: مبيحبش / مبحبش / معايزش (مـ…ش)
        if len(tok) > 3 and tok.startswith("م") and tok.endswith("ش"):
            return True
    return False


def _sentiment(text: str) -> int:
    """+1 likes/wants, -1 hates/negated-like, 0 no polarity verb."""
    toks = set(_raw_tokens(text))
    base = 0
    if toks & _POS_VERBS or toks & _DESIRE_VERBS:
        base = 1
    if toks & _NEG_VERBS:
        base = -1
    if _has_negation(text) and base != 0:
        base = -base
    return base


def _subject_tokens(text: str) -> set[str]:
    return {t for t in memory_core._tokens(text)
            if t not in _POLARITY_TOKENS and not t.isdigit()}


def _numbers(text: str) -> set[str]:
    t = (text or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    out = set()
    for m in re.findall(r"\d+(?:\.\d+)?", t):
        f = float(m)
        out.add(str(int(f)) if f == int(f) else str(f))
    return out


def _idf(corpus_tokens: list[list[str]]) -> dict[str, float]:
    n = len(corpus_tokens)
    df: dict[str, int] = {}
    for toks in corpus_tokens:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    return {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}


def _tfidf_cosine(a_text: str, b_text: str, idf: dict[str, float]) -> float:
    def vec(text: str) -> dict[str, float]:
        v: dict[str, float] = {}
        for t in memory_core._tokens(text):
            v[t] = v.get(t, 0.0) + idf.get(t, 1.0)
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}
    va, vb = vec(a_text), vec(b_text)
    return sum(va.get(t, 0.0) * w for t, w in vb.items())


def _contradiction(new_value: str, old_value: str) -> tuple[bool, str]:
    """(is_contradiction, signal) — needs a shared subject token."""
    shared = _subject_tokens(new_value) & _subject_tokens(old_value)
    if not shared:
        return False, ""
    sn, so = _sentiment(new_value), _sentiment(old_value)
    if sn * so < 0:
        toks_n, toks_o = set(_raw_tokens(new_value)), set(_raw_tokens(old_value))
        for x, y in _ANTONYM_PAIRS:
            if (x in toks_n and y in toks_o) or (y in toks_n and x in toks_o):
                return True, "antonym"
        return True, "negation"
    if sn == 0 and so == 0 and _has_negation(new_value) != _has_negation(old_value):
        return True, "negation"
    nn, no = _numbers(new_value), _numbers(old_value)
    if nn and no and nn != no:
        return True, "numbers"
    return False, ""


_SIGNAL_AR = {
    "antonym": "الكلام الجديد عكس معلومة عندي عن نفس الموضوع.",
    "negation": "الكلام الجديد بينفي معلومة عندي عن نفس الموضوع.",
    "numbers": "الأرقام في الكلام الجديد مختلفة عن معلومة عندي عن نفس الموضوع.",
}


# ---------------------------------------------------------------- detection
def detect_conflict(ctx: SessionContext, key: str, value: str) -> dict:
    """Detect whether saving (key, value) contradicts stored memory."""
    isolation.check(ctx, ctx.user_id)
    no_conflict = {"conflict": False, "existing": None, "kind": None,
                   "similarity": 0.0, "explanation_ar": ""}

    existing_same = memory.get_fact(ctx, key)
    facts = memory.recall(ctx, "", limit=1000)
    corpus = [memory_core._tokens(f["key"] + " " + f["value"]) for f in facts]
    corpus.append(memory_core._tokens(key + " " + value))
    idf = _idf(corpus)

    if existing_same is not None:
        if _normalize(existing_same) == _normalize(value):
            return no_conflict  # identical re-save is not a conflict
        sim = _tfidf_cosine(key + " " + value, key + " " + existing_same, idf)
        return {"conflict": True,
                "existing": {"key": key, "value": existing_same},
                "kind": "same_key_different_value",
                "similarity": round(sim, 4),
                "explanation_ar": "المعلومة الجديدة مختلفة عن اللي عندي لنفس البند."}

    # Semantic scan: TF-IDF cosine over the user's facts (the persisted
    # memory_core index is consulted too when it has candidates).
    index_hits = {h["key"]: h.get("cosine", 0.0)
                  for h in memory_core.search(ctx, key + " " + value, limit=10)}
    best: dict | None = None
    for f in facts:
        if f["key"] == key:
            continue
        if _normalize(f["value"]) == _normalize(value):
            continue  # same fact under another key — duplicate, not conflict
        sim = _tfidf_cosine(key + " " + value, f["key"] + " " + f["value"], idf)
        sim = max(sim, index_hits.get(f["key"], 0.0))
        contra, signal = _contradiction(value, f["value"])
        if contra and sim >= _SIMILARITY_FLOOR:
            if best is None or sim > best["similarity"]:
                best = {"conflict": True,
                        "existing": {"key": f["key"], "value": f["value"]},
                        "kind": "semantic", "similarity": round(sim, 4),
                        "explanation_ar": _SIGNAL_AR.get(signal, _SIGNAL_AR["negation"])}
    return best or no_conflict


# ---------------------------------------------------------------- save/resolve
def save_with_conflict_check(ctx: SessionContext, key: str, value: str,
                             source: str = "user",
                             resolution: str | None = None) -> dict:
    """Save a fact, surfacing contradictions instead of overwriting.

    resolution="new" forces the save; resolution="old" keeps the stored
    value. With resolution=None a conflict parks a PENDING row and the
    stored value is left untouched.
    """
    isolation.check(ctx, ctx.user_id)
    if resolution == "new":
        memory_core.capture(ctx, key, value, source=source)
        return {"status": "saved", "key": key, "value": value}
    if resolution == "old":
        return {"status": "kept_old", "key": key,
                "value": memory.get_fact(ctx, key)}

    det = detect_conflict(ctx, key, value)
    if not det["conflict"]:
        memory_core.capture(ctx, key, value, source=source)
        return {"status": "saved", "key": key, "value": value}

    existing = det["existing"] or {"key": key, "value": None}
    c = _conn()
    try:
        dup = c.execute(
            "SELECT id FROM conflicts WHERE user_id=? AND key=? AND new_value=?"
            " AND status='pending'", (ctx.user_id, key, value)).fetchone()
        if dup:
            conflict_id = dup[0]
        else:
            cur = c.execute(
                "INSERT INTO conflicts(user_id,key,old_key,old_value,new_value,"
                "kind,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (ctx.user_id, key, existing["key"], existing["value"], value,
                 det["kind"], "pending", time.time()))
            c.commit()
            conflict_id = cur.lastrowid
    finally:
        c.close()
    message_ar = (f"عندي معلومة بتقول «{existing['value']}» ودلوقتي المعلومة "
                  f"الجديدة «{value}». أنهي الصح؟ قولّي «خلي الجديد» أو «خلي القديم».")
    return {"status": "conflict", "conflict_id": conflict_id,
            "kind": det["kind"], "existing": existing, "new_value": value,
            "similarity": det["similarity"],
            "explanation_ar": det["explanation_ar"], "message_ar": message_ar}


def list_pending_conflicts(ctx: SessionContext) -> list[dict]:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        rows = c.execute(
            f"SELECT {_COLS} FROM conflicts WHERE user_id=? AND status='pending'"
            " ORDER BY created_at, id", (ctx.user_id,)).fetchall()
    finally:
        c.close()
    return [_row_to_dict(r) for r in rows]


def resolve_conflict(ctx: SessionContext, conflict_id: int,
                     keep: str = "new") -> dict:
    """Apply the user's choice: keep="new" stores the new value (and
    forgets a contradicted old fact under a different key); keep="old"
    leaves memory exactly as it was."""
    isolation.check(ctx, ctx.user_id)
    if keep not in ("new", "old"):
        raise ValueError(f"keep must be 'new' or 'old', got {keep!r}")
    c = _conn()
    try:
        row = c.execute(f"SELECT {_COLS} FROM conflicts WHERE user_id=? AND id=?",
                        (ctx.user_id, conflict_id)).fetchone()
    finally:
        c.close()
    if not row:
        return {"status": "not_found", "conflict_id": conflict_id}
    rec = _row_to_dict(row)
    if rec["status"] != "pending":
        return {"status": "already_resolved", "conflict_id": conflict_id,
                "resolution": rec["resolution"]}

    if keep == "new":
        memory_core.capture(ctx, rec["key"], rec["new_value"],
                            source="conflict-resolution")
        if rec["old_key"] and rec["old_key"] != rec["key"]:
            memory.forget_fact(ctx, rec["old_key"])
        applied = rec["new_value"]
        message_ar = f"تمام، خليت الجديد: «{applied}» ✔"
    else:
        applied = rec["old_value"]
        message_ar = f"تمام، خليت القديم: «{applied}» ومسجلتش الجديد."

    c = _conn()
    try:
        c.execute("UPDATE conflicts SET status='resolved', resolution=?,"
                  " resolved_at=? WHERE id=?", (keep, time.time(), conflict_id))
        c.commit()
    finally:
        c.close()
    return {"status": "resolved", "conflict_id": conflict_id, "keep": keep,
            "key": rec["key"], "value": applied, "message_ar": message_ar}


# ---------------------------------------------------------------- chat hook
_NEW_PHRASES = {"الجديد", "جديد", "خلي الجديد", "خليها الجديد", "الجديد صح",
                "الجديد هو الصح", "خلي الجديد صح"}
_OLD_PHRASES = {"القديم", "قديم", "خلي القديم", "خليها القديم", "القديم صح",
                "القديم هو الصح", "خلي القديم صح"}


def handle_conflict_reply(ctx: SessionContext, text: str) -> str | None:
    """Resolve the oldest pending conflict when the user answers
    «خلي الجديد» / «خلي القديم». Returns None for anything else (and
    when nothing is pending) so normal chat routing continues."""
    pending = list_pending_conflicts(ctx)
    if not pending:
        return None
    t = re.sub(r"[؟?!.,،؛:]+", "", (text or "").strip()).strip()
    t = re.sub(r"\s+", " ", t)
    keep = None
    if t in _NEW_PHRASES or t.startswith("خلي الجديد") or "الجديد صح" in t:
        keep = "new"
    elif t in _OLD_PHRASES or t.startswith("خلي القديم") or "القديم صح" in t:
        keep = "old"
    if keep is None:
        return None
    res = resolve_conflict(ctx, pending[0]["id"], keep=keep)
    reply = res.get("message_ar", "")
    remaining = len(list_pending_conflicts(ctx))
    if remaining:
        reply += (f" لسه فيه {remaining} تعارض مستني قرارك — "
                  "قولّي «خلي الجديد» أو «خلي القديم».")
    return reply
