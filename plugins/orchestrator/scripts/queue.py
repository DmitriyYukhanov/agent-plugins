"""Local coordination records. The project still enforces access and runs releases."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / ".claude-plugin/plugin.json").read_text("utf-8"))["version"]
INDICATOR_MARKS = {"owner": "🔴", "dependency": "🟡", "deferred": "⚪", "working": "🟢"}
STOPPED_MARK = "🟠"
SERIES_STEP_ACTIONS = ("series_start", "series_finish")
IDENTIFIER_LIMIT = 512
WORKER_ROLES = ("mechanical", "diagnosis", "development", "complex")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def identifier(value):
    return isinstance(value, str) and value.strip() == value and 0 < len(value) <= IDENTIFIER_LIMIT


def field(obj, key):
    value = obj.get(key)
    if isinstance(value, str) and len(value) > IDENTIFIER_LIMIT:
        raise ValueError(f"{key} has {len(value)} characters, maximum {IDENTIFIER_LIMIT}")
    require(identifier(value), f"Missing or invalid {key}")
    return value


def settings(layers):
    config = json.loads((ROOT / "defaults.json").read_text("utf-8"))
    config["models"] = json.loads((ROOT / "adapters/codex.json").read_text("utf-8"))
    config["models"].pop("delegates", None)
    require(isinstance(layers, list), "Expected global, project and task overrides in order")
    for patch in layers:
        require(isinstance(patch, dict) and patch.keys() <= config.keys(), "Unknown option")
        for key, value in patch.items():
            if key == "models":
                require(isinstance(value, dict) and value.keys() <= config[key].keys(),
                        "Unknown model role")
                for pair in value.values():
                    require(isinstance(pair, list) and len(pair) == 2 and
                            all(isinstance(s, str) and s.strip() for s in pair), "Invalid model")
                config[key].update(value)
            else:
                config[key] = value
    require(type(config["schema"]) is int and config["schema"] == 1, "Unsupported schema")
    for key in ("controller_hours", "supervisor_hours"):
        require(type(config[key]) is int and config[key] > 0, "Invalid interval")
    for key in ("merge", "production"):
        require(config[key] in ("manual", "automatic"), "Invalid release policy")
    require(config["parallelism"] in ("sequential", "opportunistic", "parallel"),
            "Invalid parallelism")
    require(config["announcements"] in ("project", "off"), "Invalid announcement policy")
    return config


def acceptance(release):
    # Evidence comes from the release owner. This function never initiates delivery.
    revision = field(release, "revision")
    require(release.get("verified") is True and revision == field(release, "deployed"),
            "Verify the deployed revision")
    field(release, "proof")
    audience = release.get("required")
    require(isinstance(audience, list) and all(map(identifier, audience)) and len(set(audience)) == len(audience), "Invalid destinations")
    if not audience:
        field(release, "skip_reason")
    receipts = release.get("receipts", [])
    require(isinstance(receipts, list), "Expected receipt list")
    pending = dict.fromkeys(audience, "MISSING")
    seen = set()
    for item in receipts:
        destination = field(item, "destination")
        require(destination in pending and destination not in seen and
                field(item, "revision") == revision, "Receipt identity mismatch")
        attempt = item.get("attempt", 1)
        require(type(attempt) is int and attempt > 0, "Invalid delivery attempt")
        seen.add(destination)
        result = item.get("result")
        require(result in ("SENT", "NOT_SENT", "UNKNOWN"), "Invalid delivery result")
        if result == "SENT":
            message = item.get("message_id")
            require(type(message) in (str, int) and str(message).isascii() and
                    str(message).isdigit() and int(message) > 0, "Missing message ID")
            del pending[destination]
        else:
            pending[destination] = result
    return {"deployed": revision, "pending": pending, "complete": not pending}


def track_release(slot, release):
    result = acceptance(release)
    previous = slot.get("release")
    if previous:
        for key in ("revision", "required"):
            require(release[key] == previous[key], "Release scope changed")
        current = {item["destination"]: item for item in release.get("receipts", [])}
        for item in previous.get("receipts", []):
            dest = item["destination"]
            require(dest in current, "Missing prior receipt")
            updated = current[dest]
            if updated == item:
                continue
            require(item["result"] != "SENT", "Confirmed receipt changed")
            retry = item["result"] == "NOT_SENT"
            require(updated.get("attempt", 1) == item.get("attempt", 1) + int(retry),
                    "Wrong delivery attempt")
            if not retry:
                field(updated, "reconciliation")
    slot["release"] = release
    slot["pending"] = result["pending"]


def state_schema(state):
    # Older writers can accept the previous result on a fresh claim.
    if any(w.get("completions") and w["phase"] != "done" for w in state["workers"].values()):
        return 10
    # Earlier writers accept callbacks against a superseded specification.
    if any("spec" in w.get("acceptance", {}) for w in state["workers"].values()):
        return 9
    # Older writers can bind a session without verifying its launch settings.
    if any("launch" in w for w in state["workers"].values()):
        return 8
    # Older controllers could renew an aborted grant before the worker yields.
    if "aborted" in (state["slot"] or {}):
        return 7
    # Older workers and controllers cannot verify or settle the step journal.
    if "series" in (state["slot"] or {}):
        return 6
    # Older writers can close an active handoff without checking its step.
    if any("handoff" in w for w in state["workers"].values()):
        return 5
    # Older writers can close a claim without checking its acceptance plan.
    if any("acceptance" in w for w in state["workers"].values()):
        return 4
    # Older writers mistake an in-flight correction for a check and can drop its receipt.
    return 3 if any(w.get("post_release") for w in state["workers"].values()) else 2


def record_criteria(worker, event, *, amend=False):
    plan = worker.get("acceptance", {})
    scoped = "spec" in plan or event["action"] in ("claim", "adopt")
    spec = field(event, "spec") if scoped else None
    pending = scoped and not plan.get("revision") and "revision" not in event
    revision = None if pending else field(event, "revision")
    if not amend:
        require(spec == plan.get("spec"), "Acceptance spec mismatch")
        require(revision == plan["revision"], "Acceptance revision mismatch")
    changed = bool(plan) and (plan.get("spec") != spec or plan["revision"] not in (None, revision))
    require(event.get("reset", False) is changed, "Explicit reset required only for a new revision or spec")

    criteria = plan.get("criteria", {})
    additions = event.get("criteria", {})
    require(amend or "criteria" not in event, "Update the criteria before handoff")
    require(isinstance(additions, dict) and all(
        re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", key) and identifier(label)
        for key, label in additions.items()
    ), "Invalid acceptance criteria")
    require(all(criteria.get(key, label) == label for key, label in additions.items()),
            "Existing criterion cannot change")
    merged = criteria | additions
    require(merged, "Declare acceptance criteria")

    evidence = event.get("criterion_evidence", {})
    require(isinstance(evidence, dict) and all(map(identifier, evidence.values())),
            "Invalid criterion evidence")
    require(evidence.keys() <= merged.keys(), "Unknown criterion")
    require(revision or (not evidence and event["action"] != "done"), "Bind a revision before acceptance")
    progress = {} if changed else plan.get("evidence", {})
    progress = progress | evidence
    missing = sorted(merged.keys() - progress.keys())
    worker["acceptance"] = dict(revision=revision, criteria=merged,
                                evidence=progress, missing=missing, complete=not missing)
    if scoped:
        worker["acceptance"]["spec"] = spec
    if changed or merged != criteria or not missing:
        worker.pop("acceptance_attempt", None)
    if (changed or not missing) and worker.get("acceptance_yield_reason") == "local":
        worker.pop("acceptance_yield_reason", None)
    return missing


def reopen(worker, event):
    """Replace a finished claim without reviving its grants, callbacks or acceptance credit."""
    require(worker["phase"] == "done", "Only completed work can reopen")
    decision = field(event, "decision")
    history = worker.get("completions", [])
    require(all(row["decision"] != decision for row in history), "Decision already used")
    plan = worker.get("acceptance", {})
    spec = field(event, "spec")
    require(spec == plan.get("spec", spec), "Acceptance spec mismatch")
    require(not event.keys() & {"revision", "criterion_evidence", "release", "release_required", "grant"},
            "Reopen without grants or credit")
    fresh = {key: worker[key] for key in ("worker", "release_required", "release", "previous_releases",
                                         "aborted_releases") if key in worker}
    prior = {key: value for key, value in worker.items() if key not in fresh and key != "completions"}
    prior.update(decision=decision, revision=worker.get("release", {}).get("revision", plan.get("revision")))
    fresh.update(claim=str(uuid.uuid4()), phase="local", completions=[*history, prior],
                 acceptance=dict(criteria=plan.get("criteria", {}), spec=spec, revision=None))
    record_criteria(fresh, event, amend=True)
    return fresh


def acceptance_handoff(state, worker, slot, event):
    owner_wait = (identifier(event.get("owner_wait")) or
                  worker.get("indicator", {}).get("status") == "owner")
    reason = event.get("yield_reason", "owner" if owner_wait else None)
    if event["action"] == "yield":
        if "yield_reason" in event:
            require(reason in ("local", "pause", "scope", "dependency", "owner"), "Invalid yield_reason")
        require(reason != "owner" or owner_wait, "Owner yield_reason requires owner_wait")
        require("owner_wait" not in event or reason == "owner", "Conflicting owner_wait and yield_reason")
        if reason in ("dependency", "scope", "pause"):
            worker["acceptance_yield_reason"] = reason
    if "acceptance" not in worker:
        require(not event.keys() & {"criteria", "criterion_evidence", "reset"},
                "Declare acceptance criteria first")
        return
    missing = record_criteria(worker, event)
    done = event["action"] == "done"
    release = worker.get("release") if done else (slot or {}).get("release")
    if release:
        require(event.get("revision") == release["revision"], "Acceptance revision must match the release")
    if done and worker.get("completions"):
        check_revision((row for row in worker["completions"] if row["revision"]), event["revision"])
    if done or not missing:
        require(not missing, "Acceptance missing criteria: " + ", ".join(missing))
        return

    require(reason, "Record yield_reason. Acceptance missing criteria: " + ", ".join(missing))
    conditions = field(event, "conditions") if reason == "local" else None
    worker["acceptance_yield_reason"] = reason
    previous = worker.pop("acceptance_attempt", {})
    if reason == "local" and slot["used"] and not state["paused"] and not owner_wait:
        scope = [slot["target"], slot["kind"], event.get("revision"), conditions, state.get("decision_at")]
        worker["acceptance_attempt"] = dict(scope=scope, repeated=previous.get("scope") == scope)


def releases(worker):
    return [*worker.get("previous_releases", []), worker["release"]]


def correction_target(obj):
    require(("tree" in obj) != ("revision" in obj), "Supply either a tree or a revision")
    key = "tree" if "tree" in obj else "revision"
    return key, field(obj, key)


def check_git_id(value, previous):
    require(len(value) in (40, 64) and re.fullmatch(r"[a-fA-F0-9]+", value), "Expected a full Git ID")
    if re.fullmatch(r"[a-fA-F0-9]{40,64}", previous):
        require(len(value) == (40 if len(previous) == 40 else 64), "Git ID format changed")


def check_revision(history, candidate):
    candidate = candidate.casefold()
    for prior in history:
        old = prior["revision"].casefold()
        # Legacy Git records may have only a prefix. Never accept another abbreviation.
        if re.fullmatch(r"[a-f0-9]{4,64}", old):
            check_git_id(candidate, old)
            require(not candidate.startswith(old), "Revision matches a previous result or ambiguous Git ID")
        else:
            require(candidate != old, "Revision matches a previous result")


def sent_ids(release):
    return {(r["destination"], int(r["message_id"])) for r in release.get("receipts", [])
            if r["result"] == "SENT"}


def close_handoff(worker, event):
    handoff = worker.get("handoff")
    if handoff or "step" in event:
        step = event.get("step")
        require(handoff and type(step) is int and step == handoff["step"], "Stale or missing handoff step")
        if "delivered" in handoff:
            worker["handoff_delivery"] = {key: handoff[key] for key in ("step", "turn", "delivered")}
        del worker["handoff"]


def handoff_waiting(worker):
    return (worker.get("indicator", {}).get("status") in ("owner", "dependency", "deferred")
            or worker.get("yield_reason") == "dependency"
            or worker.get("acceptance_yield_reason") in ("owner", "dependency", "scope", "pause"))


def handoff_turn(handoff):
    return handoff.get("recovery_turn") if handoff.get("recovery_attempted") else handoff["turn"]


def series_plan(event, state, worker):
    plan = event["series"]
    require(isinstance(plan, dict) and plan.keys() == {"environment", "decision", "seconds", "steps"},
            "Invalid series plan")
    require(worker["kind"] == "check" and plan["environment"] in ("local", "test", "staging"),
            "A series requires a non-production check")
    field(plan, "decision")
    steps = plan["steps"]
    require(type(plan["seconds"]) is int and 1 <= plan["seconds"] <= 900
            and isinstance(steps, list) and 2 <= len(steps) <= 8
            and all(map(identifier, steps)) and len(set(steps)) == len(steps),
            "Use 2 to 8 distinct steps and at most 900 seconds")
    require(sum(w["phase"] == "waiting" for w in state["workers"].values()) == 1
            and not handoff_waiting(worker), "A series requires the only pending slot request and a ready worker")
    return plan


def series_open(state, worker, slot):
    require(not state["paused"] and state["decision_at"] == slot["series_decision_at"]
            and not handoff_waiting(worker), "Series paused or authority changed")
    require(not slot.get("series_competitor")
            and all(w["phase"] != "waiting" for w in state["workers"].values()),
            "Competing request. Yield the series")


def abort_release(state, worker, slot, event):
    # Expiry blocks execution, but does not prevent reconciliation.
    require(not state["paused"] and worker["phase"] == "holding"
            and slot["worker"] == worker["worker"] and slot["kind"] == worker["kind"] == "release"
            and slot["target"] == worker["target"] == field(event, "target")
            and slot["in_flight"] is True and slot["used"] is True
            and "release" not in worker
            and not slot.keys() & {"release", "pending", "revision", "merge_proof", "series"},
            "Expected an in-flight initial release before merge")
    require(event.get("pr_state") == "OPEN" and event.get("operation_state") == "IDLE"
            and all(event.get(key) is False for key in ("merged", "auto_merge", "auto_deploy")),
            "Verify the open unmerged PR, disabled automation and idle operations")
    for ref in ("main", "deployed"):
        before = field(event, ref + "_before")
        check_git_id(before, "")
        require(before != "0" * len(before) and before.casefold() == field(event, ref + "_now").casefold(),
                f"Verify unchanged {ref}")
    require(len({field(event, key) for key in ("decision", "preparation_proof", "evidence")}) == 3,
            "Identify decision, preparation and reconciliation separately")
    require(all(old["evidence"] != event["evidence"] for old in worker.get("aborted_releases", ())),
            "Verify the current grant with fresh reconciliation evidence")
    record = {key: value for key, value in event.items()
              if key not in ("action", "actor", "project", "generation")}
    require(record.keys() == {"issue", "claim", "worker", "grant", "request", "target", "decision",
                              "preparation_proof", "evidence", "main_before", "main_now", "deployed_before",
                              "deployed_now", "pr_state", "merged", "auto_merge", "auto_deploy", "operation_state"},
            "Unexpected or conflicting abort evidence")
    if "no_effect_proof" in worker:
        record["previous_no_effect_proof"] = worker.pop("no_effect_proof")
    worker.setdefault("aborted_releases", []).append(record)
    slot.update(in_flight=False, aborted=True)


def transition(state, event, now, *, host_actor=None):
    action = field(event, "action")
    actor = field(event, "actor")
    if action == "enroll":
        require(not state, "Project already registered")
        roles = {role: field(event, role) for role in ("controller", "supervisor", "planner")}
        require(len(set(roles.values())) == 3, "Sessions must be distinct")
        require(actor == roles["controller"], "Only the controller can enroll")
        return {"roles": roles, "source": field(event, "source"), "paused": True,
                "generation": 0, "workers": {}, "slot": None}
    controller = state and actor == state["roles"]["controller"]
    worker_indication = action == "indicate" and not controller
    require(state and (controller or worker_indication), "Wrong controller")
    if worker_indication:
        require(host_actor == actor == field(event, "worker"), "Wrong host or worker session")
    workers = state["workers"]
    if action == "transfer":
        successor = field(event, "controller")
        require(state["paused"] and not state["slot"] and successor not in state["roles"].values()
                and all(w.get("worker") != successor and w["phase"] in ("local", "waiting", "done")
                        and "handoff" not in w
                        for w in workers.values()), "Unsafe controller transfer")
        state["transfer"] = field(event, "evidence")
        state["roles"]["controller"] = successor
        return state
    if action in ("pause", "resume"):
        stamp = event.get("decision_at")
        require(type(stamp) is int and stamp > state.get("decision_at", 0), "Stale decision")
        state["decision_at"] = stamp
        state["decision"] = field(event, "decision")
        state["paused"] = action == "pause"
        return state
    issue = field(event, "issue").casefold()
    if action in ("claim", "adopt"):
        require(issue not in workers, "Already claimed")
        if action == "adopt":
            require(state["paused"], "Adopt only while paused")
            field(event, "evidence")
            session = field(event, "worker")
            require(session not in state["roles"].values()
                    and all(w.get("worker") != session for w in workers.values()), "Already bound")
        else:
            require(not state["paused"], "Paused")
        require(type(event.get("release_required")) is bool, "Declare release requirement")
        workers[issue] = {"claim": str(uuid.uuid4()), "phase": "launching",
                          "release_required": event["release_required"]}
        record_criteria(workers[issue], event, amend=True)
        if action == "adopt":
            workers[issue].update(worker=session, phase="local", evidence=event["evidence"])
            if "release" in event:
                require(acceptance(event["release"])["complete"], "Reconcile before adoption")
                workers[issue]["release"] = event["release"]
        return state
    worker = workers[issue]
    require(worker["claim"] == field(event, "claim"), "Stale claim")
    if action == "cancel":
        require(state["paused"] and worker["phase"] == "launching" and "worker" not in worker,
                "Pause and reconcile an unbound claim first")
        field(event, "decision")
        field(event, "no_session_proof")
        del workers[issue]
        return state
    session = field(event, "worker")
    if action == "reopen":
        require(session == worker.get("worker"), "Wrong worker")
        require(not state["paused"] and not state["slot"], "Paused or slot occupied")
        workers[issue] = reopen(worker, event)
        return state
    if action == "bind":
        require(worker["phase"] == "launching" and session not in state["roles"].values()
                and all(w.get("worker") != session for w in workers.values()), "Already bound")
        if "launch" in worker:
            observed = dict(model=field(event, "observed_model"), thinking=field(event, "observed_effort"))
            require(observed == worker["launch"], "Worker model or effort differs from claim")
            del worker["launch"]
        worker.update(worker=session, phase="local")
        return state
    require(session == worker.get("worker") and worker["phase"] != "done", "Wrong worker")
    slot = state["slot"]
    owns = slot and slot["issue"] == issue
    if action in ("request", "grant", "begin", "renew", "recover_deploy", "pin"):
        require(not handoff_waiting(worker), "Resolve the current acceptance wait first")
    if action == "done":
        require(worker.get("acceptance_yield_reason") not in ("dependency", "scope", "pause"),
                "Resolve the current acceptance wait first")
    if action in ("request", "withdraw", "grant", "pin", "recover_deploy", "abort_release") or (
            action == "done" and ("request" in event or (not owns and "request" in worker))):
        request = event.get("request")
        require(type(request) is int and request > 0, "Invalid request number")
        if action != "request":
            require(request == worker.get("request"), "Stale request")
    if action == "indicate":
        status = field(event, "status")
        require(status in INDICATOR_MARKS, "Unknown indicator status")
        indicator = {"status": status, "evidence": field(event, "evidence")}
        previous = worker.get("indicator", {})
        owner_wait = previous.get("status") == "owner"
        resolved = owner_wait and event.get("resolved") == previous["evidence"]
        require(not state["paused"] or (resolved and status in ("dependency", "deferred")), "Paused")
        if "resolved" in event or (owner_wait and previous != indicator):
            require(resolved, "Stale or missing owner resolution")
        require(status != "owner" or indicator["evidence"] not in worker.get("resolved_owner_waits", ()),
                "Owner wait already resolved")
        if resolved and previous != indicator:
            worker.setdefault("resolved_owner_waits", []).append(previous["evidence"])
            if status != "owner" and worker.get("acceptance_yield_reason") == "owner":
                worker.pop("acceptance_yield_reason")
            if "handoff" in worker:
                worker["handoff"]["needs_turn"] = True
        if "resume_wait" in event:
            wait = event["resume_wait"]
            reason = worker.get("acceptance_yield_reason")
            require(controller and status == "working" and worker["phase"] == "local"
                    and reason in ("dependency", "scope", "pause") and isinstance(wait, dict)
                    and type(wait.get("request")) is int
                    and wait == {"reason": reason, "request": worker.get("request"),
                                 "evidence": worker.get("evidence")},
                    "Verify the current acceptance wait as controller")
            worker.pop("acceptance_yield_reason")
        worker.pop("yield_reason", None)
        worker["indicator"] = indicator
        if status != "working":
            worker.pop("acceptance_attempt", None)
    elif action == "criteria":
        record_criteria(worker, event, amend=True)
    elif action == "expect":
        step = event.get("step")
        handoff = worker.get("handoff")
        turn = field(event, "turn")
        delivered = field(event, "delivered") if "delivered" in event else None
        available = not state["paused"] and not handoff_waiting(worker)
        require(worker["phase"] == "local" and (available or delivered),
                "Only unpaused local work without a wait can be expected")
        require(type(step) is int, "Invalid handoff step")
        if "supersedes" in event:
            previous = field(event, "supersedes")
            require(available and not delivered and handoff and "delivered" not in handoff
                    and step == handoff["step"] and previous == handoff_turn(handoff)
                    and turn not in (previous, handoff["turn"]) and field(event, "newest_turn") == turn
                    and field(event, "evidence"), "Verify the replacement handoff turn")
            key = "recovery_turn" if handoff.get("recovery_attempted") else "turn"
            handoff[key] = turn
            handoff.pop("needs_turn", None)
        else:
            require(not handoff and step > worker.get("last_step", 0), "Open or stale handoff step")
            worker.update(handoff=dict(step=step, turn=turn), last_step=step)
            if delivered:
                worker["handoff"]["delivered"] = delivered
    elif action == "report":
        require("handoff" in worker, "No open handoff")
        evidence = field(event, "evidence")
        close_handoff(worker, event)
        worker["handoff_result"] = dict(step=event["step"], evidence=evidence)
    elif action == "recover":
        handoff = worker.get("handoff")
        step = event.get("step")
        require(handoff and type(step) is int and step == handoff["step"]
                and field(event, "turn") == handoff["turn"], "Stale handoff")
        require("delivered" not in handoff, "Only reconcile the delivered handoff")
        if "recovery_turn" in event:
            turn = field(event, "recovery_turn")
            require(handoff.get("recovery_attempted") and "recovery_turn" not in handoff
                    and turn != handoff["turn"], "No unbound recovery attempt")
            handoff["recovery_turn"] = turn
        else:
            require(worker["phase"] == "local" and not state["paused"] and not slot and not handoff_waiting(worker),
                    "Handoff is paused, waiting, or a slot is occupied")
            require(not handoff.get("needs_turn") and event.get("status") == "idle"
                    and field(event, "newest_turn") == handoff["turn"], "Verify the latest session turn is idle")
            require(not handoff.get("recovery_attempted"), "Recovery already attempted")
            worker["recovery_evidence"] = dict(step=step, evidence=field(event, "evidence"))
            handoff["recovery_attempted"] = True
    elif action == "request":
        require(request > worker.get("request", 0), "Stale request")
        require(not state["paused"] and worker["phase"] == "local", "Request already pending or paused")
        require("delivered" not in worker.get("handoff", {}), "Reconcile the delivered handoff before requesting")
        kind = field(event, "kind")
        require(kind in ("check", "release", "shared", "correction"), "Unknown operation kind")
        if kind == "correction":
            require("release" in worker and field(event, "corrects") == worker["release"]["revision"],
                    "Correction must identify the current release")
            key, value = correction_target(event)
            if key == "tree":
                check_git_id(value, event["corrects"])
            else:
                check_revision(releases(worker), value)
            worker["correction"] = {"corrects": event["corrects"], key: value,
                                    "decision": field(event, "decision")}
        elif kind == "release":
            require("release" not in worker, "Already deployed")
        close_handoff(worker, event)
        if "release" in worker:
            worker["post_release"] = True
        if worker.get("indicator", {}).get("status") == "working":
            worker.pop("indicator")
        worker.pop("acceptance_yield_reason", None)
        worker.pop("yield_reason", None)
        worker.update(phase="waiting", request=request, kind=kind, operation=field(event, "operation"),
                      target=field(event, "target"))
        if slot and "series" in slot and not owns:
            slot["series_competitor"] = True
    elif action == "withdraw":
        require(worker["phase"] == "waiting", "No pending request")
        worker.pop("correction", None)
        worker["phase"] = "local"
    elif action == "grant":
        require(not state["paused"] and not slot and worker["phase"] == "waiting",
                "Paused, slot occupied or request missing")
        state["slot"] = {"issue": issue, "worker": session, "kind": worker["kind"], "operation": worker["operation"],
                         "target": worker["target"], "grant": str(uuid.uuid4()),
                         "expires": now + 28800, "in_flight": False, "used": False}
        if "series" in event:
            plan = series_plan(event, state, worker)
            state["slot"].update(series=plan, series_decision_at=state["decision_at"],
                                 expires=now + plan["seconds"])
        if worker["kind"] == "correction":
            state["slot"].update(worker["correction"])
        worker["phase"] = "holding"
    elif action in ("begin", "pin", "recover_deploy", "abort_release", "settle", "renew", "yield", "done"):
        if owns:
            require(slot["grant"] == field(event, "grant"), "Stale grant")
            if slot.get("aborted"):
                require(action == "yield" and not event.keys() & {"release", "no_effect_proof"},
                        "Yield the aborted release without a receipt")
        else:
            require(action == "done" and worker["phase"] == "local" and "grant" not in event,
                    "No matching slot")
        if action == "begin":
            if "series" in slot:
                series_open(state, worker, slot)
            if slot["kind"] == "correction":
                require(correction_target(event) == correction_target(slot), "Wrong correction target")
            require(not state["paused"] and slot["expires"] > now and not slot["in_flight"]
                    and slot.get("used") is False and "release" not in slot
                    and slot["target"] == field(event, "target")
                    and slot["operation"] == field(event, "operation"), "Cannot start operation")
            slot.update(in_flight=True, used=True)
        elif action in ("pin", "recover_deploy"):
            require(not state["paused"] and slot["in_flight"] and slot["used"] is True
                    and slot["kind"] == "correction" and "release" not in slot and not slot.get("pending")
                    and field(event, "tree") == slot.get("tree"), "Cannot pin this merge")
            revision = field(event, "revision")
            proof = field(event, "evidence")
            check_git_id(revision, slot["tree"])
            require(revision.casefold() != slot["tree"].casefold(), "Expected the merged commit ID")
            check_revision(releases(worker), revision)
            if action == "pin":
                require(slot["expires"] > now and "revision" not in slot, "Cannot pin this merge")
            else:
                require(slot["expires"] <= now and slot["target"] == field(event, "target")
                        and slot["corrects"] == field(event, "corrects") == worker["release"]["revision"]
                        and slot.get("revision", revision) == revision and slot.get("merge_proof", proof) == proof,
                        "Wrong or unexpired merge")
                # Rotate only for deployment. The merge already consumed begin.
                live, idle = field(event, "no_deploy_proof"), field(event, "idle_proof")
                proofs = slot.get("recovery_proofs", [])
                require(event.get("deployment") == "NOT_DEPLOYED" and event.get("operation_state") == "IDLE"
                        and len({proof, live, idle}) == 3
                        and {live, idle}.isdisjoint(proofs),
                        "Verify deployment and queued or active operations again")
                slot.update(operation="deploy", grant=str(uuid.uuid4()), expires=now + 28800,
                            recovery_proofs=proofs + [live, idle])
            slot.update(revision=revision, merge_proof=proof)
        elif action == "abort_release":
            abort_release(state, worker, slot, event)
        elif action == "settle":
            require(slot["in_flight"], "No operation in flight")
            worker["evidence"] = field(event, "evidence")
            if slot["kind"] in ("release", "correction"):
                if "release" in event:
                    require("no_effect_proof" not in event, "Conflicting outcome")
                    release = event["release"]
                    track_release(slot, release)
                    if slot["kind"] == "correction":
                        require(release["revision"] == slot.get("revision"), "Unpinned or wrong revision")
                        sent = sent_ids(release)
                        require(all(sent.isdisjoint(sent_ids(old)) for old in releases(worker)),
                                "Receipt belongs to an earlier release")
                else:
                    require("release" not in slot and "merge_proof" not in slot, "Effect already recorded")
                    worker["no_effect_proof"] = field(event, "no_effect_proof")
            else:
                require("release" not in event, "Release outside granted scope")
            slot["in_flight"] = bool(slot.get("pending"))
        elif action == "renew":
            require("series" not in slot, "A series cannot be renewed")
            require(not state["paused"] and not slot["in_flight"], "Reconcile before renewal")
            require("release" not in slot, "Already deployed")
            slot.update(grant=str(uuid.uuid4()), expires=now + 28800, used=False)
        else:
            require(not owns or not slot["in_flight"], "Reconcile before handoff")
            if action == "done" and owns and "series" in slot:
                require(slot.get("series_complete") and slot["expires"] > now,
                        "Yield an unfinished or expired series")
                series_open(state, worker, slot)
            if action == "yield" and "owner_wait" in event:
                require(field(event, "owner_wait") not in worker.get("resolved_owner_waits", ()),
                        "Owner wait already resolved. Verify the safe stop before retrying YIELD without that wait")
            worker["evidence"] = field(event, "evidence")
            if owns and slot["kind"] == "correction":
                require(action != "done" or "release" in slot, "Correction not verified")
                if "release" in slot:
                    worker.setdefault("previous_releases", []).append(worker["release"])
                worker.pop("correction")
            if owns and "release" in slot:
                worker["release"] = slot["release"]
            acceptance_handoff(state, worker, slot if owns else None, event)
            if action == "done":
                require("owner_wait" not in event, "Cannot finish with an open owner wait")
                indicator = worker.get("indicator", {})
                require(indicator.get("status") != "owner" or event.get("resolved") == indicator["evidence"],
                        "Resolve owner wait before finishing")
                if worker["release_required"] or "release" in worker or "release" in event:
                    require("release" in worker and worker["release"] == event.get("release"),
                            "Receipt or release mismatch")
                if not state["paused"]:
                    facts = event.get("facts")
                    rows = report_signals([dict(facts, id=worker["claim"])]) if isinstance(facts, dict) else []
                    observation = rows[0] if rows else {"id": worker["claim"]}
                    if "release" in worker:
                        observation["corrections"] = len(worker.get("previous_releases", []))
                    if len(observation) > 1:
                        state["observations"] = state.get("observations", [])[-2:] + [observation]
                worker.pop("post_release", None)
                worker.pop("yield_reason", None)
                worker.pop("indicator", None)
                worker.pop("resolved_owner_waits", None)
                close_handoff(worker, event)
                worker["phase"] = "done"
            else:
                worker["phase"] = "local"
                previous = worker.get("indicator", {})
                if "owner_wait" in event:
                    question = event["owner_wait"]
                    owner = previous.get("status") == "owner"
                    if "resolved" in event or (owner and previous["evidence"] != question):
                        require(not state["paused"] and owner and event.get("resolved") == previous["evidence"],
                                "Stale, paused or missing owner resolution")
                        if question != previous["evidence"]:
                            worker.setdefault("resolved_owner_waits", []).append(previous["evidence"])
                    worker["indicator"] = {"status": "owner", "evidence": question}
                elif previous.get("status") == "working":
                    worker.pop("indicator")
            if owns:
                state["slot"] = None
    else:
        raise ValueError("Unknown action")
    return state


def profile(event, directory):
    project = field(event, "project")
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", project), "Invalid project key")
    global_path = directory / "settings.json"
    local_path = directory / "projects" / (project + ".json")
    local = json.loads(local_path.read_text(encoding="utf-8-sig"))
    require(local["project"] == project and local["schema"] == 1, "Wrong project or schema")
    require(local["plugin_major"] == int(VERSION.split(".")[0]), "Upgrade requires approval")
    layers = []
    if global_path.exists():
        layers.append(json.loads(global_path.read_text(encoding="utf-8-sig")))
    layers.extend([local.get("settings", {}), event.get("task", {})])
    return {"settings": settings(layers), "source": field(local, "source"),
            "roles": local["roles"], "schedules": local["schedules"],
            "policy": local.get("policy", [])}


def claim_alert(db, event, roles):
    """Serialize alert decisions without advancing the work queue."""
    actor = field(event, "actor")
    require(actor in (roles["controller"], roles["supervisor"]), "Wrong alert role")
    project = field(event, "project")
    incidents = event.get("incident")
    if isinstance(incidents, dict):
        # Claim each cause in this transaction even if the other role only sees a subset.
        require(incidents and all(identifier(k) and identifier(v) and v.startswith(f"{project}:stalled:")
                                  for k, v in incidents.items()), "Invalid progress incidents")
        claims = {k: claim_alert(db, dict(event, incident=v), roles) for k, v in incidents.items()}
        return {"notify": any(item["notify"] for item in claims.values()), "claims": claims}
    incident = field(event, "incident")
    # A shared outage can surface first on a ticket or on the project schedule.
    _, kind, anchor = incident.split(":", 2)
    require(identifier(kind) and identifier(anchor), "Invalid incident")
    key = project, f"{project}:{kind}:{anchor}" if kind == "missed-window" else incident
    turn = field(event, "turn")
    if actor == roles["supervisor"] and not any(identifier(event.get(k)) for k in ("omission", "risk")):
        return {"notify": False}
    db.execute("CREATE TABLE IF NOT EXISTS alerts(project TEXT, incident TEXT, turn TEXT, "
               "PRIMARY KEY(project, incident))")
    if "failed_turn" in event:
        failed = field(event, "failed_turn")
        require(turn != failed and identifier(event.get("omission")), "Verify failed turn")
        change = db.execute("UPDATE alerts SET turn=? WHERE project=? AND incident=? AND turn=?",
                            (turn, *key, failed))
    else:
        change = db.execute("INSERT OR IGNORE INTO alerts VALUES (?,?,?)", (*key, turn))
    owner = db.execute("SELECT turn FROM alerts WHERE project=? AND incident=?", key).fetchone()
    return {"notify": change.rowcount == 1, "turn": owner[0] if owner else None}


def check_handoffs(state, event, result, indicators):
    observations = event.get("handoff_observations", {})
    require(isinstance(observations, dict) and all(
        identifier(session) and isinstance(item, dict) and type(item.get("step")) is int
        and item["step"] > 0 and identifier(item.get("turn")) and identifier(item.get("evidence"))
        and identifier(item.get("newest_turn"))
        and item.get("status") in ("idle", "active", "unknown")
        for session, item in observations.items()
    ), "Invalid observed handoff")
    if not state:
        return
    generation = event.get("generation")
    fresh = type(generation) is int and generation == state["generation"]
    rechecks, missing, escalations = {}, [], []
    for worker in state["workers"].values():
        handoff = worker.get("handoff")
        if not handoff:
            continue
        session = worker["worker"]
        attempted = handoff.get("recovery_attempted", False)
        turn = handoff_turn(handoff)
        rechecks[session] = dict(step=handoff["step"], turn=turn)
        if attempted:
            rechecks[session]["recovery_attempted"] = True
        if handoff.get("needs_turn"):
            rechecks[session]["needs_turn"] = True
        if "delivered" in handoff:
            rechecks[session]["reconciliation_only"] = True
            continue
        seen = observations.get(session, {})
        if (fresh and not state["paused"] and not handoff_waiting(worker) and not handoff.get("needs_turn")
                and not observed_wait(worker, event.get("progress", {}))
                and seen.get("status") == "idle" and seen["step"] == handoff["step"]
                and seen["turn"] == seen["newest_turn"] == turn
                and indicators[session] in ("?", INDICATOR_MARKS["working"])):
            (escalations if attempted else missing).append(session)
            indicators[session] = STOPPED_MARK
    if rechecks:
        result["handoff_rechecks"] = rechecks
    if missing:
        result["deferred_handoff_results" if state["slot"] else "missing_handoff_results"] = sorted(missing)
    if escalations:
        result["handoff_escalations"] = sorted(escalations)


def queue_signals(state, now):
    if not state:
        return []
    slot = state["slot"]
    if slot:
        if slot["expires"] <= now:
            return ["expired_in_flight" if slot["in_flight"] else "grant_expired"]
    if not state["paused"]:
        pending = [w for w in state["workers"].values() if w["phase"] != "done"]
        if not slot and any(w["phase"] == "waiting" and not handoff_waiting(w) for w in pending):
            return ["waiting_with_free_slot"]
        if not slot and all(handoff_waiting(w) for w in pending):
            return ["check_next_plan"]
        return ["verify_progress"]
    return []


def queue_indicators(state, now):
    indicators = {}
    if not state:
        return indicators
    slot = state["slot"]
    for worker in state["workers"].values():
        session = worker.get("worker")
        if not session or worker["phase"] == "done":
            continue
        status = worker.get("indicator", {}).get("status")
        if status in ("owner", "dependency", "deferred"):
            mark = INDICATOR_MARKS[status]
        elif slot and session == slot["worker"]:
            mark = "?"
        elif (worker["phase"] == "waiting" or worker.get("yield_reason") == "dependency"
              or worker.get("acceptance_yield_reason") == "dependency"):
            mark = INDICATOR_MARKS["dependency"]
        else:
            mark = INDICATOR_MARKS.get(status, "?")
        indicators[session] = mark
    return indicators


USAGE_TOKENS = ("cached_input", "uncached_input", "output")
USAGE_METRICS = (*USAGE_TOKENS, "compactions", "tool_calls", "service_messages")


def delegated_usage(facts, saved=None):
    """Keep only attributed measurements that can be reconciled in a later check."""
    usage = {"invalid": True}
    if not isinstance(facts, dict):
        return usage
    leader, expected, operations = (facts.get(key) for key in ("leader", "expected", "operations"))
    if (not identifier(leader) or not isinstance(expected, list) or not all(map(identifier, expected))
            or len(set(expected)) != len(expected) or leader not in expected or not isinstance(operations, list)):
        return usage
    expected = sorted(expected)
    if saved and (saved.get("leader"), saved.get("expected")) != (leader, expected):
        return usage
    measurements = {member: dict(values) for member, values in (saved or {}).get("measurements", {}).items()}
    conflicts = set((saved or {}).get("conflicts", []))
    invalid = bool((saved or {}).get("invalid"))
    for row in operations:
        if not isinstance(row, dict) or row.get("id") not in expected or row.get("scope") not in ("inclusive", "exclusive"):
            invalid = True
            continue
        if row["scope"] == "inclusive":
            continue
        measured = {key: row[key] for key in USAGE_METRICS if type(row.get(key)) is int and row[key] >= 0}
        prior = measurements.setdefault(row["id"], {})
        if any(prior[key] != measured[key] for key in prior.keys() & measured.keys()):
            conflicts.add(row["id"])
        prior.update(measured)
    return dict(leader=leader, expected=expected, measurements=measurements, conflicts=sorted(conflicts), invalid=invalid)


def report_signals(records):
    if not isinstance(records, list) or len(records) > 3:
        return []
    by_id = {}
    for record in records:
        if isinstance(record, dict) and identifier(record.get("id")):
            by_id.setdefault(record["id"], []).append(record)

    seen = {}
    observations = []
    for operation, copies in by_id.items():
        record = copies[0]
        if record.get("paused") is not False or record.get("accepted", True) is not True:
            continue
        if len({json.dumps(copy, sort_keys=True) for copy in copies}) != 1:
            if any("usage" in copy for copy in copies):
                observations.append(dict(id=operation, usage={"invalid": True}))
            continue
        result = {}
        kind, revision, inputs = (record.get(key) for key in ("kind", "revision", "inputs"))
        justified = record.get("justified")
        scope = (record.get("method"), record.get("target")) if kind == "call" else ()
        if (kind in ("request", "test", "review", "call") and identifier(revision) and identifier(inputs)
                and all(map(identifier, scope)) and type(justified) is bool):
            fingerprint = kind, revision, inputs, scope
            original = seen.setdefault(fingerprint, operation)
            if original != operation and not justified:
                result.update(repeated=kind, original=original)
        eligible, started, done = (record.get(key) for key in
                                   ("eligible_since_ms", "started_at_ms", "done_at_ms"))
        if type(eligible) is type(started) is int and 0 <= eligible <= started:
            result["idle_ms"] = started - eligible
        if type(done) is type(started) is int and 0 <= done <= started:
            result["done_to_start_ms"] = started - done
            if "idle_ms" in result:
                result["eligible_handoff_ms"] = started - max(done, eligible)
        for key in ("manual_interventions", "service_messages", "service_chars"):
            if type(record.get(key)) is int and record[key] >= 0:
                result[key] = record[key]
        if record.get("difficulty") in WORKER_ROLES:
            result["difficulty"] = record["difficulty"]
        model, tokens = record.get("model"), record.get("tokens")
        if "usage" in record and record.get("accepted") is True:
            result["usage"] = delegated_usage(record["usage"])
        elif (record.get("accepted") is True and identifier(model) and re.fullmatch(r"[\w./:-]+", model)
                and isinstance(tokens, dict)):
            measured = {key: tokens[key] for key in ("cached_input", "uncached_input", "output")
                        if type(tokens.get(key)) is int and tokens[key] >= 0}
            if measured:
                result.update(model=model, tokens=measured)
        if result:
            observations.append(dict(result, id=operation))
    return observations


def supervisor_observations(saved, facts):
    rows = {row["id"]: row for row in saved}
    for row in report_signals(facts):
        previous = rows.get(row["id"], {})
        usage = row.pop("usage", None)
        if usage is not None and "usage" in previous:
            operations = [dict(values, id=member, scope="exclusive")
                          for member, values in usage.get("measurements", {}).items()]
            merged = delegated_usage(dict(usage, operations=operations), previous["usage"])
            merged["invalid"] = merged["invalid"] or usage["invalid"]
            merged["conflicts"] = sorted(set(merged.get("conflicts", [])) | set(usage.get("conflicts", [])))
            usage = merged
        if usage is not None:
            previous = dict(previous, usage=usage, id=row["id"])
            rows[row["id"]] = previous
        if any(previous[key] != row[key] for key in previous.keys() & row.keys() - {"tokens"}):
            continue
        if "tokens" in previous and "tokens" in row:
            old, new = previous["tokens"], row["tokens"]
            if any(old[key] != new[key] for key in old.keys() & new.keys()):
                continue
            row["tokens"] = old | new
        rows[row["id"]] = previous | row
    observations = []
    for row in rows.values():
        if "usage" in row:
            usage = row["usage"]
            row = {key: value for key, value in row.items() if key not in ("model", "tokens", "usage")}
            measured = usage.get("measurements", {})
            expected = usage.get("expected", [])
            missing = [key for key in expected if not set(USAGE_TOKENS) <= measured.get(key, {}).keys()]
            complete = bool(expected) and not (missing or usage.get("conflicts") or usage["invalid"])
            summary = {"complete": complete}
            if missing:
                summary["missing"] = missing
            if usage.get("conflicts"):
                summary["conflicts"] = usage["conflicts"]
            if usage["invalid"]:
                summary["invalid"] = True
            if complete:
                summary["totals"] = {key: sum(measured[member][key] for member in expected)
                                     for key in USAGE_METRICS if all(key in measured[member] for member in expected)}
            row["usage"] = summary
        observations.append(row)
    return observations


def active_grant(slot, now):
    return (slot and slot["expires"] > now and slot["used"] is True and slot["in_flight"] is True
            and "release" not in slot and not slot.get("pending"))


def grant_identity(event, host_actor):
    expected = {key: field(event, key) for key in
                ("project", "issue", "worker", "claim", "grant", "operation", "target")}
    expires = event.get("expires")
    require(type(expires) is int, "Missing or invalid expiry")
    require(host_actor is None or expected["worker"] == host_actor, "Wrong host session")
    return dict(expected, expires=expires)


def matching_grant(state, configured, expected):
    require(state and state.get("schema") == state_schema(state), "Missing or unsupported project state")
    require(state["roles"] == configured["roles"] and state["source"] == configured["source"],
            "Profile mismatch")
    assignment = state["workers"].get(expected["issue"], {})
    slot = state["slot"]
    require(assignment.get("phase") == "holding" and assignment.get("claim") == expected["claim"]
            and assignment.get("worker") == expected["worker"] and slot
            and all(slot.get(key) == expected[key] for key in
                    ("issue", "worker", "grant", "operation", "target", "expires")),
            "No matching active grant")
    return assignment, slot


def verify_grant(event, path, host_actor):
    expected = grant_identity(event, host_actor)
    project = expected["project"]
    configured = profile(event, path.parent)
    state = run({"action": "status", "project": project}, path).get(project)
    worker, slot = matching_grant(state, configured, expected)
    require(not state["paused"] and not handoff_waiting(worker) and active_grant(slot, int(time.time())), "No matching active grant")
    require("series" not in slot, "Series requires a fresh step authorization")
    return expected


def series_receipts(db, project, grant):
    return [dict(step=step, evidence=evidence, reconciliation=reconciliation)
            for step, evidence, reconciliation in db.execute(
                "SELECT step, evidence, reconciliation FROM series_steps "
                "WHERE project=? AND grant_id=? ORDER BY rowid", (project, grant)
            )]


def series_step(db, event, state, configured, host_actor, now):
    expected = grant_identity(event, host_actor)
    require(host_actor == expected["worker"], "Verified host identity required for a series")
    worker, slot = matching_grant(state, configured, expected)
    require("series" in slot and slot["in_flight"], "No series in flight")
    project, grant = expected["project"], expected["grant"]
    step = field(event, "step")
    receipts = series_receipts(db, project, grant)
    last = receipts[-1] if receipts else None
    if event["action"] == "series_finish":
        evidence = field(event, "evidence")
        require(last and last["step"] == step and last["evidence"] in (None, evidence),
                "No matching series start or evidence changed")
        db.execute("UPDATE series_steps SET evidence=? WHERE project=? AND grant_id=? AND step=?",
                   (evidence, project, grant, step))
        return dict(expected, step=step, recorded=True)
    require(active_grant(slot, now), "Series grant expired")
    series_open(state, worker, slot)
    require_series_policy(slot, configured)
    require(not last or last["evidence"], "Unconfirmed series step. Reconcile before continuing")
    steps = slot["series"]["steps"]
    require(len(receipts) < len(steps) and steps[len(receipts)] == step, "Wrong next series step")
    db.execute("INSERT INTO series_steps(project, grant_id, step) VALUES (?,?,?)", (project, grant, step))
    return dict(expected, step=step, start=True)


def series_settlement(db, event, slot):
    project, grant = event["project"], slot["grant"]
    receipts = series_receipts(db, project, grant)
    step = receipts[-1]["step"] if receipts else None
    require("series_step" in event and event["series_step"] == step, "Stale or missing series settlement step")
    unconfirmed = receipts and receipts[-1]["evidence"] is None
    if unconfirmed:
        db.execute("UPDATE series_steps SET reconciliation=? WHERE project=? AND grant_id=? AND step=?",
                   (field(event, "reconciliation"), project, grant, step))
    else:
        require("reconciliation" not in event, "No unconfirmed series step")
    slot["series_complete"] = bool(not unconfirmed and len(receipts) == len(slot["series"]["steps"]))


def policy_digest(policy):
    return hashlib.sha256(json.dumps(policy, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def require_series_policy(slot, configured):
    require(policy_digest(configured["policy"]) == slot["series_policy_digest"], "Series policy changed")


def worker_context(event, path, host_actor):
    identity = {key: field(event, key) for key in ("project", "issue", "worker", "claim")}
    project, session = identity["project"], identity["worker"]
    configured = profile(event if event["action"] == "worker_view" else {"project": project}, path.parent)
    state = run({"action": "status", "project": project}, path).get(project)
    require(state and state.get("schema") == state_schema(state), "Missing or unsupported project state")
    require(state["roles"] == configured["roles"] and state["source"] == configured["source"], "Profile mismatch")
    controller = configured["roles"]["controller"]
    require(host_actor is None or host_actor in (session, controller), "Wrong host session")
    identity["issue"] = identity["issue"].casefold()
    worker = state["workers"].get(identity["issue"], {})
    require(worker.get("worker") == session and worker.get("claim") == identity["claim"], "No matching assignment")
    slot = state["slot"]
    owns = slot and slot["worker"] == session and slot["issue"] == identity["issue"]
    receipts = None
    if owns and "series" in slot and (event["action"] == "worker_view" or event.get("event") == "DONE"):
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            receipts = series_receipts(db, project, slot["grant"])
        finally:
            db.close()
    grant_message = event["action"] == "message" and event.get("event") == "GRANT"
    if grant_message or (event["action"] == "worker_view" and "grant" in event):
        require(owns and not state["paused"] and not handoff_waiting(worker) and worker["phase"] == "holding"
                and active_grant(slot, int(time.time())), "No matching active grant")
        if not grant_message:
            require(slot["grant"] == field(event, "grant"), "Stale grant")
        if "series" in slot:
            require_series_policy(slot, configured)
            series_open(state, worker, slot)
    if event["action"] == "message":
        if receipts is not None:
            require_series_policy(slot, configured)
            if slot["in_flight"]:
                slot["series_complete"] = (len(receipts) == len(slot["series"]["steps"])
                                           and all(entry["evidence"] for entry in receipts))
        return format_message(event, identity, state, worker, slot if owns else None, controller, host_actor)

    policy = configured["policy"]
    digest = policy_digest(policy)
    assignment = {key: value for key, value in worker.items()
                  if key not in ("claim", "worker", "completions", "previous_releases", "aborted_releases",
                                 "resolved_owner_waits", "acceptance_attempt")}
    result = dict(identity, controller=controller, generation=state["generation"], paused=state["paused"],
                  decision=state.get("decision"), source=configured["source"], settings=configured["settings"],
                  assignment=assignment, slot=slot if owns else None, policy_digest=digest)
    if receipts is not None:
        result["series_receipts"] = receipts
    if digest != event.get("policy_digest"):
        result["policy"] = policy
    return result


def message_facts(facts):
    require(isinstance(facts, dict), "Invalid completion facts")
    keys = ("accepted", "paused", "kind", "revision", "inputs", "justified", "method", "target",
            "eligible_since_ms", "started_at_ms", "done_at_ms", "manual_interventions", "service_messages",
            "service_chars", "difficulty", "model")
    result = {key: facts[key] for key in keys if type(facts.get(key)) in (bool, int) or identifier(facts.get(key))}
    tokens = facts.get("tokens")
    if isinstance(tokens, dict):
        result["tokens"] = {key: tokens[key] for key in USAGE_TOKENS if type(tokens.get(key)) is int}
    if "usage" in facts:
        usage = facts["usage"]
        allowed = {}
        if isinstance(usage, dict):
            if identifier(usage.get("leader")):
                allowed["leader"] = usage["leader"]
            if isinstance(usage.get("expected"), list) and all(map(identifier, usage["expected"])):
                allowed["expected"] = usage["expected"]
            if isinstance(usage.get("operations"), list):
                allowed["operations"] = [
                    {key: row[key] for key in ("id", "scope", *USAGE_METRICS)
                     if (identifier(row.get(key)) if key in ("id", "scope") else type(row.get(key)) is int)}
                    if isinstance(row, dict) else {} for row in usage["operations"]
                ]
        result["usage"] = allowed
    return result


def validate_in_flight_message(state, worker, slot, event, now):
    settlement = {key: event[key] for key in ("issue", "claim", "worker", "actor", "grant", "evidence")
                  if key in event}
    if slot["kind"] in ("release", "correction"):
        settlement.update({key: event[key] for key in ("release", "no_effect_proof") if key in event})
    else:
        require("no_effect_proof" not in event and ("release" not in event or
                (event["action"] == "done" and event["release"] == worker.get("release"))),
                "Release outside granted scope")
    # Validate the actual evidence against this snapshot. No queue write or permission follows.
    transition(state, dict(settlement, action="settle"), now)
    if not slot["in_flight"]:
        transition(state, event, now)
        return
    require(event["action"] == "yield", "Release delivery still pending")
    if "owner_wait" in event:
        wait = event["owner_wait"]
        require(wait not in worker.get("resolved_owner_waits", ()), "Owner wait already resolved")
        indicator = worker.get("indicator", {})
        owner = indicator.get("status") == "owner"
        if "resolved" in event or (owner and indicator["evidence"] != wait):
            require(not state["paused"] and owner and event.get("resolved") == indicator["evidence"],
                    "Stale, paused or missing owner resolution")
    acceptance_handoff(state, worker, slot, event)


def format_message(event, identity, state, worker, slot, controller, host_actor):
    kinds = {
        "REQUEST": {"request", "kind", "operation", "target", "authority", "stop_condition",
                    "step", "corrects", "revision", "tree", "decision"},
        "GRANT": {"authority", "stop_condition"},
        "YIELD": {"request", "grant", "evidence", "next_condition", "spec", "revision", "criterion_evidence",
                  "yield_reason", "conditions", "owner_wait", "resolved", "release", "no_effect_proof"},
        "DONE": {"request", "grant", "evidence", "step", "spec", "revision", "criterion_evidence", "release", "resolved",
                 "no_effect_proof", "facts"},
    }
    kind = field(event, "event")
    require(kind in kinds, "Unsupported message event")
    require(type(event.get("generation")) is int and event["generation"] == state["generation"], "Read state again")
    details = event.get("details")
    require(isinstance(details, dict) and details.keys() <= kinds[kind], "Invalid message details")
    data = dict(details)
    for key in data.keys() - {"step", "request", "criterion_evidence", "release", "facts"}:
        field(data, key)
    if "release" in data:
        release = data["release"]
        require(isinstance(release, dict) and release.keys() <=
                {"revision", "deployed", "verified", "proof", "required", "skip_reason", "receipts"},
                "Invalid release evidence")
        receipts = release.get("receipts", [])
        require(isinstance(receipts, list) and all(
            isinstance(item, dict) and item.keys() <=
            {"destination", "revision", "result", "message_id", "attempt", "reconciliation"}
            for item in receipts
        ), "Invalid release receipt")
    if "facts" in data:
        data["facts"] = message_facts(data["facts"])
    now = int(time.time())
    if kind in ("REQUEST", "GRANT"):
        field(data, "authority")
        field(data, "stop_condition")
    if kind == "YIELD":
        field(data, "next_condition")
    if kind == "GRANT":
        require(host_actor is None or host_actor == controller, "Only the controller can format a grant")
        data.update(grant=slot["grant"], expires=slot["expires"], request=worker["request"])
        if event.get("signal") is not True:
            data.update({key: slot[key] for key in ("kind", "operation", "target", "corrects",
                                                    "revision", "tree", "decision", "series") if key in slot})
    else:
        if kind in ("YIELD", "DONE") and "request" in worker:
            require(type(data.get("request")) is int and data["request"] == worker["request"],
                    "Stale or missing request")
        proposed = dict(identity, **data, action=kind.casefold(), actor=controller)
        if kind in ("YIELD", "DONE") and slot and slot["in_flight"]:
            validate_in_flight_message(state, worker, slot, proposed, now)
        else:
            if "step" in data and "handoff" not in worker:
                require(worker["phase"] == "local"
                        and (kind == "DONE" or (not state["paused"] and not handoff_waiting(worker)))
                        and type(data["step"]) is int and data["step"] > worker.get("last_step", 0),
                        "Stale step or unavailable handoff")
                # The receiver still registers the verified expect before acting on this callback.
                proposed.pop("step")
            transition(state, proposed, now)
        if kind == "YIELD":
            require("yield_reason" in data or "owner_wait" in data,
                    "Supply a verified yield_reason or owner_wait before sending YIELD")
    payload = dict(identity, **data, event=kind, generation=state["generation"])
    return {"message": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))}


def queue_review(state, now):
    review = {"indicators": queue_indicators(state, now)}
    signals = queue_signals(state, now)
    if signals:
        review["signals"] = signals
    return review


def observed_wait(worker, facts):
    seen = facts.get("workers", {}).get(worker["claim"], {})
    if identifier(seen.get("evidence")):
        if seen.get("status") == "dependency" and identifier(seen.get("resume")):
            return INDICATOR_MARKS["dependency"]
        if seen.get("status") == "deferred" and worker["phase"] != "holding":
            return INDICATOR_MARKS["deferred"]


def observed_mark(worker, event, result, facts):
    session, claim = worker["worker"], worker["claim"]
    hint = result["indicators"][session]
    if hint == STOPPED_MARK:
        return STOPPED_MARK
    if hint == INDICATOR_MARKS["owner"]:
        wait = event.get("owner_waits", {}).get(session, {})
        if facts and wait == dict(claim=claim, evidence=worker.get("indicator", {}).get("evidence")):
            return hint
        return "?"

    seen = facts.get("workers", {}).get(claim, {})
    status = seen.get("status") if identifier(seen.get("evidence")) else None
    if status == "blocked":
        return STOPPED_MARK
    handoff = result.get("handoff_rechecks", {}).get(session)
    if handoff and (not handoff["turn"] or handoff.get("needs_turn") or handoff.get("reconciliation_only")):
        return "?"
    wait = observed_wait(worker, facts)
    if wait:
        return wait
    if handoff:
        obs = event.get("handoff_observations", {}).get(session, {})
        if (obs.get("step") != handoff["step"] or obs.get("turn") != handoff["turn"]
                or obs.get("newest_turn") != handoff["turn"] or obs.get("status") != "active"):
            return "?"
        if facts:
            status = "working"
    if status == "working" and not handoff_waiting(worker):
        return INDICATOR_MARKS["working"]
    return "?"


def check_progress(state, event, result, fresh):
    """Classify a snapshot. Only the host can verify evidence or authorize an action."""
    supplied = event.get("progress", {})
    facts = supplied if fresh else {}
    plan = facts.get("plan") if identifier(facts.get("evidence")) else None
    paused = state["paused"] or plan == "paused"
    critical = identifier(facts.get("critical"))
    question = identifier(facts.get("question"))
    marks = result["indicators"]
    gaps = {}
    for worker in state["workers"].values():
        if worker["phase"] == "done":
            continue
        session = worker.get("worker")
        mark = observed_mark(worker, event, result, facts) if session else "?"
        if session and (mark != "?" or marks[session] == INDICATOR_MARKS["working"]):
            marks[session] = mark
        if mark in ("?", STOPPED_MARK):
            # Progress on a different assignment must not hide this gap.
            claim = worker["claim"]
            progress = facts.get("workers", {}).get(claim, {}).get("last_result")
            gaps[claim] = [worker.get("handoff_result"), worker.get("evidence"), worker.get("last_step"),
                           progress if identifier(progress) else None]

    signals = result.get("signals", [])
    expired = any(s in signals for s in ("grant_expired", "expired_in_flight"))
    action = "reconcile"
    if critical or result.get("handoff_escalations"):
        action = "escalate"
    elif not expired and not result.get("owner_rechecks") and not (paused and state["slot"]):
        if paused:
            action = "paused"
        elif plan == "ready" or (plan == "waiting" and "waiting_with_free_slot" in signals):
            action = "continue"
        elif not gaps and plan == "complete" and not (marks or question):
            action = "complete"
        elif not gaps and plan == "waiting" and identifier(facts.get("wake")):
            action = "wait"

    decision = {"action": action, "unverified": sorted(gaps)}
    active = INDICATOR_MARKS["working"] in marks.values()
    if action in ("reconcile", "escalate") or (action == "continue" and (gaps or not active)):
        # Reuse the same result across ticks. Never count retries in the same host turn.
        previous = supplied.get("previous", {})
        actor = state["roles"][event["role"]]
        turn = supplied.get("turn")
        if not gaps:
            outcomes = {w["claim"]: [w["phase"], w.get("handoff_result"), w.get("evidence")]
                        for w in state["workers"].values()}
            gaps["plan"] = [facts.get("evidence"), outcomes]
        keys = {claim: policy_digest([state.get("decision_at"), claim, value]) for claim, value in gaps.items()}
        due = set()
        if identifier(turn):
            if (previous.get("actor") == actor and identifier(previous.get("turn")) and previous["turn"] != turn):
                due.update(set(keys.values()).intersection(previous.get("anchors", ())))
            decision["checkpoint"] = dict(actor=actor, turn=turn, anchors=sorted(keys.values()))
        if critical:
            decision["incident"] = f'{event["project"]}:stalled:{policy_digest(facts["critical"])}'
        else:
            for worker in state["workers"].values():
                if worker.get("worker") in result.get("handoff_escalations", ()):
                    due.add(keys[worker["claim"]])
            if due:
                decision["action"] = "escalate"
                decision["incident"] = {claim: f'{event["project"]}:stalled:{key}'
                                        for claim, key in keys.items() if key in due}

    if question:
        mark = INDICATOR_MARKS["owner"]
    elif decision["action"] == "escalate" or expired or STOPPED_MARK in marks.values():
        mark = STOPPED_MARK
    elif paused:
        mark = INDICATOR_MARKS["deferred"]
    elif action == "reconcile" or decision["unverified"]:
        mark = "?"
    elif active:
        mark = INDICATOR_MARKS["working"]
    else:
        mark = {"wait": INDICATOR_MARKS["dependency"], "complete": ""}.get(action, "?")
    decision["controller_mark"] = mark
    return decision


def idle_check(event, state, result, now):
    """Reuse an externally verified idle interval, never a queue generation alone."""
    watch = event.get("watch")
    if (not isinstance(watch, dict) or state["slot"] is not None
            or any(w["phase"] != "done" for w in state["workers"].values())
            or event.keys() & {"before_pause", "report_facts", "owner_waits", "handoff_observations", "progress"}
            or any(event.get("marks", {}).values())
            or result.get("signals", []) not in ([], ["check_next_plan"])):
        return result

    profile = result["profile"]
    schedules = profile["schedules"]
    observed, wake, cutoff = (watch.get(key) for key in ("observed_at", "next_wake", "review_by"))
    if (not isinstance(schedules, dict) or not identifier(watch.get("clear")) or not identifier(watch.get("schedule"))
            or watch["schedule"] != schedules.get("controller") or not identifier(schedules.get("supervisor"))
            or schedules["supervisor"] == schedules["controller"]
            or watch.get("controller") != profile["roles"]["controller"]
            or not all(type(t) is int for t in (observed, wake, cutoff))
            or not now - 60 <= observed <= now < wake <= cutoff):
        return result

    # A routine wake can move within the reviewed window. The cutoff cannot.
    policy = result.get("policy_digest") or policy_digest(profile["policy"])
    digest = policy_digest([VERSION, event["project"], state, profile | {"policy": policy},
                            watch["clear"], cutoff])
    if watch.get("reviewed") == digest:
        return dict(quiet=True, idle_digest=digest, prompt=result["prompt"], generation=state["generation"])
    result["idle_digest"] = digest
    return result


def run(event, path, *, host_actor=None):
    action = field(event, "action")
    if action == "verify_grant":
        return verify_grant(event, path, host_actor)
    if action in ("worker_view", "message"):
        return worker_context(event, path, host_actor)
    if action == "profile":
        return profile(event, path.parent)
    if action == "check":
        role = field(event, "role")
        require(role in ("controller", "supervisor"), "Invalid check role")
        project = field(event, "project")
        configured = profile({"project": project}, path.parent)
        field(configured["roles"], role)
        state = run({"action": "status", "project": project}, path).get(project)
        if state is not None:
            require(state.get("schema") == state_schema(state), "Unsupported state version")
            require(state.get("roles") == configured["roles"] and
                    state.get("source") == configured["source"], "Profile mismatch")
        result = {"profile": configured, "state": brief_state(state) if state is not None else None,
                  "prompt": f"Run orchestrator:{role} for {project}."}
        if "policy_digest" in event:
            result["policy_digest"] = policy_digest(configured["policy"])
            if event["policy_digest"] == result["policy_digest"]:
                del configured["policy"]
        now = int(time.time())
        if state and "completed_digest" in event:
            workers = result["state"]["workers"]
            done = {k: v for k, v in workers.items() if v["phase"] == "done"}
            result["completed_digest"] = policy_digest([project, done])
            result["completed_count"] = len(done)
            if event["completed_digest"] == result["completed_digest"]:
                for issue in done:
                    del workers[issue]
        result.update(queue_review(state, now))
        indicators = result["indicators"]
        progress = event.get("progress", {})
        observed = progress.get("observed_at")
        generation = event.get("generation")
        fresh = (state and type(generation) is int and generation == state["generation"]
                 and type(observed) is int and now - 60 <= observed <= now and identifier(progress.get("turn")))
        if "progress" in event and not fresh:
            # One stale observation invalidates the entire supplied snapshot, including recovery evidence.
            event = dict(event, generation=None)
        if "owner_waits" in event:
            waits = event["owner_waits"]
            require(isinstance(waits, dict) and all(
                identifier(session) and isinstance(wait, dict) and wait.keys() == {"claim", "evidence"}
                and identifier(wait["claim"]) and identifier(wait["evidence"])
                for session, wait in waits.items()), "Invalid observed owner waits")
            generation = event.get("generation")
            if state and type(generation) is int and state["generation"] == generation:
                owner_rechecks = []
                for worker in state["workers"].values():
                    session = worker.get("worker")
                    wait = waits.get(session)
                    if (session in indicators and wait and wait["claim"] == worker["claim"]
                            and wait["evidence"] not in worker.get("resolved_owner_waits", ())):
                        indicators[session] = INDICATOR_MARKS["owner"]
                        if worker.get("indicator") != {"status": "owner", "evidence": wait["evidence"]}:
                            owner_rechecks.append(session)
                if owner_rechecks:
                    result["owner_rechecks"] = sorted(owner_rechecks)
        check_handoffs(state, event, result, indicators)
        if state:
            result["progress"] = check_progress(state, event, result, fresh)
        if "marks" in event:
            marks = event["marks"]
            require(isinstance(marks, dict) and all(identifier(session) and
                    (mark in ("", STOPPED_MARK) or mark in INDICATOR_MARKS.values())
                    for session, mark in marks.items()), "Invalid observed marks")
            result["mismatches"] = sorted(session for session, expected in indicators.items()
                                          if expected != "?" and session in marks and marks[session] != expected)
            if state:
                handoff_mark_rechecks = sorted(
                    worker["worker"] for worker in state["workers"].values()
                    if "last_step" in worker and not handoff_waiting(worker)
                    and indicators.get(worker["worker"]) in (None, "?", INDICATOR_MARKS["working"])
                    and marks.get(worker["worker"]) == STOPPED_MARK
                )
                if handoff_mark_rechecks:
                    result["handoff_mark_rechecks"] = handoff_mark_rechecks
                green_rechecks = sorted(
                    worker["worker"] for worker in state["workers"].values()
                    if marks.get(worker.get("worker")) == INDICATOR_MARKS["working"]
                    and (worker["phase"] == "done" or (
                        worker["phase"] == "local"
                        and indicators[worker["worker"]] in ("?", INDICATOR_MARKS["working"])))
                )
                if green_rechecks:
                    result["green_rechecks"] = green_rechecks
        if event.get("before_pause"):
            require(state and type(event.get("generation")) is int
                    and event["generation"] == state["generation"] and "marks" in event,
                    "Before pausing, check current generation and observed marks")
            pending = indicators.keys() - marks.keys()
            for key in ("mismatches", "green_rechecks", "owner_rechecks", "handoff_mark_rechecks"):
                pending.update(result.get(key, ()))
            result["pending_titles"] = sorted(pending)
        if role == "supervisor" and state and not state["paused"]:
            repeated = sorted(
                issue for issue, worker in state["workers"].items()
                if (attempt := worker.get("acceptance_attempt", {})).get("repeated")
                and attempt["scope"][-1] == state.get("decision_at")
            )
            if repeated:
                result["repeated_partial_acceptance"] = repeated
            observations = supervisor_observations(state.get("observations", []), event.get("report_facts"))
            if observations:
                result["observations"] = observations
            if "watch" in event:
                return idle_check(event, state, result, int(time.time()))
        return result
    if action == "settings":
        return settings(event.get("layers", []))
    if action == "acceptance":
        return acceptance(event)
    if action == "status" and not path.exists():
        return {}
    step_action = action in SERIES_STEP_ACTIONS
    if action == "status":
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    elif step_action:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)
    else:
        configured = profile(event, path.parent)
        db = sqlite3.connect(path)
    try:
        if action == "status":
            query = "SELECT name,data FROM projects"
            if "project" in event:
                project = event["project"]
                if not isinstance(project, str):
                    return {}
                rows = db.execute(query + " WHERE name=?", (project,))
            else:
                rows = db.execute(query)
            return {name: json.loads(data) for name, data in rows}
        name = field(event, "project")
        if not step_action:
            db.execute("CREATE TABLE IF NOT EXISTS projects(name TEXT PRIMARY KEY, data TEXT NOT NULL)")
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT data FROM projects WHERE name=?", (name,)).fetchone()
            state = json.loads(row[0]) if row else {}
            if step_action:
                configured = profile(event, path.parent)
                return series_step(db, event, state, configured, host_actor, int(time.time()))
            require(type(event.get("generation")) is int and
                    event["generation"] == state.get("generation", 0), "Read status again")
            require(not state or state.get("schema") == state_schema(state), "Unsupported state version")
            if action == "alert":
                require(state and state["roles"] == configured["roles"] and
                        state["source"] == configured["source"], "Profile mismatch")
                return claim_alert(db, event, state["roles"])
            if action == "enroll":
                source = configured["source"].casefold()
                for (data,) in db.execute("SELECT data FROM projects"):
                    require(json.loads(data)["source"].casefold() != source, "Source already enrolled")
            now = int(time.time())
            if action == "reserve":
                # Both checks run in the same transaction. The project lock still precedes begin.
                state = transition(state, dict(event, action="request"), now)
                event = dict(event, action="grant")
            slot = state.get("slot")
            if slot and "series" in slot and event.get("grant") == slot["grant"]:
                if action == "settle":
                    series_settlement(db, event, slot)
                elif action == "done":
                    configured = profile(event, path.parent)
                    require_series_policy(slot, configured)
            state = transition(state, event, now, host_actor=host_actor)
            if action == "claim" and host_actor:
                role = event.get("difficulty", "development")
                require(role in WORKER_ROLES, "Invalid worker difficulty")
                model, thinking = configured["settings"]["models"][role]
                require(identifier(model), "Invalid Codex worker model")
                require(thinking in ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"),
                        "Unsupported Codex thinking level")
                state["workers"][event["issue"].casefold()]["launch"] = dict(model=model, thinking=thinking)
            if event["action"] == "grant" and "series" in event:
                state["slot"]["series_policy_digest"] = policy_digest(configured["policy"])
                db.execute("CREATE TABLE IF NOT EXISTS series_steps(project TEXT NOT NULL, "
                           "grant_id TEXT NOT NULL, step TEXT NOT NULL, evidence TEXT, reconciliation TEXT, "
                           "PRIMARY KEY(project, grant_id, step))")
            require(state["roles"] == configured["roles"] and state["source"] == configured["source"],
                    "Profile mismatch")
            state.update(generation=event["generation"] + 1, schema=state_schema(state),
                         updated=now, version=VERSION)
            db.execute("INSERT OR REPLACE INTO projects VALUES (?,?)", (name, json.dumps(state)))
            if action == "yield":
                session = event["worker"]
                return dict(state, yield_recheck={session: queue_indicators(state, now)[session]})
        return state
    finally:
        db.close()


def brief_state(state):
    workers = {}
    for issue, worker in state["workers"].items():
        if worker.get("phase") == "done":
            workers[issue] = {key: worker[key] for key in ("worker", "claim", "phase") if key in worker}
        else:
            workers[issue] = {key: value for key, value in worker.items()
                              if key not in ("completions", "previous_releases", "aborted_releases", "acceptance_attempt",
                                             "resolved_owner_waits")}
    brief = dict(state, workers=workers)
    brief.pop("observations", None)
    return brief


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path.home() / ".orchestrator" / "state.sqlite")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--full", action="store_true", help="include full state on routine writes")
    output.add_argument("--brief", action="store_true", help="omit completed task details and release history")
    args = parser.parse_args()
    try:
        request = json.load(sys.stdin)
        action = request.get("action")
        host_actor = os.getenv("CODEX_THREAD_ID")
        mutation = action not in ("profile", "status", "acceptance", "settings", "check", "verify_grant",
                                  "worker_view", "message", *SERIES_STEP_ACTIONS)
        if mutation and host_actor:
            require(host_actor == field(request, "actor"), "Wrong host session")
        include_review = request.pop("review", action in ("yield", "done")) is True
        result = run(request, args.db, host_actor=host_actor)
        response = {"version": VERSION, "result": result}
        if (mutation and action != "alert" and include_review
                and request["actor"] == result["roles"]["controller"]):
            review = queue_review(result, int(time.time()))
            check_handoffs(result, {}, review, review["indicators"])
            response["review"] = review
        if action == "check":
            response["brief"] = True
        elif args.brief or (not args.full and action in (
                "enroll", "pause", "resume", "claim", "adopt", "reopen", "bind", "transfer", "cancel", "criteria",
                "expect", "report", "recover",
                "indicate", "request", "reserve", "withdraw", "grant", "begin", "renew")):
            if action == "status":
                response.update(brief=True, result={name: brief_state(state) for name, state in result.items()})
            elif action not in ("profile", "settings", "acceptance", "alert", "verify_grant",
                                "worker_view", "message", *SERIES_STEP_ACTIONS):
                response.update(brief=True, result=brief_state(result))
        print(json.dumps(response, separators=(",", ":")))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, sqlite3.Error) as error:
        print(f"Queue refused the request: {error}", file=sys.stderr)
        sys.exit(1)
