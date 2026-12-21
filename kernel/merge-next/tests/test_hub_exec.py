"""Slice 1.8: cloud execution (hub shell/files actions) proofs.

Runs the real hub_exec handlers against an isolated data dir with a
fake brain capturing results/events. Covers: shell echo + pipes + cwd
persistence, DENY (sudo/secret), ASK card approve/deny flows, files
write/read/edit/list/delete-gated, path escape refusal, feed
read-only, mounts refusal, workspace reset/restore, guest tools
(minis-open marker, minis-mcp-cli list).
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="wanees-exec-test-")
os.environ["WANEES_DATA_DIR"] = _TMP
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wanees import gate, hub_exec  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

USER = "wa-test-exec"
CTX = SessionContext(user_id=USER, session_id="hub-exec")


class FakeHandle:
    def __init__(self):
        self.cancel = threading.Event()


class FakeRun:
    def __init__(self, call_id="call-1"):
        self.call_id = call_id
        self.sender_id = "phone-test"
        self.conversation = "exec-phone-test"
        self.turn_id = ""
        self.session = CTX.session_id
        self.ctx = CTX
        self.handle = FakeHandle()
        self.events = []
        self.cards = {}
        self.state = "running"
        self.started = time.time()


class FakeBrain:
    def __init__(self):
        self._lock = threading.Lock()
        self._runs = {}
        self._relayed = {}
        self._announced = {}
        self.results = {}
        self.fails = {}
        self.events = []

    def _event(self, call_id, body):
        self.events.append((call_id, body))

    def _result(self, call_id, body):
        self.results[call_id] = body

    def _fail(self, call_id, code, message):
        self.fails[call_id] = (code, message)


def shell(brain, run, command, **kw):
    args = {"command": command, "session_id": "sess1", "source": "terminal"}
    args.update(kw)
    hub_exec.run_shell(brain, run, args)
    return brain.results[run.call_id]


def files(brain, run, **args):
    args.setdefault("session_id", "sess1")
    hub_exec.run_files(brain, run, args)
    return brain.results[run.call_id]


def test_shell_echo_and_pipe():
    brain, run = FakeBrain(), FakeRun()
    r = shell(brain, run, "echo hello | tr a-z A-Z")
    assert r["status"] == "ok", r
    assert "HELLO" in r["stdout"], r
    assert r["exit_code"] == 0


def test_shell_cwd_and_paths():
    brain, run = FakeBrain(), FakeRun()
    r = shell(brain, run, "mkdir -p sub && cd sub && pwd && echo x > f.txt && cat /var/minis/workspace/sub/f.txt")
    assert r["status"] == "ok", r
    assert r["cwd"].endswith("/sub"), r
    r2 = shell(brain, run, "pwd", cwd=r["cwd"])
    assert r2["cwd"].endswith("/sub"), r2


def test_shell_deny():
    brain, run = FakeBrain(), FakeRun()
    r = shell(brain, run, "sudo cat /etc/shadow")
    assert r["status"] == "blocked", r
    r = shell(brain, run, "cat ~/.ssh/id_rsa")
    assert r["status"] == "blocked", r


def test_shell_ask_card_approve_and_deny():
    brain, run = FakeBrain(), FakeRun("call-ask")
    brain._runs[run.call_id] = run

    def approve_soon():
        for _ in range(100):
            pending = gate.list_pending(USER)
            if pending:
                gate.decide(pending[0]["id"], "approved", USER)
                return
            time.sleep(0.1)

    t = threading.Thread(target=approve_soon, daemon=True)
    t.start()
    r = shell(brain, run, "echo approved-content > /var/minis/workspace/ask.txt",
              source="agent")
    assert r["status"] == "ok", r
    r2 = files(brain, run, op="read", path="/var/minis/workspace/ask.txt")
    assert "approved-content" in r2["content"], r2

    brain2, run2 = FakeBrain(), FakeRun("call-deny")
    brain2._runs[run2.call_id] = run2

    def deny_soon():
        for _ in range(100):
            pending = gate.list_pending(USER)
            if pending:
                gate.decide(pending[0]["id"], "denied", USER)
                return
            time.sleep(0.1)

    threading.Thread(target=deny_soon, daemon=True).start()
    r3 = shell(brain2, run2, "echo nope > /var/minis/workspace/denied.txt",
               source="agent")
    assert r3["status"] == "denied", r3
    r4 = files(brain2, run2, op="stat", path="/var/minis/workspace/denied.txt")
    assert r4["exists"] is False, r4


def test_files_roundtrip():
    brain, run = FakeBrain(), FakeRun()
    r = files(brain, run, op="write", path="/var/minis/workspace/a/b.txt",
              content="line1\nline2\nline3\n")
    assert r["status"] == "ok", r
    r = files(brain, run, op="read", path="/var/minis/workspace/a/b.txt",
              offset=2, lines=1)
    assert r["content"] == "line2", r
    assert r["total_lines"] == 3, r
    r = files(brain, run, op="edit", path="/var/minis/workspace/a/b.txt",
              old="line2", new="LINE2")
    assert r["replaced"] == 1, r
    r = files(brain, run, op="list", path="/var/minis/workspace/a")
    assert [e["name"] for e in r["entries"]] == ["b.txt"], r
    r = files(brain, run, op="list", path="/var/minis")
    names = {e["name"] for e in r["entries"]}
    assert {"workspace", "memory", "skills", "mounts"} <= names, r


def test_files_delete_gated_for_agent():
    brain, run = FakeBrain(), FakeRun("call-del")
    brain._runs[run.call_id] = run
    files(brain, run, op="write", path="/var/minis/workspace/del.txt",
          content="x")

    def approve_soon():
        for _ in range(100):
            pending = gate.list_pending(USER)
            if pending:
                gate.decide(pending[0]["id"], "approved", USER)
                return
            time.sleep(0.1)

    threading.Thread(target=approve_soon, daemon=True).start()
    r = files(brain, run, op="delete", path="/var/minis/workspace/del.txt",
              source="agent")
    assert r["deleted"] is True, r
    # user-initiated (terminal source) deletes direct
    files(brain, run, op="write", path="/var/minis/workspace/del2.txt",
          content="y")
    r = files(brain, run, op="delete", path="/var/minis/workspace/del2.txt",
              source="terminal")
    assert r["deleted"] is True, r


def test_path_safety():
    brain, run = FakeBrain(), FakeRun()
    r = files(brain, run, op="read", path="/var/minis/workspace/../../etc/passwd")
    assert r["status"] == "error", r
    r = files(brain, run, op="write", path="/var/minis/feed/x.md", content="x")
    assert r["code"] == "read_only", r
    r = files(brain, run, op="read", path="/var/minis/mounts/usb/f.txt")
    assert r["code"] == "mounts_on_phone", r
    r = files(brain, run, op="read", path="/var/minis/workspace/.env")
    assert r["code"] == "blocked", r


def test_guest_tools():
    brain, run = FakeBrain(), FakeRun()
    r = shell(brain, run, "minis-open https://example.com")
    assert "MinisOpenURL=https://example.com" in r["stdout"], r
    r = shell(brain, run, "minis-mcp-cli list")
    assert r["exit_code"] == 0, r
    assert "mcpServers" in r["stdout"] or "servers" in r["stdout"], r


def test_workspace_reset_restore():
    brain, run = FakeBrain(), FakeRun()
    files(brain, run, op="write", path="/var/minis/workspace/keep.txt",
          content="keepme")
    r = files(brain, run, op="workspace", action="status")
    assert r["ready"] is True, r
    r = files(brain, run, op="workspace", action="reset", keep_user_data=False)
    assert r["reset"] is True and r["backup"], r
    r = files(brain, run, op="stat", path="/var/minis/workspace/keep.txt")
    assert r["exists"] is False, r
    r = files(brain, run, op="workspace", action="restore")
    assert r["restored"], r
    r = files(brain, run, op="read", path="/var/minis/workspace/keep.txt")
    assert "keepme" in r["content"], r


def test_sysinfo_and_timeout():
    brain, run = FakeBrain(), FakeRun()
    r = files(brain, run, op="sysinfo")
    assert r["status"] == "ok" and "workspace_bytes" in r, r
    r = shell(brain, run, "sleep 5", timeout=1)
    assert r["timed_out"] is True and r["exit_code"] == 124, r


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} passed; data dir {_TMP}")
    sys.exit(1 if failed else 0)
