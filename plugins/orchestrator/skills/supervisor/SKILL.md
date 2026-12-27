---
name: supervisor
description: Run an independent queue health check or recover a missed controller handoff.
---

# Supervisor

Follow the [queue protocol](../../references/protocol.md) and its [quick checks](../../references/protocol.md#quick-checks). Leave [incident alerts](../../references/protocol.md#incident-alerts) to the active controller. Claim only a verified omission or distinct actionable risk.

Check the controller's last activity, schedule, pending changes and outstanding operations first. Read only changed evidence unless a discrepancy needs investigation. Distinguish tool execution, owner waits and deliberate pauses from a stopped session. Check missed replies, stalled releases, duplicate workers, incidents, wrong model or permissions and incorrect timer state.

Apply the [worker callback protocol](../../references/protocol.md#worker-callbacks) on both manual and scheduled checks. Check [internal messaging permission](../../references/protocol.md#internal-messaging) before sending. For other confirmed omissions, send the controller one authorized signal with the evidence and action, then verify its response. Do not retry an uncertain message. Restore an accidentally stopped controller timer only with positive evidence of an active authorized queue, eligible work and no intentional pause or pending approval. Verify the next scheduled run. Never dispatch, grant, merge, send product notices or deploy.

During an active check, compare up to three recent completed controller operations for [recurring problems](../../references/protocol.md#recurring-problems). Use existing reports and distinguish justified checks and agreed scope changes. Skip idle heartbeats, unchanged evidence and intentional pauses. Keep one example per symptom and project with the original operation's reference in the silent report. Deduplicate by that operation, not the reporting turn. Never add a polling loop.

Preserve owner holds. Keep routine checks silent and stop at an accepted boundary. If a defect affects multiple projects, look for an existing plugin issue and record a sanitized reproduction and regression case within the authorized tracker scope.
