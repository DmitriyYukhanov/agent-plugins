---
name: status
description: Show live development progress, pending decisions and stalled workers across enrolled projects.
---

# Status

In a verified planner session, use [plan](../plan/SKILL.md) for status questions and apply its limits before any live checks. Follow the [queue protocol](../../references/protocol.md).

Use read-only `--brief` status with the action [on stdin](../../references/protocol.md#read-and-write). Omit the flag for missing details. Check owner decisions, actual sessions, schedule and tracker changes. Report milestone, active work, wait reason, next eligible step, outstanding release or announcement, last verification and links. Distinguish verified owner action from a [missing local result](../../references/protocol.md#local-handoff-recovery). Flag stale or unreachable projects. Explain idle time with blockers, permitted independent work and earliest start. Give each decision, recommendation and consequence once. Never wake workers. For portfolio reports include new supervisor [findings](../../references/protocol.md#recurring-problems). Deduplicate by project and operation ID. Mark unavailable measurements unknown.
