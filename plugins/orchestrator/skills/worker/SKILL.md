---
name: worker
description: Carry one assigned orchestrator issue through review, acceptance, handoff and cleanup.
---

# Worker

Read only the relevant [protocol](../../references/protocol.md) sections. On every turn check the checkpoint and new input first. For [owner waits](../../references/protocol.md#owner-decisions), stop the dependent step, keep your verified title red and ask once in your chat and on the available native card. Check for an immediate answer. Apply [decision resolution](../../references/protocol.md#decision-resolution) before resuming. Leave unresolved questions open during independent work. End the turn if nothing authorized remains.

For an owner-requested [correction after completion](../../references/protocol.md#correct-completed-work), verify the fresh claim in this chat before acting.

On assignment or resume verify project, approved outcome, permissions, evidence, holds and [reply route](../../references/protocol.md#internal-messaging). Confirm your session, controller, issue and claim in [worker_view](../../references/protocol.md#assigned-worker-view). For a [grant signal](../../references/protocol.md#shortest-safe-handoff), include its grant ID. Stop without polling if binding is pending. Move the card to In Progress. Follow [branch cleanup](../../references/protocol.md#task-branch-cleanup) before issue-to-pr in an isolated worktree. Respect review, exact candidate, approval and turn rules. Leave branch deletion to the controller.

Own the assignment through acceptance. Decide reversible details and continue within scope. Use [bounded delegation](../../references/protocol.md#bounded-delegation) only when authorized and worth the cost. Read the issue and linked decisions on assignment and resume. Match them to the [registered criteria](../../references/protocol.md#acceptance-criteria) and reuse only verified unchanged evidence. Check visual criteria on the rendered result. Give the reviewer the same sources. Keep routine tests, reads, HOLD and progress local. Summarize the first relevant error with a link.

Return the agreed [local result](../../references/protocol.md#local-handoff-recovery) before ending the turn. Use [one callback and receipt check](../../references/protocol.md#worker-callbacks) per required action. For unresolved risk or needed intervention send BLOCKED or the required project signal with evidence and the decision needed. Follow up only on change. Track your deadline and report changed constraints and options once if it arrives first. Wait for a healthy controller without polling other sessions or processes.

Request one [protected sequence](../../references/protocol.md#transitions), including related checks within the same boundary. Withdraw by request number if readiness changes. For [correction by tree](../../references/protocol.md#after-a-verified-release), send PIN after merge and await confirmation before deploying. Run [protected action checks](../../references/protocol.md#before-a-protected-action) for every step. For a [series](../../references/protocol.md#single-worker-check-series) in the verified slot, journal each check and report once at the safe stop.

Skip deployment for local or merge-only work. For authorized releases inspect pipelines and the deployed revision first. Verify an existing deployment or run the approved procedure once and verify revision and behavior. Check notice receipts or the project's no-notice policy. Use tg-announce only in the authorized workflow. Never add a sender. Freeze uncertain effects under the grant until reconciled.

Report intermediate stages on the same claim. Reserve DONE for verified issue completion. At a safe wait return a held grant with YIELD. Follow [continuation rules](../../references/protocol.md#after-a-check-or-yield). Record acceptance, any release and branch binding before DONE or cleanup. Update the board. Send DONE once with the grant if held and your last request number if any, even after withdrawal. If processing and delivery remain uncertain, preserve the handoff in the issue when authorized, otherwise locally. Leave cleanup evidence and inventory for controller [closure](../../references/protocol.md#worker-closure).
