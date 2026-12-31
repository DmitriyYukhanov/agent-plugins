from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts" / "queue.py"
DEVELOPMENT = dict(observed_model="gpt-6.3-astra", observed_effort="medium")


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="orchestrator-test-")
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "queue.sqlite"
        self.generation = 0
        folder = self.db.parent / "projects"
        folder.mkdir()
        spec = dict(project="board", source="org/repo#1", schema=1, plugin_major=1,
                    roles=dict(controller="control", supervisor="watch", planner="plan"),
                    schedules={})
        (folder / "board.json").write_text(json.dumps(spec))

    def send(self, action, *, brief=False, full=False, reject=False, host="control", **fields):
        data = {"action": action, "actor": "control", "project": "board",
                "generation": self.generation}
        if action in ("request", "withdraw", "grant"):
            data["request"] = 1
        if action in ("resume", "pause"):
            data["decision_at"] = self.generation + 1
        if action == "check":
            del data["actor"], data["generation"]
        data.update(fields)
        command = [sys.executable, "-B", str(CLI), "--db", str(self.db)]
        if brief:
            command.append("--brief")
        if full:
            command.append("--full")
        env = dict(os.environ)
        if host is None:
            env.pop("CODEX_THREAD_ID", None)
        else:
            env["CODEX_THREAD_ID"] = host
        process = subprocess.run(command, input=json.dumps(data), text=True, capture_output=True, env=env)
        if full and brief:
            self.assertEqual(process.returncode, 2)
            self.assertIn("--full", process.stderr)
            return
        if reject:
            self.assertEqual(process.returncode, 1)
            self.assertIn("Queue refused", process.stderr)
            self.assertEqual(process.stdout, "")
            return process.stderr
        self.assertEqual(process.returncode, 0, process.stderr)
        response = json.loads(process.stdout)
        routine = action in ("enroll", "pause", "resume", "claim", "adopt", "bind", "transfer", "cancel",
                             "indicate", "request", "reserve", "withdraw", "grant", "begin", "renew")
        compact = action == "check" or (routine and not full) or (
            brief and action not in ("profile", "settings", "acceptance", "alert"))
        self.assertEqual(response.get("brief"), True if compact else None)
        state = response["result"]
        if action not in ("profile", "settings", "status", "acceptance", "alert", "check",
                          "verify_grant", "worker_view", "message", "series_start", "series_finish"):
            self.generation += 1
            self.assertEqual(state["generation"], self.generation)
        return state

    def test_check_reads_worker_ids_and_builds_short_role_prompts(self):
        before = self.send("check", role="controller")
        self.assertEqual(before, {
            "profile": self.send("profile"),
            "state": None,
            "prompt": "Run orchestrator:controller for board.",
            "indicators": {},
        })
        self.assertFalse(self.db.exists())

        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(release=False)
        self.send("done", **owner, evidence="private-acceptance-evidence")
        brief = self.send("status", brief=True)["board"]
        original_db = self.db.read_bytes()
        for role, host in (("controller", "control"), ("supervisor", "watch")):
            with self.subTest(role=role):
                result = self.send("check", role=role, host=host, brief=True)
                self.assertEqual(result, dict(
                    profile=before["profile"], state=brief,
                    prompt=f"Run orchestrator:{role} for board.",
                    indicators={}, signals=["check_next_plan"],
                ))
                self.assertEqual(result["state"]["workers"][owner["issue"]], {
                    "worker": owner["worker"], "claim": owner["claim"], "phase": "done",
                })
        self.assertEqual(self.db.read_bytes(), original_db)

    def test_check_indicators_preserve_owner_wait_during_independent_work(self):
        red, yellow, white, green = "🔴", "🟡", "⚪", "🟢"
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        session = worker["worker"]
        other = self.assign("org/repo#3", "other", release=False)
        launching = self.send("claim", issue="org/repo#4", release_required=False)
        check = {"role": "controller"}
        self.assertEqual(self.send("check", **check)["indicators"], {session: "?", "other": "?"})
        self.assertEqual(self.send("check", **check, marks={session: red})["mismatches"], [])
        self.assertIn("observed marks", self.send("check", **check, marks={session: []}, reject=True))
        self.send("indicate", issue="org/repo#4", worker="unbound", reject=True,
                  claim=launching["workers"]["org/repo#4"]["claim"], status="owner", evidence="turn-old")
        wait = dict(worker, status="owner", evidence="turn-current")
        for invalid in (dict(wait, actor="watch", host="watch"), dict(wait, generation=0),
                        dict(wait, claim="old"), dict(wait, worker="other"), dict(wait, status="green"),
                        dict(wait, evidence="")):
            with self.subTest(invalid=invalid):
                self.send("indicate", **invalid, reject=True)
        self.send("indicate", **wait)
        self.assertIn("resolution", self.send("indicate", **dict(wait, evidence="turn-old"), reject=True))
        self.send("indicate", **other, status="deferred", evidence="accepted-deferral")
        self.send("request", **worker, kind="check", operation="verify", target="lab")
        scope = self.send("grant", **worker)["slot"]
        evidence = dict(worker, status="working", evidence="work-log")
        self.assertIn("resolution", self.send("indicate", **evidence, reject=True))
        self.assertIn("resolution", self.send("indicate", **evidence, resolved="turn-old", reject=True))
        claimed = dict(worker, grant=scope["grant"])
        self.assertIn("owner", self.send("done", **claimed, evidence="done-log", reject=True))
        before = self.db.read_bytes()
        result = self.send("check", role="supervisor", host="watch",
                           marks={session: "", "unbound": red})
        self.assertEqual(result["indicators"], {session: red, "other": white})
        self.assertEqual(result["mismatches"], [session])
        self.assertEqual(result["state"]["slot"], scope)
        self.assertNotIn("evidence", result["state"]["workers"][worker["issue"]])
        self.assertEqual(self.db.read_bytes(), before)
        self.assertNotIn("mismatches", self.send("check", **check))

        self.send("pause", decision="hold")
        self.assertIn("Paused", self.send("indicate", **evidence, resolved="turn-current", reject=True))
        self.send("resume", decision="go")
        self.send("indicate", **evidence, resolved="turn-current")
        self.assertEqual(self.send("check", **check)["indicators"], {session: green, "other": white})
        self.send("yield", **claimed, evidence="operation-log")
        self.send("indicate", **worker, status="dependency", evidence="ticket-link")
        self.assertEqual(self.send("check", **check)["indicators"], {session: yellow, "other": white})
        state = self.send("done", **worker, request=1, evidence="done-log")
        self.assertNotIn("indicator", state["workers"][worker["issue"]])
        done = self.send("check", **check, marks={session: red})
        self.assertEqual(done["indicators"], {"other": white})
        self.assertEqual(done["mismatches"], [])
        self.send("indicate", **evidence, reject=True)

    def test_before_pause_requires_current_titles_and_resolved_discrepancies(self):
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(release=False)
        check = dict(role="controller", before_pause=True, generation=self.generation)
        self.send("check", **check, reject=True)
        for marks in ({}, {"work": "🟢"}):
            self.assertEqual(self.send("check", **check, marks=marks)["pending_titles"], ["work"])
        wait = {"work": dict(claim=owner["claim"], evidence="question")}
        observed = self.send("check", **check, marks={"work": "🔴"}, owner_waits=wait)
        self.assertEqual(observed["pending_titles"], ["work"])
        self.send("indicate", **owner, status="owner", evidence="question")
        self.send("check", **check, marks={"work": "🔴"}, reject=True)
        check["generation"] = self.generation
        self.assertEqual(self.send("check", **check, marks={"work": "🟢"})["pending_titles"], ["work"])
        self.assertEqual(self.send("check", **check, marks={"work": "🔴"})["pending_titles"], [])

    def test_check_green_rechecks_follow_yield_and_done_without_writing(self):
        green = "🟢"
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(worker="z-worker", release=False)
        complete = self.assign("org/repo#3", "a-worker", release=False)
        marks = {owner["worker"]: green, complete["worker"]: green, "unbound": green}
        check = {"role": "controller", "marks": marks}

        self.send("indicate", **owner, status="working", evidence="local-work")
        self.send("indicate", **complete, status="owner", evidence="owner-question")
        self.assertEqual(self.send("check", **check).get("green_rechecks"), ["z-worker"])
        scope = {"operation": "verify", "target": "lab"}
        self.send("request", **owner, kind="check", **scope)
        waiting = self.send("check", **check)
        self.assertNotIn("green_rechecks", waiting)
        self.assertEqual(waiting["mismatches"], ["a-worker", "z-worker"])

        grant = self.send("grant", **owner)["slot"]["grant"]
        self.send("begin", **owner, grant=grant, **scope)
        self.assertNotIn("green_rechecks", self.send("check", **check))
        self.send("settle", **owner, grant=grant, evidence="verified")
        self.send("yield", **owner, grant=grant, evidence="handoff")
        self.send("done", **complete, evidence="accepted", resolved="owner-question")

        before = self.db.read_bytes()
        first = self.send("check", **check)
        self.assertEqual(first["state"]["generation"], self.generation)
        self.assertEqual(first["indicators"], {"z-worker": "?"})
        self.assertEqual(first["mismatches"], [])
        self.assertEqual(first.get("green_rechecks"), ["a-worker", "z-worker"])
        self.assertEqual(self.send("check", **check), first)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(self.send("check", role="supervisor", marks=marks)["green_rechecks"],
                         ["a-worker", "z-worker"])

        # A recorded wait supersedes the stale-green recheck.
        for status in ("dependency", "deferred", "owner"):
            self.send("indicate", **owner, status=status, evidence="new-activity")
            self.assertNotIn("green_rechecks", self.send("check", role="controller", marks={
                "z-worker": green, "a-worker": "", "unbound": green,
            }))

    def test_yield_message_requires_verified_reason_and_direct_write_rechecks(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        scope = dict(kind="check", operation="verify", target="lab")
        for request, (reason, mark) in enumerate((
                ("dependency", "🟡"), ("scope", "?"), ("pause", "?"), ("local", "?"), (None, "?")
        ), 1):
            self.send("request", **worker, request=request, **scope)
            grant = self.send("grant", **worker, request=request)["slot"]["grant"]
            self.assertEqual(self.send("check", role="controller")["indicators"], {"work": "🟢"})
            details = dict(request=request, grant=grant, evidence="stop", next_condition="owner approval")
            message = dict(worker, host="work", event="YIELD")
            if request == 1:
                before = self.send("status")
                for bad in ({}, {"yield_reason": "unknown"}, {"yield_reason": "owner"},
                            {"yield_reason": "local", "owner_wait": "question"}):
                    self.assertIn("yield_reason", self.send("message", **message, details=details | bad, reject=True))
                    if bad:
                        self.send("yield", **worker, **details, **bad, reject=True)
                self.assertEqual(before, self.send("status"))
            if reason:
                details["yield_reason"] = reason
                self.send("message", **message, details=details)
            result = self.send("yield", **worker, **details, brief=True)
            self.assertEqual(result["yield_recheck"], {"work": mark})
            self.assertEqual(self.send("check", role="controller")["indicators"], {"work": mark})
        self.assertNotIn("yield_recheck", self.send("status")["board"])

    def test_yield_records_owner_wait_atomically_and_validates_replacement(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        scope = dict(kind="check", operation="verify", target="lab")
        self.send("indicate", **worker, status="working", evidence="local-work")
        self.send("request", **worker, **scope)
        grant = self.send("grant", **worker)["slot"]["grant"]
        event = dict(worker, grant=grant, evidence="handoff", owner_wait="question-1")
        before = self.send("status")
        for invalid in ({"generation": 0}, {"actor": "watch"}, {"claim": "old"}, {"worker": "other"},
                        {"grant": "old"}, {"owner_wait": ""}, {"resolved": "old"}):
            with self.subTest(invalid=invalid):
                self.send("yield", **(event | invalid), reject=True)
        self.assertEqual(self.send("status"), before)

        self.send("message", **worker, host="work", event="YIELD",
                  details=dict(request=1, grant=grant, evidence="handoff",
                               owner_wait="question-1", next_condition="answer"))
        result = self.send("yield", **event)
        self.assertEqual(result["yield_recheck"], {"work": "🔴"})
        self.assertIsNone(result["slot"])
        self.assertEqual(result["workers"][worker["issue"]]["indicator"],
                         {"status": "owner", "evidence": "question-1"})
        self.assertEqual(self.send("check", role="controller")["indicators"], {"work": "🔴"})

        self.send("request", **worker, request=2, **scope)
        grant = self.send("grant", **worker, request=2)["slot"]["grant"]
        next_question = dict(event, grant=grant, owner_wait="question-2")
        before = self.send("status")
        for invalid in ("", None, " question", []):
            self.send("yield", **dict(next_question, owner_wait=invalid, yield_reason="owner"),
                      resolved="question-1", reject=True)
        self.send("yield", **next_question, reject=True)
        self.send("yield", **next_question, resolved="old", reject=True)
        self.assertEqual(self.send("status"), before)
        result = self.send("yield", **next_question, resolved="question-1")
        self.assertIsNone(result["slot"])
        self.assertEqual(result["workers"][worker["issue"]]["indicator"],
                         {"status": "owner", "evidence": "question-2"})
        old_wait = {"work": {"claim": worker["claim"], "evidence": "question-1"}}
        self.assertNotIn("owner_rechecks", self.send("check", role="controller", owner_waits=old_wait,
                                                   generation=self.generation))
        self.send("done", **worker, request=2, evidence="done", resolved="question-1", reject=True)
        current = {"status": "owner", "evidence": "question-2"}
        for request, pause, owner in ((3, True, {"owner_wait": "question-2"}), (4, False, {}),
                                      (5, False, {"yield_reason": "dependency"})):
            self.send("request", **worker, request=request, **scope)
            grant = self.send("grant", **worker, request=request)["slot"]["grant"]
            if pause:
                self.send("pause", decision="hold")
                self.send("yield", **worker, grant=grant, evidence="handoff", owner_wait="question-3",
                          resolved="question-2", reject=True)
            result = self.send("yield", **worker, grant=grant, evidence="handoff", **owner)
            self.assertEqual(result["yield_recheck"], {"work": "🔴"})
            self.assertEqual(result["paused"], pause)
            self.assertEqual(result["workers"][worker["issue"]]["indicator"], current)
            if pause:
                self.send("resume", decision="go")

    def test_done_cannot_record_a_new_owner_wait(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        before = self.send("status")
        self.send("done", **worker, evidence="handoff", owner_wait="question", reject=True)
        self.assertEqual(self.send("status"), before)

    def test_resolved_owner_wait_rejects_replayed_yield_and_allows_new_question(self):
        self.enroll()
        self.send("resume", decision="go")
        revision = "candidate"
        issue = "org/repo#2"
        claimed = self.send("claim", issue=issue, release_required=False, revision=revision,
                            criteria={"smoke": "Run smoke"})
        worker = dict(issue=issue, worker="work", claim=claimed["workers"][issue]["claim"])
        self.send("bind", **worker, **DEVELOPMENT)

        scope = dict(kind="check", operation="verify", target="lab")
        self.send("request", **worker, **scope)
        first = self.send("grant", **worker)["slot"]["grant"]
        event = dict(worker, revision=revision, grant=first, evidence="handoff")
        self.send("yield", **event, owner_wait="first-question")
        self.send("indicate", **worker, status="owner", evidence="second-question", resolved="first-question")
        closed = self.send("indicate", **worker, status="working", evidence="answer",
                           resolved="second-question")

        self.send("request", **worker, request=2, **scope)
        grant = self.send("grant", **worker, request=2)["slot"]["grant"]
        late = dict(event, grant=grant)
        before = self.send("status")
        for resolved in ("first-question", "second-question"):
            refusal = self.send("yield", **late, owner_wait=resolved, reject=True)
            self.assertIn("already resolved", refusal)
        self.assertNotIn("acceptance_yield_reason", closed["workers"][issue])
        self.assertNotIn("resolved_owner_waits", closed["workers"][issue])
        self.assertEqual(before["board"]["workers"][issue]["resolved_owner_waits"],
                         ["first-question", "second-question"])
        self.assertNotIn("resolved_owner_waits", self.send("status", brief=True)["board"]["workers"][issue])
        self.assertNotIn("resolved_owner_waits", self.send("check", role="controller")["state"]["workers"][issue])
        self.assertIn("yield_reason", self.send("yield", **late, reject=True))
        self.assertEqual(self.send("status"), before)
        self.send("yield", **late, yield_reason="dependency")

        self.send("request", **worker, request=3, **scope)
        grant = self.send("grant", **worker, request=3)["slot"]["grant"]
        current = self.send("yield", **dict(event, grant=grant), owner_wait="third-question")
        self.assertEqual(current["workers"][issue]["indicator"], {"status": "owner", "evidence": "third-question"})
        done = self.send("done", **worker, request=3, revision=revision, evidence="accepted",
                         criterion_evidence={"smoke": "verified"}, resolved="third-question")
        self.assertNotIn("resolved_owner_waits", done["workers"][issue])

    def test_resolved_owner_wait_rejects_replayed_indicate_and_check_observations(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        question = dict(worker, status="owner", evidence="first-question")
        self.send("indicate", **question)
        self.send("indicate", **dict(question, evidence="second-question"), resolved="first-question")
        previous = {"work": {"claim": worker["claim"], "evidence": "first-question"}}
        before = self.send("status")
        self.send("indicate", **question, resolved="second-question", reject=True)
        current = self.send("check", role="supervisor", generation=self.generation, owner_waits=previous)
        self.assertNotIn("owner_rechecks", current)
        self.assertEqual(self.send("status"), before)

        self.send("indicate", **worker, status="working", evidence="answer", resolved="second-question")
        for resolved in ("first-question", "second-question"):
            closed = {"work": {"claim": worker["claim"], "evidence": resolved}}
            current = self.send("check", role="controller", generation=self.generation, owner_waits=closed)
            self.assertEqual(current["indicators"], {"work": "🟢"})
            self.assertNotIn("owner_rechecks", current)
            self.send("indicate", **dict(question, evidence=resolved), reject=True)
        self.send("indicate", **dict(question, evidence="third-question"))

    def test_check_current_owner_wait_observation_overrides_working_and_grant(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        done = self.assign("org/repo#3", "done", release=False)
        self.send("done", **done, evidence="finished")
        self.send("indicate", **worker, status="working", evidence="local-work")
        observation = dict(claim=worker["claim"], evidence="question-1")
        waits = {"work": observation, "done": dict(claim=done["claim"], evidence="old"),
                 "foreign": observation}

        for granted in (False, True):
            if granted:
                self.send("request", **worker, kind="check", operation="verify", target="lab")
                self.send("grant", **worker)
            before = self.db.read_bytes()
            for role in ("controller", "supervisor"):
                with self.subTest(granted=granted, role=role):
                    check = dict(role=role, owner_waits=waits, generation=self.generation)
                    result = self.send("check", **check, marks={"work": "🟢"})
                    self.assertEqual(result["indicators"], {"work": "🔴"})
                    self.assertEqual(result["mismatches"], ["work"])
                    self.assertNotIn("green_rechecks", result)
                    already_red = self.send("check", **check, marks={"work": "🔴"})
                    self.assertEqual(already_red["mismatches"], [])
                    self.assertEqual(already_red["owner_rechecks"], ["work"])
                    for stale in (dict(generation=0), dict(owner_waits={"work": dict(observation, claim="old")})):
                        ignored = self.send("check", **(check | stale))
                        self.assertEqual(ignored["indicators"], {"work": "🟢"})
                        self.assertNotIn("owner_rechecks", ignored)
            self.assertEqual(self.db.read_bytes(), before)

        self.send("indicate", **worker, status="owner", evidence="question-1")
        check = dict(role="controller", generation=self.generation, owner_waits=waits)
        self.assertNotIn("owner_rechecks", self.send("check", **check))
        for invalid in ([], {"work": {"evidence": "question-1"}}, {"work": dict(observation, evidence="")}):
            self.send("check", **(check | {"owner_waits": invalid}), reject=True)
        conflict = self.send("check", **(check | {"owner_waits": {"work": dict(observation, evidence="other")}}))
        self.assertEqual(conflict["owner_rechecks"], ["work"])
        self.assertEqual(conflict["state"]["workers"][worker["issue"]]["indicator"]["evidence"], "question-1")
        self.send("indicate", **worker, status="working", evidence="answer", resolved="question-1")
        self.assertEqual(self.send("check", **check)["indicators"], {"work": "🟢"})


    def test_worker_updates_own_indicator_and_reconciles_exact_answer(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        actor = worker["worker"]
        identity = dict(worker, host=actor, actor=actor)
        before = self.send("status")["board"]
        self.send("indicate", **identity, status="owner", evidence="question-1")
        original_generation = self.generation
        self.assertEqual(self.send("check", role="controller")["indicators"][actor], "🔴")
        self.send("indicate", **identity, status="owner", evidence="question-2", resolved="question-1")
        self.assertEqual(self.send("check", role="controller")["indicators"][actor], "🔴")
        resolution = dict(identity, status="working", evidence="answer-2", resolved="question-2")
        self.assertIn("Read status again", self.send("indicate", **resolution,
                                                    generation=original_generation, reject=True))
        self.assertIn("owner resolution", self.send("indicate", **dict(resolution, resolved="question-1"),
                                                    reject=True))
        after = self.send("indicate", **resolution, full=True)
        self.assertEqual(self.send("check", role="controller")["indicators"][actor], "🟢")
        self.assertEqual(after["workers"][worker["issue"]].pop("indicator"),
                         {"status": "working", "evidence": "answer-2"})
        self.assertEqual(after["workers"][worker["issue"]].pop("resolved_owner_waits"), ["question-1", "question-2"])
        self.assertEqual(dict(after, generation=before["generation"], updated=before["updated"]), before)
        self.assertIn("owner resolution", self.send("indicate", **resolution, reject=True))

    def test_controller_cannot_apply_answer_already_reconciled_by_worker(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        self.send("indicate", **worker, status="owner", evidence="question")
        reconciled = self.send("indicate", **worker, host="work", actor="work",
                               status="dependency", evidence="gate", resolved="question", full=True)
        self.assertIn("owner resolution", self.send("indicate", **worker, status="working",
                                                    evidence="answer", resolved="question", reject=True))
        self.assertEqual(self.send("status")["board"], reconciled)

    def test_worker_indicator_authority_is_bound_to_host_and_assignment(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        other = self.assign(number="org/repo#3", worker="other", release=False)
        identity = dict(worker, host="work", actor="work")
        indicator = dict(identity, status="owner", evidence="question")
        before = self.send("status")
        for changes in ({"host": None}, {"host": ""}, {"host": "other"}, {"worker": "other"},
                        {"actor": "watch", "host": "watch"}, {"claim": "stale"}, other):
            with self.subTest(changes=changes):
                self.send("indicate", **dict(indicator, **changes), reject=True)
        self.send("request", **identity, kind="shared", operation="test", target="target", reject=True)
        self.send("done", **identity, evidence="done", reject=True)
        self.assertEqual(self.send("status"), before)

        self.send("indicate", **indicator)
        self.send("pause", decision="hold")
        self.assertIn("Paused", self.send("indicate", **dict(indicator, status="working", resolved="question"),
                                          reject=True))
        state = self.send("indicate", **dict(indicator, status="dependency", evidence="gate", resolved="question"))
        self.assertTrue(state["paused"])
        self.send("done", **worker, evidence="done")
        self.assertIn("Wrong worker", self.send("indicate", **indicator, reject=True))

    def test_done_resolves_owner_wait_during_pause(self):
        self.enroll()
        self.send("resume", decision="go")
        worker = self.assign(release=False)
        self.send("indicate", **worker, status="owner", evidence="question")
        self.send("pause", decision="hold")
        self.assertIn("Paused", self.send("indicate", **worker, status="working",
                                         evidence="answer", resolved="question", reject=True))
        done = dict(worker, evidence="answer")
        self.assertIn("owner", self.send("done", **done, reject=True))
        self.assertIn("owner", self.send("done", **done, resolved="old-question", reject=True))
        state = self.send("done", **done, resolved="question")
        self.assertTrue(state["paused"])
        self.assertEqual(state["workers"][worker["issue"]]["phase"], "done")
        self.assertNotIn("indicator", state["workers"][worker["issue"]])

    def test_indicate_resolves_owner_wait_during_pause_after_failed_done(self):
        self.enroll()
        self.send("resume", decision="go")
        cases = ((self.assign(release=True), "dependency", "🟡"),
                 (self.assign("org/repo#3", "other", release=True), "deferred", "⚪"))
        for worker, _, _ in cases:
            self.send("indicate", **worker, status="owner", evidence="question")
        self.send("pause", decision="hold")
        for worker, status, mark in cases:
            with self.subTest(status=status):
                paused = self.send("status")["board"]
                done = dict(worker, evidence="answer", resolved="question")
                self.assertIn("Receipt", self.send("done", **done, reject=True))
                self.assertEqual(self.send("status")["board"], paused)
                indicate = dict(worker, status=status, evidence="remaining-gate")
                for invalid in ({}, {"resolved": "old-question"}, {"resolved": "question", "status": "working"},
                                {"resolved": "question", "status": "owner"}):
                    self.send("indicate", **(indicate | invalid), reject=True)
                state = self.send("indicate", **indicate, resolved="question", full=True)
                self.assertTrue(state["paused"])
                self.assertIsNone(state["slot"])
                issue = worker["issue"]
                self.assertEqual(state["workers"][issue], paused["workers"][issue] |
                                 {"indicator": {"status": status, "evidence": "remaining-gate"},
                                  "resolved_owner_waits": ["question"]})
                self.assertEqual(self.send("check", role="controller")["indicators"][worker["worker"]], mark)
                self.send("indicate", **indicate, resolved="question", reject=True)
                self.assertIn("Receipt", self.send("done", **done, reject=True))
                self.send("request", **worker, kind="release", operation="ship", target="lab", reject=True)

    def test_check_signals_follow_queue_state_without_writing(self):
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(release=False)
        scope = dict(operation="verify", target="lab")
        self.send("indicate", **owner, status="working", evidence="local-work")
        self.assertEqual(self.send("check", role="controller")["indicators"], {owner["worker"]: "🟢"})
        waiting = self.send("request", **owner, kind="check", **scope)
        self.assertNotIn("indicator", waiting["workers"][owner["issue"]])
        before = self.db.read_bytes()
        for role in ("controller", "supervisor"):
            result = self.send("check", role=role)
            self.assertEqual(result["signals"], ["waiting_with_free_slot"])
            self.assertEqual(result["indicators"], {owner["worker"]: "🟡"})
        self.assertEqual(self.db.read_bytes(), before)
        self.send("pause", decision="hold")
        self.assertNotIn("signals", self.send("check", role="supervisor"))
        self.send("resume", decision="go")
        slot = self.send("grant", **owner)["slot"]
        result = self.send("check", role="controller")
        self.assertNotIn("signals", result)
        self.assertEqual(result["indicators"], {owner["worker"]: "🟢"})
        self.send("indicate", **owner, status="working", evidence="shared-work")
        state = self.send("begin", **owner, grant=slot["grant"], **scope)
        self.assertNotIn("signals", self.send("check", role="controller"))
        state["slot"]["expires"] = 1
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE projects SET data=? WHERE name='board'", (json.dumps(state),))
        before = self.db.read_bytes()
        result = self.send("check", role="supervisor")
        self.assertEqual(result["signals"], ["expired_in_flight"])
        self.assertEqual(result["indicators"], {owner["worker"]: "?"})
        self.assertEqual(self.db.read_bytes(), before)
        self.send("settle", **owner, grant=slot["grant"], evidence="verified")
        self.send("yield", **owner, grant=slot["grant"], evidence="handoff")
        self.assertEqual(self.send("check", role="controller")["indicators"], {owner["worker"]: "?"})
        self.send("indicate", **owner, status="working", evidence="new-local-work")
        self.assertEqual(self.send("check", role="controller")["indicators"], {owner["worker"]: "🟢"})

    def test_check_report_facts_use_only_distinct_eligible_operations(self):
        self.enroll()
        self.send("resume", decision="go")
        first = dict(id="first", paused=False, kind="test", revision="sha-a",
                     inputs="all-inputs-key", justified=True)
        second = dict(first, id="second", justified=False, eligible_since_ms=25,
                      done_at_ms=10, started_at_ms=45,
                      manual_interventions=0, accepted=True, model="effective-model",
                      tokens={"cached_input": 0, "uncached_input": 15})
        before = self.db.read_bytes()
        result = self.send("check", role="supervisor", report_facts=[first, first, second])
        self.assertEqual(result["observations"], [
            dict(id="second", repeated="test", original="first", idle_ms=20, done_to_start_ms=35,
                 eligible_handoff_ms=20,
                 manual_interventions=0, model="effective-model",
                 tokens={"cached_input": 0, "uncached_input": 15}),
        ])
        for changes in ({"revision": "sha-b"}, {"inputs": "new-inputs"},
                        {"justified": True}, {"justified": None}, {"paused": True},
                        {"paused": None}, {"revision": None}, {"inputs": None}):
            candidate = dict(first, id="candidate", justified=False)
            candidate.update(changes)
            with self.subTest(changes=changes):
                self.assertNotIn("observations", self.send(
                    "check", role="supervisor", report_facts=[first, first, candidate]))
        duplicate = dict(first, id="duplicate", justified=False)
        conflict = dict(duplicate, justified=0)
        for facts in ([first, duplicate, conflict], [first, conflict, duplicate]):
            self.assertNotIn("observations", self.send(
                "check", role="supervisor", report_facts=facts))
        for times, expected in (
            ({"done_at_ms": 10, "eligible_since_ms": 50}, {"done_to_start_ms": 35}),
            ({"done_at_ms": 50, "eligible_since_ms": 25}, {"idle_ms": 20}),
        ):
            fact = dict(id="handoff", paused=False, started_at_ms=45, **times)
            self.assertEqual(self.send("check", role="supervisor",
                                       report_facts=[fact])["observations"], [
                dict(expected, id="handoff"),
            ])
        self.assertNotIn("observations", self.send("check", role="supervisor"))
        self.assertNotIn("observations", self.send(
            "check", role="supervisor", report_facts=[first, first]))
        for facts in ([first]*4, [None, {"id": []}, first], None):
            self.assertNotIn("observations", self.send(
                "check", role="supervisor", report_facts=facts))
        self.assertNotIn("observations", self.send(
            "check", role="controller", report_facts=[first, second]))
        self.assertEqual(self.db.read_bytes(), before)
        self.send("pause", decision="hold")
        self.assertNotIn("observations", self.send(
            "check", role="supervisor", report_facts=[first, second]))

    def test_check_next_plan_after_completion_with_parked_work(self):
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(release=False)
        other = self.assign("org/repo#3", "next", False)
        self.send("done", **owner, evidence="done")
        self.assertNotIn("signals", self.send("check", role="controller"))
        self.send("request", **other, request=1, kind="check", operation="verify", target="lab")
        grant = self.send("grant", **other, request=1)["slot"]["grant"]
        self.send("yield", **other, request=1, grant=grant, yield_reason="dependency", evidence="blocked")
        self.assertEqual(self.send("check", role="controller").get("signals"), ["check_next_plan"])
        self.send("indicate", **other, status="dependency", evidence="blocked")
        for role in ("controller", "supervisor"):
            self.assertEqual(self.send("check", role=role)["signals"], ["check_next_plan"])
        self.send("pause", decision="hold")
        self.assertNotIn("signals", self.send("check", role="controller"))

    def test_check_refuses_invalid_or_mismatched_profile(self):
        for fields in ({}, {"role": "planner"}, {"role": "controller\nextra"}):
            self.assertIn("role", self.send("check", **fields, reject=True))
        self.assertIn("project", self.send("check", project="../board", role="controller", reject=True))

        path = self.db.parent / "projects" / "board.json"
        configured = json.loads(path.read_text())
        self.enroll()
        original_db = self.db.read_bytes()
        for updated, error in (
            (dict(configured, roles={"controller": "control"}), "supervisor"),
            (dict(configured, roles=dict(configured["roles"], supervisor="other")), "Profile mismatch"),
            (dict(configured, source="org/repo#90"), "Profile mismatch"),
        ):
            with self.subTest(error=error):
                path.write_text(json.dumps(updated))
                self.assertIn(error, self.send("check", role="supervisor", reject=True))
        self.assertEqual(self.db.read_bytes(), original_db)

    def test_check_refuses_unsupported_state_schema(self):
        state = self.enroll()
        state["schema"] = 99
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE projects SET data=? WHERE name=?", (json.dumps(state), "board"))
        original_db = self.db.read_bytes()

        self.assertIn("Unsupported state version", self.send("check", role="controller", reject=True))
        self.assertEqual(self.send("status")["board"], state)
        self.assertEqual(self.db.read_bytes(), original_db)

    def alert(self, actor, turn, incident="680:missed-window:2026-12-23T15:40Z", **fields):
        return self.send("alert", host=actor, actor=actor, turn=turn, incident=incident, **fields)

    def test_alert_both_completion_orders(self):
        initial = self.enroll()
        for order in (("watch", "control"), ("control", "watch")):
            incident = "680:missed-window:" + order[0]
            decisions = [self.alert(role, role + "-turn", incident)["notify"] for role in order]
            self.assertEqual(decisions, [role == "control" for role in order])
        self.assertEqual(self.send("status")["board"], initial)

    def test_alert_shared_outage_ignores_reporting_scope(self):
        self.enroll()
        self.assertTrue(self.alert("control", "c1")["notify"])
        self.assertFalse(self.alert("watch", "s1", "board:missed-window:2026-12-23T15:40Z",
                                    omission="missed-c1")["notify"])

        for ticket in ("680", "681"):
            self.assertTrue(self.alert("control", "c2", ticket + ":ticket-window:2026-12-23T15:40Z")["notify"])

    def test_alert_monitor_sources_are_independent(self):
        self.enroll()
        first = "board:monitor:source-a:1"
        second = "board:monitor:source-b:1"
        self.assertTrue(self.alert("control", "c1", first)["notify"])
        self.assertFalse(self.alert("watch", "s1", first, omission="checked-c1")["notify"])
        self.assertTrue(self.alert("watch", "s2", second, risk="source-b")["notify"])
        self.assertFalse(self.alert("control", "c2", second)["notify"])

    def test_alert_concurrent_claims(self):
        self.enroll()
        with ThreadPoolExecutor(max_workers=2) as pool:
            controller = pool.submit(self.alert, "control", "c2")
            supervisor = pool.submit(self.alert, "watch", "s1", omission="missed-c1")
            results = [controller.result(), supervisor.result()]
        self.assertEqual(sum(r["notify"] for r in results), 1)
        self.assertEqual(results[0]["turn"], results[1]["turn"])

    def test_alert_failure_and_recovery(self):
        self.enroll()
        self.assertTrue(self.alert("control", "c1")["notify"])
        self.assertFalse(self.alert("watch", "s1", omission="failed-c1")["notify"])
        self.assertFalse(self.alert("watch", "s2", omission="failed-c1", failed_turn="old")["notify"])
        self.assertTrue(self.alert("watch", "s3", omission="failed-c1", failed_turn="c1")["notify"])
        self.assertFalse(self.alert("control", "c2")["notify"])
        self.assertFalse(self.alert("watch", "s4", omission="failed-c1", failed_turn="c1")["notify"])

    def test_alert_omission_and_new_risk(self):
        self.enroll()
        self.alert("plan", "p1", reject=True)
        self.assertTrue(self.alert("watch", "s1", omission="missed-c1")["notify"])
        self.assertFalse(self.alert("control", "c2")["notify"])
        self.assertTrue(self.alert("control", "c2", "680:missed-window:2026-12-24T15:40Z")["notify"])
        risk = "680:loss:artifact-42"
        self.assertTrue(self.alert("watch", "s2", risk, risk="artifact-42")["notify"])
        self.assertFalse(self.alert("control", "c3", risk)["notify"])

    def enroll(self):
        return self.send("enroll", controller="control", planner="plan",
                         supervisor="watch", source="org/repo#1")

    def assign(self, number="org/repo#2", worker="work", release=True):
        state = self.send("claim", issue=number, release_required=release)
        identity = dict(issue=number, worker=worker, claim=state["workers"][number]["claim"])
        self.send("bind", **identity, **DEVELOPMENT)
        return identity

    def start(self):
        self.enroll()
        self.send("resume", decision="approved")
        owner = self.assign()
        scope = dict(operation="release", target="prod")
        self.send("request", **owner, kind="release", **scope)
        state = self.send("grant", **owner)
        owner["grant"] = state["slot"]["grant"]
        self.send("begin", **owner, **scope)
        return owner

    def series_setup(self, release=False):
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(release=release)
        scope = dict(operation="verify", target="lab")
        plan = dict(environment="test", decision="series-approval", seconds=120, steps=["smoke", "report"])
        return owner, scope, plan

    def begin_series(self, owner, scope, plan, request=1):
        admission = self.send("reserve", **owner, **scope, kind="check", request=request, series=plan)
        slot = admission["slot"]
        self.assertEqual(admission["schema"], 6)
        self.assertEqual(slot["expires"], admission["updated"] + plan["seconds"])
        started = self.send("begin", **owner, **scope, grant=slot["grant"])
        self.assertEqual(started["slot"]["expires"], slot["expires"])
        return dict(owner, **scope, grant=slot["grant"], expires=slot["expires"])

    def test_series_uses_one_grant_and_two_private_receipts(self):
        owner, scope, plan = self.series_setup()
        held = self.begin_series(owner, scope, plan)
        grant = held["grant"]
        self.check_pending_launch_schema(6)
        before = self.send("status")["board"]
        grant_message = self.send("message", **owner, event="GRANT",
                                  details=dict(authority="approval", stop_condition="new risk"))
        rendered = json.loads(grant_message["message"])
        self.assertEqual(rendered["series"], plan)
        self.assertEqual(rendered["grant"], grant)
        self.assertIn("step authorization", self.send("verify_grant", **held, host="work", reject=True))
        self.assertIn("next series step", self.send("series_start", **held, host="work", step="report", reject=True))
        for wrong in (dict(worker="imposter"), dict(grant="old"), dict(target="prod"), dict(operation="deploy"),
                      dict(expires=held["expires"] + 1), dict(claim="other"), dict(issue="org/repo#3")):
            with self.subTest(wrong=wrong):
                self.send("series_start", **dict(held, **wrong), host="work", step="smoke", reject=True)
        for host in (None, "control", "imposter"):
            self.send("series_start", **held, host=host, step="smoke", reject=True)

        def compete_for_same_start(_):
            # These parallel calls use the CLI and the same journal, with no controller turn.
            data = dict(action="series_start", project="board", step="smoke", **held)
            return subprocess.run([sys.executable, "-B", str(CLI), "--db", str(self.db)],
                                  input=json.dumps(data), text=True, capture_output=True,
                                  env=dict(os.environ, CODEX_THREAD_ID="work"))

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = list(pool.map(compete_for_same_start, range(2)))
        self.assertEqual(sorted(attempt.returncode for attempt in attempts), [0, 1])
        success = next(attempt for attempt in attempts if attempt.returncode == 0)
        self.assertEqual(json.loads(success.stdout)["result"],
                         dict(held, project="board", start=True, step="smoke"))
        self.send("series_start", **held, host="work", step="report", reject=True)
        for _ in range(2):
            self.assertEqual(self.send("series_finish", **held, host="work", step="smoke", evidence="ok-1"),
                             dict(held, project="board", recorded=True, step="smoke"))
        self.send("series_finish", **held, host="work", step="smoke", evidence="changed", reject=True)
        self.send("series_start", **held, host="work", step="smoke", reject=True)
        self.send("series_start", **held, host="work", step="report")
        self.send("series_finish", **held, host="work", step="report", evidence="ok-2")
        self.assertEqual(self.send("status")["board"], before)
        self.assertEqual(self.send("worker_view", **owner, host="work")["series_receipts"], [
            dict(step="smoke", evidence="ok-1", reconciliation=None),
            dict(step="report", evidence="ok-2", reconciliation=None),
        ])
        done_details = dict(request=1, grant=grant, evidence="stage-accepted")
        message = json.loads(self.send("message", **owner, host="work", event="DONE",
                                       details=done_details)["message"])
        self.assertEqual({key: message[key] for key in done_details}, done_details)
        self.assertNotIn("series_receipts", message)
        self.assertNotIn("ok-1", json.dumps(message))
        self.send("settle", **owner, grant=grant, evidence="stage-verified", series_step="report")
        self.assertIn("renewed", self.send("renew", **owner, grant=grant, reject=True))
        profile = self.db.parent / "projects" / "board.json"
        original = profile.read_text()
        profile.write_text(json.dumps(dict(json.loads(original), policy=["changed"])))
        self.assertIn("policy changed", self.send("message", **owner, host="work", event="DONE",
                                                details=done_details, reject=True))
        self.assertIn("policy changed", self.send("done", **owner, **done_details, reject=True))
        self.send("message", **owner, host="work", event="YIELD",
                  details=dict(done_details, next_condition="a new decision", yield_reason="scope"))
        profile.write_text(original)
        state = self.send("done", **owner, **done_details)
        self.assertIsNone(state["slot"])
        self.assertEqual(state["schema"], 2)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM series_steps").fetchone()[0], 2)

    def test_series_yields_to_competitor_after_safe_boundary(self):
        owner, scope, plan = self.series_setup()
        other = self.assign("org/repo#3", "next", release=False)
        held = self.begin_series(owner, scope, plan)
        self.send("series_start", **held, host="work", step="smoke")
        self.send("request", **other, kind="check", **scope)
        self.send("series_finish", **held, host="work", step="smoke", evidence="safe")
        self.assertIn("Competing request", self.send("series_start", **held, host="work",
                                                   step="report", reject=True))
        self.send("withdraw", **other)
        self.assertIn("Competing request", self.send("series_start", **held, host="work",
                                                   step="report", reject=True))
        self.send("request", **other, request=2, kind="check", **scope)
        details = dict(request=1, grant=held["grant"], evidence="stage-stopped")
        self.send("message", **owner, host="work", event="YIELD",
                  details=dict(details, next_condition="a new grant", yield_reason="dependency"))
        self.send("settle", **owner, grant=held["grant"], evidence="safe", series_step="smoke")
        self.send("done", **owner, **details, reject=True)
        self.send("yield", **owner, **details)
        state = self.send("grant", **other, request=2)
        self.assertEqual(state["slot"]["worker"], "next")
        self.assertNotIn("series", state["slot"])

    def test_series_interruption_requires_independent_reconciliation(self):
        owner, scope, plan = self.series_setup()
        held = self.begin_series(owner, scope, plan)
        self.send("series_start", **held, host="work", step="smoke")
        for step in plan["steps"]:
            self.assertIn("Unconfirmed", self.send("series_start", **held, host="work", step=step, reject=True))
        details = dict(request=1, grant=held["grant"], evidence="uncertain")
        self.send("message", **owner, host="work", event="YIELD",
                  details=dict(details, next_condition="independent reconciliation", yield_reason="dependency"))
        self.send("message", **owner, host="work", event="DONE", details=details, reject=True)
        self.send("yield", **owner, **details, reject=True)
        self.assertIn("reconciliation", self.send("settle", **owner, grant=held["grant"],
                                                 evidence="report", series_step="smoke", reject=True))
        self.send("series_finish", **held, host="work", step="smoke", evidence="ok")
        self.send("series_start", **held, host="work", step="report")
        settlement = dict(owner, grant=held["grant"], evidence="report", reconciliation="independent-proof")
        self.assertIn("series settlement step", self.send(
            "settle", **settlement, series_step="smoke", reject=True))
        self.send("series_finish", **held, host="imposter", step="report", evidence="forged", reject=True)
        self.assertEqual(self.send("worker_view", **owner)["series_receipts"][-1],
                         dict(step="report", evidence=None, reconciliation=None))
        self.assertTrue(self.send("status")["board"]["slot"]["in_flight"])
        self.send("yield", **owner, **details, reject=True)
        self.send("settle", **settlement, series_step="report")
        self.assertEqual(self.send("worker_view", **owner)["series_receipts"], [
            dict(step="smoke", evidence="ok", reconciliation=None),
            dict(step="report", evidence=None, reconciliation="independent-proof"),
        ])
        self.send("series_finish", **held, host="work", step="report", evidence="late", reject=True)
        self.send("yield", **owner, **details)
        self.send("series_start", **held, host="work", step="smoke", reject=True)

    def test_series_stops_at_expiry_or_authority_change(self):
        owner, scope, plan = self.series_setup()
        held = self.begin_series(owner, scope, plan)
        self.send("series_start", **held, host="work", step="smoke")
        profile = self.db.parent / "projects" / "board.json"
        original = profile.read_text()
        profile.write_text(json.dumps(dict(json.loads(original), policy=["changed"])))
        self.send("series_finish", **held, host="work", step="smoke", evidence="ok")
        self.assertIn("policy changed", self.send("series_start", **held, host="work", step="report", reject=True))
        profile.write_text(original)
        self.send("pause", decision="wait")
        self.assertIn("authority changed", self.send("series_start", **held, host="work", step="report", reject=True))
        self.send("resume", decision="revised-authority")
        self.assertIn("authority changed", self.send("series_start", **held, host="work", step="report", reject=True))
        self.expire_slot()
        self.assertIn("expired", self.send("series_start", **dict(held, expires=1),
                                          host="work", step="report", reject=True))
        self.send("settle", **owner, grant=held["grant"], evidence="safe", series_step="smoke")
        self.send("yield", **owner, grant=held["grant"], evidence="expired")

    def test_series_settlement_compares_even_an_empty_journal(self):
        owner, scope, plan = self.series_setup()
        held = self.begin_series(owner, scope, plan)
        settlement = dict(owner, grant=held["grant"], evidence="safe")
        self.send("settle", **settlement, reject=True)
        self.send("settle", **settlement, series_step="smoke", reject=True)
        self.send("settle", **settlement, series_step=None)
        self.send("yield", **settlement)

    def test_series_rejects_unscoped_or_contested_reservation(self):
        owner, scope, plan = self.series_setup()
        first = self.send("status")["board"]
        for invalid in (dict(plan, environment="production"), dict(plan, seconds=901), dict(plan, seconds=True),
                        dict(plan, steps=["duplicate", "duplicate"]), dict(plan, steps=["one"]),
                        dict(plan, decision=""), dict(plan, target="another")):
            with self.subTest(invalid=invalid):
                self.send("reserve", **owner, **scope, kind="check", request=1, series=invalid, reject=True)
        for kind in ("shared", "release"):
            self.send("reserve", **owner, **scope, kind=kind, request=1, series=plan, reject=True)
        self.assertEqual(self.send("status")["board"], first)
        other = self.assign("org/repo#3", "next", release=False)
        self.send("request", **other, **scope, kind="check")
        self.send("request", **owner, **scope, kind="check")
        self.assertIn("only pending slot request", self.send("grant", **owner, series=plan, reject=True))
        ordinary = self.send("grant", **other)
        self.assertNotIn("series", ordinary["slot"])

    def test_series_preserves_release_and_blocks_repeat_deployment(self):
        owner, scope, plan = self.series_setup(release=True)
        release = dict(revision="build-a", deployed="build-a", verified=True, proof="live",
                       required=["feed"],
                       receipts=[dict(destination="feed", revision="build-a", message_id=1, result="SENT")])
        slot = self.send("reserve", **owner, request=1, kind="release", operation="deploy", target="prod")["slot"]
        self.send("begin", **owner, grant=slot["grant"], operation="deploy", target="prod")
        self.send("settle", **owner, grant=slot["grant"], evidence="release-proof", release=release)
        self.send("yield", **owner, grant=slot["grant"], evidence="release-complete")
        held = self.begin_series(owner, scope, plan, request=2)
        for step in plan["steps"]:
            self.send("series_start", **held, host="work", step=step)
            self.send("series_finish", **held, host="work", step=step, evidence="test-proof")
        settlement = dict(owner, grant=held["grant"], evidence="stage-proof", series_step="report")
        self.send("settle", **settlement, release=release, reject=True)
        self.send("settle", **settlement)
        self.send("yield", **owner, grant=held["grant"], evidence="stage-done")
        self.send("request", **owner, request=3, kind="release", operation="deploy", target="prod", reject=True)
        final = self.send("done", **owner, request=2, evidence="accepted", release=release)
        self.assertEqual(final["workers"][owner["issue"]]["release"], release)

    def test_reserve_keeps_begin_separate_and_rolls_back_busy_request(self):
        self.enroll()
        self.send("resume", decision="go")
        first = self.assign()
        second = self.assign("org/repo#3", "next")
        scope = dict(operation="verify", target="lab")
        args = dict(request=1, kind="check", **scope)
        self.send("reserve", **first, **dict(args, request=0), reject=True)
        s = self.send("reserve", **first, **args)
        grant = s["slot"]["grant"]
        self.assertFalse(s["slot"]["in_flight"])
        self.send("reserve", **second, **args, reject=True)
        self.assertEqual(self.send("status")["board"], s)
        self.send("pause", decision="hold")
        self.send("begin", **first, **scope, grant=grant, reject=True)
        self.send("yield", **first, grant=grant, evidence="unused")
        self.send("reserve", **second, **args, reject=True)
        self.send("resume", decision="go")
        self.send("reserve", **first, **args, reject=True)
        s = self.send("reserve", **second, **args)
        self.send("begin", **second, **scope, grant=s["slot"]["grant"])

    def test_reserved_slot_survives_interrupted_handoff(self):
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign()
        scope = dict(operation="verify", target="lab")
        args = dict(**owner, request=1, kind="check", **scope)
        reserved = self.send("reserve", **args)
        # A failed project lock write leaves the controller with an unused grant.
        self.send("reserve", **args, reject=True)
        recovered = self.send("status")["board"]
        self.assertEqual(recovered, reserved)
        held = dict(**owner, grant=recovered["slot"]["grant"])
        self.send("begin", **held, **scope)
        self.send("begin", **held, **scope, reject=True)
        self.send("settle", **held, evidence="passed on retry")
        result = self.send("yield", **held, evidence="safe")
        self.assertIsNone(result["slot"])

    def check_pending_launch_schema(self, slot_schema):
        pending = self.send("claim", issue="other", release_required=False)
        self.assertEqual(pending["schema"], 8)
        bound = self.send("bind", issue="other", claim=pending["workers"]["other"]["claim"],
                          worker="other", **DEVELOPMENT)
        self.assertEqual(bound["schema"], slot_schema)

    def test_codex_claim_pins_launch_until_verified_bind(self):
        self.enroll()
        self.send("resume", decision="go")
        claim = dict(issue="App#2", release_required=False)
        before = self.send("status")
        self.send("claim", **claim, difficulty="controller", reject=True)
        for pair in (["custom", "normal"], [" custom", "medium"]):
            self.send("claim", **claim, task={"models": {"development": pair}}, reject=True)
        self.assertEqual(self.send("status"), before)
        pending = self.send("claim", **claim)
        worker = pending["workers"]["app#2"]
        self.assertEqual(worker["launch"], {"model": "gpt-6.3-astra", "thinking": "medium"})
        self.assertEqual(pending["schema"], 8)
        owner = dict(issue="app#2", worker="work", claim=worker["claim"])
        for observed in ({}, {"observed_effort": "medium"}, {"observed_model": "gpt-6.3-astra"},
                         dict(observed_model="terra", observed_effort="low"),
                         dict(observed_model="terra", observed_effort="medium"),
                         dict(observed_model="gpt-6.3-astra", observed_effort="low")):
            with self.subTest(observed=observed):
                self.send("bind", **owner, **observed, reject=True)
        self.assertEqual(self.send("status")["board"], pending)
        bound = self.send("bind", **owner, **DEVELOPMENT)
        self.assertNotIn("launch", bound["workers"]["app#2"])
        self.assertEqual(bound["schema"], 2)
        self.send("bind", **owner, **DEVELOPMENT, reject=True)
        self.assertEqual(self.send("status")["board"], bound)

    def test_codex_launch_uses_claim_overrides_and_preserves_legacy_claim(self):
        self.enroll()
        self.send("resume", decision="go")
        legacy = self.send("claim", issue="old", release_required=False, host=None)["workers"]["old"]
        self.assertNotIn("launch", legacy)
        self.send("bind", issue="old", worker="existing", claim=legacy["claim"])
        project = self.db.parent / "projects" / "board.json"
        spec = json.loads(project.read_text())
        spec["settings"] = {"models": {"diagnosis": ["local", "medium"]}}
        project.write_text(json.dumps(spec))
        for role, model, effort, task in (
            ("diagnosis", "local", "medium", {}),
            ("mechanical", "gpt-6.2-sol", "low", {}),
            ("complex", "custom", "low", {"models": {"complex": ["custom", "low"]}}),
        ):
            pending = self.send("claim", issue=role, release_required=False, difficulty=role, task=task)
            worker = pending["workers"][role]
            self.assertEqual(worker["launch"], dict(model=model, thinking=effort))
            self.send("bind", issue=role, claim=worker["claim"], worker=role,
                      observed_model=model, observed_effort=effort)

    def test_profile_and_session_identity(self):
        folder = self.db.parent / "projects"
        (self.db.parent / "settings.json").write_text('{"controller_hours":2}')
        spec = dict(project="app", source="org/repo#1", schema=1, plugin_major=1,
                    roles=dict(controller="control", supervisor="watch", planner="plan"),
                    schedules={}, settings={"controller_hours": 3, "models": {
                        "complex": ["gpt-6.3-astra", "medium"],
                    }})
        (folder / "app.json").write_text(json.dumps(spec))
        config = self.send("profile", project="app")["settings"]
        self.assertEqual(config["controller_hours"], 3)
        self.assertEqual(config["models"]["complex"], ["gpt-6.3-astra", "medium"])
        self.assertEqual(config["models"]["planner"], ["gpt-6.3-astra", "medium"])
        self.assertEqual(config["models"]["architecture_advisor"], ["gpt-6.3-astra", "high"])
        self.assertEqual(self.send("profile", project="app", task={"controller_hours": 5})
                         ["settings"]["controller_hours"], 5)
        self.send("profile", project="../app", reject=True)
        self.send("enroll", project="app", **spec["roles"], source="other", reject=True)
        self.send("enroll", project="app", **spec["roles"], source=spec["source"])
        self.send("resume", project="app", actor="watch", decision="go", reject=True)

        spec["roles"]["supervisor"] = "new-watch"
        (folder / "app.json").write_text(json.dumps(spec))
        self.send("adopt", project="app", issue="task", worker="new-watch",
                  evidence="ref", release_required=False, reject=True)

    def test_invalid_key(self):
        self.send("enroll", project="../app", controller="control", planner="plan",
                  supervisor="watch", source="org/repo#1", reject=True)

    def test_empty_after_failure(self):
        self.send("resume", decision="bad", reject=True)
        self.assertEqual(self.send("status"), {})

    def abort_details(self, owner):
        return dict(owner, request=1, target="prod", decision="stop before merge",
                    preparation_proof="branch push and PR 12", evidence="ref and job audit",
                    main_before="a" * 40, main_now="a" * 40,
                    deployed_before="b" * 40, deployed_now="b" * 40,
                    pr_state="OPEN", merged=False, auto_merge=False, auto_deploy=False,
                    operation_state="IDLE")

    def test_abort_release_preserves_preparation_until_and_after_yield(self):
        owner = self.start()
        details = self.abort_details(owner)
        state = self.send("abort_release", review=True, **details)
        self.assertEqual(state["schema"], 7)
        self.check_pending_launch_schema(7)
        self.assertTrue(state["slot"]["aborted"])
        self.assertFalse(state["slot"]["in_flight"])
        self.assertTrue(state["slot"]["used"])
        self.send("abort_release", **details, reject=True)
        self.send("begin", **owner, operation="release", target="prod", reject=True)
        self.send("renew", **owner, reject=True)
        self.send("settle", **owner, evidence="none", no_effect_proof="none", reject=True)
        self.send("done", **owner, evidence="finished", reject=True)
        self.send("yield", **owner, evidence="finished", release={}, reject=True)
        self.assertNotIn("aborted_releases", self.send("status", brief=True)["board"]["workers"][owner["issue"]])
        state = self.send("yield", **owner, evidence="handed back")
        self.assertIsNone(state["slot"])
        self.assertEqual(state["schema"], 2)
        worker = state["workers"][owner["issue"]]
        self.assertEqual(worker["phase"], "local")
        for key in ("release", "no_effect_proof"):
            self.assertNotIn(key, worker)
        self.assertEqual(worker["aborted_releases"], [details])
        self.send("abort_release", **details, reject=True)
        owner.pop("grant")
        self.send("done", **owner, request=1, evidence="finished", reject=True)
        scope = dict(operation="release", target="prod")
        slot = self.send("reserve", **owner, request=2, kind="release", **scope)["slot"]
        owner["grant"] = slot["grant"]
        self.send("begin", **owner, **scope)
        retry = dict(details, request=2, grant=slot["grant"])
        self.send("abort_release", **retry, reject=True)
        retry.update(evidence="fresh ref and job audit")
        state = self.send("abort_release", **retry)
        self.assertEqual(state["workers"][owner["issue"]]["aborted_releases"], [details, retry])

    def test_abort_release_requires_verified_idle_pre_merge_state(self):
        owner = self.start()
        details = self.abort_details(owner)
        before = self.send("status")
        for change in (dict(actor="work", host="work"), dict(host="work"), dict(generation=0),
                       dict(request=True), dict(request=2), dict(grant="old"), dict(claim="old"),
                       dict(worker="other"), dict(target="test"), dict(decision=""),
                       dict(decision=details["preparation_proof"]), dict(decision=details["evidence"]),
                       dict(preparation_proof=details["evidence"]), dict(merged=None),
                       dict(preparation_proof=""), dict(evidence=""), dict(pr_state="MERGED"),
                       dict(merged=True), dict(auto_merge=True), dict(auto_deploy=0),
                       dict(operation_state="QUEUED"), dict(operation_state="UNKNOWN"),
                       dict(main_now="c" * 40), dict(deployed_now="c" * 40),
                       dict(deployed_before="unknown", deployed_now="unknown"),
                       dict(main_before="abc", main_now="abc"), dict(release={}),
                       dict(main_before="0" * 40, main_now="0" * 40),
                       dict(no_effect_proof="none"), dict(merge_proof="merged")):
            with self.subTest(change=change):
                self.send("abort_release", **dict(details, **change), reject=True)
        self.assertEqual(self.send("status"), before)
        self.send("pause", decision="hold")
        self.send("abort_release", **details, reject=True)
        self.send("resume", decision="resume")
        self.expire_slot()
        self.send("abort_release", **details)
        self.send("renew", **owner, reject=True)
        self.assertIsNone(self.send("yield", **owner, evidence="safe stop")["slot"])

    def test_abort_release_archives_no_effect_proof_from_before_renewal(self):
        owner = self.start()
        self.send("settle", **owner, evidence="stopped before push", no_effect_proof="audit A")
        owner["grant"] = self.send("renew", **owner)["slot"]["grant"]
        self.send("begin", **owner, operation="release", target="prod")
        details = self.abort_details(owner)
        self.send("abort_release", **details)
        worker = self.send("yield", **owner, evidence="handed back")["workers"][owner["issue"]]
        self.assertNotIn("no_effect_proof", worker)
        self.assertEqual(worker["aborted_releases"], [dict(details, previous_no_effect_proof="audit A")])

    def test_late_result(self):
        owner = self.start()
        self.send("settle", **owner, evidence="aborted", no_effect_proof="checked")
        self.send("begin", **owner, operation="release", target="prod", reject=True)
        updated = self.send("renew", **owner)["slot"]
        self.send("begin", **dict(owner, grant=updated["grant"]), operation="release", target="prod")
        self.send("settle", **owner, evidence="old", no_effect_proof="old", reject=True)
        self.assertTrue(self.send("status")["board"]["slot"]["in_flight"])

    def test_late_withdraw(self):
        self.enroll()
        self.send("resume", decision="start")
        owner = self.assign()
        self.send("request", **owner, request=1, kind="check", target="lab", operation="test")
        self.send("withdraw", **owner, request=1)
        self.send("request", **owner, request=2, kind="release", target="prod", operation="ship")
        self.send("withdraw", **owner, request=1, reject=True)
        self.send("grant", **owner, request=1, reject=True)
        self.send("grant", **owner, request=2)
        self.send("yield", **owner, grant=self.send("status")["board"]["slot"]["grant"], evidence="ok")
        self.send("request", **owner, request=2, kind="check", target="lab", operation="test", reject=True)

    def test_adopt_verified_release(self):
        self.enroll()
        release = dict(revision="a", deployed="a", proof="run", verified=True, required=[],
                       skip_reason="technical")
        state = self.send("adopt", issue="app#1", release_required=True, worker="existing",
                          evidence="proof", release=release)
        owner = dict(issue="app#1", worker="existing", claim=state["workers"]["app#1"]["claim"])
        self.send("done", **owner, release=release, evidence="accepted")

    def test_yield_after_verified_release(self):
        owner = self.start()
        release = dict(revision="a", deployed="a", proof="run", verified=True, required=[],
                       skip_reason="technical")
        self.send("settle", **owner, evidence="live", release=release)
        self.send("yield", **owner, evidence="manual acceptance")
        owner.pop("grant")
        self.send("done", **owner, request=1, release=release, evidence="accepted")

    def test_post_release_acceptance_and_operational_rollback(self):
        owner = self.start()
        release = dict(revision="a", deployed="a", proof="run", verified=True, required=["feed"],
                       receipts=[dict(destination="feed", revision="a", result="SENT", message_id=42)])
        self.send("settle", **owner, evidence="live", release=release)
        self.send("yield", **owner, evidence="awaiting pilot")
        old_grant = owner.pop("grant")
        check = dict(**owner, request=2, kind="check", operation="monitor", target="prod")
        for changed in (dict(request=1), dict(worker="other"), dict(claim="other"), dict(kind="release")):
            self.send("request", **{**check, **changed}, reject=True)
        self.send("pause", decision="hold")
        self.send("request", **check, reject=True)
        self.send("resume", decision="approved")

        for request, kind, operation in ((2, "check", "monitor"), (3, "shared", "restore routing")):
            scope = dict(operation=operation, target="prod")
            self.send("request", **owner, request=request, kind=kind, **scope)
            state = self.send("grant", **owner, request=request)
            grant = state["slot"]["grant"]
            self.send("begin", **owner, grant=old_grant, **scope, reject=True)
            self.send("begin", **owner, grant=grant, **scope)
            self.send("settle", **owner, grant=grant, evidence="wrong", release=release, reject=True)
            self.send("yield", **owner, grant=grant, evidence="early", reject=True)
            self.send("settle", **owner, grant=grant, evidence="verified")
            state = self.send("yield", **owner, grant=grant, evidence="safe")
            self.assertIsNone(state["slot"])
            self.assertEqual(state["workers"][owner["issue"]]["release"], release)
            old_grant = grant

        self.send("request", **owner, request=4, kind="release", operation="ship", target="prod",
                  reject=True)
        for request in (None, 1, 2, 3.0):
            self.send("done", **owner, request=request, evidence="stale", release=release, reject=True)
        self.send("done", **owner, request=3, evidence="wrong", release=dict(release, receipts=[]), reject=True)
        state = self.send("done", **owner, request=3, evidence="accepted", release=release)
        self.assertEqual(state["schema"], 2)
        self.assertEqual(state["workers"][owner["issue"]]["phase"], "done")
        self.send("request", **{**check, "request": 4}, reject=True)

    def test_corrective_release_keeps_history_and_reconciles_its_own_receipt(self):
        owner = self.start()
        first = dict(revision="a", deployed="a", proof="run-a", verified=True, required=["feed"],
                     receipts=[dict(destination="feed", revision="a", result="SENT", message_id=1)])
        self.send("settle", **owner, evidence="live", release=first)
        self.send("yield", **owner, evidence="pilot")
        owner.pop("grant")
        scope = dict(operation="fix monitor", target="prod")
        correction = dict(**owner, request=2, kind="correction", corrects="a", revision="b",
                          decision="approved fix", **scope)
        for change in (dict(corrects="x"), dict(revision="A"), dict(revision=""), dict(decision="")):
            self.send("request", **{**correction, **change}, reject=True)
        self.send("request", **correction)
        granted = self.send("grant", **owner, request=2)
        self.assertEqual(granted["schema"], 3)
        slot = granted["slot"]
        held = dict(**owner, grant=slot["grant"])
        self.send("begin", **held, **scope, revision="a", reject=True)
        self.send("begin", **held, **scope, revision="b")
        self.send("settle", **held, evidence="old", release=first, reject=True)
        second = dict(revision="b", deployed="b", proof="run-b", verified=True, required=["feed"],
                      receipts=[dict(destination="feed", revision="b", result="UNKNOWN")])
        state = self.send("settle", **held, evidence="timeout", release=second)
        self.assertTrue(state["slot"]["in_flight"])
        self.assertEqual(self.send("status", brief=True)["board"], state)
        self.assertEqual(state["workers"][owner["issue"]]["release"], first)
        self.send("yield", **held, evidence="pending", reject=True)
        self.send("settle", **held, evidence="wrong", no_effect_proof="old", reject=True)
        second["receipts"][0].update(result="SENT", message_id="1", reconciliation="checked feed")
        self.send("settle", **held, evidence="old receipt", release=second, reject=True)
        second["receipts"][0]["message_id"] = 2
        self.send("settle", **held, evidence="confirmed", release=second)
        self.send("renew", **held, reject=True)
        state = self.send("yield", **held, evidence="verify fix")
        worker = state["workers"][owner["issue"]]
        self.assertEqual(worker["previous_releases"], [first])
        self.assertEqual(worker["release"], second)
        self.send("request", **dict(correction, request=3, corrects="b", revision="a"), reject=True)
        self.send("done", **owner, request=2, evidence="old", release=first, reject=True)
        full = self.send("status")
        brief = self.send("status", brief=True)
        compact_worker = dict(worker)
        del compact_worker["previous_releases"]
        self.assertEqual(brief, {"board": dict(full["board"], workers={
            owner["issue"]: compact_worker,
        })})
        self.assertEqual(self.send("status"), full)
        self.send("done", **owner, request=2, evidence="wrong", release=first, brief=True, reject=True)
        self.assertEqual(self.send("status"), full)
        done = self.send("done", **owner, request=2, evidence="accepted", release=second, brief=True)
        full = self.send("status", project="board")
        completed = full["board"]["workers"][owner["issue"]]
        self.assertEqual(completed["previous_releases"], [first])
        self.assertEqual(completed["release"], second)
        self.assertEqual(full["board"].pop("observations"), [{"id": owner["claim"], "corrections": 1}])
        self.assertEqual(done, dict(full["board"], workers={
            owner["issue"]: {key: completed[key] for key in ("worker", "claim", "phase")},
        }))
        self.assertEqual(self.send("status", brief=True)["board"], done)
        active = self.send("claim", issue="org/repo#22", release_required=False, brief=True)
        self.assertEqual(active["workers"][owner["issue"]], done["workers"][owner["issue"]])
        self.assertEqual(active["workers"]["org/repo#22"],
                         self.send("status")["board"]["workers"]["org/repo#22"])
        self.assertEqual(self.send("profile", brief=True), self.send("profile"))

    def test_correction_requires_full_revision_for_git_history(self):
        self.enroll()
        rev = "a" * 40
        release = dict(revision=rev, deployed=rev, proof="live", verified=True, required=[],
                       skip_reason="internal")
        state = self.send("adopt", issue="app#1", release_required=True, worker="existing",
                          evidence="proof", release=release)
        self.send("resume", decision="go")
        args = dict(issue="app#1", worker="existing", claim=state["workers"]["app#1"]["claim"],
                    kind="correction", corrects=rev, operation="fix", target="prod", decision="approved")
        for invalid in (rev.upper(), rev[:8], "HEAD", "b" * 39, "b" * 64):
            self.send("request", **args, revision=invalid, reject=True)
        self.send("request", **args, revision="b" * 40)

    def test_legacy_revision_rejects_shorter_longer_and_full_aliases(self):
        self.enroll()
        full = "89dbfd03" + "c" * 32
        initial = dict(revision=full[:8], deployed=full[:8], proof="live", verified=True, required=[],
                       skip_reason="internal")
        state = self.send("adopt", issue="app#1", release_required=True, worker="existing",
                          evidence="proof", release=initial)
        self.send("resume", decision="go")
        owner = dict(issue="app#1", worker="existing", claim=state["workers"]["app#1"]["claim"])
        scope = dict(operation="fix", target="prod")
        rev = "a" * 40
        for alias in (full[:9], full[:7].upper(), full, "HEAD", "1234dead"):
            self.send("request", **owner, **scope, kind="correction", corrects=full[:8],
                      revision=alias, decision="approved", reject=True)
        self.send("request", **owner, **scope, kind="correction", corrects=full[:8],
                  revision=rev, decision="approved")
        grant = self.send("grant", **owner)["slot"]["grant"]
        self.send("begin", **owner, **scope, grant=grant, revision=rev)
        self.send("settle", **owner, grant=grant, evidence="live",
                  release=dict(initial, revision=rev, deployed=rev, proof="new"))
        self.send("yield", **owner, grant=grant, evidence="acceptance")
        self.send("request", **owner, **scope, kind="correction", request=2, corrects=rev,
                  revision=full.upper(), decision="approved", reject=True)

    def test_squash_correction_holds_the_grant_until_the_merged_revision_is_verified(self):
        owner = self.start()
        old, tree, new = "a" * 40, "b" * 40, "c" * 40
        first = dict(revision=old, deployed=old, verified=True, proof="live", required=[],
                     skip_reason="internal")
        self.send("settle", **owner, evidence="live", release=first)
        self.send("yield", **owner, evidence="pilot")
        owner.pop("grant")
        scope = dict(operation="merge and fix", target="prod")
        args = dict(**owner, **scope, request=2, kind="correction", corrects=old, decision="approved")
        for invalid in (tree[:8], "d" * 64, "z" * 40):
            self.send("request", **args, tree=invalid, reject=True)
        self.send("request", **args, tree=tree, revision=new, reject=True)
        self.send("request", **args, tree=tree)
        slot = self.send("grant", **owner, request=2)["slot"]
        held = dict(**owner, grant=slot["grant"])
        pin = dict(**held, request=2, tree=tree, revision=new, evidence="merged tree matches")
        self.send("pin", **pin, reject=True)
        self.send("begin", **held, **scope, tree=old, reject=True)
        self.send("begin", **held, **scope, tree=tree)
        fixed = dict(first, revision=new, deployed=new, proof="fixed")
        self.send("settle", **held, evidence="early", release=fixed, reject=True)
        for change in (dict(tree=old), dict(revision=old), dict(revision=tree), dict(revision=new[:8]),
                       dict(grant="other"), dict(request=1), dict(evidence="")):
            self.send("pin", **{**pin, **change}, reject=True)
        self.send("pause", decision="hold")
        self.send("pin", **pin, reject=True)
        self.send("resume", decision="go")
        pinned = self.send("pin", **pin)["slot"]
        self.send("abort_release", **dict(self.abort_details(held), request=2), reject=True)
        self.assertEqual((pinned["grant"], pinned["revision"]), (held["grant"], new))
        self.send("pin", **dict(pin, revision="d" * 40), reject=True)
        self.send("settle", **held, evidence="merged", no_effect_proof="none", reject=True)
        self.send("yield", **held, evidence="early", reject=True)
        self.send("settle", **held, evidence="live", release=fixed)
        result = self.send("done", **held, evidence="accepted", release=fixed)
        self.assertEqual(result["workers"][owner["issue"]]["previous_releases"], [first])
        self.assertIsNone(result["slot"])

    def expire_slot(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            state = json.loads(db.execute("SELECT data FROM projects").fetchone()[0])
            state["slot"]["expires"] = 1
            db.execute("UPDATE projects SET data=?", (json.dumps(state),))

    def test_recover_deploy_after_pin(self):
        self.recover_merge(pinned=True)

    def test_recover_deploy_before_pin(self):
        self.recover_merge(pinned=False)

    def recover_merge(self, pinned):
        owner = self.start()
        old, tree, new = "a" * 40, "b" * 40, "c" * 40
        first = dict(revision=old, deployed=old, verified=True, proof="live", required=["feed"],
                     receipts=[dict(destination="feed", revision=old, result="SENT", message_id=1)])
        self.send("settle", **owner, evidence="live", release=first)
        self.send("yield", **owner, evidence="pilot")
        owner.pop("grant")
        scope = dict(operation="merge and fix", target="prod", tree=tree)
        slot = self.send("reserve", **owner, **scope, request=2, kind="correction",
                         corrects=old, decision="approved")["slot"]
        held = dict(**owner, grant=slot["grant"])
        self.send("begin", **held, **scope)
        pin = dict(**held, request=2, tree=tree, revision=new, evidence="merged tree matches")
        if pinned:
            self.send("pin", **pin)
        recover = dict(**pin, target="prod", corrects=old, deployment="NOT_DEPLOYED",
                       operation_state="IDLE", no_deploy_proof="live-old", idle_proof="queue-empty")
        self.send("recover_deploy", **recover, reject=True)
        self.expire_slot()
        self.send("pause", decision="hold")
        self.send("recover_deploy", **recover, reject=True)
        self.send("resume", decision="go")
        before = self.db.read_bytes()
        for change in (dict(worker="other"), dict(claim="other"), dict(generation=0), dict(tree=old),
                       dict(grant="other"), dict(request=1), dict(request=True), dict(evidence=""),
                       dict(revision=old), dict(revision=new[:8]), dict(target="test"), dict(corrects=new),
                       dict(deployment="UNKNOWN"), dict(operation_state="QUEUED"), dict(idle_proof=""),
                       dict(no_deploy_proof=""), dict(no_deploy_proof="queue-empty")):
            self.send("recover_deploy", **dict(recover, **change), reject=True)
        if pinned:
            self.send("recover_deploy", **dict(recover, revision="d" * 40), reject=True)
        self.assertEqual(self.db.read_bytes(), before)
        recovered = self.send("recover_deploy", **recover)["slot"]
        self.assertEqual((recovered["operation"], recovered["tree"], recovered["revision"],
                          recovered["merge_proof"]), ("deploy", tree, new, pin["evidence"]))
        self.assertTrue(recovered["in_flight"] and recovered["used"])
        self.assertNotEqual(recovered["grant"], held["grant"])
        self.send("recover_deploy", **recover, reject=True)
        self.send("settle", **held, evidence="stale", release=first, reject=True)
        recover["grant"] = recovered["grant"]
        self.expire_slot()
        self.send("recover_deploy", **recover, reject=True)
        recover.update(no_deploy_proof="live-old-2", idle_proof="queue-empty-2")
        held["grant"] = self.send("recover_deploy", **recover)["slot"]["grant"]
        self.expire_slot()
        self.send("recover_deploy", **dict(recover, **held, no_deploy_proof="live-old",
                                           idle_proof="queue-empty"), reject=True)
        recover.update(**held, no_deploy_proof="live-old-3", idle_proof="queue-empty-3")
        held["grant"] = self.send("recover_deploy", **recover)["slot"]["grant"]
        self.send("begin", **held, **scope, reject=True)
        self.send("renew", **held, reject=True)
        self.send("yield", **held, evidence="early", reject=True)
        self.send("settle", **held, evidence="early", no_effect_proof="none", reject=True)
        self.send("settle", **held, evidence="wrong", release=first, reject=True)
        fixed = dict(first, revision=new, deployed=new, receipts=[])
        self.send("settle", **held, evidence="deployed", release=fixed)
        self.expire_slot()
        self.send("recover_deploy", **dict(recover, grant=held["grant"], no_deploy_proof="next",
                                          idle_proof="next-2"), reject=True)
        fixed["receipts"] = [dict(first["receipts"][0], revision=new, message_id=2)]
        self.send("settle", **held, evidence="sent", release=fixed)
        result = self.send("done", **held, evidence="accepted", release=fixed)
        self.assertEqual(result["workers"][owner["issue"]]["previous_releases"], [first])
        self.assertEqual(self.send("check", role="supervisor")["observations"],
                         [dict(id=owner["claim"], corrections=1)])

    def test_late_decision(self):
        self.enroll()
        self.send("resume", decision="start", decision_at=100)
        self.send("pause", decision="hold", decision_at=200)
        self.send("resume", decision="start", decision_at=100, reject=True)
        self.assertTrue(self.send("status")["board"]["paused"])
        self.send("resume", decision="new", decision_at=300)

    def test_migrated_issue_key(self):
        self.enroll()
        self.send("adopt", issue="org/repo#2", worker="old", release_required=False, evidence="ref")
        self.send("resume", decision="start")
        self.send("claim", issue="Org/Repo#2", release_required=True, reject=True)

    def test_unknown_legacy_slot(self):
        owner = self.start()
        self.send("settle", **owner, evidence="live", release=dict(
            revision="a", deployed="a", verified=True, proof="live", required=[], skip_reason="technical"))
        with closing(sqlite3.connect(self.db)) as db, db:
            state = json.loads(db.execute("SELECT data FROM projects").fetchone()[0])
            del state["slot"]["used"]
            db.execute("UPDATE projects SET data=?", (json.dumps(state),))
        self.send("begin", **owner, operation="release", target="prod", reject=True)

    def test_receipt_identity(self):
        release = dict(revision="a", deployed="a", verified=True, proof="live")
        for value in ("feed ", " feed", "x" * 513):
            self.send("acceptance", **release, required=[value], reject=True)
        self.send("acceptance", **release, required=["x" * 512])

    def test_reconcile_one_destination(self):
        owner = self.start()
        release = dict(revision="a", deployed="a", verified=True, proof="live", required=["a","b"],
                       receipts=[dict(destination=x, revision="a", result="UNKNOWN") for x in "ab"])
        self.send("settle", **owner, evidence="live", release=release)
        release["receipts"][0].update(result="SENT", message_id=1, reconciliation="checked a")
        release["reconciliation"] = "checked a"
        self.send("settle", **owner, evidence="first", release=release)
        release["receipts"][1].update(result="NOT_SENT")
        self.send("settle", **owner, evidence="second", release=release, reject=True)

    def test_new_attempt_rejects_old_reconciliation(self):
        owner = self.start()
        receipt = dict(revision="a", destination="topic", result="UNKNOWN", attempt=1)
        release = dict(revision="a", deployed="a", proof="run", verified=True,
                       required=["topic"], receipts=[receipt])
        self.send("settle", **owner, release=release, evidence="timeout")
        receipt.update(result="NOT_SENT", reconciliation="check1")
        self.send("settle", **owner, release=release, evidence="checked")
        receipt.pop("reconciliation")
        receipt.update(result="UNKNOWN", attempt=2)
        self.send("settle", **owner, release=release, evidence="timeout2")
        receipt.update(result="NOT_SENT", attempt=1, reconciliation="check1")
        self.send("settle", **owner, release=release, evidence="stale", reject=True)
        self.assertEqual(self.send("status")["board"]["slot"]["pending"], {"topic":"UNKNOWN"})
        receipt.update(result="SENT", attempt=2, reconciliation="check2", message_id=123)
        self.send("settle", **owner, release=release, evidence="confirmed")
        self.send("done", **owner, release=release, evidence="accepted")

    def test_one_queue_per_source(self):
        self.enroll()
        self.send("resume", decision="go", decision_at=100)
        self.send("pause", decision="stop", decision_at=200)
        directory = self.db.parent / "projects"
        spec = json.loads((directory / "board.json").read_text())
        spec["project"] = "duplicate"
        (directory / "duplicate.json").write_text(json.dumps(spec))
        self.send("enroll", project="duplicate", generation=0, source=spec["source"], **spec["roles"], reject=True)

    def test_cancel_only_confirmed_unlaunched_claim(self):
        self.enroll()
        self.send("resume", decision="go")
        bound = self.assign()
        issue = "org/repo#3"
        claim = self.send("claim", issue=issue, release_required=False)["workers"][issue]["claim"]
        pending = dict(issue=issue, claim=claim, decision="cancelled", no_session_proof="lookup-1")
        self.send("cancel", **pending, reject=True)
        self.send("pause", decision="stop")
        self.send("cancel", **bound, decision="cancelled", no_session_proof="lookup-2", reject=True)
        for key in ("claim", "decision", "no_session_proof"):
            self.send("cancel", **{**pending, key: ""}, reject=True)
        state = self.send("cancel", **pending)
        self.assertNotIn(issue, state["workers"])
        self.assertIn(bound["issue"], state["workers"])
        file = self.db.parent / "projects" / "board.json"
        spec = json.loads(file.read_text())
        spec["roles"]["controller"] = "successor"
        file.write_text(json.dumps(spec))
        self.assertTrue(self.send("transfer", controller="successor", evidence="approval")["paused"])

    def test_replace_controller_preserves_pause(self):
        self.enroll()
        self.send("resume", decision="go", decision_at=100)
        self.send("pause", decision="stop", decision_at=200)
        file = self.db.parent / "projects" / "board.json"
        spec = json.loads(file.read_text())
        spec["roles"]["controller"] = "successor"
        file.write_text(json.dumps(spec))
        state = self.send("transfer", controller="successor", evidence="approval")
        self.assertTrue(state["paused"])
        self.assertEqual(state["decision_at"], 200)
        self.assertEqual(state["roles"]["controller"], "successor")

    def test_brief_status_retains_completed_worker_identity_with_no_active_work(self):
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(release=False)
        done = self.send("done", **owner, evidence="accepted")
        brief = self.send("status", brief=True)["board"]

        self.assertIsNone(brief["slot"])
        self.assertEqual(brief["workers"], {owner["issue"]: {
            "worker": owner["worker"], "claim": owner["claim"], "phase": "done",
        }})
        self.assertEqual(brief["generation"], done["generation"])
        self.assertEqual(self.send("status", brief=True)["board"], brief)
        self.assertEqual(self.send("status")["board"], done)

    def test_brief_write_with_incomplete_completed_worker(self):
        state = self.enroll()
        worker = {"phase": "done", "claim": "old-claim"}
        state["workers"]["org/repo#20"] = worker
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE projects SET data=? WHERE name=?", (json.dumps(state), "board"))

        resumed = self.send("resume", decision="go", brief=True)
        self.assertFalse(resumed["paused"])
        self.assertEqual(resumed["workers"]["org/repo#20"], worker)
        self.assertEqual(self.send("status")["board"], resumed)

    def test_old_schema_is_read_only(self):
        self.enroll()
        with closing(sqlite3.connect(self.db)) as db, db:
            state = json.loads(db.execute("SELECT data FROM projects").fetchone()[0])
            state["schema"] = 1
            db.execute("UPDATE projects SET data=?", (json.dumps(state),))
        self.send("resume", decision="old state", reject=True)

    def test_done_checks_request_even_without_a_release(self):
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(release=False)
        done = dict(**owner, evidence="done")
        self.send("done", **done, request=1, reject=True)
        scope = dict(kind="check", target="lab", operation="test")
        held = self.send("reserve", **owner, request=1, **scope)["slot"]
        for wrong in (True, 1.0, 2):
            self.send("done", **done, grant=held["grant"], request=wrong, reject=True)
        self.send("yield", **owner, grant=held["grant"], evidence="safe")
        self.send("request", **owner, request=2, **scope)
        self.send("withdraw", **owner, request=2)
        for change in ({}, {"request": 1}, {"request": 2.0}, {"request": None}):
            self.send("done", **done, **change, reject=True)
        self.send("done", **done, request=2)

    def test_default_short_writes_and_full_override(self):
        self.enroll()
        self.send("resume", decision="go")
        owner = self.assign(release=False)
        self.send("done", **owner, evidence="private")
        claim = dict(issue="next", release_required=False)
        before = self.db.read_bytes()
        self.send("claim", **claim, full=True, brief=True)
        self.assertEqual(before, self.db.read_bytes())
        short = self.send("claim", **claim)
        self.assertNotIn("private", json.dumps(short))
        full = self.send("bind", issue="next", worker="next-session",
                         claim=short["workers"]["next"]["claim"], full=True, **DEVELOPMENT)
        self.assertEqual(full, self.send("status")["board"])
        self.assertEqual(full["workers"][owner["issue"]]["evidence"], "private")

    def test_completion_observations_and_call_repeats(self):
        self.enroll()
        self.send("resume", decision="go")
        facts = dict(paused=False, service_messages=2, manual_interventions=0, accepted=True,
                     model="custom", difficulty="complex", tokens={"output": 1, "raw": "secret"},
                     done_at_ms=30, eligible_since_ms=15, started_at_ms=40, id="spoof", raw="secret")
        completed = []
        for index in range(4):
            owner = self.assign(str(index), "worker-" + str(index), False)
            state = self.send("done", **owner, evidence="done", facts=facts)
            completed.append(owner["claim"])
        self.assertNotIn("secret", json.dumps(state))
        self.assertEqual([row["id"] for row in state["observations"]], completed[-3:])
        self.assertNotIn("service_messages", json.dumps(self.send("status", brief=True)))
        self.assertNotIn("observations", self.send("check", role="controller"))
        check = dict(role="supervisor")
        first = dict(id="a", paused=False, kind="call", method="GET", target="repo",
                     revision="sha", inputs="same", justified=True)
        second = dict(first, id="b", justified=False)
        clash = dict(first, id=owner["claim"], service_messages=44)
        rows = self.send("check", **check, report_facts=[first, second, clash])["observations"]
        self.assertEqual(rows[:-1], [dict(id=claim, service_messages=2, manual_interventions=0,
                         model="custom", difficulty="complex", tokens={"output": 1},
                         idle_ms=25, done_to_start_ms=10, eligible_handoff_ms=10)
                         for claim in completed[1:]])
        self.assertEqual(rows[-1], dict(id="b", original="a", repeated="call"))
        extra = dict(id=owner["claim"], paused=False, accepted=True, model="custom", tokens={"cached_input": 5})
        enriched = self.send("check", **check, report_facts=[extra])["observations"]
        self.assertEqual(enriched[-1]["tokens"], {"output": 1, "cached_input": 5})
        for conflict in (dict(extra, model="other"), dict(extra, tokens={"output": 8, "cached_input": 5})):
            self.assertEqual(self.send("check", **check, report_facts=[conflict])["observations"], rows[:-1])
        for rejected in ([dict(first, accepted=False, service_messages=9), second],
                         [first, dict(second, accepted=False)]):
            self.assertEqual(self.send("check", **check, report_facts=rejected)["observations"], rows[:-1])
        for change in (dict(method="PUT"), dict(target="other"), dict(target=None), dict(justified=True)):
            self.assertEqual(self.send("check", **check, report_facts=[
                first, dict(second, **change)])["observations"], rows[:-1])
        self.send("pause", decision="stop")
        self.assertNotIn("observations", self.send("check", **check))

    def test_late_usage_completes_one_observation_without_rewriting_history(self):
        owner = self.start()
        release = dict(revision="a", deployed="a", verified=True, proof="live", required=[],
                       skip_reason="internal")
        self.send("settle", **owner, evidence="live", release=release)
        self.send("done", **owner, evidence="accepted", release=release)
        before = self.db.read_bytes()
        late = dict(id=owner["claim"], paused=False, accepted=True, model="m",
                    tokens={"output": 7}, corrections=90)
        check = dict(role="supervisor", report_facts=[late])
        for _ in range(2):
            self.assertEqual(self.send("check", **check)["observations"], [
                dict(id=owner["claim"], corrections=0, model="m", tokens={"output": 7})])
        self.assertEqual(self.db.read_bytes(), before)

    def test_done_does_not_store_free_text_or_rejected_facts(self):
        self.enroll()
        self.send("resume", decision="go")
        for i, facts in enumerate((dict(difficulty="private text", model="private text", accepted=True,
                                         tokens={"output": 5}), dict(accepted=False, service_messages=2))):
            owner = self.assign(str(i), f"w{i}", False)
            state = self.send("done", **owner, evidence="ok", facts=dict(facts, paused=False))
            self.assertNotIn("private text", json.dumps(state))
        self.assertNotIn("observations", self.send("check", role="supervisor"))

    def test_settings(self):
        defaults = self.send("settings")
        self.assertEqual(defaults["models"], {
            "planner": ["gpt-6.3-astra", "medium"],
            "architecture_advisor": ["gpt-6.3-astra", "high"],
            "controller": ["gpt-6.3-astra", "low"],
            "supervisor": ["gpt-6.3-astra", "low"],
            "control": ["gpt-6.3-astra", "low"],
            "diagnosis": ["gpt-6.3-astra", "low"],
            "development": ["gpt-6.3-astra", "medium"],
            "complex": ["gpt-6.3-astra", "high"],
            "mechanical": ["gpt-6.2-sol", "low"],
        })
        override = ["custom-model", "high"]
        self.assertEqual(self.send("settings", layers=[{"models": {"development": override}}])
                         ["models"]["development"], override)
        planner_override = {"models": {"planner": override}}
        self.assertEqual(self.send("settings", layers=[planner_override])
                         ["models"]["planner"], override)
        self.send("settings", layers=[{"models": {"development": ["", "low"]}}], reject=True)
        self.assertEqual(defaults["supervisor_hours"], 6)
        profile = self.send("settings", layers=[{"merge": "automatic"},
                                                {"controller_hours": 2}])
        self.assertEqual((profile["merge"], profile["production"]), ("automatic", "manual"))
        self.send("settings", layers=[{"production": "yes"}], reject=True)
        self.assertFalse(self.db.exists())

    def test_migration_and_pause(self):
        self.assertTrue(self.enroll()["paused"])
        self.send("claim", issue="task", release_required=False, reject=True)
        self.send("adopt", issue="task", release_required=False, evidence="check", worker="existing")
        self.send("resume", actor="watch", decision="test", reject=True)
        self.send("resume", decision="start")
        self.send("claim", issue="task", release_required=False, reject=True)
        self.send("pause", decision="stale", generation=1, reject=True)
        self.assertEqual(self.send("status")["board"]["workers"]["task"]["worker"], "existing")

    def test_lost_launch_and_duplicate_request(self):
        self.enroll()
        self.send("resume", decision="start")
        owner = self.assign()
        self.send("claim", issue=owner["issue"], release_required=True, reject=True)
        self.send("bind", **owner, reject=True)
        self.send("request", **owner, kind="check", operation="check", target="lab")
        self.send("request", **owner, kind="check", operation="check", target="lab", reject=True)
        self.send("withdraw", **owner)
        self.send("done", **owner, evidence="local", reject=True)

    def test_transfer(self):
        owner = self.start()
        other = self.assign("org/repo#3", "next", False)
        result = self.send("done", **other, evidence="test")
        self.assertEqual(result["slot"]["grant"], owner["grant"])
        self.send("yield", **owner, evidence="timeout", reject=True)
        self.send("renew", **owner, reject=True)
        self.send("settle", **owner, evidence="confirmed no changes", no_effect_proof="checked log")
        rotated = self.send("renew", **owner)["slot"]
        self.send("yield", **owner, evidence="stale", reject=True)
        owner["grant"] = rotated["grant"]
        self.assertIsNone(self.send("yield", **owner, evidence="safe")["slot"])
        self.send("begin", **owner, operation="release", target="prod", reject=True)

    def test_interrupted_before_first_receipt(self):
        owner = self.start()
        self.send("settle", **owner, evidence="timed out", reject=True)
        self.send("yield", **owner, evidence="no result", reject=True)
        self.send("pause", decision="hold")
        with closing(sqlite3.connect(self.db)) as db, db:
            state = json.loads(db.execute("SELECT data FROM projects").fetchone()[0])
            state["slot"]["expires"] = 1
            db.execute("UPDATE projects SET data=?", (json.dumps(state),))
        self.send("resume", decision="resume")
        other = self.assign("org/repo#5", "other")
        self.send("request", **other, kind="shared", target="prod", operation="merge")
        self.send("grant", **other, reject=True)
        self.send("renew", **owner, reject=True)
        self.send("settle", **owner, evidence="stopped", no_effect_proof="audit-123")
        self.send("begin", **owner, operation="release", target="prod", reject=True)
        self.send("yield", **owner, evidence="safe")
        self.send("grant", **other)

    def test_delivery_is_separate_from_deployment(self):
        owner = self.start()
        release = dict(revision="a", deployed="a", proof="deployment-42", verified=True,
                       required=["feed", "topic"], receipts=[
                           dict(revision="a", destination="feed", result="SENT", message_id=1),
                           dict(revision="a", destination="topic", result="UNKNOWN")])
        self.send("settle", **owner, release=dict(release, deployed="b"), evidence="bad", reject=True)
        state = self.send("settle", **owner, release=release, evidence="deployment-42")
        self.assertEqual(state["slot"]["pending"], {"topic": "UNKNOWN"})
        self.send("abort_release", **self.abort_details(owner), reject=True)
        self.send("yield", **owner, evidence="timeout", reject=True)
        self.send("settle", **owner, evidence="omit", reject=True)
        self.send("settle", **owner, evidence="omit", no_effect_proof="stale", reject=True)
        self.send("done", **owner, evidence="partial", release=release, reject=True)
        release["receipts"][1].update(result="SENT", message_id=2)
        self.send("settle", **owner, evidence="unconfirmed", release=release, reject=True)
        release["receipts"][1]["reconciliation"] = "topic history"
        state = self.send("settle", **owner, evidence="recovered", release=release)
        self.assertFalse(state["slot"]["in_flight"])
        self.send("begin", **owner, operation="release", target="prod", reject=True)
        self.send("done", **owner, evidence="accepted", release=release)
        self.send("done", **owner, evidence="again", release=release, reject=True)
        final = self.send("status")["board"]
        self.assertIsNone(final["slot"])
        self.assertEqual(final["workers"][owner["issue"]]["release"], release)

    def test_technical_release_and_bad_receipts(self):
        info = dict(revision="a", deployed="a", proof="run", verified=True, required=[])
        self.send("acceptance", **info, reject=True)
        self.assertTrue(self.send("acceptance", **info, skip_reason="technical")["complete"])
        info["required"] = ["team"]
        self.assertEqual(self.send("acceptance", **info)["pending"], {"team": "MISSING"})
        receipt = dict(revision="a", destination="team", result="NOT_SENT")
        self.assertFalse(self.send("acceptance", **info, receipts=[receipt])["complete"])
        for bad in (dict(receipt, revision="b"), dict(receipt, destination="other"),
                    dict(receipt, result="SENT"), dict(receipt, result="SENT", message_id=True)):
            self.send("acceptance", **info, receipts=[bad], reject=True)
        self.send("acceptance", **info, receipts=[receipt, receipt], reject=True)


if __name__ == "__main__":
    unittest.main()
