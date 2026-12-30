import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "scripts" / "queue.py"


class DelegatedUsageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="orchestrator-usage-")
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        self.db = directory / "queue.sqlite"
        (directory / "projects").mkdir()
        (directory / "projects" / "board.json").write_text(json.dumps(dict(
            project="board", schema=1, plugin_major=1, source="org/repo#1",
            roles=dict(controller="control", supervisor="watch", planner="plan"), schedules={},
        )), encoding="utf-8")
        self.generation = 0
        self.send("enroll", supervisor="watch", controller="control", planner="plan", source="org/repo#1")
        self.send("resume", decision="go", decision_at=1)
        claimed = self.send("claim", issue="org/repo#2", release_required=False)
        self.owner = dict(issue="org/repo#2", worker="worker", claim=claimed["workers"]["org/repo#2"]["claim"])
        self.send("bind", **self.owner, observed_model="gpt-6.3-astra", observed_effort="medium")

    def send(self, action, **fields):
        event = dict(action=action, actor="control", project="board", generation=self.generation, **fields)
        proc = subprocess.run([sys.executable, "-B", str(CLI), "--db", str(self.db)],
                              input=json.dumps(event), text=True, capture_output=True,
                              env=dict(os.environ, CODEX_THREAD_ID="control"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        state = json.loads(proc.stdout)["result"]
        if action != "check":
            self.generation = state["generation"]
        return state

    def report(self, *operations, **fields):
        return dict(paused=False, accepted=True, usage=dict(dict(
            leader="leader", expected=["leader", "child", "retry"], operations=list(operations),
        ), **fields))

    def measurement(self, operation, cached=0, uncached=0, output=0, **extra):
        return dict(dict(id=operation, scope="exclusive", cached_input=cached,
                         uncached_input=uncached, output=output), **extra)

    def test_check_fills_saved_missing_members_and_collapses_duplicate_measurements(self):
        leader = self.measurement("leader", 10, 4, 2, tool_calls=3)
        child = self.measurement("child", 30, 8, 3, tool_calls=1)
        retry = self.measurement("retry", tool_calls=0)
        day = self.send("done", **self.owner, evidence="accepted", facts=self.report(
            leader, self.measurement("leader", 40, 12, 5, scope="inclusive")))
        self.assertEqual(day["workers"][self.owner["issue"]]["phase"], "done")
        before = self.db.read_bytes()
        row = self.send("check", role="supervisor")["observations"][0]
        self.assertEqual(row["usage"], {"complete": False, "missing": ["child", "retry"]})
        additional = dict(self.report(child, child, retry), id=self.owner["claim"], service_messages=0)
        row = self.send("check", role="supervisor", report_facts=[additional])["observations"][0]
        self.assertEqual(row["usage"], {"complete": True, "totals": dict(
            cached_input=40, uncached_input=12, output=5, tool_calls=4)})
        self.assertEqual(row["service_messages"], 0)
        self.assertEqual(self.db.read_bytes(), before)

    def test_conflicting_unattributed_or_unexpected_members_have_no_total(self):
        leader = self.measurement("leader", 1)
        self.send("done", **self.owner, evidence="accepted", facts=self.report(leader))
        child = self.measurement("child", 2)
        retry = self.measurement("retry", 3)
        for records, issue in (
            ([self.measurement("leader", 9), child, retry], "conflicts"),
            ([child, retry, self.measurement("unconfirmed")], "invalid"),
            ([child, self.measurement("retry", scope="inclusive")], "missing"),
        ):
            with self.subTest(issue=issue):
                extra = dict(self.report(*records), id=self.owner["claim"])
                usage = self.send("check", role="supervisor", report_facts=[extra])["observations"][0]["usage"]
                self.assertFalse(usage["complete"])
                self.assertIn(issue, usage)
                self.assertNotIn("totals", usage)

    def test_malformed_usage_never_blocks_done_or_turns_missing_into_zero(self):
        bad = self.report(self.measurement("leader"), expected=["leader", "leader"])
        self.send("done", **self.owner, evidence="accepted", facts=bad)
        usage = self.send("check", role="supervisor")["observations"][0]["usage"]
        self.assertFalse(usage["complete"])
        self.assertTrue(usage["invalid"])
        self.assertNotIn("totals", usage)

    def test_legacy_measured_single_run_preserves_format_and_zero(self):
        facts = dict(paused=False, accepted=True, model="model-1", tokens={"cached_input": 0, "output": 5})
        self.send("done", **self.owner, evidence="accepted", facts=facts)
        rows = self.send("check", role="supervisor")["observations"]
        self.assertEqual(rows, [dict(id=self.owner["claim"], model="model-1", tokens={"cached_input": 0, "output": 5})])

    def test_explicit_zero_totals_and_partial_optional_metrics(self):
        zero = self.measurement("leader", compactions=0, tool_calls=0)
        child = self.measurement("child", compactions=0)
        retry = self.measurement("retry", compactions=0, tool_calls=0)
        self.send("done", **self.owner, evidence="accepted", facts=self.report(zero, child, retry))
        usage = self.send("check", role="supervisor")["observations"][0]["usage"]
        self.assertEqual(usage, dict(complete=True, totals=dict(cached_input=0, uncached_input=0,
                                                               output=0, compactions=0)))
