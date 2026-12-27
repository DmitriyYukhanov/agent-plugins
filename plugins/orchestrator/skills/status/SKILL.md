---
name: status
description: Show live development progress, pending decisions and stalled workers across enrolled projects.
---

# Status

In a verified planner session, use [plan](../plan/SKILL.md) for status questions and apply its limits before any live checks. Follow the [queue protocol](../../references/protocol.md).

Start with read-only `--brief` status. Use full status when the [queue protocol](../../references/protocol.md#read-and-write) calls for details. For each requested project check the owner decision, actual sessions, latest schedule and tracker changes. Report the milestone, active work, wait reason, next eligible step, outstanding release or announcement, last verification time and relevant links. Distinguish stale or unreachable projects from idle projects. If asked about idle time, say what prevents progress, what independent work the current parallelism setting permits and when it can start. For each human decision show the recommendation and consequence once. Never wake a worker to obtain progress. For a cross-project report, include new [recurring problems](../../references/protocol.md#recurring-problems) from the supervisors. Report unavailable usage as unknown.
