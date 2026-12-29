import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "scripts" / "queue.py"
SPEC = importlib.util.spec_from_file_location("orchestrator_recovery_queue", CLI)
queue = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(queue)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="orchestrator-recovery-")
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
        self.owner = self.assign("org/repo#2", "worker")
        self.observation = dict(step=1, turn="turn-local", newest_turn="turn-local",
                                status="idle", evidence="host-history")

    def event(self, action, **fields):
        return dict(dict(action=action, actor="control", project="board", generation=self.generation), **fields)

    def send(self, action, **fields):
        state = queue.run(self.event(action, **fields), self.db)
        self.generation = state["generation"]
        return state

    def status(self):
        return queue.run(dict(action="status", project="board"), self.db)["board"]

    def check(self, role="controller", observation=None, **fields):
        event = self.event("check", role=role, **fields)
        if observation is not None:
            event["handoff_observations"] = {"worker": observation}
        return queue.run(event, self.db)

    def assign(self, issue, session):
        state = self.send("claim", issue=issue, release_required=False)
        owner = dict(issue=issue, claim=state["workers"][issue]["claim"], worker=session)
        self.send("bind", **owner)
        return owner

    def request(self, action="request", owner=None, **fields):
        return self.send(action, **(owner or self.owner), **dict(
            dict(request=1, operation="verify", kind="check", target="sandbox"), **fields))

    def expect(self, **fields):
        return self.send("expect", **self.owner, **dict(dict(step=1, turn="turn-local"), **fields))

    def recover(self, **fields):
        return self.send("recover", **self.owner, **dict(self.observation, **fields))

    def test_idle_without_callback_after_yield_is_detected_without_green(self):
        self.send("indicate", **self.owner, status="working", evidence="started")
        self.request()
        grant = self.send("grant", **self.owner, request=1)["slot"]["grant"]
        held = dict(self.owner, grant=grant)
        self.send("begin", **held, operation="verify", target="sandbox")
        self.send("settle", **held, evidence="checked")
        self.send("yield", **held, evidence="returned")
        state = self.expect()
        self.assertEqual(state["schema"], 5)
        before = self.db.read_bytes()
        for role in ("controller", "supervisor"):
            result = self.check(role)
            self.assertEqual(result["handoff_rechecks"], {"worker": {"step": 1, "turn": "turn-local"}})
            self.assertNotIn("missing_handoff_results", result)
            observed = self.check(role, self.observation, marks={"worker": ""})
            self.assertEqual(observed["missing_handoff_results"], ["worker"])
            self.assertEqual(observed["indicators"]["worker"], "🟠")
            self.assertEqual(self.check(role, self.observation, marks={"worker": "🟠"})["mismatches"], [])
            self.assertEqual(observed["state"]["generation"], self.generation)
            self.assertIsNone(observed["state"]["slot"])
        self.assertEqual(self.db.read_bytes(), before)

    def test_idle_evidence_must_match_current_snapshot_turn_and_step(self):
        self.expect()
        for patch in ({"turn": "old"}, {"newest_turn": "owner-answer"}, {"step": 2},
                      {"status": "active"}, {"status": "unknown"}):
            with self.subTest(patch=patch):
                result = self.check(observation=dict(self.observation, **patch))
                self.assertIn("handoff_rechecks", result)
                self.assertNotIn("missing_handoff_results", result)
                with self.assertRaises(ValueError):
                    self.recover(**patch)
        stale = self.check(observation=self.observation, generation=self.generation - 1)
        self.assertNotIn("missing_handoff_results", stale)

    def test_recover_reserves_one_attempt_then_escalates_only_on_its_turn(self):
        self.expect()
        recovery = self.recover()
        self.assertTrue(recovery["workers"][self.owner["issue"]]["handoff"]["recovery_attempted"])
        self.assertIsNone(recovery["slot"])
        with self.assertRaises(ValueError):
            self.recover()
        self.assertNotIn("handoff_escalations", self.check(observation=self.observation))
        self.send("recover", **self.owner, step=1, turn="turn-local", recovery_turn="turn-retry")
        self.assertNotIn("handoff_escalations", self.check(observation=self.observation))
        finished = self.check("supervisor", dict(self.observation, turn="turn-retry", newest_turn="turn-retry"))
        self.assertEqual(finished["handoff_escalations"], ["worker"])
        self.assertNotIn("missing_handoff_results", finished)
        with self.assertRaises(ValueError):
            self.send("recover", **self.owner, step=1, turn="turn-local", recovery_turn="another")
        self.send("report", **self.owner, step=1, evidence="result")
        self.assertNotIn("handoff_rechecks", self.check())

    def test_recover_checks_role_claim_worker_pause_and_shared_slot(self):
        self.expect()
        for patch in ({"actor": "watch"}, {"claim": "old"}, {"worker": "other"},
                      {"generation": self.generation - 1}, {"evidence": ""}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                queue.run(self.event("recover", **dict(self.owner, **dict(self.observation, **patch))), self.db)
        self.send("pause", decision="hold", decision_at=2)
        self.assertNotIn("missing_handoff_results", self.check(observation=self.observation))
        with self.assertRaises(ValueError):
            self.recover()
        self.send("resume", decision="go", decision_at=3)
        someone = self.assign("org/repo#3", "other")
        self.request("reserve", owner=someone)
        with self.assertRaises(ValueError):
            self.recover()
        self.assertEqual(self.status()["slot"]["worker"], "other")

    def test_independent_wait_suppresses_recovery_without_closing_local_assignment(self):
        self.expect()
        for wait in ("dependency", "deferred", "owner"):
            self.send("indicate", **self.owner, status=wait, evidence="wait-" + wait)
            self.assertIn("handoff_rechecks", self.check())
            self.assertNotIn("missing_handoff_results", self.check(observation=self.observation))
            with self.assertRaises(ValueError):
                self.recover()
        self.send("indicate", **self.owner, status="working", evidence="continued", resolved="wait-owner")
        after = self.check(observation=self.observation)
        self.assertTrue(after["handoff_rechecks"]["worker"]["needs_turn"])
        self.assertNotIn("missing_handoff_results", after)

    def test_only_exact_current_step_can_close_or_follow_local_assignment(self):
        self.expect()
        with self.assertRaises(ValueError):
            self.expect(step=2, turn="other-turn")
        with self.assertRaises(ValueError):
            self.send("done", **self.owner, step=2, evidence="wrong")
        with self.assertRaises(ValueError):
            self.request("reserve")
        self.request("reserve", step=1)
        status = self.status()
        self.assertNotIn("handoff", status["workers"][self.owner["issue"]])
        grant = status["slot"]["grant"]
        self.send("yield", **self.owner, grant=grant, evidence="give back unused")
        with self.assertRaises(ValueError):
            self.expect()
        self.expect(step=2, turn="next-turn")
        with self.assertRaises(ValueError):
            self.send("report", **self.owner, step=1, evidence="late")
        self.send("done", **self.owner, step=2, request=1, evidence="finished")
        self.assertNotIn("handoff_rechecks", self.check())

    def test_expect_normal_cli_and_legacy_check_shape(self):
        self.assertNotIn("handoff_rechecks", self.check())
        event = self.event("expect", **self.owner, step=1, turn="turn-local")
        reply = subprocess.run([sys.executable, "-B", str(CLI), "--db", str(self.db)],
                               input=json.dumps(event), text=True, capture_output=True,
                               env=dict(os.environ, CODEX_THREAD_ID="control"))
        self.assertEqual(reply.returncode, 0, reply.stderr)
        self.assertTrue(json.loads(reply.stdout)["brief"])

    def test_partial_yield_wait_requires_explicit_resume_and_preserves_receipts(self):
        self.send("criteria", **self.owner, revision="r1", criteria={"smoke": "Run smoke"})
        grant = self.request("reserve")["slot"]["grant"]
        self.send("yield", **self.owner, grant=grant, evidence="yield-proof", revision="r1", yield_reason="dependency")
        with self.assertRaises(ValueError):
            self.expect()
        self.send("indicate", **self.owner, status="working", evidence="unrelated-work")
        with self.assertRaises(ValueError):
            self.expect()
        wait = dict(reason="dependency", evidence="yield-proof", request=1)
        indicated = self.event("indicate", **self.owner, status="working", evidence="dependency-resolved",
                               resume_wait=wait)
        for stale in (dict(wait, reason="scope"), dict(wait, evidence="old-yield"), dict(wait, request=2)):
            with self.assertRaises(ValueError):
                queue.run(dict(indicated, resume_wait=stale), self.db)
        with self.assertRaises(ValueError):
            queue.run(dict(indicated, actor="worker"), self.db, host_actor="worker")
        self.send("indicate", **self.owner, status="working", evidence="dependency-resolved", resume_wait=wait)
        self.expect()
        self.recover()
        self.send("report", **self.owner, step=1, evidence="local-result")
        state = self.status()["workers"][self.owner["issue"]]
        self.assertEqual(state["evidence"], "yield-proof")
        self.assertEqual(state["recovery_evidence"], {"step": 1, "evidence": "host-history"})
        self.assertEqual(state["handoff_result"], {"step": 1, "evidence": "local-result"})

    def test_owner_answer_supersedes_stale_idle_and_rechecks_previous_marks(self):
        self.expect()
        self.send("indicate", **self.owner, status="owner", evidence="question")
        self.send("indicate", **self.owner, status="working", evidence="answer", resolved="question")
        seen = dict(self.observation, newest_turn="after-answer")
        self.assertNotIn("missing_handoff_results", self.check(observation=seen))
        with self.assertRaises(ValueError):
            self.recover(newest_turn="after-answer")
        self.expect(turn="after-answer", newest_turn="after-answer", supersedes="turn-local",
                    evidence="verified-current-turn")
        self.assertEqual(self.check(marks={"worker": "🟠"})["handoff_mark_rechecks"], ["worker"])
        self.assertNotIn("missing_handoff_results", self.check(observation=self.observation))
        current = dict(self.observation, turn="after-answer", newest_turn="after-answer")
        self.assertEqual(self.check(observation=current)["missing_handoff_results"], ["worker"])
        self.send("report", **self.owner, step=1, evidence="completed")
        green = self.check(marks={"worker": "🟢"})
        self.assertEqual(green["green_rechecks"], ["worker"])
        self.assertNotIn("handoff_mark_rechecks", green)
        self.assertEqual(self.check(marks={"worker": "🟠"})["handoff_mark_rechecks"], ["worker"])
        self.send("indicate", **self.owner, status="dependency", evidence="separate-wait")
        self.assertNotIn("handoff_mark_rechecks", self.check(marks={"worker": "🟠"}))

    def test_confirmed_early_done_can_be_reconciled_during_pause(self):
        self.send("pause", decision="hold", decision_at=2)
        with self.assertRaises(ValueError):
            self.expect()
        with self.assertRaises(ValueError):
            self.expect(delivered="")
        with self.assertRaises(ValueError):
            self.expect(delivered="delivery-turn-1", actor="worker")
        with self.assertRaises(ValueError):
            self.send("done", **self.owner, step=1, evidence="already finished")
        self.expect(delivered="delivery-turn-1")
        with self.assertRaises(ValueError):
            self.recover()
        done = self.send("done", **self.owner, step=1, evidence="already finished")
        self.assertTrue(done["paused"])
        self.assertIsNone(done["slot"])
        worker = done["workers"][self.owner["issue"]]
        self.assertEqual(worker["phase"], "done")
        self.assertEqual(worker["handoff_delivery"], dict(step=1, turn="turn-local", delivered="delivery-turn-1"))

    def test_confirmed_delivery_under_wait_never_wakes_even_after_wait_resolves(self):
        self.send("indicate", **self.owner, status="owner", evidence="unrelated question")
        with self.assertRaises(ValueError):
            self.expect()
        self.expect(delivered="delivery-turn-1")
        with self.assertRaisesRegex(ValueError, "owner"):
            self.send("done", **self.owner, step=1, evidence="result")
        with self.assertRaises(ValueError):
            self.request(step=1)
        self.send("report", **self.owner, step=1, evidence="existing result")
        self.assertEqual(self.check()["indicators"], {"worker": "🔴"})
        somebody_else = self.assign("org/repo#3", "other")
        slot = self.request("reserve", owner=somebody_else)["slot"]
        self.assertEqual(slot["worker"], "other")
        self.send("yield", **somebody_else, grant=slot["grant"], evidence="independent operation deferred")
        self.expect(step=2, turn="turn-local-2", delivered="delivery-turn-2")
        self.send("indicate", **self.owner, status="working", evidence="continued", resolved="unrelated question")
        view = self.check(observation=dict(self.observation, step=2, turn="turn-local-2", newest_turn="turn-local-2"))
        self.assertNotIn("missing_handoff_results", view)
        self.assertTrue(view["handoff_rechecks"]["worker"]["reconciliation_only"])
        with self.assertRaises(ValueError):
            self.recover(step=2, turn="turn-local-2", newest_turn="turn-local-2")
        stop = CLI.with_name("stop.py")
        hook = dict(hook_event_name="Stop", stop_hook_active=False, permission_mode="default",
                    session_id="worker", turn_id="turn-local-2")
        reply = subprocess.run([sys.executable, "-B", str(stop), "--db", str(self.db)],
                               input=json.dumps(hook), text=True, capture_output=True,
                               env=dict(os.environ, CODEX_THREAD_ID="worker"))
        self.assertEqual(reply.returncode, 0, reply.stderr)
        self.assertEqual(reply.stdout, "")
        self.send("report", **self.owner, step=2, evidence="independent work completed")
