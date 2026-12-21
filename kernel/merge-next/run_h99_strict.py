"""H99-strict: kill the Hermes driver subprocess MID-MODEL-CALL.

Corrects the earlier inline attempt, where `pgrep -f _hermes_driver.py`
matched the searching `python -c` process itself (its -c source contains
the pattern) and the kill hit the wrong pid. This file's own cmdline does
NOT contain the pattern, and the killer excludes its own pid explicitly.

Procedure: start the same summary task in a thread; wait 25 s (the
driver is inside its first live model call by then — first calls take
20-45 s); SIGKILL the driver pid; join the delegate thread and report
bounded return + structured error + no partial file. Then a clean retry.
"""
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wanees import delegate  # noqa: E402
from wanees.isolation import SessionContext, user_workspace  # noqa: E402

A = SessionContext(user_id="user-a", session_id="live-a1")
TASK = ("اعملي ملخص من المحاضرة اللي في ملف lecture-carbs.txt: بالعربي بس، "
        "خطوات مرقمة، يغطي كل حاجة في المحاضرة بما فيها الأجهزة، "
        "وحطه في ملف summary-h99c.md")
WS = user_workspace(A)
F = WS / "summary-h99c.md"
if F.exists():
    F.unlink()


def driver_pids() -> list[int]:
    out = subprocess.run(["pgrep", "-f", "[_]hermes_driver.py"],
                         capture_output=True, text=True)
    mine = os.getpid()
    return [int(p) for p in out.stdout.split()
            if p.strip().isdigit() and int(p) != mine]


def main() -> int:
    delegate.RUN_REAL_TIMEOUT_SECONDS = 900
    holder: dict = {}

    def _run() -> None:
        holder["r"] = delegate.delegate_hermes(A, TASK, budget_steps=15)

    th = threading.Thread(target=_run, daemon=True)
    t0 = time.perf_counter()
    th.start()
    time.sleep(25)
    procs = driver_pids()
    print(f"driver procs at 25s: {procs}", flush=True)
    print(f"delegate thread alive at 25s: {th.is_alive()}", flush=True)
    killed = None
    if procs:
        killed = procs[0]
        os.kill(killed, signal.SIGKILL)
        print(f"SIGKILL -> {killed} at ms "
              f"{int((time.perf_counter() - t0) * 1000)}", flush=True)
    else:
        print("NO DRIVER FOUND at 25s — kill did not happen", flush=True)
    th.join(timeout=300)
    ret_ms = int((time.perf_counter() - t0) * 1000)
    r = holder.get("r", {})
    print(f"H99-strict: killed_pid={killed} return_ms={ret_ms} "
          f"alive={th.is_alive()} status={r.get('status')} "
          f"error_kind={r.get('error_kind')}", flush=True)
    print(f"H99-strict: result={(r.get('resultText', '') or '')[:250]}",
          flush=True)
    print(f"H99-strict: summary-h99c.md exists after kill: {F.exists()}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
