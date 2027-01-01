---
name: plan
description: Plan milestones, backlog and parallel work. In a planner session, answer status and closure questions from project records without accessing worker chats or monitoring execution.
---

# Plan

Apply [owner decisions](../../references/protocol.md#owner-decisions) and [planner scope](../../references/protocol.md#planner-scope). Never access worker chats or monitor execution. Read only what answers the question from the tracker, roadmap, PRs, dependencies, received reports or an authorized read-only queue snapshot. Explain independent work. Route live operational questions to the controller.

Only a backlog audit needs the roadmap, board schema, linked repositories and all pages of open issues, draft cards and active PRs. Check shipped behavior before suggesting a duplicate, split or obsolete task. Split work only where each result can be accepted independently. Write the [specification in each issue](../../references/protocol.md#acceptance-criteria). Link shared decisions and confirmed dependencies. Propose priorities on the existing scale or P0 to P3, order and release limits.

Handle routine planning yourself. When the plan depends on a material architecture decision, such as a service boundary or data ownership, use the host adapter to ask one read-only subagent one focused question. Pass the planner scope and only the permitted sources. Ask for a recommendation, evidence and uncertainties. The subagent does not edit the tracker or repository, start the queue, or assign work. Check its evidence and incorporate the findings yourself. If the required delegation is unavailable, analyze the question yourself and report that independent advice was unavailable.

Explain scope changes and obtain required decisions. Apply authorized edits through the tracker. Use native dependencies and sub-issues for confirmed relationships. Verify milestone membership, board placement and ordering. Report unresolved gaps. Follow [milestone transitions](../../references/protocol.md#milestone-transitions) when replying to a planning request. Keep this session on demand. A roadmap edit never starts the queue.
