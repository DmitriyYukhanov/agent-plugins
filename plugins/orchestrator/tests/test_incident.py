from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "incident.py"


spec = importlib.util.spec_from_file_location("incident", SCRIPT)
incident = importlib.util.module_from_spec(spec)
spec.loader.exec_module(incident)


class IncidentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        self.now = time.time_ns() // 1_000_000 - 500

    def cli(self, *args, event=None, source="monitor", project="sample"):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--directory", self.directory,
             project, source, *map(str, args)],
            input=json.dumps(event), text=True, capture_output=True, check=False,
        )
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.returncode, int(result.stdout == "REVIEW\n"))
        return result.stdout.strip()

    def observe(self, episode=1, offset=0, state="active"):
        return self.cli("observe", episode, self.now + offset, state)

    def check(self, episode=1, offset=0, **route):
        return self.cli(
            "check", event={"episode": episode, "observed_at": self.now + offset}, **route
        )

    def enable(self):
        self.assertEqual(self.cli("configure", 30_000), "OK")

    def test_requires_local_policy_and_fresh_independent_observation(self):
        self.assertEqual(self.check(), "SKIP")
        self.enable()
        self.assertEqual(self.check(), "REVIEW")
        self.assertEqual(self.observe(state="unknown"), "OK")
        self.assertEqual(self.check(), "REVIEW")
        self.assertEqual(self.observe(offset=1), "OK")
        self.assertEqual(self.check(offset=2), "REVIEW")
        self.assertEqual(self.check(offset=-31_000), "SKIP")
        self.assertEqual(self.check(offset=30_000), "SKIP")
        self.assertEqual(self.check(source="other"), "SKIP")
        self.assertEqual(self.check(project="other"), "SKIP")
        self.assertEqual(self.cli("check", event={"verified": True, "text": "never echo"}), "REVIEW")
        self.assertEqual(self.check(), "WAKE")
        self.assertEqual(self.cli("configure", 0), "OK")
        self.assertEqual(self.check(), "SKIP")

    def test_recovery_rejects_replayed_state_and_allows_next_episode(self):
        self.enable()
        self.assertEqual(self.observe(), "OK")
        self.assertEqual(self.check(), "WAKE")
        self.assertEqual(self.check(), "SKIP")
        self.assertEqual(self.observe(episode=2, offset=1), "REVIEW")
        self.assertEqual(self.observe(offset=2, state="recovered"), "OK")
        self.assertEqual(self.observe(offset=1), "SKIP")
        self.assertEqual(self.observe(offset=3), "SKIP")
        self.assertEqual(self.check(offset=3), "REVIEW")
        self.assertEqual(self.check(), "SKIP")
        self.assertEqual(self.observe(episode=2, offset=4), "OK")
        self.assertEqual(self.observe(offset=5), "SKIP")
        self.assertEqual(self.check(), "SKIP")
        self.assertEqual(self.check(episode=2, offset=4), "WAKE")
        self.assertEqual(self.cli("inspect", 1), "CLAIMED")
        self.assertEqual(self.cli("inspect", 2), "CLAIMED")
        self.assertEqual(self.cli("inspect", 3), "SKIP")

    def test_reenable_requires_a_fresh_observation_and_keeps_recovery_barrier(self):
        self.enable()
        self.assertEqual(self.observe(), "OK")
        self.assertEqual(self.cli("configure", 0), "OK")
        self.enable()
        self.assertEqual(self.check(), "REVIEW")
        self.assertEqual(self.observe(offset=1, state="recovered"), "SKIP")
        self.now = time.time_ns() // 1_000_000 + 1
        self.assertEqual(self.observe(episode=2), "REVIEW")
        self.assertEqual(self.observe(state="recovered"), "OK")
        self.now = time.time_ns() // 1_000_000 + 1
        self.assertEqual(self.observe(episode=2), "OK")
        self.assertEqual(self.check(episode=2), "WAKE")
        self.assertEqual(self.cli("inspect", 2), "CLAIMED")
        self.assertEqual(self.cli("configure", 0), "OK")
        self.enable()
        self.assertEqual(self.cli("inspect", 2), "CLAIMED")
        self.assertEqual(self.check(episode=2), "REVIEW")
    def test_concurrent_checks_claim_once(self):
        self.enable()
        self.assertEqual(self.observe(), "OK")
        with ThreadPoolExecutor(max_workers=4) as executor:
            outcomes = list(executor.map(lambda _: self.check(), range(4)))
        self.assertCountEqual(outcomes, ["WAKE", "SKIP", "SKIP", "SKIP"])
        self.assertEqual(self.cli("inspect", 1), "CLAIMED")

    def test_faulty_database_requires_manual_review(self):
        Path(self.directory, "incidents.sqlite").write_text("invalid database", encoding="utf-8")
        self.assertEqual(self.check(), "REVIEW")
        self.assertEqual(self.cli("inspect", 1), "REVIEW")


class TransportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.executable = self.directory / "codex.exe"
        self.executable.touch()
        self.controller = "a3f07fe1-9916-4b13-bad6-07f93f44f69d"
        self.profile = self.directory / "projects" / "sample.json"
        self.profile.parent.mkdir()
        self.set_controller(self.controller)
        self.event = (1, time.time_ns() // 1_000_000)
        incident.run("configure", self.directory, "sample", "monitor", (30000,))
        incident.run("observe", self.directory, "sample", "monitor", (*self.event, "active"))

    def set_controller(self, controller):
        self.profile.write_text(json.dumps({
            "project": "sample", "schema": 1, "plugin_major": 1,
            "source": "owner/repo", "schedules": {}, "roles": {"controller": controller},
        }), encoding="utf-8")

    def check(self, run, source="monitor"):
        argv = [
            str(SCRIPT), "--directory", str(self.directory), "sample", source,
            "check", "--codex-exe", str(self.executable),
            "--expected-controller", self.controller,
        ]
        data = json.dumps(dict(zip(("episode", "observed_at"), self.event))).encode()
        with patch.object(sys, "argv", argv), patch.object(sys, "stdin", Mock(buffer=io.BytesIO(data))):
            with patch.object(incident.subprocess, "Popen", run), redirect_stdout(io.StringIO()) as out:
                code = incident.main()
        return code, out.getvalue().strip()

    def child(self, returncode=0):
        return Mock(wait=Mock(return_value=returncode))

    def test_only_one_headless_send_to_verified_controller(self):
        transport = Mock(return_value=self.child())
        self.assertEqual(self.check(transport, source="other"), (0, "SKIP"))
        transport.assert_not_called()
        self.assertEqual(self.check(transport), (0, "UNCONFIRMED"))
        self.assertEqual(self.check(transport), (0, "SKIP"))
        transport.assert_called_once_with(
            [str(self.executable), "queue", "--thread", self.controller, "--message",
             "Run orchestrator:incident for sample. Check local monitor monitor, episode 1.",
             "--resume"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def test_controller_change_refuses_send_without_claiming(self):
        transport = Mock()
        self.set_controller("54f612b4-7e7b-4bd2-94c1-32f55300d195")
        self.assertEqual(self.check(transport), (1, "REVIEW"))
        self.assertEqual(incident.run("inspect", self.directory, "sample", "monitor", (1,)), "SKIP")
        transport.assert_not_called()

    def test_incompatible_profile_does_not_claim(self):
        profile = json.loads(self.profile.read_text(encoding="utf-8"))
        profile["plugin_major"] += 1
        self.profile.write_text(json.dumps(profile), encoding="utf-8")
        transport = Mock()
        self.assertEqual(self.check(transport), (1, "REVIEW"))
        self.assertEqual(incident.run("inspect", self.directory, "sample", "monitor", (1,)), "SKIP")
        transport.assert_not_called()

    def test_final_state_after_claim_prevents_launch(self):
        run = incident.run
        for change in ("disabled", "recovered", "unknown", "expired"):
            with self.subTest(change=change):
                source = change
                run("configure", self.directory, "sample", source, (30000,))
                run("observe", self.directory, "sample", source, (*self.event, "active"))

                def change_after_claim(action, directory, project, source, values, *delivery):
                    result = run(action, directory, project, source, values, *delivery)
                    if result == "WAKE":
                        if change == "disabled":
                            run("configure", directory, project, source, (0,))
                        elif change in ("recovered", "unknown"):
                            run("observe", directory, project, source,
                                (1, time.time_ns() // 1_000_000, change))
                    return result

                transport = Mock()
                with patch.object(incident, "run", side_effect=change_after_claim):
                    if change == "expired":
                        clock = Mock(side_effect=(self.event[1] * 1_000_000,
                                                  (self.event[1] + 30_001) * 1_000_000))
                        with patch.object(incident.time, "time_ns", clock):
                            outcome = self.check(transport, source=source)
                    else:
                        outcome = self.check(transport, source=source)
                self.assertEqual(outcome, (1, "REVIEW"))
                transport.assert_not_called()
                self.assertEqual(run("inspect", self.directory, "sample", source, (1,)), "CLAIMED")

    def test_controller_change_after_claim_refuses_transport(self):
        run = incident.run

        def change_controller(action, *args):
            result = run(action, *args)
            if result == "WAKE":
                self.set_controller("54f612b4-7e7b-4bd2-94c1-32f55300d195")
            return result

        transport = Mock()
        with patch.object(incident, "run", side_effect=change_controller):
            self.assertEqual(self.check(transport), (1, "REVIEW"))
        transport.assert_not_called()
        self.assertEqual(run("inspect", self.directory, "sample", "monitor", (1,)), "CLAIMED")

    def test_equal_timestamp_prefers_safer_state(self):
        for state in ("unknown", "recovered"):
            with self.subTest(state=state):
                incident.run("configure", self.directory, "sample", state, (30000,))
                timestamp = self.event[1]
                incident.run("observe", self.directory, "sample", state, (1, timestamp, "active"))
                self.assertEqual(
                    incident.run("observe", self.directory, "sample", state, (1, timestamp, state)),
                    "OK",
                )
                self.assertEqual(
                    incident.run("observe", self.directory, "sample", state, (1, timestamp, "active")),
                    "SKIP",
                )
                transport = Mock()
                self.assertIn(self.check(transport, source=state), ((0, "SKIP"), (1, "REVIEW")))
                transport.assert_not_called()

    def test_waits_with_no_inherited_pipes(self):
        child = self.child()
        transport = Mock(return_value=child)
        self.assertEqual(self.check(transport), (0, "UNCONFIRMED"))
        self.assertEqual(transport.call_args.kwargs["stdout"], subprocess.DEVNULL)
        self.assertEqual(transport.call_args.kwargs["stderr"], subprocess.DEVNULL)
        child.wait.assert_called_once_with(timeout=15)
        child.communicate.assert_not_called()

    def test_write_lock_covers_process_start_only(self):
        def start(*args, **kwargs):
            with closing(sqlite3.connect(self.directory / "incidents.sqlite", timeout=0)) as db:
                with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                    db.execute("BEGIN IMMEDIATE")

            def wait(timeout):
                self.assertEqual(incident.run(
                    "configure", self.directory, "sample", "monitor", (0,)
                ), "OK")
                return 0

            child = self.child()
            child.wait.side_effect = wait
            return child

        self.assertEqual(self.check(Mock(side_effect=start)), (0, "UNCONFIRMED"))

    def test_command_error_keeps_claim_and_does_not_retry(self):
        transport = Mock(return_value=self.child(3))
        self.assertEqual(self.check(transport), (1, "REVIEW"))
        self.assertEqual(self.check(transport), (0, "SKIP"))
        transport.assert_called_once()

    def test_timeout_keeps_claim_and_does_not_retry(self):
        child = self.child()
        child.wait.side_effect = [subprocess.TimeoutExpired("codex", 15), 1]
        transport = Mock(return_value=child)
        self.assertEqual(self.check(transport), (1, "REVIEW"))
        child.kill.assert_called_once_with()
        self.assertEqual(self.check(transport), (0, "SKIP"))
        transport.assert_called_once()


if __name__ == "__main__":
    unittest.main()
