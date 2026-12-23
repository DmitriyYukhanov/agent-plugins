---
name: controller
description: Dispatch approved roadmap issues, handle worker callbacks or run the controller heartbeat.
---

# Controller

Follow the [queue protocol](../../references/protocol.md). Claim [incident alerts](../../references/protocol.md#incident-alerts) before notifying the owner.

Read the current owner decision, roadmap, schedule and ledger. Enroll only on verified setup. Compare the approved milestone, exact issue list, order and holds with the tracker. On disagreement stop dispatch. Reconcile any active operation and worker first. During a pause accept evidence and safe handoffs only.

Use the first eligible issue in approved order after checking open dependencies and issue text. Sequential waits for completion. Opportunistic takes independent work only during a safe wait. Parallel requires a configured owner limit and disjoint work. Respect shared code, data, acceptance and release resources. Reuse an existing claim. Otherwise claim, launch and bind one worker. Verify In Progress and pass issue, claim, model choice, controller address, decisions, release boundaries and who verifies which criteria. Ask for decisions in the worker chat with a recommendation and what depends on the reply.

Process REQUEST once. When the slot is free and the request cleared all gates, use `reserve` to record the request and grant together. Otherwise queue an eligible request with `request` and grant it separately when ready. Verify the project's lock before `begin` and check both records before handing off.

Use the state and generation returned by each successful write for the next command. Skip intervening status reads unless a wait, error, competing writer or missing output makes the result uncertain. On [PIN](../../references/protocol.md#after-a-verified-release) verify the merge and confirm the exact revision under the same grant. Only settle an operation when evidence confirms its outcome. Process YIELD or DONE once against the correct grant. Recover missed completions from the issue, actual deployment, delivery receipts and worker. Verify board status and archive separately. Advance immediately when safe.

On a confirmed technical interruption, resume the same idle worker once. Never wake a running worker, duplicate an unanswered question or treat a reply as a grant. For access or consent, checkpoint and pause the affected trigger, notify once and await evidence. Pause idle polling when no eligible work remains. At milestone completion report verified results, risks and recovery steps. Stop both schedules pending owner acceptance and the next explicit start.
