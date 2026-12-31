"""Verify that a controller can review a write without rereading the queue."""

import contextlib
import io
import json
import os
import runpy
import sqlite3
import sys
import unittest
from unittest.mock import patch

import test_queue


class ControllerTurnTests(unittest.TestCase):
    def setUp(self):
        self.board = test_queue.QueueTests()
        self.addCleanup(self.board.doCleanups)
        self.board.setUp()
        self.board.enroll()
        self.board.send("resume", decision="go")
        self.owner = self.board.assign(release=False)

    def write(self, action, **fields):
        event = dict(action=action, actor="control", project="board", generation=self.board.generation,
                     review=True, **fields)
        queries = []
        connect = sqlite3.connect

        def trace(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(queries.append)
            return db

        output = io.StringIO()
        with (patch.object(sqlite3, "connect", trace),
              patch.dict(os.environ, CODEX_THREAD_ID="control"),
              patch.object(sys, "argv", [str(test_queue.CLI), "--db", str(self.board.db)]),
              patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
              contextlib.redirect_stdout(output)):
            runpy.run_path(str(test_queue.CLI), run_name="__main__")
        self.assertEqual(sum("FROM projects" in sql for sql in queries), 1, queries)
        response = json.loads(output.getvalue())
        self.board.generation = response["result"]["generation"]
        # A separate read is the test oracle only.
        check = self.board.send("check", role="controller")
        self.assertEqual(response["review"], {k: v for k, v in check.items()
                                             if k not in ("profile", "prompt", "state")})
        self.assertNotIn("review", check["state"])
        return response

    def test_handoff_needs_host_evidence_and_stale_generation_still_fails(self):
        reply = self.write("expect", **self.owner, step=1, turn="turn-local")
        self.assertEqual(reply["review"]["handoff_rechecks"], {"work": dict(step=1, turn="turn-local")})
        paused = self.write("pause", decision="stop", decision_at=20)
        self.assertTrue(paused["result"]["paused"])
        self.assertIn("Read status again", self.board.send(
            "resume", generation=reply["result"]["generation"], decision="go", reject=True))

    def test_yield_exposes_competitor_and_preserves_receipt(self):
        other = self.board.assign("org/repo#3", "next", release=False)
        scope = dict(kind="check", operation="verify", target="lab", request=1)
        slot = self.board.send("reserve", **self.owner, **scope)["slot"]
        self.board.send("request", **other, **scope)
        reply = self.write("yield", **self.owner, grant=slot["grant"], request=1,
                           yield_reason="dependency", evidence="stop", next_condition="approval")
        self.assertEqual(reply["review"]["signals"], ["waiting_with_free_slot"])
        self.assertEqual(reply["result"]["yield_recheck"], {"work": "🟡"})
        self.assertIsNone(reply["result"]["slot"])

    def test_expiry_still_requires_a_fresh_check(self):
        scope = dict(operation="verify", target="lab")
        slot = self.board.send("reserve", **self.owner, kind="check", request=1, **scope)["slot"]
        reply = self.write("begin", **self.owner, grant=slot["grant"], **scope)
        self.assertNotIn("signals", reply["review"])
        run = runpy.run_path(str(test_queue.CLI))["run"]
        with patch("time.time", return_value=slot["expires"]):
            fresh = run(dict(action="check", project="board", role="controller"), self.board.db)
        self.assertEqual(fresh["state"]["generation"], reply["result"]["generation"])
        self.assertEqual(fresh["signals"], ["expired_in_flight"])

    def test_controller_requires_a_timely_wake_and_recovery_before_return(self):
        skill = test_queue.CLI.parents[1] / "skills/controller/SKILL.md"
        text = skill.read_text(encoding="utf-8")
        for condition in ('"review":true', "nothing else is due", "verified callback or scheduled check",
                          "in time", "recovery route", "delivery is uncertain", "grant expiry"):
            self.assertIn(condition, text)
