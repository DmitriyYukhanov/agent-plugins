"""Exercise the documented shell check with a disposable queue and effect."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

import test_queue


CLI = test_queue.CLI
PLUGIN = CLI.parents[1]
ADAPTER = PLUGIN / "adapters" / "codex.md"
VERSION = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text("utf-8"))["version"]
PWSH = shutil.which("pwsh")


@unittest.skipUnless(PWSH, "PowerShell is required for the Codex shell regression")
class ProtectedActionTests(unittest.TestCase):
    def setUp(self):
        self.queue = test_queue.QueueTests()
        self.addCleanup(self.queue.doCleanups)
        self.queue.setUp()
        self.directory = self.queue.db.parent
        self.marker = self.directory / "effect"
        self.check_script = self.directory / "check.ps1"

        blocks = re.findall(r"```(?:powershell|ps1|ps)\n(.*?)\n```", ADAPTER.read_text("utf-8"), re.S)
        checks = [block for block in blocks if "$queueReply =" in block]
        self.assertEqual(len(checks), 1, "Expected one documented PowerShell grant check")
        self.check_script.write_text(
            "param($queueScript, $db, $loadedVersion)\n"
            "$verifyGrant = $env:ORCHESTRATOR_TEST_REQUEST | ConvertFrom-Json -AsHashtable\n"
            "$queueArgs = @('--db', $db)\n"
            + checks[0] + "\n",
            encoding="utf-8",
        )
        self.queue.enroll()
        self.queue.send("resume", decision="go")
        self.owner = self.queue.assign(release=False)
        self.scope = {"operation": "prepare-review", "target": "lab"}
        self.queue.send("request", **self.owner, kind="shared", **self.scope)
        slot = self.queue.send("grant", **self.owner)["slot"]
        self.bound = dict(self.owner, grant=slot["grant"])
        self.expected = dict(self.bound, project="board", expires=slot["expires"], **self.scope)

    def verify(self, queue_script=CLI, **overrides):
        request = dict(self.expected, action="verify_grant")
        request.update(overrides)
        before = self.queue.db.read_bytes()
        result = subprocess.run(
            [PWSH, "-NoProfile", "-NonInteractive", "-File", str(self.check_script),
             str(queue_script), str(self.queue.db), VERSION],
            env=dict(os.environ, CODEX_THREAD_ID=self.owner["worker"],
                     ORCHESTRATOR_TEST_REQUEST=json.dumps(request),
                     PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]),
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(self.queue.db.read_bytes(), before)
        return result

    def attempt(self, *, lock, queue_script=CLI, lose_response=False, **overrides):
        checked = self.verify(queue_script, **overrides)
        if checked.returncode or lock != self.expected:
            return False
        # The marker is the external readback. A lost response cannot tell us whether it ran.
        if self.marker.exists():
            return True
        effect = subprocess.run(
            [sys.executable, "-c",
             "from pathlib import Path; import sys; "
             "Path(sys.argv[1]).open('a').write('ready\\n'); sys.exit(int(sys.argv[2]))",
             str(self.marker), str(int(lose_response))],
            timeout=10,
        )
        return effect.returncode == 0

    def begin(self):
        self.queue.send("begin", **self.bound, **self.scope)

    def test_refuses_missing_invalid_or_foreign_receipt(self):
        self.begin()
        wrong_receipt = json.dumps({
            "version": VERSION,
            "result": dict(self.expected, grant="foreign"),
        })
        valid_receipt = json.dumps({"version": VERSION, "result": self.expected})
        old_receipt = json.dumps({"version": "0.0.0", "result": self.expected})
        for output, code in (
            (None, 2), ("", 0), ("{", 0), ("{}", 0), (wrong_receipt, 0), (old_receipt, 0),
            ("[" + valid_receipt + "]", 0), (valid_receipt, 2),
        ):
            with self.subTest(output=output, code=code):
                script = self.directory / ("missing.py" if output is None else "stub.py")
                if output is not None:
                    script.write_text(f"print({output!r})\nraise SystemExit({code})\n", encoding="utf-8")
                self.assertFalse(self.attempt(lock=self.expected, queue_script=script))
                self.assertFalse(self.marker.exists())

    def test_series_receipt_matches_step_confirmation_and_grant(self):
        script = self.directory / "stub.py"
        for action, flag in (("series_start", "start"), ("series_finish", "recorded")):
            receipt = dict(self.expected, step="smoke", **{flag: True})
            for changed in ({}, {"step": "other"}, {flag: False}, {"grant": "different"}):
                with self.subTest(action=action, changed=changed):
                    response = json.dumps(dict(version=VERSION, result=receipt | changed))
                    script.write_text(f"print({response!r})", encoding="utf-8")
                    check = self.verify(script, action=action, step="smoke")
                    self.assertEqual(check.returncode == 0, not changed, check.stderr)

    def test_checks_active_assignment_and_matching_project_lock(self):
        self.assertFalse(self.attempt(lock=self.expected))
        self.begin()
        for overrides in (
            {"project": "foreign"}, {"issue": "org/repo#99"}, {"worker": "foreign"},
            {"claim": "foreign"}, {"grant": "foreign"}, {"target": "other-lab"},
            {"operation": "deploy"}, {"expires": self.expected["expires"] - 1},
        ):
            with self.subTest(overrides=overrides):
                self.assertFalse(self.attempt(lock=self.expected, **overrides))
                self.assertFalse(self.marker.exists())

        checked = self.verify()
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertFalse(self.attempt(lock=dict(self.expected, grant="wrong-lock-owner")))
        self.assertFalse(self.marker.exists())

        # Advance the clock without hand-editing the grant produced by the real writer.
        future_cli = self.directory / "expired.py"
        future_cli.write_text(
            "import runpy, time\n"
            f"time.time = lambda: {self.expected['expires']}\n"
            f"runpy.run_path({str(CLI)!r}, run_name='__main__')\n",
            encoding="utf-8",
        )
        self.assertFalse(self.attempt(lock=self.expected, queue_script=future_cli))
        self.assertFalse(self.marker.exists())
        self.queue.send("pause", decision="hold")
        self.assertFalse(self.attempt(lock=self.expected))
        self.assertFalse(self.marker.exists())

    def test_lost_effect_response_reconciles_without_replay(self):
        self.begin()
        checked = self.verify()
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertFalse(self.attempt(lock=self.expected, lose_response=True))
        self.assertEqual(self.marker.read_text(), "ready\n")
        self.assertTrue(self.attempt(lock=self.expected))
        self.assertEqual(self.marker.read_text(), "ready\n")
