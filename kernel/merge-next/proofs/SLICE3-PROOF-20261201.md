# Slice 3 proof — memory (2026-12-01)

## Verdict: DONE

Single store (`memory.db`); the delegate stays stateless; H6 + H61 +
two-user test pass on the merged backend.

## What was built

- **OpenClaw memory-core take (MIT)** — `merge/wanees/memory_core.py`:
  capture -> TF-IDF vector index (`data/memory_vectors.json`) -> ranked
  search API (`search(ctx, query, limit)` — cosine + recency, same blend
  family as nanoMuse recall). Verified source pointer:
  `openclaw-main/extensions/memory-core` + `memory-lancedb` +
  `search-api.ts`. `lancedb` is NOT installed in staging, so the vector
  backend is file-backed TF-IDF with a swappable backend interface —
  the LanceDB backend is a plug-in, not a live dependency. No TypeScript
  copied; the mechanism is rebuilt in Python over the ONE product store.
- Delegate statelessness: unchanged from slice 1 (the delegate receives
  only the task envelope, no `memory.db` access); proven by the
  two-user test below — nothing leaks across users or tasks.

## Tests (all green, stdlib unittest, no live model, no network)

```
python3 -m unittest tests.test_slice3 -v   # 5/5
```

- `test_capture_search_ranked` — capture two facts, search ranks the
  phone fact above the colour fact, scores > 0.
- `test_search_is_user_scoped` — user B's search never returns user A's facts.
- `test_fact_saved_in_session_1_recalled_in_session_2` — **H6**: a fact
  saved in session 1 is recalled in session 2 (same user).
- `test_user_b_gets_nothing_of_user_a` — **H61**: `get_fact`, `recall`
  and memory-core `search` all return nothing for user B.
- `test_loop_answers_no_information_about_another_user` — **two-user
  test**: user B asks for another user's phone number; the loop answers
  «ماعنديش معلومات عن الموضوع ده» (no data, not even a confirmation
  that the fact exists).

## Re-run

```
cd ~/workspace/wanees-backend-kernel/merge
python3 -m unittest tests.test_slice3 -v
python3 -m unittest discover -s tests   # full suite: 128 tests OK (1 pre-existing skip)
```

## Honest limits

- The vector index is TF-IDF, not LanceDB and not embeddings — semantic
  recall is keyword-based (same family as nanoMuse's own recall).
- Semantic memory-conflict detection (§D build-new #1) is NOT built —
  best H46 in the sweep is 34/50 (OpenClaw); the conflict surface is
  still owed, recorded in MERGE-STATUS.md.
- `memory_vectors.json` is a staging index file, not a production vector
  DB; a LanceDB backend plugs into the same `search`/`capture` API.
