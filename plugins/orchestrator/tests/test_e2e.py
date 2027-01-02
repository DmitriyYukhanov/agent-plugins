"""Exercise the installed commands against disposable projects. No live sessions or sends."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "scripts/queue.py"
VERSION = json.loads((ROOT / ".claude-plugin/plugin.json").read_text("utf-8"))["version"]
SCOPE = dict(operation="verify", target="sandbox")


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="orchestrator-e2e-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.db = self.home / ".orchestrator/state.sqlite"
        self.profile = self.db.parent / "projects/board.json"
        self.profile.parent.mkdir(parents=True)
        self.spec = dict(project="board", schema=1, plugin_major=1, source="org/repo#1",
                         roles=dict(controller="control", supervisor="watch", planner="plan"),
                         schedules={"controller": "timer"}, policy=["sandbox only"])
        self.save_profile()
        self.generation = 0
        self.send("enroll", source=self.spec["source"], **self.spec["roles"])
        self.send("resume", decision="approved", decision_at=1)

    def save_profile(self):
        self.profile.write_text(json.dumps(self.spec), encoding="utf-8")

    def send(self, action, *, host="control", refused=None, **fields):
        event = dict(project="board", action=action, actor=host, generation=self.generation) | fields
        proc = subprocess.run([sys.executable, "-B", QUEUE, "--db", self.db],
                              env=dict(os.environ, CODEX_THREAD_ID=host), input=json.dumps(event),
                              text=True, capture_output=True, timeout=10)
        if refused:
            self.assertEqual(proc.returncode, 1, action)
            self.assertIn(refused, proc.stderr)
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        reply = json.loads(proc.stdout)
        self.assertEqual(reply["version"], VERSION)
        result = reply["result"]
        self.generation = result.get("generation", self.generation)
        self.review = reply.get("review")
        return result

    def assign(self, worker="work", issue="org/repo#2", release=False, **fields):
        fields.setdefault("spec", "issue-v1")
        fields.setdefault("criteria", {"goal": "Outcome"})
        claim = self.send("claim", issue=issue, release_required=release, **fields)["workers"][issue]
        owner = dict(issue=issue, worker=worker, claim=claim["claim"])
        self.send("bind", **owner, observed_model=claim["launch"]["model"],
                  observed_effort=claim["launch"]["thinking"])
        return owner

    def test_idle_without_an_open_handoff(self):
        claims = [self.assign(f"w{i}", f"org/repo#{i + 2}") for i in range(5)]
        for owner in claims[:2]:
            self.send("indicate", **owner, status="dependency", evidence="CI")
        waiting = dict(status="dependency", evidence="CI", resume="CI completes")
        workers = {w["claim"]: waiting for w in claims[:2]}
        facts = dict(observed_at=int(time.time()), turn="first", plan="waiting",
                     evidence="plan-v1", wake="next-run", workers=workers)

        def check(role="controller", **changes):
            return self.send("check", host=self.spec["roles"][role], role=role, progress=facts | changes)

        first = check()
        self.assertIn("verify_progress", first["signals"])
        gap = first["progress"]
        self.assertEqual(gap["action"], "reconcile")
        self.assertEqual(gap["unverified"], sorted(w["claim"] for w in claims[2:]))
        self.assertNotIn("incident", check(previous=gap["checkpoint"])["progress"])
        # One recovery must not hide a second assignment that is still unexplained.
        partial = workers | {w["claim"]: waiting for w in claims[2:4]}
        self.assertEqual(check(workers=partial, turn="next", previous=gap["checkpoint"])["progress"]["action"],
                         "escalate")
        for role in ("controller", "supervisor"):
            previous = check(role)["progress"]["checkpoint"]
            second = check(role, turn="next", previous=previous)["progress"]
            self.assertEqual(second["action"], "escalate")
            if role == "supervisor":
                # A later supervisor sees just one of the gaps already reported by the controller.
                second = check(role, workers=partial, turn="third", previous=second["checkpoint"])["progress"]
                self.assertEqual(len(second["incident"]), 1)
            alert = self.send("alert", host=self.spec["roles"][role], turn=role, omission="missed",
                              incident=second["incident"])
            self.assertEqual(alert["notify"], role == "controller")
        self.assertEqual(check(critical="outage")["progress"]["action"], "escalate")
        self.assertEqual(check(plan="paused")["progress"]["controller_mark"], "⚪")
        self.assertEqual(check(question="Q")["progress"]["controller_mark"], "🔴")

        for owner in claims[2:]:
            workers[owner["claim"]] = waiting
        self.assertEqual(check()["progress"]["action"], "wait")
        ready = check(plan="ready")["progress"]
        self.assertEqual(ready["action"], "continue")
        self.send("criteria", **claims[4], spec="issue-v1", revision="v", criterion_evidence={"goal": "proof"})
        self.send("done", **claims[4], spec="issue-v1", revision="v", evidence="result")
        self.assertEqual(check(plan="ready", turn="next", previous=ready["checkpoint"])["progress"]["action"],
                         "continue")
        stale = check(observed_at=1, turn="late", previous=gap["checkpoint"])["progress"]
        self.assertEqual(stale["action"], "reconcile")
        self.assertNotIn("checkpoint", stale)
        self.assertEqual(check(wake=None)["progress"]["action"], "reconcile")
        workers[claims[2]["claim"]] = dict(status="working", evidence="active-turn")
        back = check(previous=gap["checkpoint"])["progress"]
        self.assertEqual(back["controller_mark"], "🟢")
        self.assertNotIn("checkpoint", back)
        self.assertNotIn("checkpoint", check(plan="ready")["progress"])
        self.send("expect", **claims[2], step=1, turn="job")
        self.send("indicate", **claims[2], status="dependency", evidence="gate")
        self.assertEqual(check(workers=workers | {claims[2]["claim"]: waiting})["progress"]["action"], "wait")
        self.assertEqual(check()["progress"]["action"], "reconcile")
        self.assertEqual(self.send("check", role="supervisor")["progress"]["action"], "reconcile")

    def test_interrupted_handoff_then_controller_transfer(self):
        owner = self.assign()
        step = dict(step=1, turn="first")
        self.send("expect", **owner, **step)
        observed = dict(step, newest_turn="first", status="idle", evidence="host")
        check = self.send("check", role="controller", handoff_observations={"work": observed})
        self.assertEqual(check["missing_handoff_results"], ["work"])
        stale = self.send("check", role="controller", handoff_observations={"work": observed},
                          progress=dict(turn="old", observed_at=1))
        self.assertNotIn("missing_handoff_results", stale)
        self.send("recover", **owner, **observed, generation=self.generation - 1, refused="Read status again")
        other = self.assign("second", "org/repo#3")
        slot = self.send("reserve", **other, **SCOPE, request=1, kind="check")["slot"]
        busy = self.send("check", role="controller", handoff_observations={"work": observed})
        self.assertEqual(busy["deferred_handoff_results"], ["work"])
        self.assertNotIn("missing_handoff_results", busy)
        self.send("recover", **owner, **observed, refused="slot is occupied")
        self.send("yield", **other, grant=slot["grant"], evidence="idle", spec="issue-v1", yield_reason="pause")
        self.assertIn("work", self.review["handoff_rechecks"])
        self.send("criteria", **other, spec="issue-v2", revision="build", reset=True)
        self.send("reserve", **other, **SCOPE, request=2, kind="check", refused="acceptance wait")
        self.send("indicate", **other, status="working", evidence="approved",
                  resume_wait=dict(reason="pause", request=1, evidence="idle"))
        slot = self.send("reserve", **other, **SCOPE, request=2, kind="check")["slot"]
        self.send("yield", **other, grant=slot["grant"], evidence="question", spec="issue-v2",
                  revision="build", owner_wait="Q", criterion_evidence={"goal": "test"})
        self.send("reserve", **other, **SCOPE, request=3, kind="check", refused="acceptance wait")
        self.send("done", **other, request=2, evidence="answer", resolved="Q", spec="issue-v2",
                  revision="build")
        self.send("recover", **owner, **observed)
        self.send("recover", **owner, **observed, refused="already attempted")
        self.send("indicate", host="work", **owner, status="owner", evidence="question")
        self.send("pause", decision="transfer", decision_at=2)
        transfer = dict(controller="next", evidence="approved")
        self.spec["roles"]["controller"] = "next"
        self.save_profile()
        self.send("transfer", **transfer, refused="Unsafe controller transfer")
        self.spec["roles"]["controller"] = "control"
        self.save_profile()
        before = self.send("report", **owner, step=1, evidence="stopped")
        self.spec["roles"]["controller"] = "next"
        self.save_profile()
        self.send("worker_view", **owner, host="work", refused="Profile mismatch")
        self.send("transfer", **transfer)
        cold = self.send("check", host="next", role="controller", policy_digest=None)
        self.assertTrue(cold["state"]["paused"])
        self.assertEqual(cold["profile"]["schedules"], self.spec["schedules"])
        self.assertEqual(cold["state"]["workers"], before["workers"])
        self.assertEqual(self.send("worker_view", host="work", **owner)["controller"], "next")
        self.send("resume", decision="old", decision_at=3, refused="Wrong controller")
        self.send("resume", host="next", decision="new", decision_at=3)
        proof = dict(spec="issue-v1", revision="build", criterion_evidence={"goal": "test"})
        self.send("criteria", host="next", **owner, **proof)
        self.send("done", host="next", **owner, **proof, evidence="done", refused="Resolve owner wait")
        self.send("done", host="next", **owner, **proof, evidence="done", resolved="question")
        self.assertEqual(self.send("worker_view", host="work", **owner)["assignment"]["phase"], "done")

        # Only a reviewed, time-limited idle decision can survive the next check.
        now = int(time.time())
        watch = dict(controller="next", schedule="timer", observed_at=now, next_wake=now + 90,
                     review_by=now + 3600, clear="plan-v1")

        def check(**changes):
            return self.send("check", host="watch", role="supervisor", watch=watch | changes)

        self.assertNotIn("idle_digest", check())
        with self.subTest("shared timer"):
            self.spec["schedules"]["supervisor"] = "timer"
            self.save_profile()
            self.assertNotIn("idle_digest", check())
        self.spec["schedules"]["supervisor"] = "audit"
        self.save_profile()
        cold = self.send("check", host="watch", role="supervisor", watch=watch, policy_digest=None)
        self.assertEqual(cold["signals"], ["check_next_plan"])
        completion = self.send("check", host="watch", role="supervisor", completed_digest=None)
        cached_done = self.send("check", host="watch", role="supervisor", completed_digest=completion["completed_digest"])
        self.assertEqual(cached_done["completed_count"], 2)
        self.assertEqual(cached_done["state"]["workers"], {})
        watch["reviewed"] = cold["idle_digest"]
        critical = self.send("check", host="watch", role="supervisor", watch=watch,
                             progress=dict(turn="check", observed_at=now, critical="risk"))
        self.assertEqual(critical["progress"]["action"], "escalate")
        cached = self.send("check", host="watch", role="supervisor", watch=watch,
                           policy_digest=cold["policy_digest"])
        self.assertTrue(cached["quiet"])
        self.assertTrue(check(next_wake=now + 180)["quiet"])
        for drift in (dict(clear="reply"), dict(clear=None), dict(controller="control"),
                      dict(next_wake=None), dict(next_wake=now + 3601), dict(observed_at=now - 120),
                      dict(review_by=now), dict(review_by=now + 7200)):
            self.assertIn("state", check(**drift))
        marked = self.send("check", role="supervisor", watch=watch, marks={"work": "\U0001f7e2"})
        self.assertEqual(marked["green_rechecks"], ["work"])
        with self.subTest("unresolved owner mark"):
            self.assertIn("state", self.send("check", role="supervisor", watch=watch, marks={"work": "\U0001f534"}))
        self.spec["policy"].append("hold")
        self.save_profile()
        self.assertIn("hold", check()["profile"]["policy"])
        self.assertNotIn("quiet", self.send("check", role="controller", watch=watch))
        self.send("claim", host="next", issue="org/repo#4", release_required=False,
                  spec="issue-v1", criteria={"goal": "Outcome"})
        self.assertNotIn("idle_digest", check())

    def test_one_grant_for_two_checks_and_exact_acceptance(self):
        self.send("claim", issue="org/repo#2", release_required=False, spec="issue-v1",
                  refused="Declare acceptance criteria")
        original, fixed = "a" * 40, "b" * 40
        owner = self.assign(criteria={"smoke": "Smoke", "load": "Load"})
        self.send("expect", **owner, step=1, turn="first", delivered="receipt")
        self.send("report", **owner, step=1, evidence="result")
        view = self.send("worker_view", host="work", **owner)["assignment"]["acceptance"]
        self.assertIsNone(view["revision"])
        self.send("done", **owner, spec="issue-v1", evidence="early", refused="revision")
        self.send("criteria", **owner, spec="issue-v1", revision=original, criterion_evidence={"load": "old"})
        change = dict(owner, spec="issue-v2", revision=original)
        self.send("criteria", **change, refused="reset")
        self.send("criteria", **change, reset=True)
        self.send("criteria", **change, criteria={"load": "Skipped"}, refused="cannot change")
        plan = dict(environment="test", decision="approved", seconds=300, steps=["smoke", "load"])
        slot = self.send("reserve", **owner, **SCOPE, request=1, kind="check", series=plan)["slot"]
        held = dict(owner, grant=slot["grant"])
        self.send("begin", **held, **SCOPE)
        self.send("worker_view", **owner, host="other", refused="Wrong host session")
        message = self.send("message", **owner, event="GRANT", signal=True,
                            details=dict(authority="approved", stop_condition="new risk"))
        signal = json.loads(message["message"])
        self.assertNotIn("series", signal)
        for key, value in dict(owner, project="board", event="GRANT", request=1, grant=slot["grant"]).items():
            self.assertEqual(signal.get(key), value, key)
        view = self.send("worker_view", host="work", **owner, grant=signal["grant"])
        self.assertEqual(view["slot"]["series"], plan)
        journal = dict(held, **SCOPE, expires=signal["expires"], host="work")
        evidence = {}
        for step in plan["steps"]:
            self.assertTrue(self.send("series_start", **journal, step=step)["start"])
            self.send("series_start", **journal, step=step, refused="Unconfirmed")
            evidence[step] = "log-" + step
            self.assertTrue(self.send("series_finish", **journal, step=step, evidence=evidence[step])["recorded"])
        self.send("settle", **held, evidence="checked", series_step="load")
        result = dict(held, request=1, evidence="accepted", revision=original, spec="issue-v2")
        details = dict(request=1, grant=slot["grant"], evidence="old", revision=original,
                       spec="issue-v1", criterion_evidence=evidence)
        self.send("message", **owner, host="work", event="DONE", details=details, refused="spec")
        self.send("done", **result, criterion_evidence={"smoke": "log-smoke"}, refused="missing criteria")
        self.send("done", **dict(result, revision="other"), criterion_evidence=evidence, refused="revision")
        self.send("done", **result, criterion_evidence=evidence)
        final = self.send("status")["board"]
        self.assertIsNone(final["slot"])
        accepted = final["workers"][owner["issue"]]["acceptance"]
        self.assertTrue(accepted["complete"])

        reopen = dict(owner, spec="issue-v2", decision="owner-fix")
        self.send("reopen", **reopen, host="work", refused="Wrong controller")
        self.send("reopen", **dict(reopen, worker="other"), refused="Wrong worker")
        self.send("pause", decision="hold", decision_at=2)
        self.send("reopen", **reopen, refused="Paused")
        self.send("resume", decision="continue", decision_at=3)
        fresh = self.send("reopen", **reopen)
        worker = fresh["workers"][owner["issue"]]
        self.assertEqual(fresh["schema"], 10)
        self.assertEqual(worker["acceptance"]["missing"], ["load", "smoke"])
        self.assertNotIn("completions", worker)
        self.assertNotIn("request", worker)
        current = dict(owner, claim=worker["claim"])
        self.send("reopen", **reopen, refused="Stale claim")
        self.send("done", **result, criterion_evidence=evidence, refused="Stale claim")
        self.send("worker_view", **owner, host="work", refused="No matching assignment")
        view = self.send("worker_view", **current, host="work")["assignment"]
        self.assertNotIn("completions", view)
        prior = self.send("status")["board"]["workers"][owner["issue"]]["completions"][0]
        self.assertEqual(prior["acceptance"], accepted)
        self.assertEqual(prior["handoff_delivery"]["delivered"], "receipt")
        self.assertEqual(prior["handoff_result"]["evidence"], "result")
        self.assertNotIn("handoff_delivery", worker)
        with self.subTest("abbreviated old result"):
            self.send("criteria", **current, spec="issue-v2", revision=original[:7])
            self.send("done", **current, spec="issue-v2", revision=original[:7], evidence="old",
                      criterion_evidence=evidence, refused="full Git ID")
        self.send("criteria", **current, spec="issue-v2", revision=fixed, reset=True,
                  criterion_evidence={"load": "log-load"})
        done = dict(current, spec="issue-v2", revision=fixed, evidence="verified")
        self.send("done", **done, refused="missing criteria")
        self.send("done", **done, criterion_evidence={"smoke": "new"})
        self.send("reopen", **current, decision="owner-fix", spec="issue-v2", refused="already used")

    def test_busy_slot_and_interrupted_series_yield_to_waiter(self):
        first = self.assign()
        other = self.assign("second", "org/repo#3")
        request = dict(SCOPE, request=1, kind="check")
        plan = dict(environment="test", decision="approved", seconds=300, steps=["smoke", "load"])
        slot = self.send("reserve", **first, **request, series=plan)["slot"]
        held = dict(first, grant=slot["grant"])
        self.assertEqual(self.send("check", role="controller")["indicators"]["work"], "?")
        self.send("begin", **held, **SCOPE)
        self.send("series_start", **held, **SCOPE, host="work", expires=slot["expires"], step="smoke")
        self.send("reserve", **other, **request, refused="slot occupied")
        self.send("request", **other, **request)
        self.send("yield", **held, evidence="lost", refused="Reconcile")
        self.send("settle", **held, evidence="lost", series_step="smoke", refused="reconciliation")
        self.send("settle", **held, evidence="stopped", series_step="smoke", reconciliation="audit")
        self.send("yield", **held, evidence="safe", spec="issue-v1", yield_reason="dependency")
        self.assertEqual(self.review["signals"], ["waiting_with_free_slot"])
        self.send("indicate", **other, status="owner", evidence="Q")
        self.send("grant", **other, request=1, refused="acceptance wait")
        self.send("indicate", **other, status="working", resolved="Q", evidence="answer")
        slot = self.send("grant", **other, request=1)["slot"]
        self.assertEqual(slot["worker"], "second")
        self.send("indicate", **other, status="owner", evidence="Q2")
        self.send("begin", **other, **SCOPE, grant=slot["grant"], refused="acceptance wait")
        self.send("indicate", **other, status="working", resolved="Q2", evidence="reply")
        self.send("criteria", **other, spec="issue-v1", revision="build", criterion_evidence={"goal": "proof"})
        for number, reason in enumerate(("scope", "pause", "dependency"), 1):
            self.send("yield", **other, grant=slot["grant"], evidence="stop", spec="issue-v1",
                      revision="build", yield_reason=reason)
            self.send("reserve", **other, **SCOPE, request=number + 1, kind="check", refused="acceptance wait")
            self.send("indicate", **other, status="working", evidence="clear",
                      resume_wait=dict(reason=reason, request=number, evidence="stop"))
            slot = self.send("reserve", **other, **SCOPE, request=number + 1, kind="check")["slot"]

    def test_uncertain_delivery_then_pinned_correction(self):
        owner = self.assign(release=True)
        scope = dict(operation="release", target="sandbox")
        old, tree, new = "a" * 40, "b" * 40, "c" * 40
        slot = self.send("reserve", **owner, **scope, request=1, kind="release")["slot"]
        held = dict(owner, grant=slot["grant"])
        self.send("begin", **held, **scope)
        receipt = dict(destination="feed", revision=old, result="UNKNOWN")
        release = dict(revision=old, deployed=old, verified=True, proof="live", required=["feed"], receipts=[receipt])
        pending = self.send("settle", **held, evidence="live", release=release)
        self.assertEqual(pending["slot"]["pending"], {"feed": "UNKNOWN"})
        self.send("yield", **held, evidence="lost", refused="Reconcile")
        receipt.update(result="SENT", message_id=1)
        self.send("settle", **held, evidence="live", release=release, refused="reconciliation")
        receipt["reconciliation"] = "history"
        self.send("settle", **held, evidence="live", release=release)
        self.send("criteria", **owner, spec="issue-v1", revision=old)
        self.send("yield", **held, spec="issue-v1", revision=old, evidence="pilot", yield_reason="local",
                  conditions="pilot")
        slot = self.send("reserve", **owner, **scope, kind="correction", request=2,
                         tree=tree, corrects=old, decision="fix")["slot"]
        held = dict(owner, grant=slot["grant"])
        self.send("begin", **held, **scope, tree=tree)
        fixed = dict(revision=new, deployed=new, verified=True, proof="fixed", required=[], skip_reason="internal")
        self.send("settle", **held, evidence="early", release=fixed, refused="Unpinned")
        self.send("pin", **held, request=2, tree=tree, revision=new, evidence="merged")
        self.send("settle", **held, evidence="live", release=fixed)
        self.send("criteria", **owner, revision=new, spec="issue-v1", reset=True)
        self.send("done", **held, release=fixed, evidence="accepted", revision=new, spec="issue-v1",
                  criterion_evidence={"goal": "live"})
        worker = self.send("status")["board"]["workers"][owner["issue"]]
        self.assertEqual(worker["previous_releases"], [release])
        self.assertEqual(worker["release"], fixed)

        # A completed release needs a fresh claim and a new verified receipt.
        decision = "owner-fix"
        reopened = self.send("reopen", **owner, spec="issue-v1", decision=decision)
        current = dict(owner, claim=reopened["workers"][owner["issue"]]["claim"])
        self.send("criteria", **current, spec="issue-v1", revision=new)
        self.send("done", **current, release=fixed, evidence="old", revision=new, spec="issue-v1",
                  criterion_evidence={"goal": "old"}, refused="previous result")
        latest = "d" * 40
        slot = self.send("reserve", **current, **scope, kind="correction", request=1,
                         revision=latest, corrects=new, decision=decision)["slot"]
        held = dict(current, grant=slot["grant"])
        self.send("begin", **held, **scope, revision=latest)
        deployed = dict(fixed, revision=latest, deployed=latest, proof="fresh")
        self.send("settle", **held, evidence="live", release=deployed)
        self.send("criteria", **current, revision=latest, spec="issue-v1", reset=True)
        self.send("yield", **held, spec="issue-v1", revision=latest, evidence="test", yield_reason="local",
                  conditions="verify")
        result = self.send("done", **current, request=1, release=deployed, evidence="accepted", revision=latest,
                           spec="issue-v1", criterion_evidence={"goal": "live"})
        worker = result["workers"][owner["issue"]]
        self.assertEqual(worker["previous_releases"], [release, fixed])
        self.assertEqual(worker["release"], deployed)

    @unittest.skipUnless(shutil.which("pwsh"), "Requires PowerShell 7")
    def test_documented_grant_check_rejects_replay_after_pause(self):
        owner = self.assign()
        slot = self.send("reserve", **owner, **SCOPE, kind="shared", request=1)["slot"]
        self.send("begin", **owner, **SCOPE, grant=slot["grant"])
        request = dict(owner, **SCOPE, project="board", action="verify_grant",
                       grant=slot["grant"], expires=slot["expires"])
        adapter = (ROOT / "adapters/codex.md").read_text("utf-8")
        block, = re.findall(r"```powershell\n(\$queueReply = .*?)\n```", adapter, re.S)
        script = self.home / "check.ps1"
        script.write_text("param($queueScript,$db,$loadedVersion)\n$queueArgs = @('--db',$db)\n"
                          "$verifyGrant = $env:REQUEST | ConvertFrom-Json -AsHashtable\n" + block, encoding="utf-8")

        def verify():
            return subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", script, QUEUE, self.db, VERSION],
                                  env=dict(os.environ, CODEX_THREAD_ID="work", REQUEST=json.dumps(request),
                                           PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]),
                                  text=True, capture_output=True, timeout=15)

        valid = verify()
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.send("indicate", **owner, status="dependency", evidence="CI")
        waiting = dict(status="dependency", evidence="CI", resume="CI completes")
        facts = dict(turn="tick", observed_at=int(time.time()), plan="waiting", evidence="plan",
                     wake="next-run", workers={owner["claim"]: waiting})
        check = self.send("check", role="supervisor", host="watch", progress=facts)
        self.assertEqual(check["progress"]["action"], "wait")
        self.assertTrue(check["state"]["slot"]["in_flight"])
        self.send("indicate", **owner, status="owner", evidence="question")
        self.assertNotEqual(verify().returncode, 0)
        self.send("indicate", **owner, status="working", evidence="answer", resolved="question")
        self.send("pause", decision="hold", decision_at=2)
        paused = verify()
        self.assertNotEqual(paused.returncode, 0)
        self.assertIn("No matching active grant", paused.stderr)

    def test_installed_stop_hook_only_until_report(self):
        owner = self.assign()
        self.send("expect", **owner, step=1, turn="job")
        hook = json.loads((ROOT / "hooks/hooks.json").read_text("utf-8"))["hooks"]["Stop"][0]["hooks"][0]
        env = dict(os.environ, CODEX_THREAD_ID="work", PLUGIN_ROOT=str(ROOT),
                   HOME=str(self.home), USERPROFILE=str(self.home))
        if os.name == "nt":
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            if not pythonw.is_file():
                self.skipTest("Requires pythonw.exe")
            env["ORCHESTRATOR_STOP_PYTHONW"] = str(pythonw)
            command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", hook["commandWindows"]]
        else:
            command = ["/bin/sh", "-c", hook["command"]]

        def stop():
            event = dict(hook_event_name="Stop", session_id="work", turn_id="job",
                         stop_hook_active=False, permission_mode="default")
            proc = subprocess.run(command, input=json.dumps(event), env=env, cwd=self.home, text=True,
                                  capture_output=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout or "{}")

        self.assertEqual(stop()["decision"], "block")
        self.send("report", **owner, step=1, evidence="complete")
        self.assertEqual(stop(), {})


class SupervisorTests(unittest.TestCase):
    def test_scheduled_usage_excludes_manual_and_incomplete_turns(self):
        with tempfile.TemporaryDirectory(prefix="supervisor-") as directory:
            log = Path(directory) / "supervisor.jsonl"
            cmd = [sys.executable, "-B", ROOT / "adapters/supervisor_usage.py", log, "watch", "audit"]

            def event(kind, **fields):
                with log.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(dict(type=kind, payload=fields)) + "\n")

            def measure():
                return json.loads(subprocess.check_output(cmd, timeout=10))

            trigger = dict(turn_trigger="automation_heartbeat_scheduled")
            event("event_msg", type="task_started", turn_id="first", turn_attribution=trigger)
            usage = dict(input_tokens=55, cached_input_tokens=40, output_tokens=4)
            for _ in range(2):
                event("token_usage_record", thread_id="watch", turn_id="first", response_id="one",
                      model="test", usage=usage, turn_token_usage=usage)
            self.assertIsNone(measure())
            event("event_msg", type="task_complete", turn_id="first",
                  last_agent_message="<heartbeat>\n  <automation_id>audit</automation_id>\n</heartbeat>")
            event("event_msg", type="task_started", turn_id="manual", turn_attribution=dict(turn_trigger="composer"))
            self.assertEqual(measure(), dict(turn="first", model="test", calls=1, first_uncached=15,
                                             uncached_input=15, cached_input=40, output=4))
            self.assertEqual(subprocess.check_output(cmd[:-1] + ["other"]).strip(), b"null")
            event("event_msg", type="task_started", turn_id="second", turn_attribution=trigger)
            for i, model in enumerate([None, "test"], 1):
                event("token_usage_record", thread_id="watch", turn_id="second", response_id=str(i),
                      model=model, usage=usage, turn_token_usage={k: v * i for k, v in usage.items()})
            event("event_msg", type="task_complete", turn_id="second",
                  last_agent_message="<automation_id>audit</automation_id>")
            self.assertIsNone(measure())


class IncidentTests(unittest.TestCase):
    def test_concurrent_checks_wake_once_and_ignore_recovered_episode(self):
        with tempfile.TemporaryDirectory(prefix="orchestrator-incident-") as directory:
            command = [sys.executable, "-B", ROOT / "scripts/incident.py", "--directory", directory, "board", "sensor"]
            now = time.time_ns() // 1_000_000 - 1000

            def call(*args):
                proc = subprocess.run([*command, *map(str, args)], text=True, capture_output=True, timeout=10,
                                      input=json.dumps(dict(episode=1, observed_at=now)))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return proc.stdout.strip()

            self.assertEqual(call("configure", 60000), "OK")
            self.assertEqual(call("observe", 1, now, "active"), "OK")
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(pool.map(call, ["check", "check"]), ["WAKE", "SKIP"])
            self.assertEqual(call("observe", 1, now + 1, "recovered"), "OK")
            self.assertEqual(call("check"), "SKIP")
            self.assertEqual(call("observe", 2, now + 2, "active"), "OK")
