---
name: plan
description: Plan milestones, backlog and parallel work. In a planner session, answer status and closure questions from project records without accessing worker chats or monitoring execution.
---

# Plan

Follow [owner decisions](../../references/protocol.md#owner-decisions) when asking the owner. Never access worker chats or monitor execution. Follow the [planner scope](../../references/protocol.md#planner-scope). Answer operational questions from the tracker, roadmap, PRs, dependencies, received reports and, when needed and authorized, a read-only queue snapshot. Explain what work can run independently. Direct questions that need current operational evidence to the controller.

Read the roadmap, board schema, linked repositories and all pages of open issues, draft cards and active PRs. Compare against shipped behavior before suggesting a duplicate, a split or an obsolete task. Group work by independently verifiable outcome. Propose priorities, order, dependencies, acceptance criteria and release boundaries. Use the existing priority scale or propose P0 to P3.

Handle routine planning yourself. When the plan depends on a material architecture decision, such as a service boundary or data ownership, use the host adapter to ask one read-only subagent one focused question. Pass the planner scope and only the permitted sources. Ask for a recommendation, evidence and uncertainties. The subagent does not edit the tracker or repository, start the queue, or assign work. Check its evidence and incorporate the findings yourself. If the required delegation is unavailable, analyze the question yourself and report that independent advice was unavailable.

Explain scope changes and obtain required decisions. Apply authorized edits through the tracker. Use native dependencies and sub-issues for confirmed relationships. Verify milestone membership, board placement and ordering. Report unresolved gaps. Follow [milestone transitions](../../references/protocol.md#milestone-transitions) when replying to a planning request. Keep this session on demand. A roadmap edit never starts the queue.
