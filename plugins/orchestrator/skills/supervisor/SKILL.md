---
name: supervisor
description: Run an independent queue health check or recover a missed controller handoff.
---

# Supervisor

Start scheduled runs with [quick checks](../../references/protocol.md#quick-checks). Open only the relevant protocol section as work comes up. Follow [incident alerts](../../references/protocol.md#incident-alerts) for a verified omission or distinct actionable risk.

Check the controller's last activity, schedule, pending changes and outstanding operations first. Use verified chat IDs and read only changed evidence unless a discrepancy needs investigation. Distinguish tool execution, owner waits and deliberate pauses from a stopped session. A phase or [title mark](../../references/protocol.md#chat-status) alone cannot establish a stall. Check missed replies, stalled releases, duplicate workers, incidents, wrong model or permissions and incorrect timer state.

Apply the [worker callback protocol](../../references/protocol.md#worker-callbacks) on both manual and scheduled checks. For other confirmed omissions, including a missed owner signal, use the same path to send the controller one authorized signal with the evidence and action, then verify its response. Check [internal messaging permission](../../references/protocol.md#internal-messaging) before sending. Leave worker titles to the worker and controller. Do not retry an uncertain message. Restore an accidentally stopped controller timer only with positive evidence of an active authorized queue, eligible work and no intentional pause or pending approval. Follow the host's ownership rules for recovery ([Codex](../../adapters/codex.md#heartbeat-writes)). Verify the next scheduled run. Never dispatch, grant, merge, send product notices or deploy.

During an active check, compare up to three recent controller operations for [recurring problems](../../references/protocol.md#recurring-problems). Use the optional report facts when they are already available. Keep one example per symptom and project in the silent report, with the original operation reference. Skip idle checks, unchanged evidence and intentional pauses.

At a [milestone transition](../../references/protocol.md#milestone-transitions), use the existing controller recovery path for a confirmed missed transition or question. Claim an owner alert with omission evidence only after confirming the question is still missing. Preserve owner holds.
