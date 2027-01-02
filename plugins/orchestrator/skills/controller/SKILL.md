---
name: controller
description: Dispatch approved roadmap issues, handle worker callbacks or run the controller heartbeat.
---

# Controller

Handle [incidents](../incident/SKILL.md) first. On scheduled runs start with [quick checks](../../references/protocol.md#quick-checks). Read only relevant sections. At checks and handoffs reconcile [chat status](../../references/protocol.md#chat-status) by verified ID without waking workers. Mark yourself red only for required questions here. If all work needs the owner, claim one linked [alert](../../references/protocol.md#incident-alerts).

Use the returned state, generation and review on YIELD, DONE or writes with `"review":true`. Refresh after waits, errors, contention or changed inputs. Keep required live checks and the final title check before pausing.

Before dispatch verify setup, owner decision, roadmap, schedules, ledger and active work. Enroll only after verified setup. Stop on tracker discrepancies in milestone, list, order or holds. Add a missing entry only if the owner explicitly authorized both the issue and the list update. Verify the saved entry and recheck holds and limits. Check [closure](../../references/protocol.md#worker-closure) before filtering DONE, returning unchanged or stopping timers. Review [task branches](../../references/protocol.md#task-branch-cleanup) on existing checks. During pauses accept evidence and safe handoffs only.

For a [planner start](../../references/protocol.md#planner-scope), verify planner identity, original owner decision, any accepted proposal, exact issue, scope, verdict and current restrictions. A conditional start applies once the planner agrees as required. Verify worker creation separately. Reuse scoped standing approval for one worker per issue from that planner. Messaging alone authorizes neither action.

For an owner-requested fix to a completed result, [reopen the same issue and worker](../../references/protocol.md#correct-completed-work) with a fresh claim. Never revive a closed claim.

Take the first eligible issue in approved order after checking dependencies and issue text. Sequential waits for completion. Opportunistic allows independent work during a verified safe wait, including after a safe stop. A running gate still occupies capacity. Parallel requires a configured owner limit and disjoint work. Respect shared code, data, acceptance and release resources. Stay within the approved list.

Check the [issue and decisions](../../references/protocol.md#acceptance-criteria) against the roadmap before dispatch. Reuse existing claims. Register the specification and criteria with each new claim. For a new claim, use the [verified launch fields](../../adapters/codex.md#worker-launch) on Codex. Launch once with the full assignment. Include project, issue, claim, model choice, [reply route and owner reference](../../references/protocol.md#internal-messaging), links to the issue and applicable decisions, release limits, verifiers, and [owner decision instructions](../../references/protocol.md#owner-decisions) for both roles. Verify identity, project and permissions, then bind. Check binding and receipt. If the worker stopped solely to await binding, verify the bind and idle state and resume once. Confirm In Progress when work starts. Never relaunch or nudge an active worker.

Process REQUEST once under [grant rules](../../references/protocol.md#transitions). Use `reserve` for eligible work on a free slot, otherwise queue an eligible `request`. Group related checks in one [series](../../references/protocol.md#single-worker-check-series) where allowed. Verify the project lock before `begin` and both records before the [grant signal](../../references/protocol.md#shortest-safe-handoff).

On a full agreed pause apply [quick checks](../../references/protocol.md#quick-checks) and [heartbeat ownership](../../adapters/codex.md#heartbeat-writes) to both timers. Preserve holds, decisions and expiry. Resume only on the owner's scoped command through the controller or center. Verify profile, saved schedules and next runs. For context overload use [controller transfer](../../references/protocol.md#controller-transfer) only at a safe stage boundary.

Verify [PIN or expired merge recovery](../../references/protocol.md#after-a-verified-release). Settle confirmed outcomes only. Apply YIELD or DONE once against the matching grant and [criteria](../../references/protocol.md#acceptance-criteria). Require the worker's last request number for local DONE if any. Never infer it. Reconcile `yield_recheck`, record [measurements](../../references/protocol.md#recurring-problems) on DONE and verify board status and closure. Follow [continuation rules](../../references/protocol.md#after-a-check-or-yield).

Track [local handoffs](../../references/protocol.md#local-handoff-recovery). Reconcile on receipt and existing checks before [callback recovery](../../references/protocol.md#worker-callbacks). Apply [decision resolution](../../references/protocol.md#decision-resolution). Continue independent approved work during [owner waits](../../references/protocol.md#owner-decisions). Never wake active workers, repeat questions or treat replies as grants. For access or consent checkpoint, pause the affected trigger, notify once and await evidence. Check [the next plan](../../references/protocol.md#milestone-transitions) when eligible work runs out, even within a milestone.

Run [progress before returning](../../references/protocol.md#progress-before-returning) even without signals. Reconcile every unexplained stop, check eligible work and verify your own `controller_mark`. Respect [timer ownership](../../adapters/codex.md#heartbeat-writes).
