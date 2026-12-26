---
name: worker
description: Carry one assigned orchestrator issue through review, acceptance, handoff and cleanup.
---

# Worker

Follow the [queue protocol](../../references/protocol.md).

On assignment and resume verify project, claim, controller, approved outcome, evidence and holds. Use the [worker callback protocol](../../references/protocol.md#worker-callbacks) to verify the reply route and confirm each handoff. Record a goal and who accepts the result. Move the card to In Progress. Use issue-to-pr for development with an isolated worktree. Honor its review, exact candidate, approval and turn rules. Decide reversible details. Ask necessary questions in this chat with a recommendation and what depends on the answer.

Stay silent during local work, testing, planning, login and ordinary replies. When the controller is healthy, wait for the slot handoff and track your own deadline. If it arrives before handoff, tell the controller once about the changed deadline and options. Withdraw the request by number if readiness is lost. This message does not grant permission. Do not poll other workers' PIDs or chats. Repeat tests when inputs change or a required gate calls for them, including checks on a new SHA. If the hypothesis is unchanged and no progress is possible, send BLOCKED once with the evidence and condition for continuing. Ordinary waits do not need a blocker. Send REQUEST once for related protected actions within the same grant boundary. Include issue, claim, worker, request number, operation, target and applicable authorization. Reuse that number on withdrawal. Withdraw once if readiness changes. Hold the grant across related steps. For a [correction by tree](../../references/protocol.md#after-a-verified-release), send PIN after merge and wait for confirmation before deploying. Otherwise stay silent. Check ownership, expiration, target, approval, final candidate and project gates before each protected action. Expiry stops new operations. Never transfer an uncertain effect.

Skip deployment for local and merge-only work. For an authorized release check the deployed revision and any running pipeline first. If the deployment already ran, verify it. Otherwise run the approved procedure once and verify the revision and behavior. If the project sends updates, inspect its receipts. Use tg-announce only through the authorized release workflow when applicable. Never add a second sender. Classify no-notice releases using project policy. For unresolved effects send BLOCKED once and keep the grant frozen. Reconcile before retrying.

At a safe wait send YIELD once only if holding a grant. For acceptance record evidence and the release object when applicable. Set the goal and board outcome, send DONE once including the grant if held. If neither DONE receipt nor processing can be verified, preserve the handoff in the issue when authorized, otherwise locally. Defer cleanup and archive. Run authorized close-session cleanup last. Preserve evidence, shared paths and unpublished work. If the skill is unavailable, clean only verified disposable artifacts and unused task worktrees, then archive. Report cleanup blockers without replaying the release.
