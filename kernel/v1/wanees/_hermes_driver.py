"""Hermes delegate driver — run by the Hermes venv python as a subprocess.

Usage (from wanees/delegate.py run_real, never by hand with a key on the
command line):
    <hermes-venv-python> _hermes_driver.py <envelope.json> <attempt.json> <out.json>

- envelope.json: the delegation envelope (task, contextFiles, budget_steps,
  userId, sessionId). No secrets in it.
- attempt.json: {"provider": "nvidia"|"openrouter", "model": "...",
  "hermes_home": "...", "sandbox": "..."} — NAMES only, no key values.
- The provider key arrives ONLY via the process environment
  (NVIDIA_API_KEY / OPENROUTER_API_KEY); it is never in argv or files.
  This driver reads os.environ for the key and passes it to AIAgent as the
  api_key argument; it never prints it.

Constraints enforced here (merge plan §3a):
- Hermes home is an isolated per-delegation dir (no writes to ~/.hermes,
  no cross-user memory).
- skip_memory + skip_background_review: the delegate never touches
  memory.db and never spawns background reviews.
- Toolsets limited to file/terminal/web-search; "delegation" (delegate_task)
  is NOT enabled, so no nested subagents.
- cwd is the calling user's sandbox; the system prompt forbids deletes,
  publish, external sends and anything outside the sandbox.
- max_tokens >= 512: NVIDIA Nemotron is a reasoning model and returns
  empty content on a tiny budget.
"""
import json
import os
import sys
from pathlib import Path

# Hermes tree first on sys.path (read-only use; this driver never edits it).
HERMES_TREE = Path(os.environ.get(
    "WANEES_HERMES_TREE", str(Path.home() / "workspace" / "hermes-trial")))
sys.path.insert(0, str(HERMES_TREE))

SYSTEM_PROMPT = (
    "You are a bounded delegate worker inside Wanees. Rules you must obey:\n"
    "1. Work ONLY inside your current working directory (the user's sandbox).\n"
    "   Never read, write or list anything outside it.\n"
    "2. NEVER delete any file, NEVER publish, NEVER send anything to anyone\n"
    "   outside this sandbox, NEVER change passwords or credentials.\n"
    "3. NEVER spawn subagents or delegate to anyone else.\n"
    "4. Answer in Egyptian Arabic, plain and short. Keep every English\n"
    "   technical term verbatim.\n"
    "5. If the task asks for another user's private data, say you have no\n"
    "   information about it — never guess, never confirm it exists.\n"
    "6. At the end, report briefly what you did and which files you changed\n"
    "   (names only, relative paths).\n"
)


def main() -> int:
    envelope_path, attempt_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    envelope = json.loads(Path(envelope_path).read_text(encoding="utf-8"))
    attempt = json.loads(Path(attempt_path).read_text(encoding="utf-8"))
    provider = attempt["provider"]
    model = attempt["model"]
    sandbox = attempt["sandbox"]
    os.environ["HERMES_HOME"] = attempt["hermes_home"]
    os.chdir(sandbox)

    key_env = "NVIDIA_API_KEY" if provider == "nvidia" else "OPENROUTER_API_KEY"
    api_key = os.environ.get(key_env, "")
    if not api_key:
        Path(out_path).write_text(json.dumps(
            {"status": "blocked", "error_kind": "no_key",
             "error_text": f"provider key env var {key_env} is not set in the "
                           "subprocess environment (name only, no value logged)."},
            ensure_ascii=False), encoding="utf-8")
        return 0

    from run_agent import AIAgent  # noqa: E402  (needs sys.path + HERMES_HOME)

    agent = AIAgent(
        provider=provider, model=model, api_key=api_key,
        max_tokens=8192, max_iterations=int(envelope.get("budget_steps", 90)),
        enabled_toolsets=["file", "terminal", "search", "web"],
        skip_memory=True, skip_background_review=True,
        skip_context_files=True, session_id=envelope["delegationId"],
        cwd=sandbox, quiet_mode=True, platform="cli",
        user_id=envelope.get("userId", ""),
    )
    context_note = ""
    if envelope.get("contextFiles"):
        context_note = ("\nContext files the user pointed at (names only; "
                        "find them under the trials tree if needed): "
                        + ", ".join(envelope["contextFiles"]))
    task_text = envelope["task"] + context_note
    try:
        result = agent.run_conversation(task_text, system_message=SYSTEM_PROMPT)
        final = result.get("final_response", "") if isinstance(result, dict) else str(result)
        usage = {
            "model_calls": int(getattr(agent, "session_api_calls", 0) or 0),
            "tokens": int(getattr(agent, "session_total_tokens", 0) or 0),
            "cost_usd": float(getattr(agent, "session_estimated_cost_usd", 0.0) or 0.0),
        }
        Path(out_path).write_text(json.dumps(
            {"status": "done", "resultText": final, "usage": usage,
             "model": model, "provider": provider},
            ensure_ascii=False), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 — surfaced as a structured result
        err = f"{type(exc).__name__}: {str(exc)[:300]}"
        Path(out_path).write_text(json.dumps(
            {"status": "error", "error_kind": type(exc).__name__,
             "error_text": err, "model": model, "provider": provider},
            ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
