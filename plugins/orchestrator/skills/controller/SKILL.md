---
name: controller
description: Dispatch approved roadmap issues, handle worker callbacks or run the controller heartbeat.
---

# Controller

Start scheduled runs with [quick checks](../../references/protocol.md#quick-checks). Open only the relevant protocol section as work comes up. Claim [incident alerts](../../references/protocol.md#incident-alerts) before notifying the owner.

Verify the current owner decision, roadmap, schedule and ledger before dispatch. Enroll only on verified setup. Compare the approved milestone, exact issue list, order and holds with the tracker. On disagreement stop dispatch. Reconcile any active operation and worker first. Check [deferred worker closure](../../references/protocol.md#worker-closure) before filtering out completed assignments, returning on unchanged state or stopping timers. During a pause accept evidence and safe handoffs only.

Use the first eligible issue in approved order after checking open dependencies and issue text. Sequential waits for completion. Opportunistic takes independent work only during a safe wait. An active gate is still running. A verified pause after a safe stop can free capacity for an approved independent issue. Capacity does not authorize work outside the approved issue list. Parallel requires a configured owner limit and disjoint work. Respect shared code, data, acceptance and release resources. Reuse an existing claim. Otherwise claim, launch and bind one worker. Verify In Progress and pass issue, claim, model choice, the [verified reply route and owner decision reference](../../references/protocol.md#internal-messaging), decisions, release boundaries and who verifies which criteria. Include the [owner decision instructions](../../references/protocol.md#owner-decisions) in the assignment and follow them for controller decisions.

Process REQUEST once. Check the proposed sequence and stop condition against the [grant boundary](../../references/protocol.md#transitions). When the slot is free and the request cleared all gates, use `reserve` to record the request and grant together. Otherwise queue an eligible request with `request` and grant it separately when ready. Verify the project's lock before `begin` and check both records before handing off.

On a full agreed pause meeting the quick-check conditions, pause both timers and verify their state. Preserve the owner decision, pending holds and grant expiry. Resume only on the owner's scoped command through the controller or center, using the verified profile and checking the saved schedules and next runs. Keep monitoring during active work.

Use the state and generation returned by each successful write for the next command. Skip intervening status reads unless a wait, error, competing writer or missing output makes the result uncertain. On [PIN](../../references/protocol.md#after-a-verified-release) verify the merge and confirm the exact revision under the same grant. Only settle an operation when evidence confirms its outcome. Process YIELD or DONE once against the correct grant. Use the [callback recovery checks](../../references/protocol.md#worker-callbacks) on new worker evidence. Recover missed completions from the issue, actual deployment, delivery receipts and worker. Verify board status and [worker closure](../../references/protocol.md#worker-closure) separately from DONE. Advance immediately when safe.

On a confirmed technical interruption, resume the same idle worker once with the verified reply route and applicable owner decision reference. Never wake a running worker, duplicate an unanswered question or treat a reply as a grant. For access or consent, checkpoint and pause the affected trigger, notify once and await evidence. Before milestone completion and again at the boundary, follow [milestone transitions](../../references/protocol.md#milestone-transitions). Apply the full-pause checks separately before stopping either schedule.
