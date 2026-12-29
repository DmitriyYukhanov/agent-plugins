"""Optional Codex Stop check for a local worker handoff."""

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from queue import field, profile, run, state_schema


def should_continue(event, db):
    if (event.get("hook_event_name") != "Stop" or event.get("stop_hook_active") is not False
            or event.get("permission_mode") not in ("default", "acceptEdits", "dontAsk", "bypassPermissions")
            or {"agent_id", "agent_type", "agent_transcript_path"} & event.keys()):
        return False
    thread, turn = field(event, "session_id"), field(event, "turn_id")
    if os.environ.get("CODEX_THREAD_ID", thread) != thread:
        return False

    matches = [
        (project, state, worker)
        for project, state in run({"action": "status"}, db).items()
        for worker in state["workers"].values()
        if worker.get("worker") == thread
    ]
    if len(matches) != 1:
        return False
    project, state, worker = matches[0]
    field(worker, "claim")
    if (state["schema"] != state_schema(state) or state["paused"] is not False
            or state["slot"] is not None or worker["phase"] != "local"
            or worker.get("indicator", {}).get("status") not in (None, "working")
            or worker.get("acceptance_yield_reason") in ("pause", "scope", "dependency", "owner")):
        return False
    handoff = worker.get("handoff")
    if not isinstance(handoff, dict) or handoff.keys() != {"step", "turn"}:
        return False
    if type(handoff["step"]) is not int or handoff["step"] <= 0 or handoff["turn"] != turn:
        return False
    configured = profile({"project": project}, db.parent)
    return (state["source"] == configured["source"] and state["roles"] == configured["roles"]
            and thread not in state["roles"].values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path.home() / ".orchestrator" / "state.sqlite")
    try:
        if should_continue(json.load(sys.stdin), parser.parse_args().db):
            print(json.dumps({
                "decision": "block",
                "reason": (
                    "Check this assignment's expected result, existing callback and actual wait or chat status. "
                    "Send the already-authorized internal result only if verified unsent. Otherwise record "
                    "the result, delivery status and any approved next step locally for the controller. "
                    "Keep open questions as they are. Add no permissions or external actions. End the turn."
                ),
            }))
    except (AttributeError, KeyError, OSError, TypeError, ValueError, sqlite3.Error):
        pass
