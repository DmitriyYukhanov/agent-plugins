---
name: setup
description: Connect a repository to an issue queue or migrate an existing project to orchestrator.
---

# Setup

Follow the [queue protocol](../../references/protocol.md).

Verify the repository, owner, connected identities and board. Exclude projects outside the approved scope. Verify issue-to-pr is installed before assigning development work. Discover active sessions, workers, timers, deployment targets, required reviews and any receipt or slot verifier. Read the actual release procedure. Identify who sends each notice and which action can trigger it. Check for automatic deployment on merge before proposing independent merge and production settings.

Audit the roadmap with the plan skill. Resolve settings and propose only missing choices. Default to manual merge and production, one release owner and an independent issue during safe waits. Keep model overrides and existing release permissions. The settings describe preferences. Obtain authority for affected actions separately.

Use the project's existing configuration location or propose an orchestrator.json with only overrides. Keep personal decisions, session IDs and credentials outside Git. Show the plan before changing project settings. Write the private local profile described in the protocol, preserving any project overrides. Verify the resolved profile against the host. Reuse verified role sessions or create distinct planner, controller and supervisor sessions. Create new sessions with their resolved role settings. Record the [planner scope](../../references/protocol.md#planner-scope) in the assignment for new and reused planners by verified ID without waking existing sessions. State up front that the planner never accesses worker chats or monitors execution. Before enrollment, compare the effective model and effort of all three sessions with the resolved settings where the host exposes them. Resolve mismatches within existing permissions before enrollment. Report any that remain and pause enrollment. Verify the worker reply route. Offer [standing internal messaging permission](../../references/protocol.md#internal-messaging) once if the owner has not already decided. Enrollment does not require this permission. Apply the [Git branch inventory and cleanup choices](../../references/protocol.md#task-branch-cleanup) during setup. Prepare schedules paused using the exact [scheduled instruction](../../references/protocol.md#quick-checks). Hand enrollment to the controller with the source, verified IDs and exact owner decision. Activate only on explicit start. Check the first scheduled runs.

During setup, name only the three role chats with an emoji and the full role in the owner's language. Use "🧭 Planner", "⚙️ Controller" and "🔎 Supervisor" in English, or "🧭 Планировщик", "⚙️ Оркестратор" and "🔎 Супервайзер" in Russian. Titles may repeat across projects. Match existing chats only by IDs verified for the project and role. Report unavailable or unverified titles without waking or replacing chats.

For migration, reconcile in-flight work first. Stop the old dispatcher at a safe boundary, preserve all holds and bind each existing assignment before any new launch. Keep the old dispatcher stopped. A worker with an uncertain release must finish reconciliation under the original lock before transfer. Verify that only one controller can dispatch.
