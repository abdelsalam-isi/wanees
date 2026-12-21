# Borrows B2–B5 — status fragment (for the parent to consolidate)

Taken 1 Dec 2026 (owner approval 00:35 EET). Full evidence:
`merge/proofs/BORROWS-B2-B5-PROOF-20261201.md`. Licence fragments:
`merge/proofs/THIRD-PARTY-B2-B5.md`.

| # | Borrow | Status | Proof |
|---|---|---|---|
| B2 | OpenMausBot quota/billing → kernel `quota` | TAKEN | `kernel/src/quota.ts` + `merge/wanees/quota_client.py`; `node kernel/test/quota.ts` 10/10; `tests.test_borrows_b2` 10/10; shared-ledger cross-check TS↔Python passed. Hook into `delegate.py::run_real()` LEFT for the parent (slice 1) — exact hook in `quota_client.py` header + proof file §B2. |
| B3 | open-design video provider skills → Hermes delegate video providers | TAKEN | `merge/wanees/agent/video_gen_{provider,registry}.py` + `merge/wanees/plugins/video_gen/{remotion,sora,venice_video,fal_video_edit}/`; `tests.test_borrows_b3` 16/16. All four register, report capabilities, fail closed without keys; job→poll→result proven on a fake transport. No live call made (no keys in staging) — live proof still owed. Source skill files NOT available locally; implemented from merge-map spec + public API docs. |
| B4 | open-design pptx skills → kernel `office-docs` | TAKEN | `merge/wanees/office_docs/pptx.py` + `kernel/src/office-docs.ts`; `tests.test_borrows_b4_b5` 10/10; `node kernel/test/office-docs.ts` 4/4. Real .pptx built + read back + LibreOffice-rendered to PDF. Artifact: `merge/proofs/evidence/borrows-b4-b5-deck.pptx`. Source skill files NOT available locally; implemented from merge-map spec. |
| B5 | goose xlsx tool design → `office-docs` (openpyxl port) | TAKEN | `merge/wanees/office_docs/xlsx.py` (same module/tests as B4). Real .xlsx built + read back; formulas stored as live formulas; LibreOffice computed `B6 =SUM(B3:B5)` = 1000. Artifact: `merge/proofs/evidence/borrows-b4-b5-book.xlsx`. Source Rust NOT available locally; design ported from merge-map spec. |

Kernel boots with both new modules (`quota`, `office-docs`);
existing smoke test still green; full merge suite green
(system python 68 OK + 1 skipped; office venv 77 OK).
