"""Summarize an existing local tool log."""

import argparse
from collections import deque
import json
from pathlib import Path
import re
import sys


LINE_LIMIT = 240
FAILURE = re.compile(r"^\s*(?:FAIL:|ERROR:|FAILED\s+\S+::|E\s{2,}\S|error\s+\w+:)", re.I)
UNITTEST_RUN = re.compile(r"Ran ([0-9]+) tests? in [0-9.]+s")
UNITTEST_RESULT = re.compile(r"(OK|FAILED)(?: \(([a-z ,=0-9]+)\))?")
PYTEST_RESULT = re.compile(r"([0-9]+ [a-z]+(?:, [0-9]+ [a-z]+)*) in [0-9.]+s(?: \([^)]*\))?")


def bounded_lines(stream):
    while line := stream.readline(LINE_LIMIT + 1):
        if len(line) > LINE_LIMIT and not line.endswith("\n"):
            yield line[:LINE_LIMIT] + "..."
            while line and not line.endswith("\n"):
                line = stream.readline(LINE_LIMIT + 1)
        else:
            yield line.rstrip("\r\n")


def add_test_counts(result, passed, failed):
    totals = result.setdefault("tests", dict(passed=0, failed=0))
    totals["passed"] += passed
    totals["failed"] += failed


def summarize(path, revision, exit_code):
    result = dict(path=str(path), revision=revision, exit_code=exit_code)
    nearby = deque(maxlen=2)
    after_failure = 0
    ran = None
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for number, line in enumerate(bounded_lines(stream), 1):
            if after_failure:
                result["failure"]["context"].append(line)
                after_failure -= 1
            elif "failure" not in result and FAILURE.match(line):
                result["failure"] = dict(line=number, context=[*nearby, line])
                after_failure = 2
            nearby.append(line)
            if match := UNITTEST_RUN.fullmatch(line):
                ran = int(match[1])
            elif ran is not None and (match := UNITTEST_RESULT.fullmatch(line)):
                counts = {key.strip(): int(count)
                          for key, count in re.findall(r"([a-z ]+)=([0-9]+)", match[2] or "")}
                failed = sum(counts.get(key, 0) for key in ("failures", "errors", "unexpected successes"))
                passed = ran - sum(counts.values())
                if passed >= 0 and bool(failed) == (match[1] == "FAILED"):
                    add_test_counts(result, passed, failed)
                ran = None
            elif match := PYTEST_RESULT.fullmatch(line.strip("= ")):
                counts = {key: int(count) for count, key in re.findall(r"([0-9]+) (passed|failed|errors?)", match[1])}
                if counts:
                    failed = sum(counts.get(key, 0) for key in ("failed", "error", "errors"))
                    add_test_counts(result, counts.get("passed", 0), failed)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--exit-code", type=int, required=True)
    args = parser.parse_args()
    try:
        summary = summarize(args.path, args.revision, args.exit_code)
    except OSError as error:
        parser.exit(1, f"Could not read log: {error}\n")
    sys.stdout.buffer.write((json.dumps(summary, ensure_ascii=False) + "\n").encode())
