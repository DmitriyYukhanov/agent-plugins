from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
STOP = ROOT / "scripts" / "stop.py"


class StopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="orchestrator-stop-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / ".orchestrator" / "state.sqlite"
        self.roles = {"controller": "control", "supervisor": "watch", "planner": "plan"}
        self.source = "org/repo#1"
        path = self.db.parent / "projects" / "board.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(dict(project="board", schema=1, plugin_major=1, roles=self.roles,
                                        source=self.source, schedules={})), encoding="utf-8")
        self.worker = dict(worker="work", claim="claim", phase="local", handoff=dict(step=1, turn="first"))
        self.state = dict(schema=5, roles=self.roles, source=self.source, generation=4, paused=False,
                          slot=None, workers={"org/repo#2": self.worker})
        self.event = dict(hook_event_name="Stop", session_id="work", turn_id="first",
                          stop_hook_active=False, permission_mode="default")
        self.save()

    def save(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS projects(name TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute("INSERT OR REPLACE INTO projects VALUES (?,?)", ("board", json.dumps(self.state)))

    def call(self, *, command=None, env=None, **changes):
        args = command or [sys.executable, "-I", "-B", str(STOP), "--db", str(self.db)]
        env = dict(os.environ, CODEX_THREAD_ID="work") | (env or {})
        process = subprocess.run(args, input=json.dumps(self.event | changes), text=True, capture_output=True,
                                 cwd=self.root, env=env, timeout=5,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, "")
        return json.loads(process.stdout or "{}")

    def test_only_the_expected_turn_can_continue(self):
        before = self.db.read_bytes()
        self.assertEqual(self.call().get("decision"), "block")
        for event in ({"stop_hook_active": True}, {"session_id": "control"}, {"turn_id": "other"},
                      {"hook_event_name": "SubagentStop"}, {"agent_id": "foreign"}, {"permission_mode": "plan"}):
            with self.subTest(event=event):
                self.assertEqual(self.call(**event), {})
        self.assertEqual(self.call(env={"CODEX_THREAD_ID": "other-host-thread"}), {})
        self.assertEqual(self.db.read_bytes(), before)

    def test_queue_expect_enables_the_hook_and_report_disables_it(self):
        del self.worker["handoff"]
        self.state["schema"] = 2
        self.save()
        common = dict(project="board", actor="control", claim="claim", issue="org/repo#2", worker="work", step=1)
        command = [sys.executable, "-B", str(STOP.with_name("queue.py")), "--db", str(self.db)]
        env = dict(os.environ, CODEX_THREAD_ID="control")

        def send(**fields):
            process = subprocess.run(command, input=json.dumps(common | fields), text=True, capture_output=True,
                                     env=env, timeout=5)
            self.assertEqual(process.returncode, 0, process.stderr)

        self.assertEqual(self.call(), {})
        send(action="expect", generation=4, turn="first")
        self.assertEqual(self.call().get("decision"), "block")
        send(action="report", generation=5, evidence="result")
        self.assertEqual(self.call(), {})

    def test_no_continuation_after_callback_recovery_or_a_real_wait(self):
        for change in ({"phase": "done"}, {"phase": "holding"}, {"handoff": None},
                       {"handoff": dict(step=1, turn="first", recovery_attempted=True)},
                       {"yield_reason": "dependency"},
                       {"indicator": dict(status="owner", evidence="question")},
                       {"indicator": dict(status="unknown", evidence="status")}):
            with self.subTest(change=change):
                local = self.state["workers"]
                local["org/repo#2"] = self.worker | change
                self.save()
                self.assertEqual(self.call(), {})
        self.state["workers"]["org/repo#2"] = self.worker
        for change in ({"paused": True}, {"schema": 999}, {"slot": {"worker": "work"}}):
            with self.subTest(change=change):
                original = self.state
                self.state = self.state | change
                self.save()
                self.assertEqual(self.call(), {})
                self.state = original

    @unittest.skipUnless(os.name == "posix", "POSIX command hook")
    def test_posix_hook_uses_the_installed_plugin_and_skips_without_it(self):
        hook = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        command = ["/bin/sh", "-c", hook["hooks"]["Stop"][0]["hooks"][0]["command"]]
        self.assertEqual(self.call(command=command, env=dict(HOME=str(self.root), PLUGIN_ROOT="")), {})
        self.assertEqual(self.call(command=command, env=dict(HOME=str(self.root), PLUGIN_ROOT=str(ROOT)))
                         .get("decision"), "block")

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell hook")
    def test_windows_hook_uses_the_opted_in_hidden_python_with_pipes(self):
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if not pythonw.is_file():
            self.skipTest("pythonw.exe is not installed")
        hook = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = [str(powershell), "-NoProfile", "-NonInteractive", "-Command",
                   hook["hooks"]["Stop"][0]["hooks"][0]["commandWindows"]]
        env = dict(USERPROFILE=str(self.root), ORCHESTRATOR_STOP_PYTHONW="", PLUGIN_ROOT=str(ROOT))
        self.assertEqual(self.call(command=command, env=env), {})
        env["ORCHESTRATOR_STOP_PYTHONW"] = str(pythonw)
        self.assertEqual(self.call(command=command, env=env).get("decision"), "block")
