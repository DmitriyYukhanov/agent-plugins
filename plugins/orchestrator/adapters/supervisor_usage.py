"""Read aggregate cost for the last completed scheduled check from one Codex transcript."""

import argparse
import json
from pathlib import Path


def summarize(turn, calls):
    if not calls:
        return None
    totals = dict(input_tokens=0, cached_input_tokens=0, output_tokens=0)
    first = model = None
    for call in calls.values():
        usage = call["usage"]
        if not isinstance(call["model"], str) or not call["model"].strip():
            return None
        if model is not None and model != call["model"]:
            return None
        model = call["model"]
        for key in totals:
            if type(usage[key]) is not int or usage[key] < 0:
                return None
            totals[key] += usage[key]
            if totals[key] != call["turn_token_usage"][key]:
                return None
        uncached = usage["input_tokens"] - usage["cached_input_tokens"]
        if uncached < 0:
            return None
        if first is None:
            first = uncached
    return dict(turn=turn, model=model, calls=len(calls), first_uncached=first,
                uncached_input=totals["input_tokens"] - totals["cached_input_tokens"],
                cached_input=totals["cached_input_tokens"], output=totals["output_tokens"])


def latest(stream, thread, automation):
    result = turn = None
    calls = {}
    for line in stream:
        row = json.loads(line)
        if row["type"] not in ("event_msg", "token_usage_record"):
            continue
        p = row["payload"]
        if row["type"] == "token_usage_record":
            if turn and p.get("turn_id") == turn and p.get("thread_id") == thread:
                if calls.setdefault(p["response_id"], p) != p:
                    return None
        elif p.get("type") == "task_started":
            scheduled = p.get("turn_attribution", {}).get("turn_trigger") == "automation_heartbeat_scheduled"
            turn = p["turn_id"] if scheduled else None
            calls.clear()
        elif turn and p.get("type") == "task_complete" and p.get("turn_id") == turn:
            if f"<automation_id>{automation}</automation_id>" in (p.get("last_agent_message") or ""):
                result = summarize(turn, calls)
            turn = None
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    parser.add_argument("thread")
    parser.add_argument("automation")
    args = parser.parse_args()
    try:
        with args.transcript.open(encoding="utf-8") as source:
            print(json.dumps(latest(source, args.thread, args.automation)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        print("null")
