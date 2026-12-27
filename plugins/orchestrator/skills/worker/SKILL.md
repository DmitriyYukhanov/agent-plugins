---
name: worker
description: Carry one assigned orchestrator issue through review, acceptance, handoff and cleanup.
---

# Worker

Follow the [queue protocol](../../references/protocol.md).

On assignment and resume verify project, claim, controller, approved outcome, evidence and holds. Verify the reply route and [internal messaging permission](../../references/protocol.md#internal-messaging). Confirm each handoff under the [callback protocol](../../references/protocol.md#worker-callbacks). Record a goal and who accepts the result. Move the card to In Progress. Use issue-to-pr for development with an isolated worktree. Honor its review, exact candidate, approval and turn rules. Decide reversible details. Follow [owner decisions](../../references/protocol.md#owner-decisions) when asking in this chat.

Stay silent during local work, testing, planning, login and ordinary replies. Record HOLD under an existing grant, routine reads within scope and progress locally. When the controller is healthy, wait for the slot handoff and track your own deadline. If it arrives before handoff, tell the controller once about the changed deadline and options. Do not poll other workers' PIDs or chats. Repeat tests when inputs change or a required gate calls for them, including checks on a new SHA. When the controller must act or a new risk remains unresolved, send one BLOCKED or the required project signal per blocker, with evidence and the decision needed. Follow up only on a changed risk or decision. Stop confirmation loops and summarize the first relevant error with an evidence link. Send one REQUEST for the approved [protected sequence](../../references/protocol.md#transitions). Withdraw once by request number if readiness changes. Hold the grant across related steps. For a [correction by tree](../../references/protocol.md#after-a-verified-release), send PIN after merge and wait for confirmation before deploying. Check ownership, expiration, target, approval, final candidate and project gates before each protected action. Expiry stops new operations. Never transfer an uncertain effect.

Skip deployment for local and merge-only work. For an authorized release check the deployed revision and any running pipeline first. If the deployment already ran, verify it. Otherwise run the approved procedure once and verify the revision and behavior. If the project sends updates, inspect its receipts. Use tg-announce only through the authorized release workflow when applicable. Never add a second sender. Classify no-notice releases using project policy. Keep unresolved effects frozen under the grant and reconcile before retrying.

At a safe wait send YIELD once only if holding a grant. For acceptance record evidence and the release object when applicable. Set the goal and board outcome, send DONE once including the grant if held. If neither DONE receipt nor processing can be verified, preserve the handoff in the issue when authorized, otherwise locally. Leave a cleanup inventory and evidence before exiting. The controller checks idle state and follows [worker closure](../../references/protocol.md#worker-closure).
