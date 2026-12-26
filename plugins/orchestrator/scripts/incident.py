"""Gate a local monitor event before requesting an Orchestrator turn."""

import argparse
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from uuid import UUID

SCHEMA = """
CREATE TABLE IF NOT EXISTS monitors (
    project TEXT, source TEXT, max_age_ms INTEGER NOT NULL,
    enabled_after INTEGER NOT NULL, episode INTEGER, checked_at INTEGER, state TEXT,
    PRIMARY KEY (project, source)
);
CREATE TABLE IF NOT EXISTS claims (
    project TEXT, source TEXT, episode INTEGER,
    PRIMARY KEY (project, source, episode)
);
"""
MAX_INT = 2**63 - 1
SAFETY_PRIORITY = {"active": 0, "unknown": 1, "recovered": 2}
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")


def positive_integer(value):
    return type(value) is int and 0 < value <= MAX_INT


def process(db, action, key, values):
    now = time.time_ns() // 1_000_000
    if action == "configure":
        (max_age_ms,) = values
        db.execute(
            """INSERT INTO monitors (project, source, max_age_ms, enabled_after)
               VALUES (?, ?, ?, 0)
               ON CONFLICT (project, source) DO UPDATE SET
                   max_age_ms = excluded.max_age_ms,
                   enabled_after = CASE WHEN monitors.max_age_ms = 0 AND excluded.max_age_ms > 0
                       THEN max(?, monitors.enabled_after, coalesce(monitors.checked_at, 0))
                       ELSE monitors.enabled_after END""",
            (*key, max_age_ms, now),
        )
        return "OK"

    policy = db.execute(
        """SELECT max_age_ms, enabled_after, episode, checked_at, state FROM monitors
           WHERE project = ? AND source = ?""",
        key,
    ).fetchone()
    if action == "inspect":
        (episode,) = values
        claim = db.execute(
            "SELECT 1 FROM claims WHERE project = ? AND source = ? AND episode = ?",
            (*key, episode),
        ).fetchone()
        return "CLAIMED" if claim else "SKIP"

    if not policy or not policy[0]:
        return "SKIP"
    max_age_ms, enabled_after, episode, checked_at, state = policy

    if action == "observe":
        proposed_episode, proposed_time, proposed_state = values
        if proposed_time <= enabled_after or not now - max_age_ms <= proposed_time <= now:
            return "SKIP"
        if episode is not None:
            if proposed_time < checked_at or proposed_episode < episode:
                return "SKIP"
            if proposed_time == checked_at and (
                proposed_episode != episode
                or SAFETY_PRIORITY[proposed_state] <= SAFETY_PRIORITY[state]
            ):
                return "SKIP"
            if state == "recovered" and proposed_episode == episode and proposed_state != "recovered":
                return "SKIP"
            if proposed_episode > episode and state != "recovered":
                return "REVIEW"
        db.execute(
            "UPDATE monitors SET episode = ?, checked_at = ?, state = ? WHERE project = ? AND source = ?",
            (*values, *key),
        )
        return "OK"

    event_episode, observed_at = values
    if not now - max_age_ms <= observed_at <= now:
        return "SKIP"
    if episode is None or event_episode > episode:
        return "REVIEW"
    if event_episode < episode:
        return "SKIP"
    if state == "recovered":
        return "REVIEW" if observed_at > checked_at else "SKIP"
    if state != "active" or checked_at <= enabled_after or not observed_at <= checked_at <= now:
        return "REVIEW"
    if action == "recheck":
        return "WAKE"
    claim = db.execute(
        "INSERT INTO claims VALUES (?, ?, ?) ON CONFLICT DO NOTHING", (*key, episode)
    )
    return "WAKE" if claim.rowcount else "SKIP"


def run(action, directory, project, source, values, delivery=None):
    path = (directory / "incidents.sqlite").resolve()
    if action != "configure" and not path.is_file():
        return "REVIEW" if action == "inspect" else "SKIP"
    mode = {"configure": "rwc", "inspect": "ro"}.get(action, "rw")
    with closing(sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)) as db:
        with db:
            if action == "configure":
                db.executescript(SCHEMA)
            if action != "inspect":
                db.execute("BEGIN IMMEDIATE")
            if delivery is not None:
                return start_transport(db, directory, (project, source), values, *delivery)
            return process(db, action, (project, source), values)



def controller_for(directory, project, expected):
    spec = importlib.util.spec_from_file_location(
        "_orchestrator_queue", Path(__file__).with_name("queue.py")
    )
    queue = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(queue)
    controller = queue.profile({"project": project}, directory)["roles"]["controller"]
    if controller != expected:
        raise ValueError("Controller or profile mismatch")
    return controller


def start_transport(db, directory, key, values, codex_exe, expected):
    project, source = key
    controller = controller_for(directory, project, expected)
    result = process(db, "recheck", key, values)
    if result != "WAKE":
        return result

    episode, _ = values
    message = (
        f"Run orchestrator:incident for {project}. "
        f"Check local monitor {source}, episode {episode}."
    )
    return subprocess.Popen(
        [str(codex_exe), "queue", "--thread", controller, "--message", message, "--resume"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    )


def check(directory, project, source, values, codex_exe, expected):
    if codex_exe is None and expected is None:
        return run("check", directory, project, source, values)
    if codex_exe is None or expected is None or not (
        codex_exe.is_absolute() and codex_exe.is_file()
        and (os.name != "nt" or codex_exe.suffix.lower() == ".exe")
        and str(UUID(expected)) == expected
        and SLUG.fullmatch(project) and SLUG.fullmatch(source)
    ):
        raise ValueError("Invalid local adapter configuration")
    controller_for(directory, project, expected)
    result = run("check", directory, project, source, values)
    if result != "WAKE":
        return result

    transport = run("dispatch", directory, project, source, values, (codex_exe, expected))
    if isinstance(transport, str):
        return "REVIEW"
    try:
        return "UNCONFIRMED" if transport.wait(timeout=15) == 0 else "REVIEW"
    except subprocess.TimeoutExpired:
        transport.kill()
        transport.wait(timeout=1)
        raise

def read_event():
    data = sys.stdin.buffer.read(4097)
    if len(data) > 4096:
        raise ValueError("Invalid event")
    payload = json.loads(data)
    if type(payload) is not dict or payload.keys() != {"episode", "observed_at"}:
        raise ValueError("Invalid event")
    values = (payload["episode"], payload["observed_at"])
    if not all(map(positive_integer, values)):
        raise ValueError("Invalid event")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path.home() / ".orchestrator")
    parser.add_argument("project")
    parser.add_argument("source")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("configure").add_argument("max_age_ms", type=int)
    observe = actions.add_parser("observe")
    observe.add_argument("episode", type=int)
    observe.add_argument("checked_at", type=int)
    observe.add_argument("state", choices=("active", "recovered", "unknown"))
    gate = actions.add_parser("check")
    gate.add_argument("--codex-exe", type=Path)
    gate.add_argument("--expected-controller")
    actions.add_parser("inspect").add_argument("episode", type=int)
    args = parser.parse_args()
    try:
        if args.action == "check":
            values = read_event()
        elif args.action == "configure":
            if args.max_age_ms != 0 and not positive_integer(args.max_age_ms):
                raise ValueError("Invalid age")
            values = (args.max_age_ms,)
        else:
            if not positive_integer(args.episode):
                raise ValueError("Invalid episode")
            values = (args.episode,)
            if args.action == "observe":
                if not positive_integer(args.checked_at):
                    raise ValueError("Invalid observation")
                values += (args.checked_at, args.state)
        if args.action == "check":
            result = check(args.directory, args.project, args.source, values,
                           args.codex_exe, args.expected_controller)
        else:
            result = run(args.action, args.directory, args.project, args.source, values)
    except (ValueError, KeyError, TypeError, RecursionError, OSError, sqlite3.Error, subprocess.TimeoutExpired):
        result = "REVIEW"
    print(result, flush=True)
    return 1 if result == "REVIEW" else 0


if __name__ == "__main__":
    sys.exit(main())
