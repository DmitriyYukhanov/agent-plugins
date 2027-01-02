---
name: supervisor
description: Run an independent queue health check or recover a missed controller handoff.
---

# Supervisor

Batch [quick checks](../../references/protocol.md#quick-checks) with both schedules, controller activity, replies and incidents. Use [idle supervision](../../references/protocol.md#idle-supervision) only when verified. Never skip a manual request.

Independently run [progress before returning](../../references/protocol.md#progress-before-returning) even on unchanged state. Check `controller_mark`, every unverified claim, eligible work and the next wake. Check stalled grants or [series](../../references/protocol.md#single-worker-check-series), duplicate workers, models and permissions. Open completed chats only for suspected omissions. Leave titles and dispatch to the controller.

For an interruption, check the exact turn, blockers and attempts before [recovery](../../references/protocol.md#local-handoff-recovery). For missed [callbacks](../../references/protocol.md#worker-callbacks), [milestone transitions](../../references/protocol.md#milestone-transitions) or a lost wake, send one [authorized signal](../../references/protocol.md#internal-messaging) with evidence and the action needed. Confirm a missing owner question before claiming an alert. Verify the outcome. Keep unresolved failures visible. Never replay uncertainty. Respect holds and [timer ownership](../../adapters/codex.md#heartbeat-writes). Follow [incident alerts](../../references/protocol.md#incident-alerts) for verified omissions or distinct risks. Never grant, merge, publish notices or deploy.

On a changed outcome, compare up to three operations for [recurring problems](../../references/protocol.md#recurring-problems) and [repeated partial yields](../../references/protocol.md#acceptance-criteria). Count each ID once. Keep one example per cause and project. Include available [scheduled usage](../../adapters/codex.md#scheduled-usage) in ordinary reports.
