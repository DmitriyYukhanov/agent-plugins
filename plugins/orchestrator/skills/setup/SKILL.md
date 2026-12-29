---
name: setup
description: Connect a repository to an issue queue or migrate an existing project to orchestrator.
---

# Setup

Follow the [queue protocol](../../references/protocol.md).

Verify the repository, owner, connected identities and board. Exclude projects outside the approved scope. Verify issue-to-pr is installed before assigning development work. Discover active sessions, workers, timers, deployment targets, required reviews and any receipt or slot verifier. Verify the [reply route](../../references/protocol.md#internal-messaging) for local results. Treat any host Stop notification as optional. Read the actual release procedure. Identify who sends each notice and which action can trigger it. Check for automatic deployment on merge before proposing independent merge and production settings.

Audit the roadmap with the plan skill. Default to manual merge and production, one release owner and an independent issue during safe waits. Keep model overrides and existing release permissions. Settings express preferences. Verify current owner decisions and present only undecided permissions, with a scope for each.

- Plan within the agreed backlog scope. Ask separately about creating issues.
- Start work on an authorized issue after a verified handoff from the assigned planner. Ask separately about creating one worker chat per authorized issue. Record the scoped standing instruction under `Planner dispatch:` in policy.
- Request the next milestone plan. Ask separately about selecting items and accepting or advancing milestones automatically within the owner's limits.
- Perform reviews, open PRs, merge and deploy to production. Ask about each separately. An auto-deploying merge requires both merge and production authority.
- Coordinate through [internal messages](../../references/protocol.md#internal-messaging) and, separately, [share feedback](../../references/protocol.md#feedback-participation) when an existing route qualifies.
- Use [bounded delegation](../../references/protocol.md#bounded-delegation) only under an applicable owner decision.

On connect or migration, reuse verified decisions within scope. Record feedback consent only in the existing private `control.json` under the [route rules](../../references/protocol.md#feedback-participation). Record other decisions and original owner references in private policy. Reread before updating, preserve prior decisions and verify writes. Checkpoint pending questions without repeating them. Silence grants nothing. Keep holds and required gates. Before enabling [single-worker check series](../../references/protocol.md#single-worker-check-series), verify the migration decision, loaded roles and shared ledger.

Use the project's existing configuration location or propose an orchestrator.json with only overrides. Keep personal decisions, session IDs and credentials outside Git. Show the plan before changing project settings. Write the private local profile described in the protocol, preserving any project overrides. Verify the resolved profile against the host. Reuse verified role sessions or create distinct planner, controller and supervisor sessions. Create new sessions with their resolved role settings. Record the [planner scope](../../references/protocol.md#planner-scope) in the assignment for new and reused planners by verified ID without waking existing sessions. State up front that the planner never accesses worker chats or monitors execution. Before enrollment, compare the effective model and effort of all three sessions with the resolved settings where the host exposes them. Resolve mismatches within existing permissions before enrollment. Report any that remain and pause enrollment. Verify the worker reply route. Enrollment can proceed without internal messaging or feedback permission. Apply the [Git branch inventory and cleanup choices](../../references/protocol.md#task-branch-cleanup) during setup. Prepare paused schedules with the exact [scheduled prompt](../../references/protocol.md#quick-checks) under the host's ownership rules ([Codex](../../adapters/codex.md#heartbeat-writes)). Hand enrollment to the controller with the source, verified IDs and exact owner decision. Activate only on explicit start. Leave [first scheduled-run verification](../../references/protocol.md#quick-checks) with the controller and supervisor. End setup at handoff without reading worker progress or waiting for workers.

During setup, name only the three role chats with an emoji and the full role in the owner's language. Use "🧭 Planner", "⚙️ Controller" and "🔎 Supervisor" in English, or "🧭 Планировщик", "⚙️ Оркестратор" and "🔎 Супервайзер" in Russian. Titles may repeat across projects. Match existing chats only by IDs verified for the project and role. Report unavailable or unverified titles without waking or replacing chats.

For migration, reconcile in-flight work first. Stop the old dispatcher at a safe boundary, preserve all holds and bind each existing assignment before any new launch. Keep the old dispatcher stopped. A worker with an uncertain release must finish reconciliation under the original lock before transfer. Verify that only one controller can dispatch.
