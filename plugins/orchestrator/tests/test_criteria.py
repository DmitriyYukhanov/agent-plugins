import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "scripts" / "queue.py"
SPEC = importlib.util.spec_from_file_location("orchestrator_queue", CLI)
queue = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(queue)


class CriterionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="orchestrator-criteria-")
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        self.db = directory / "state.sqlite"
        self.state = {}
        self.issue = "org/repo#8"
        (directory / "projects").mkdir()
        (directory / "projects" / "board.json").write_text(json.dumps(dict(
            project="board", schema=1, plugin_major=1, source="org/repo#1",
            roles=dict(controller="control", supervisor="watch", planner="plan"), schedules={},
        )), encoding="utf-8")
        self.send("enroll", supervisor="watch", controller="control", planner="plan", source="org/repo#1")

    def send(self, action, **fields):
        event = dict(action=action, actor="control", project="board",
                     generation=self.state.get("generation", 0), **fields)
        self.state = queue.run(event, self.db)
        return self.state

    def check(self, role="supervisor"):
        return queue.run(dict(action="check", role=role, project="board"), self.db)

    def assign(self, **fields):
        self.send("resume", decision="go", decision_at=1)
        self.send("claim", issue=self.issue, release_required=False, **fields)
        owner = dict(issue=self.issue, claim=self.state["workers"][self.issue]["claim"], worker="worker")
        self.send("bind", **owner)
        return owner

    def slot(self, owner, number, *, target="staging", operation="verify", use=True):
        self.send("request", **owner, request=number, kind="check", target=target, operation=operation)
        self.send("grant", **owner, request=number)
        claimed = dict(owner, grant=self.state["slot"]["grant"])
        if use:
            self.send("begin", **claimed, target=target, operation=operation)
            self.send("settle", **claimed, evidence="operation settled")
        return claimed

    def plan(self):
        return self.state["workers"][self.issue]["acceptance"]

    def test_partial_done_and_stale_revision_leave_persisted_state_unchanged(self):
        owner = self.assign(revision="candidate-1", criteria={"smoke": "Run smoke", "pages": "Verify pages"})
        granted = self.slot(owner, 1)
        before = self.db.read_bytes()
        with self.assertRaisesRegex(ValueError, "missing.*pages"):
            self.send("done", **granted, revision="candidate-1", evidence="handoff",
                      criterion_evidence={"smoke": "smoke-log"})
        with self.assertRaisesRegex(ValueError, "revision"):
            self.send("done", **granted, revision="candidate-2", evidence="handoff",
                      criterion_evidence={"smoke": "smoke-log", "pages": "pages-log"})
        self.assertEqual(self.db.read_bytes(), before)
        self.send("yield", **granted, revision="candidate-1", evidence="wait for a dependency",
                  yield_reason="dependency", criterion_evidence={"smoke": "smoke-log"})
        self.assertIsNone(self.state["slot"])
        self.assertEqual(self.plan(), dict(
            revision="candidate-1", criteria={"smoke": "Run smoke", "pages": "Verify pages"},
            evidence={"smoke": "smoke-log"}, missing=["pages"], complete=False,
        ))
        self.send("done", **owner, request=1, revision="candidate-1", evidence="handoff",
                  criterion_evidence={"pages": "pages-log"})
        self.assertTrue(self.plan()["complete"])
        self.assertEqual(self.state["workers"][self.issue]["phase"], "done")

    def test_existing_assignment_can_only_add_criteria_and_explicitly_reset_revision(self):
        owner = self.assign()
        self.send("criteria", **owner, revision="candidate-1", criteria={"smoke": "Run smoke"},
                  criterion_evidence={"smoke": "old-log"})
        self.send("criteria", **owner, revision="candidate-1", criteria={"pages": "Verify pages"})
        self.assertEqual(self.plan()["missing"], ["pages"])
        with self.assertRaisesRegex(ValueError, "criterion"):
            self.send("criteria", **owner, revision="candidate-1", criteria={"smoke": "Rewrite smoke"})
        with self.assertRaisesRegex(ValueError, "reset"):
            self.send("criteria", **owner, revision="candidate-2")
        with self.assertRaisesRegex(ValueError, "Unknown criterion"):
            self.send("criteria", **owner, revision="candidate-1", criterion_evidence={"typo": "log"})
        self.send("criteria", **owner, revision="candidate-2", reset=True,
                  criterion_evidence={"pages": "candidate-2-pages"})
        self.assertEqual(self.plan()["evidence"], {"pages": "candidate-2-pages"})
        self.assertEqual(self.plan()["missing"], ["smoke"])
        self.assertEqual(self.plan()["criteria"], {"pages": "Verify pages", "smoke": "Run smoke"})

    def test_adopt_records_plan_and_cli_enforces_controller(self):
        self.send("adopt", issue=self.issue, worker="worker", release_required=False, evidence="legacy",
                  revision="candidate-1", criteria={"smoke": "Run smoke"})
        self.assertEqual(self.plan()["missing"], ["smoke"])
        owner = self.check("controller")["state"]["workers"][self.issue]
        event = dict(action="criteria", project="board", actor="worker", issue=self.issue, worker="worker",
                     claim=owner["claim"], generation=self.state["generation"], revision="candidate-1",
                     criterion_evidence={"smoke": "example-log"})
        with self.assertRaisesRegex(ValueError, "Wrong controller"):
            queue.run(event, self.db, host_actor="worker")
        env = dict(os.environ, CODEX_THREAD_ID="control")
        command = [sys.executable, "-B", str(CLI), "--db", str(self.db)]
        rejected = subprocess.run(command, input=json.dumps(event), text=True, capture_output=True, env=env)
        self.assertEqual(rejected.returncode, 1)
        self.assertIn("Wrong host session", rejected.stderr)
        result = subprocess.run(command, input=json.dumps(dict(event, actor="control")), text=True,
                                capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["brief"])
        persisted = queue.run(dict(action="status", project="board"), self.db)["board"]
        self.assertEqual(persisted["schema"], 4)
        self.assertTrue(persisted["workers"][self.issue]["acceptance"]["complete"])

    def test_released_claim_cannot_finish_on_evidence_for_other_revision(self):
        release = dict(revision="release-1", deployed="release-1", verified=True, proof="deployment-log",
                       required=[], skip_reason="private usage")
        self.send("adopt", issue=self.issue, worker="worker", release_required=True, evidence="legacy",
                  release=release, revision="release-2", criteria={"smoke": "Run smoke"})
        owner = dict(issue=self.issue, worker="worker", claim=self.state["workers"][self.issue]["claim"])
        with self.assertRaisesRegex(ValueError, "revision"):
            self.send("done", **owner, revision="release-2", release=release, evidence="handoff",
                      criterion_evidence={"smoke": "tested-other-revision"})
        self.send("criteria", **owner, revision="release-1", reset=True)
        self.send("done", **owner, revision="release-1", release=release, evidence="handoff",
                  criterion_evidence={"smoke": "tested-released-revision"})
        self.assertTrue(self.plan()["complete"])

    def test_invalid_claim_plan_does_not_create_assignment(self):
        self.send("resume", decision="go", decision_at=1)
        for invalid in ({}, {" bad": "Run smoke"}, {"smoke": ""}, ["smoke"]):
            with self.subTest(criteria=invalid):
                with self.assertRaisesRegex(ValueError, "criteria|criterion"):
                    self.send("claim", issue=self.issue, release_required=False, revision="r1", criteria=invalid)
                self.assertEqual(self.check()["state"]["workers"], {})

    def test_partial_yield_requires_revision_reason_and_local_conditions(self):
        owner = self.assign(revision="candidate-1", criteria={"smoke": "Run smoke"})
        granted = self.slot(owner, 1)
        with self.assertRaisesRegex(ValueError, "revision"):
            self.send("yield", **granted, evidence="handoff")
        with self.assertRaisesRegex(ValueError, "yield_reason.*smoke"):
            self.send("yield", **granted, revision="candidate-1", evidence="handoff")
        with self.assertRaisesRegex(ValueError, "conditions"):
            self.send("yield", **granted, revision="candidate-1", evidence="handoff", yield_reason="local")
        self.send("yield", **granted, revision="candidate-1", evidence="stop for a project pause",
                  yield_reason="pause")
        self.assertIsNone(self.state["slot"])
        brief = self.check()["state"]["workers"][self.issue]
        self.assertEqual(brief["acceptance_yield_reason"], "pause")
        self.assertEqual(brief["acceptance"]["missing"], ["smoke"])
        self.slot(owner, 2, use=False)
        self.assertNotIn("acceptance_yield_reason", self.check()["state"]["workers"][self.issue])

    def test_owner_wait_allows_partial_yield_without_a_second_reason(self):
        owner = self.assign(revision="candidate-1", criteria={"smoke": "Run smoke"})
        granted = self.slot(owner, 1)
        self.send("yield", **granted, revision="candidate-1", evidence="handoff", owner_wait="owner-question")
        view = self.check()
        self.assertIsNone(view["state"]["slot"])
        self.assertEqual(view["indicators"][owner["worker"]], "🔴")
        assignment = view["state"]["workers"][self.issue]
        self.assertEqual(assignment["acceptance"]["missing"], ["smoke"])
        self.assertEqual(assignment["acceptance_yield_reason"], "owner")
        self.assertNotIn("repeated_partial_acceptance", view)
        self.send("criteria", **owner, revision="candidate-2", reset=True)
        self.assertNotIn("acceptance_yield_reason", self.check()["state"]["workers"][self.issue])

    def test_unregistered_criteria_in_handoff_cannot_be_ignored(self):
        owner = self.assign()
        inline = dict(revision="r1", criteria={"smoke": "Run smoke"}, evidence="handoff")
        with self.assertRaisesRegex(ValueError, "Declare acceptance criteria"):
            self.send("done", **owner, **inline)
        granted = self.slot(owner, 1)
        with self.assertRaisesRegex(ValueError, "Declare acceptance criteria"):
            self.send("yield", **granted, **inline)
        self.assertIsNotNone(self.check()["state"]["slot"])

    def test_supervisor_reports_two_executed_partial_yields_in_same_conditions_read_only(self):
        owner = self.assign(revision="candidate-1", criteria={"smoke": "Run smoke", "pages": "Verify pages"})
        handoff = dict(revision="candidate-1", evidence="split", yield_reason="local", conditions="same-fixture")
        empty_grant = self.slot(owner, 1, use=False)
        self.send("yield", **empty_grant, **handoff)
        self.send("yield", **self.slot(owner, 2), **handoff)
        self.assertNotIn("repeated_partial_acceptance", self.check())
        self.send("yield", **self.slot(owner, 3, operation="verify-pages"), **handoff,
                  criterion_evidence={"pages": "pages-log"})
        before = self.db.read_bytes()
        self.assertEqual(self.check()["repeated_partial_acceptance"], [self.issue])
        self.assertEqual(self.check()["repeated_partial_acceptance"], [self.issue])
        self.assertNotIn("repeated_partial_acceptance", self.check("controller"))
        self.assertEqual(self.db.read_bytes(), before)
        self.send("criteria", **owner, revision="candidate-1", criterion_evidence={"smoke": "log"})
        self.assertNotIn("repeated_partial_acceptance", self.check())

    def test_supervisor_resets_comparison_for_new_inputs_target_revision_or_real_pause(self):
        owner = self.assign(revision="r1", criteria={"smoke": "Run smoke"})
        local = dict(revision="r1", evidence="split", yield_reason="local", conditions="first-fixture")
        self.send("yield", **self.slot(owner, 1), **local)
        changed = dict(local, conditions="next-fixture")
        self.send("yield", **self.slot(owner, 2), **changed)
        self.assertNotIn("repeated_partial_acceptance", self.check())
        self.send("yield", **self.slot(owner, 3, target="new-stage"), **changed)
        self.assertNotIn("repeated_partial_acceptance", self.check())
        self.send("yield", **self.slot(owner, 4), **changed)
        self.assertNotIn("repeated_partial_acceptance", self.check())
        self.send("pause", decision="hold", decision_at=2)
        self.assertNotIn("repeated_partial_acceptance", self.check())
        self.send("resume", decision="continue", decision_at=3)
        self.send("yield", **self.slot(owner, 5), **changed)
        self.assertNotIn("repeated_partial_acceptance", self.check())
        self.send("criteria", **owner, revision="r2", reset=True)
        self.send("yield", **self.slot(owner, 6), **dict(changed, revision="r2"))
        self.assertNotIn("repeated_partial_acceptance", self.check())
