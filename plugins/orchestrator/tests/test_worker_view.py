import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


CLI = Path(__file__).resolve().parents[1] / "scripts" / "queue.py"
SPEC = importlib.util.spec_from_file_location("orchestrator_worker_view_queue", CLI)
queue = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(queue)


class WorkerViewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="orchestrator-worker-view-")
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        self.db = directory / "queue.sqlite"
        (directory / "projects").mkdir()
        self.profile = directory / "projects" / "board.json"
        self.spec = dict(project="board", schema=1, plugin_major=1, source="org/repo#1",
                         roles=dict(controller="control", supervisor="watch", planner="plan"), schedules={},
                         policy=["Keep protected operations within current authority. " * 200])
        self.write_profile()
        self.generation = 0
        self.send("enroll", supervisor="watch", controller="control", planner="plan", source="org/repo#1")
        self.send("resume", decision="go", decision_at=1)
        self.owner = self.assign("org/repo#2", "worker", revision="sha-1", criteria={"smoke": "Run smoke"})
        self.sibling = self.assign("org/repo#3", "sibling")

    def write_profile(self):
        self.profile.write_text(json.dumps(self.spec), encoding="utf-8")

    def send(self, action, **fields):
        event = dict(action=action, actor="control", project="board", generation=self.generation, **fields)
        state = queue.run(event, self.db)
        self.generation = state["generation"]
        return state

    def assign(self, issue, session, **fields):
        state = self.send("claim", issue=issue, release_required=False, **fields)
        owner = dict(issue=issue, claim=state["workers"][issue]["claim"], worker=session)
        self.send("bind", **owner)
        return owner

    def view(self, host="worker", **fields):
        event = dict(dict(action="worker_view", project="board", **self.owner), **fields)
        return queue.run(event, self.db, host_actor=host)

    def message(self, event, details, host="worker", **fields):
        request = dict(dict(action="message", project="board", event=event, details=details,
                            generation=self.generation, **self.owner), **fields)
        result = queue.run(request, self.db, host_actor=host)
        return json.loads(result["message"])

    def reserve(self, owner):
        scope = dict(operation="verify", kind="check", target="sandbox")
        state = self.send("reserve", **owner, request=1, **scope)
        grant = state["slot"]["grant"]
        self.send("begin", **owner, grant=grant, operation="verify", target="sandbox")
        return grant

    def test_check_reuses_only_known_policy_and_keeps_live_state(self):
        for role in ("controller", "supervisor"):
            check = dict(action="check", project="board", role=role)
            first = queue.run(dict(check, policy_digest=None), self.db)
            self.assertEqual(first["profile"], queue.run(check, self.db)["profile"])
            check["policy_digest"] = first["policy_digest"]
            self.spec["schedules"][role] = "timer"
            self.write_profile()
            warm = queue.run(check, self.db)
            self.assertNotIn("policy", warm["profile"])
            self.assertEqual(warm["profile"]["schedules"][role], "timer")
            self.assertEqual(warm["state"], first["state"])
            self.spec["policy"].append("Revoke " + role)
            self.write_profile()
            self.assertEqual(queue.run(check, self.db)["profile"]["policy"], self.spec["policy"])

    def test_grant_signal_points_to_the_active_series(self):
        series = dict(environment="test", decision="approved", seconds=90, steps=["lint", "smoke"])
        scope = dict(operation="verify", target="sandbox")
        slot = self.send("reserve", **self.owner, request=1, kind="check", series=series, **scope)["slot"]
        self.send("begin", **self.owner, grant=slot["grant"], **scope)
        details = dict(authority="approved", stop_condition="new scope")
        full = self.message("GRANT", details, host="control")
        signal = self.message("GRANT", details, host="control", signal=True)
        self.assertEqual(signal, dict(self.owner, **details, project="board", request=1, event="GRANT",
                                      generation=self.generation, grant=slot["grant"], expires=slot["expires"]))
        view = self.view(grant=signal["grant"])
        self.assertEqual(view["slot"]["series"], full["series"])
        self.assertEqual(view["assignment"]["request"], signal["request"])
        with self.assertRaises(ValueError):
            self.view(grant="old")
        with self.assertRaises(ValueError):
            self.message("GRANT", details, signal=True)
        self.spec["policy"].append("Withdraw approval")
        self.write_profile()
        with self.assertRaisesRegex(ValueError, "policy changed"):
            self.message("GRANT", details, host="control", signal=True)
        self.spec["policy"].pop()
        self.write_profile()
        self.send("pause", decision="hold", decision_at=2)
        with self.assertRaises(ValueError):
            self.view(grant=signal["grant"])
        self.assertEqual(self.view()["slot"]["grant"], signal["grant"])

    def test_grant_rechecks_time_after_journal_read_and_skips_it_for_messages(self):
        series = dict(environment="test", decision="approved", seconds=90, steps=["lint", "smoke"])
        scope = dict(operation="verify", target="sandbox")
        slot = self.send("reserve", **self.owner, request=1, kind="check", series=series, **scope)["slot"]
        self.send("begin", **self.owner, grant=slot["grant"], **scope)
        with patch.object(queue, "series_receipts", return_value=[]) as journal:
            self.message("GRANT", dict(authority="approved", stop_condition="new scope"), host="control", signal=True)
            with self.subTest("no journal for formatting"):
                journal.assert_not_called()
            journal.reset_mock()
            with patch.object(queue.time, "time", side_effect=lambda: slot["expires"] - int(not journal.called)):
                with self.assertRaisesRegex(ValueError, "active grant"):
                    self.view(grant=slot["grant"])

    def test_controller_transfer_requires_a_wake_before_the_successor_check(self):
        protocol = (CLI.parents[1] / "references/protocol.md").read_text(encoding="utf-8")
        transfer = protocol.split("## Controller transfer")[1].split("## Transitions")[0]
        self.assertLess(transfer.index("verify the wake route and schedule rebinding"), transfer.index("pause dispatch"))
        self.assertLess(transfer.index("send one authorized host signal"), transfer.index("cold [check]"))
        self.assertIn("verify receipt", transfer)
        self.assertIn("without replay", transfer)

    def test_controller_list_edit_requires_separate_authority(self):
        skill = (CLI.parents[1] / "skills/controller/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("both the issue and the list update", skill)
        self.assertIn("recheck holds", skill)

    def test_transfer_drains_recovery_and_preserves_workers_and_routes(self):
        self.send("request", **self.sibling, request=1, operation="verify", target="test", kind="check")
        self.send("expect", **self.owner, step=1, turn="turn")
        self.send("recover", **self.owner, step=1, turn="turn", newest_turn="turn",
                  status="idle", evidence="interrupted")
        self.send("indicate", **self.owner, status="owner", evidence="open-question")
        self.send("pause", decision="hold", decision_at=2)
        self.spec["schedules"] = dict(controller="timer", supervisor="watch-timer")
        self.spec["roles"]["controller"] = "next"
        self.write_profile()
        with self.assertRaisesRegex(ValueError, "Unsafe controller transfer"):
            self.send("transfer", controller="next", evidence="approved")
        with self.assertRaisesRegex(ValueError, "Profile mismatch"):
            self.view()
        self.spec["roles"]["controller"] = "control"
        self.write_profile()
        before = self.send("report", **self.owner, step=1, evidence="verified-stop")
        self.spec["roles"]["controller"] = "next"
        self.write_profile()
        after = self.send("transfer", controller="next", evidence="approved")
        self.assertEqual(after["workers"], before["workers"])
        self.assertEqual(self.view()["controller"], "next")
        self.assertTrue(after["paused"])
        check = queue.run(dict(action="check", project="board", role="controller"), self.db)
        self.assertEqual(check["profile"]["schedules"], self.spec["schedules"])
        self.assertEqual(check["profile"]["policy"], self.spec["policy"])
        with self.assertRaisesRegex(ValueError, "Wrong controller"):
            self.send("resume", decision="start", decision_at=3)
        with self.assertRaisesRegex(ValueError, "Wrong controller"):
            self.send("transfer", controller="next", evidence="approved")
        resumed = queue.run(dict(action="resume", actor="next", project="board", generation=self.generation,
                                 decision="start", decision_at=3), self.db, host_actor="next")
        self.assertEqual(resumed["workers"], before["workers"])

    def test_review_repeat_and_measured_message_size(self):
        facts = dict(kind="review", revision="sha", inputs="scope", justified=True, paused=False)
        prior = dict(facts, id="first")
        repeat = dict(facts, id="second", justified=False)
        check = dict(action="check", project="board", role="supervisor")
        for change in (dict(inputs="other"), dict(justified=True)):
            self.assertNotIn("observations", queue.run(dict(check, report_facts=[prior, repeat | change]), self.db))
        done = self.message("DONE", dict(evidence="pass", revision="sha-1", criterion_evidence={"smoke": "log"},
                                         facts=dict(paused=False, service_messages=1, service_chars=94)))
        self.send("done", **self.owner, evidence="pass", revision="sha-1",
                  criterion_evidence={"smoke": "log"}, facts=done["facts"])
        rows = queue.run(dict(check, report_facts=[prior, repeat]), self.db)["observations"]
        self.assertEqual(rows[0]["service_chars"], 94)
        self.assertEqual(rows[1], dict(id="second", repeated="review", original="first"))

    def test_view_matches_binding_without_exposing_other_assignments_or_slots(self):
        self.reserve(self.sibling)
        self.send("indicate", **self.owner, status="owner", evidence="decision-link")
        self.send("pause", decision="hold", decision_at=2)
        result = self.view()
        self.assertIsNone(result["slot"])
        self.assertTrue(result["paused"])
        self.assertEqual(result["decision"], "hold")
        self.assertEqual(result["assignment"]["indicator"]["evidence"], "decision-link")
        self.assertEqual(result["assignment"]["acceptance"]["missing"], ["smoke"])
        self.assertEqual(result["assignment"]["acceptance"]["revision"], "sha-1")
        self.assertNotIn("sibling", json.dumps(result))
        for fields in ({"claim": "old"}, {"issue": "org/repo#3"}, {"worker": "sibling"}):
            with self.assertRaises(ValueError):
                self.view(**fields)
        with self.assertRaises(ValueError):
            self.view(host="sibling")
        with self.assertRaises(ValueError):
            self.message("REQUEST", dict(request=1, kind="check", operation="verify", target="sandbox",
                                         stop_condition="new scope", authority="owner-ref"))
        self.spec["roles"]["supervisor"] = "stranger"
        self.write_profile()
        with self.assertRaisesRegex(ValueError, "Profile mismatch"):
            self.view()

    def test_view_reuses_only_exact_policy_digest(self):
        first = self.view()
        self.assertEqual(first["policy"], self.spec["policy"])
        self.assertNotIn("policy", self.view(policy_digest=first["policy_digest"]))
        self.spec["policy"].append("New approval boundary.")
        self.write_profile()
        updated = self.view(policy_digest=first["policy_digest"])
        self.assertEqual(updated["policy"], self.spec["policy"])
        self.assertNotEqual(first["policy_digest"], updated["policy_digest"])

    def test_view_validates_task_settings_without_changing_shared_profile(self):
        baseline = self.view()
        scoped = self.view(task={"parallelism": "sequential", "merge": "manual"})
        self.assertEqual(scoped["settings"]["parallelism"], "sequential")
        self.assertEqual(scoped["settings"]["merge"], "manual")
        self.assertEqual(self.view()["settings"], baseline["settings"])
        with self.assertRaises(ValueError):
            self.view(task={"parallelism": "invalid"})

    def test_messages_use_actual_slot_request_scope_and_current_step_without_writing(self):
        self.send("expect", **self.owner, step=1, turn="turn-local")
        self.assertEqual(self.view()["assignment"]["handoff"]["step"], 1)
        scope = dict(request=1, kind="check", operation="verify", target="sandbox",
                     stop_condition="new scope", authority="owner-ref")
        before = self.db.read_bytes()
        request = self.message("REQUEST", dict(scope, step=1))
        self.assertEqual(request["generation"], self.generation)
        self.assertEqual(request["step"], 1)
        self.assertEqual(request["authority"], "owner-ref")
        self.assertEqual(self.db.read_bytes(), before)
        with self.assertRaises(ValueError):
            self.message("REQUEST", scope)
        with self.assertRaises(ValueError):
            self.message("REQUEST", dict(scope, step=1), generation=self.generation - 1)
        self.send("reserve", **self.owner, request=1, kind="check", operation="verify", target="sandbox", step=1)
        view = self.view()
        grant = view["slot"]["grant"]
        with self.assertRaises(ValueError):
            self.message("GRANT", dict(stop_condition="new scope", authority="owner-ref"), host="control")
        with self.assertRaises(ValueError):
            self.message("GRANT", dict(stop_condition="new scope", authority="owner-ref"), host="control",
                         task={"merge": "automatic"})
        self.send("begin", **self.owner, grant=grant, operation="verify", target="sandbox")
        with self.assertRaises(ValueError):
            self.message("GRANT", dict(stop_condition="new scope", authority="owner-ref"))
        rendered = self.message("GRANT", dict(stop_condition="new scope", authority="owner-ref"), host="control")
        self.assertEqual(rendered["grant"], grant)
        self.assertEqual(rendered["target"], "sandbox")
        self.assertEqual(rendered["expires"], view["slot"]["expires"])
        before = self.db.read_bytes()
        result = self.message("YIELD", dict(request=1, grant=grant, evidence="safe", next_condition="external check",
                                          revision="sha-1", yield_reason="dependency"))
        self.assertEqual(result["request"], 1)
        self.assertEqual(result["next_condition"], "external check")
        with self.assertRaises(ValueError):
            self.message("YIELD", dict(request=1, grant="stale", evidence="safe", next_condition="check", revision="sha-1"))
        with self.assertRaisesRegex(ValueError, "request"):
            self.message("YIELD", dict(grant=grant, evidence="safe", next_condition="check", revision="sha-1"))
        done = self.message("DONE", dict(request=1, grant=grant, evidence="accepted", revision="sha-1",
                                        criterion_evidence={"smoke": "run-log"}))
        self.assertEqual(done["criterion_evidence"], {"smoke": "run-log"})
        self.assertEqual(self.db.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "Reconcile before handoff"):
            self.send("yield", **self.owner, grant=grant, evidence="safe", revision="sha-1",
                      yield_reason="dependency")
        self.send("settle", **self.owner, grant=grant, evidence="settled")
        self.send("yield", **self.owner, grant=grant, request=1, evidence="safe", revision="sha-1",
                  yield_reason="dependency")
        with self.assertRaisesRegex(ValueError, "request"):
            self.message("DONE", dict(evidence="accepted", revision="sha-1", criterion_evidence={"smoke": "log"}))

    def test_early_request_and_done_render_but_require_registered_step_to_apply(self):
        request = dict(request=1, operation="verify", kind="check", target="sandbox",
                       authority="owner-ref", stop_condition="new scope", step=1)
        self.assertEqual(self.message("REQUEST", request)["step"], 1)
        done = dict(evidence="accepted", revision="sha-1", criterion_evidence={"smoke": "log"}, step=1)
        self.assertEqual(self.message("DONE", done)["step"], 1)
        with self.assertRaisesRegex(ValueError, "handoff step"):
            self.send("done", **self.owner, **done)
        self.send("expect", **self.owner, step=1, turn="turn-local")
        self.send("report", **self.owner, step=1, evidence="already handled")
        with self.assertRaises(ValueError):
            self.message("REQUEST", request)

    def test_evidence_limit_matches_settlement_and_only_yield_returns_the_slot(self):
        grant = self.reserve(self.owner)
        details = dict(request=1, grant=grant, revision="sha-1", next_condition="external check",
                       yield_reason="dependency")
        before = self.db.read_bytes()
        for size in (513, 563):
            with self.assertRaisesRegex(ValueError, f"evidence.*{size}.*512"):
                self.message("YIELD", dict(details, evidence="x" * size))
        proof = "x" * 511 + "🔍"
        result = self.message("YIELD", dict(details, evidence=proof))
        self.assertEqual(result["evidence"], proof)
        self.assertEqual(self.db.read_bytes(), before)
        self.send("settle", **self.owner, grant=grant, evidence=result["evidence"])
        settled = self.view()
        self.assertEqual(settled["assignment"]["evidence"], proof)
        self.assertEqual(settled["slot"]["grant"], grant)
        self.assertEqual(settled["assignment"]["phase"], "holding")
        self.send("yield", **self.owner, **details, evidence=result["evidence"])
        returned = self.view()
        self.assertIsNone(returned["slot"])
        for key, expected in dict(request=1, phase="local", evidence=proof).items():
            self.assertEqual(returned["assignment"][key], expected)

    def test_early_done_can_report_ready_evidence_during_pause_or_wait(self):
        done = dict(evidence="accepted", revision="sha-1", criterion_evidence={"smoke": "log"}, step=1)
        request = dict(request=1, operation="verify", kind="check", target="sandbox",
                       authority="owner-ref", stop_condition="new scope", step=1)
        self.send("pause", decision="hold", decision_at=2)
        for reason in ("pause", "dependency"):
            with self.subTest(reason=reason):
                if reason == "dependency":
                    self.send("resume", decision="go", decision_at=3)
                    self.send("indicate", **self.owner, status="dependency", evidence="wait")
                before = self.db.read_bytes()
                self.assertEqual(self.message("DONE", done)["step"], 1)
                with self.assertRaisesRegex(ValueError, "unavailable handoff"):
                    self.message("REQUEST", request)
                with self.assertRaisesRegex(ValueError, "handoff step"):
                    self.send("done", **self.owner, **done)
                self.assertEqual(self.db.read_bytes(), before)

    def test_in_flight_release_message_carries_proof_and_facts_into_supervisor_check(self):
        self.send("reserve", **self.owner, request=1, kind="release", operation="deploy", target="sandbox")
        grant = self.view()["slot"]["grant"]
        self.send("begin", **self.owner, grant=grant, operation="deploy", target="sandbox")
        before = self.db.read_bytes()
        yield_details = dict(request=1, grant=grant, evidence="no changes", revision="sha-1", next_condition="external check",
                             yield_reason="dependency")
        with self.assertRaises(ValueError):
            self.message("YIELD", yield_details)
        proof = self.message("YIELD", dict(yield_details, no_effect_proof="status-proof"))
        self.assertEqual(proof["no_effect_proof"], "status-proof")
        release = dict(revision="sha-1", deployed="sha-1", verified=True, proof="deployment-log", required=[],
                       skip_reason="test-only")
        facts = dict(accepted=True, paused=False, model="model1", tokens=dict(output=7, prompt="DROP"), log="DROP")
        done = self.message("DONE", dict(request=1, grant=grant, evidence="accepted", revision="sha-1", release=release,
                                        criterion_evidence={"smoke": "log"}, facts=facts))
        self.assertNotIn("DROP", json.dumps(done))
        self.assertEqual(self.db.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "Reconcile before handoff"):
            self.send("done", **self.owner, grant=grant, evidence="accepted", revision="sha-1", release=release,
                      criterion_evidence={"smoke": "log"}, facts=done["facts"])
        self.send("settle", **self.owner, grant=grant, evidence=done["evidence"], release=done["release"])
        self.send("done", **self.owner, **{key: done[key] for key in
                                        ("grant", "evidence", "revision", "release", "criterion_evidence", "facts")})
        check = queue.run(dict(action="check", role="supervisor", project="board"), self.db)
        self.assertEqual(check["observations"][0]["tokens"], {"output": 7})

    def test_incomplete_delivery_receipt_can_be_reported_but_keeps_slot_frozen(self):
        self.send("reserve", **self.owner, request=1, kind="release", operation="deploy", target="sandbox")
        grant = self.view()["slot"]["grant"]
        self.send("begin", **self.owner, grant=grant, operation="deploy", target="sandbox")
        release = dict(revision="sha-1", deployed="sha-1", verified=True, proof="deployment-log", required=["channel"],
                       receipts=[dict(destination="channel", result="UNKNOWN", revision="sha-1")])
        report = self.message("YIELD", dict(request=1, grant=grant, evidence="uncertain delivery",
                                          next_condition="verify channel", revision="sha-1", yield_reason="dependency",
                                          release=release))
        self.assertEqual(report["release"], release)
        done = dict(request=1, grant=grant, evidence="reported", revision="sha-1", release=release,
                    criterion_evidence={"smoke": "log"})
        with self.subTest("unfinished DONE"), self.assertRaisesRegex(ValueError, "pending"):
            self.message("DONE", done)
        settled = self.send("settle", **self.owner, grant=grant, evidence=report["evidence"], release=report["release"])
        self.assertTrue(settled["slot"]["in_flight"])
        with self.subTest("stale GRANT"), self.assertRaisesRegex(ValueError, "active grant"):
            self.message("GRANT", dict(authority="owner-ref", stop_condition="new scope"), host="control")
        verify = dict(action="verify_grant", project="board", **self.owner, operation="deploy", target="sandbox",
                      grant=grant, expires=settled["slot"]["expires"])
        with self.subTest("stale verify_grant"), self.assertRaisesRegex(ValueError, "active grant"):
            queue.run(verify, self.db, host_actor="worker")
        with self.assertRaisesRegex(ValueError, "Reconcile before handoff"):
            self.send("yield", **self.owner, grant=grant, evidence="uncertain delivery", revision="sha-1",
                      yield_reason="dependency")
        receipt = dict(destination="channel", result="SENT", revision="sha-1", message_id=42,
                       attempt=1, reconciliation="confirmed-channel-history")
        reconciled = dict(release, receipts=[receipt])
        for private in (dict(reconciled, raw="PRIVATE"),
                        dict(reconciled, receipts=[dict(receipt, raw="PRIVATE")])):
            with self.subTest("private receipt"), self.assertRaisesRegex(ValueError, "release|receipt"):
                self.message("DONE", dict(done, release=private))
        complete = self.message("DONE", dict(done, release=reconciled))
        self.assertEqual(complete["release"]["receipts"], [receipt])
        self.send("settle", **self.owner, grant=grant, evidence="confirmed delivery", release=reconciled)
        self.send("yield", **self.owner, grant=grant, evidence="plus independent check", revision="sha-1",
                  yield_reason="dependency")
        status = self.send("reserve", **self.owner, request=2, kind="check", operation="verify", target="sandbox")
        new_slot = status["slot"]
        self.send("begin", **self.owner, grant=new_slot["grant"], operation="verify", target="sandbox")
        new_grant = dict(verify, operation="verify", grant=new_slot["grant"], expires=new_slot["expires"])
        self.assertEqual(queue.run(new_grant, self.db, host_actor="worker")["grant"], new_slot["grant"])

    def test_cli_round_trip_no_write_and_no_spoofed_host(self):
        before = self.db.read_bytes()
        command = [sys.executable, "-B", str(CLI), "--db", str(self.db)]
        event = dict(action="worker_view", project="board", **self.owner)
        result = subprocess.run(command, input=json.dumps(event), text=True, capture_output=True,
                                env=dict(os.environ, CODEX_THREAD_ID="worker"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["result"], self.view())
        payload = dict(request=1, operation="verify", kind="check", target="sandbox",
                       authority="owner-ref", stop_condition="new scope")
        request = dict(event, action="message", event="REQUEST", generation=self.generation, details=payload)
        result = subprocess.run(command, input=json.dumps(request), text=True, capture_output=True,
                                env=dict(os.environ, CODEX_THREAD_ID="worker"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(json.loads(result.stdout)["result"]["message"]), self.message("REQUEST", payload))
        wrong = subprocess.run(command, input=json.dumps(event), text=True, capture_output=True,
                               env=dict(os.environ, CODEX_THREAD_ID="sibling"))
        self.assertEqual(wrong.returncode, 1)
        self.assertEqual(self.db.read_bytes(), before)
