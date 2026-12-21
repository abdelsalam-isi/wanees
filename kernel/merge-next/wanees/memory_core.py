"""Memory-core plugin — OpenClaw take (slice 3, MIT).

Source (verified on disk, read-only):
``~/workspace/wanees-trials/projects/openclaw-main/extensions/memory-core``
+ ``extensions/memory-lancedb`` (``lancedb-custody.ts``) +
``extensions/memory-core/search-api.ts``. OpenClaw memory is the #1
memory in the sweep (H6 44/50): a memory-core extension with a LanceDB
vector store, a memory-wiki, and a search API.

Form of the take (MIT, with attribution): the SEARCH API + the
capture/recall shape, rebuilt in Python over the ONE product store
(``memory.db`` — nanoMuse's store, not a second store). Vector backend:
``lancedb`` is NOT installed in staging, so the vector index is a
file-backed TF-IDF vector store (``data/memory_vectors.json``) with the
same interface a LanceDB backend would plug into (``VectorBackend``
protocol — swap the backend, keep the API). Nothing is copied from the
TypeScript sources; the mechanism (capture -> index -> ranked search
with recency) is reimplemented.

API: ``search(ctx, query, limit)`` -> ranked facts with scores;
``capture(ctx, text, source)`` -> store + index; ``forget`` via
``memory.forget_fact`` (unchanged). Recall stays user-scoped: the SQL
itself filters on user_id, and isolation.check() runs on top.
"""
from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path

from . import config, isolation, memory
from .isolation import SessionContext

_STOP = set("من في على إلى أن ما لا لم هل يا ده دي دا هو هي كان كانت the a an of to in".split())


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[\w\u0600-\u06FF]+", (text or "").lower())
    out = []
    for w in words:
        if w in _STOP or len(w) <= 1:
            continue
        out.append(w)
        if w.startswith("ال") and len(w) > 3:
            out.append(w[2:])
    return out


def _vec_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "memory_vectors.json"


def _load_index() -> dict:
    p = _vec_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save_index(index: dict) -> None:
    _vec_path().write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")


def capture(ctx: SessionContext, key: str, value: str,
            source: str = "memory-core") -> dict:
    """Store a fact AND index its TF-IDF vector (capture -> index)."""
    isolation.check(ctx, ctx.user_id)
    memory.save_fact(ctx, key, value, source=source)
    index = _load_index()
    user_index = index.setdefault(ctx.user_id, {})
    toks = _tokens(key + " " + value)
    vec: dict[str, float] = {}
    for t in toks:
        vec[t] = vec.get(t, 0.0) + 1.0
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    user_index[key] = {"vec": {t: v / norm for t, v in vec.items()},
                       "updated_at": time.time()}
    _save_index(index)
    return {"key": key, "tokens": len(toks), "source": source}


def search(ctx: SessionContext, query: str, limit: int = 5) -> list[dict]:
    """Ranked search API: cosine similarity over TF-IDF vectors, blended
    with recency (same blend family as nanoMuse recall: keyword + recency).
    Returns ONLY this user's facts, with scores."""
    isolation.check(ctx, ctx.user_id)
    qt = _tokens(query)
    if not qt:
        return []
    qvec: dict[str, float] = {}
    for t in qt:
        qvec[t] = qvec.get(t, 0.0) + 1.0
    qnorm = math.sqrt(sum(v * v for v in qvec.values())) or 1.0
    qvec = {t: v / qnorm for t, v in qvec.items()}
    index = _load_index().get(ctx.user_id, {})
    now = time.time()
    scored = []
    for key, entry in index.items():
        vec = entry.get("vec", {})
        cos = sum(qvec.get(t, 0.0) * w for t, w in vec.items())
        if cos <= 0:
            continue
        age_days = max(0.0, (now - entry.get("updated_at", now)) / 86400.0)
        recency = 1.0 / (1.0 + age_days)
        score = round(0.7 * cos + 0.3 * recency, 4)
        value = memory.get_fact(ctx, key)
        if value is None:
            continue
        scored.append({"key": key, "value": value, "score": score,
                       "cosine": round(cos, 4), "recency": round(recency, 4)})
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:limit]


def reindex_user(ctx: SessionContext) -> int:
    """Rebuild this user's vector index from memory.db (repair path)."""
    isolation.check(ctx, ctx.user_id)
    facts = memory.recall(ctx, "", limit=1000)
    index = _load_index()
    index[ctx.user_id] = {}
    _save_index(index)
    for f in facts:
        capture(ctx, f["key"], f["value"], source=f.get("source", "reindex"))
    return len(facts)
