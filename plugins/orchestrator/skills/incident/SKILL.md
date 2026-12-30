---
name: incident
description: Triage a verified local monitor incident or a manual incident report in an enrolled Orchestrator project.
---

Read the current project profile, status and owner decision. Confirm that your session holds the assigned controller or supervisor role. If configured, read the trusted local monitor through the approved adapter. Verify manual reports, including Telegram and GitHub leads, against independent evidence within scope. For a service outage, check the service independently using the approved probe. Probe again before recording recovery. A healthy probe or green CI alone cannot close a missed operation.

On confirmation, the controller immediately records the responder and any useful deadline in the existing checkpoint. Give the worker the affected outcome and deadline. Instruct the worker to check the time left before any long check, even after a grant, and report a risk with the evidence gap and fallback before starting. Reconcile prior effects at each destination. Preserve confirmed successes. For unknown outcomes, record the gap and defer repairs and retries until reconciled. Verify the cause before designing a repair.

Prioritize the narrowest approved way to restore the missing result. Keep required checks. Reassess the window at existing handoffs. If the window is at risk, report the missing evidence and a safe fallback or why none exists before the deadline. Reassess late action against current approval. Verify the user outcome at the destination. If already restored, record the evidence and stop recovery work. Route broader improvements to planning separately.

Diagnose the incident with read-only checks. Use the [incident alert rules](../../references/protocol.md#incident-alerts) to decide who reports it and to claim the alert once. Use `project:monitor:source:episode` for monitor alerts and keep the shared outage key for `missed-window`. The supervisor reports findings. The controller independently verifies the event and current owner approval before taking action, then routes an approved fix to the worker assigned through the profile, using the usual slot and handoff rules. Verify the worker's session before sending a task and avoid duplicate wakes. If authority or access is missing, ask for the required decision once and record the blocker.

## Optional local monitor gate

[incident.py](../../scripts/incident.py) uses Python 3 and SQLite. An owner can enable it for a specific project and monitor stream. The operator verifies the local adapter and fixes the database directory, project, source and destination in the adapter's configuration. Run it under a local account with access to the private Orchestrator directory. Keep that directory outside the checkout beside the project profiles, and restrict writes to the operator and trusted local monitor. A check payload supplies only the incident number and observation time. Route each independent incident stream under its own source name.

For example, provision a stream in a private synthetic directory that already exists. The last two commands assume a synthetic clock or current Unix timestamps in milliseconds. Use a later time for the independent observation.

```text
python -B incident.py --directory PRIVATE_DIR sample local-monitor configure 30000
python -B incident.py --directory PRIVATE_DIR sample local-monitor observe 1 CHECKED_AT active
python -B incident.py --directory PRIVATE_DIR sample local-monitor check
```

Pass `{"episode":1,"observed_at":EVENT_TIME}` on stdin for the last command, replacing `EVENT_TIME` with the integer timestamp of the event. In this example both timestamps must be within 30 seconds. Supply `active`, `recovered` or `unknown` to `observe` from an independent monitor check. Use the same episode number until recovery. After recording `recovered`, give a new incident a larger number. A new stream starts disabled and `configure 0` disables it again. After re-enabling, take a fresh observation. The episode and claim history still apply.

Only `WAKE` permits the caller to request one check in the verified destination. Use a fixed prompt. `SKIP` means there is no turn to request. `REVIEW` exits with status 1 and calls for manual reconciliation. The gate records the decision before printing it. If the caller loses the result, run `inspect EPISODE` with the same project and source. `CLAIMED` means the gate claimed the episode. It can still be claimed if the final check canceled the launch. Keep the claim history across restarts.

### Optional Codex delivery

With the owner's approval, the verified adapter may pass two more arguments to `check`: `--codex-exe ABSOLUTE_PATH --expected-controller THREAD_UUID`. The expected thread must match `roles.controller` in the private project profile. Reconfirm the destination with the owner before changing this setting. On Windows, run the Python wrapper as a hidden process or through `pythonw.exe` with stdin and stdout redirected.

The script attempts to queue one fixed prompt. It discards the command output to avoid waiting on inherited pipes. A zero exit yields `UNCONFIRMED`; a canceled attempt, error or timeout yields `REVIEW`. Read back the same controller session, and use `inspect EPISODE` if the outcome is uncertain. `CLAIMED` only confirms that the gate recorded the claim. If you have evidence that no message was sent and the incident still warrants action, hand off the check manually in that same controller session with the owner's approval. Keep the claim and leave automatic retry disabled.
