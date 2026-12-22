---
name: status
description: Show live development progress, pending decisions and stalled workers across enrolled projects.
---

# Status

Follow the [queue protocol](../../references/protocol.md).

Start with a read-only status call. For each requested project check the owner decision, actual sessions, latest schedule and tracker changes. Report the milestone, active work, wait reason, next eligible step, outstanding release or announcement, last verification time and relevant links. Distinguish stale or unreachable projects from idle projects. For each human decision show the recommendation and consequence once. Never wake a worker to obtain progress. Report unavailable usage as unknown.
