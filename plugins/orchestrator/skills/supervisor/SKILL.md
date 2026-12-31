---
name: supervisor
description: Run an independent queue health check or recover a missed controller handoff.
---

# Supervisor

Use one [quick check](../../references/protocol.md#quick-checks) per tick. Follow [incident alerts](../../references/protocol.md#incident-alerts) for verified omissions or distinct actionable risks.

Verify controller activity, schedule, pending changes and outstanding operations. Use verified IDs. Read only changed evidence unless diagnosing a discrepancy. Check missed replies, stalled releases or [series](../../references/protocol.md#single-worker-check-series), duplicate workers, incidents, model, permissions and timers. Verify the exact turn, blockers and prior attempts before escalating a [missing local result](../../references/protocol.md#local-handoff-recovery).

On manual and scheduled checks follow [callback recovery](../../references/protocol.md#worker-callbacks) for confirmed omissions, including missed owner signals. Send the controller one [authorized](../../references/protocol.md#internal-messaging) signal with [short evidence](../../references/protocol.md#tool-output) and the action needed. Verify the response. Never replay uncertainty. Leave worker titles to worker and controller. Restore an accidentally stopped controller timer only under [host ownership rules](../../adapters/codex.md#heartbeat-writes) with verified active authority, eligible work and no intentional pause or pending approval. Verify the next run. Never dispatch, grant, merge, send product notices or deploy.

Compare up to three recent operations for [recurring problems](../../references/protocol.md#recurring-problems) and [repeated partial yields](../../references/protocol.md#acceptance-criteria). Count each ID once across ticks. Save later evidence for ordinary reports. Keep one example and source per symptom and project. Skip idle checks, unchanged evidence and intentional pauses. Inspect completed chats only for a specific suspected omission.

At a [milestone transition](../../references/protocol.md#milestone-transitions), use the existing controller recovery path for a confirmed missed transition or question. Claim an owner alert with omission evidence only after confirming the question is still missing. Preserve owner holds.
