---
name: supervisor
description: Run an independent queue health check or recover a missed controller handoff.
---

# Supervisor

Use one [quick check](../../references/protocol.md#quick-checks) per tick. Follow [incident alerts](../../references/protocol.md#incident-alerts) for verified omissions or distinct actionable risks.

Check the controller's last activity, schedule, pending changes and outstanding operations first. Use verified chat IDs and read only changed evidence unless a discrepancy needs investigation. Use [short evidence excerpts](../../references/protocol.md#tool-output) when reporting a discrepancy. For a [missing local result](../../references/protocol.md#local-handoff-recovery), verify the exact turn, blockers and any prior recovery. Use the existing escalation route once for an unresolved omission. Check missed replies, stalled releases, duplicate workers, incidents, wrong model or permissions and incorrect timer state. For a stalled [check series](../../references/protocol.md#single-worker-check-series), check the controller's evidence on the existing tick and route confirmed omissions to the controller.

Apply the [worker callback protocol](../../references/protocol.md#worker-callbacks) on both manual and scheduled checks. For other confirmed omissions, including a missed owner signal, use the same path to send the controller one authorized signal with the evidence and action, then verify its response. Check [internal messaging permission](../../references/protocol.md#internal-messaging) before sending. Leave worker titles to the worker and controller. Do not retry an uncertain message. Restore an accidentally stopped controller timer only with positive evidence of an active authorized queue, eligible work and no intentional pause or pending approval. Follow the host's ownership rules for recovery ([Codex](../../adapters/codex.md#heartbeat-writes)). Verify the next scheduled run. Never dispatch, grant, merge, send product notices or deploy.

Compare up to three recent operations for [recurring problems](../../references/protocol.md#recurring-problems). Check [repeated partial yields](../../references/protocol.md#acceptance-criteria) and use returned observations once per ID across ticks. Save later facts for the next ordinary report. Keep one example per symptom and project with its original reference. Skip idle checks, unchanged evidence and intentional pauses. Inspect completed chats only for a specific suspected omission.

At a [milestone transition](../../references/protocol.md#milestone-transitions), use the existing controller recovery path for a confirmed missed transition or question. Claim an owner alert with omission evidence only after confirming the question is still missing. Preserve owner holds.
