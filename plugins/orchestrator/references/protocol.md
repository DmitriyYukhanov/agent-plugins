# Operating a project queue

Resolve resources from the installed plugin root, two levels above each skill directory. Use the [Codex Desktop adapter](../adapters/codex.md) or equivalent capabilities on another host. Use the same host and private database for all sessions in a project. Only the controller changes the work queue. Both monitoring roles can claim incident alerts. The local ledger coordinates cooperative sessions. It cannot authenticate callers, enforce production access or override the project's locks.

## Planner scope

Keep the planner role bound to its verified project and session ID, including on reuse or resume. These limits apply throughout this protocol, including live verification and internal messaging. The planner never lists, opens, reads, waits on, polls, manages or messages worker chats, even on request. Do not obtain worker chat activity indirectly through status, control, logs, linked threads in issues, another role or an architecture advisor.

Only forward an explicit owner instruction to the verified assigned controller when authorized under [internal messaging](#internal-messaging). Check only the receipt of that handoff there once, including after a timeout. Report uncertain delivery without resending. Leave execution and monitoring to the controller. Send no unsolicited status requests. For a planning reply, follow [milestone transitions](#milestone-transitions).

## Read and write

Run Python 3.10+ with the absolute path to `scripts/queue.py`. Send one JSON object on stdin. The command returns JSON with version and result. It exits 1 on refusal. The default database is ~/.orchestrator/state.sqlite. Use --db with the same absolute path for a separate installation. Keep it outside repositories. Store opaque IDs and evidence references only. Never pass secrets, message bodies or personal data.

- Read with `{"action":"status"}` or include a project key. Check live sessions, issues and external operations before acting on a snapshot. Missing state for a known deployment requires reconciliation.
- Use `--brief` for routine status and successful queue writes. A response marked `"brief": true` keeps every issue, the worker ID, claim and phase for completed work, active records except previous releases, and full project and slot state. Omit the flag for receipt checks, recovery, closure, corrections or any missing detail.
- Resolve defaults with `{"action":"settings","layers":[]}`. Supply overrides in order from private global settings, project configuration and task decisions. Omit missing layers. The included model map targets the Codex adapter. Other hosts supply their own mapping.
- For each queue mutation include action, project (stable local profile key), actor (actual controller session ID) and generation from the latest verified read or successful write. Use 0 for enrollment. A rejected or uncertain write requires a fresh read and a check of the actual effect. Never replay a launch, merge, deploy or message based on an error alone.
- Verify the loaded plugin version at each handoff. A marketplace refresh alone is insufficient. Keep cached installation paths out of handoffs. If a path disappears, resolve the active root through the host and verify the loaded version, same ledger, authority, grant and lock with read-only checks. Finish ongoing work under its original rules only when compatible. Otherwise retain the grant and reconcile without replaying writes or external actions. On a major or schema change, stop new dispatch until the owner approves migration.

## Internal messaging

Setup offers one optional standing permission for coordination between verified agents in this project. Save a single private `Internal messaging: <scope>; owner decision: <source reference>` entry in the existing profile policy only after the owner explicitly agrees. Use it as a pointer to the decision. Replace or remove the entry when authority narrows or is revoked.

At setup, assignment and resume, verify the controller ID and authorized reply route. Carry the applicable owner decision reference in the handoff. Before sending, verify the original owner decision and current scope against the sender and recipient's project, role, ID and current assignment where applicable, plus the message purpose. Reuse verified permission without asking again while it applies. Reuse unchanged evidence and read only what is needed to verify the decision and recipient. Host restrictions still apply. This permission covers internal coordination only. External sends, other projects and any new operations or access need their own authority.

Honor current denials, limits and revocations. If a send is forbidden, do not ask again. Otherwise, when permission is missing, ask once through the host for that send only and keep the handoff pending. Verify actual receipt at the destination, including after a timeout. On restart after an uncertain send, check the recipient first and leave unconfirmed delivery pending without resending. An issue note preserves evidence but does not prove delivery.

## Worker callbacks

Use the verified reply route and [internal messaging permission](#internal-messaging).

Send REQUEST, WITHDRAW, PIN, YIELD, DONE or BLOCKED once to the verified controller. Include project, issue, claim, worker and any applicable request number, grant and evidence. For REQUEST include kind, operation, target, stop condition and the applicable authorization reference. Before waiting for a response or cleaning up, check the controller's receipt or the corresponding effect in the current queue. A local note or a successful send alone does not prove receipt. Receipt is not a grant. After REQUEST, wait for the explicit grant and verify it against the queue and any required project lock. After PIN, wait for confirmation of the exact revision under the same grant. Other callbacks require no new grant.

If a send is uncertain, check the recipient and queue first. If neither confirms receipt or processing, preserve the evidence and report the handoff problem, including any unavailable route or missing permission. Keep the claim and any required lock pending until reconciled. Follow [worker closure](#worker-closure) separately. Send no duplicate callback or second BLOCKED about a failed callback. Ordinary waits are not blockers.

During an existing check, the controller compares new worker evidence with received callbacks and queue state. If a callback was missed, verify the original worker, claim, applicable request and grant, and check whether it was already handled. Recover only the missing action through the usual readiness, permission, pause and lock checks. Preserve any existing grant and reconcile its handoff. Never issue a second grant for the same request.

Only the supervisor sends this signal, including when asked manually to check progress. The controller handles the missing queue action. The status skill and explicitly read-only checks only report. The supervisor verifies the suspected omission and checks both roles' history for the original callback and any previous supervisor signal. Match project, claim, event type and applicable request or grant, using the original evidence reference when needed. A delivered or uncertain callback or signal rules out another signal for that omission. Diagnose a controller stall after receipt separately. If the omission is confirmed, the controller is not handling it and sending is authorized, signal the controller immediately once with the original evidence and action needed. Verify its response. Respect project permissions, read-only checks and intentional pauses. If sending is unavailable or unauthorized, report the omission without taking over. The supervisor never grants a slot.

## Worker closure

DONE records the assignment outcome. On existing checks, the controller follows up on newly completed, deferred or reopened workers before filtering out done assignments, returning on unchanged state or stopping timers. Do this even if the queue has no active work and generation is unchanged. Record the session ID and why closure was deferred or what would unblock it in the existing checkpoint. Drop the pending entry once the authorized closure is verified. Never wake the worker or replay DONE or a release.

On existing checks, match changes in unarchived session metadata to DONE IDs from `check` or brief `status`, even with a valid checkpoint. If coverage is unclear or the checkpoint is incomplete, match against paginated unarchived metadata. Read full status and targeted evidence only for candidates that may need action. Check archived metadata only to verify an archive action or resolve uncertainty. Before automatically stopping timers, give a worker still active after the last DONE one recheck on the next existing check. Mark it used in the checkpoint, then apply normal stop rules. Respect an explicit stop and preserve pending closure without keeping timers running solely for closure or a human decision.

Before cleanup or archive, verify DONE receipt or processing, idle state, and that no decision, acceptance, new assignment or uncertain effect is pending. Preserve assigned role sessions and any session with a separate active schedule. Use close-session only with explicit authority to close that specific worker and when it can target that worker safely. Cleanup-only and archive-only permissions authorize just their respective actions. Use the host archive action for archive-only. Identify task-owned temporary resources, including worktrees, files and temporary servers, and check for other users before removing files or stopping a process. Preserve shared, retained and unverified resources. Verify the result at the host by exact session ID. If an archive is uncertain, check archive state before any retry. If closure is pending or uncertain, report the reason and retain evidence for the next existing check.

## Quick checks

On each scheduled tick run `{"action":"check","project":"app","role":"controller"}` once in place of separate profile and status reads. Use `supervisor` for that role. The response has version, `brief: true`, and `result` with resolved `profile`, brief `state` including DONE worker IDs (`null` before enrollment), and `prompt`. Verify project and role. If `check` fails or returns incomplete state, use `status` for diagnosis only and keep watching known deadlines. Reconcile state before acting.

Compare with the last verified checkpoint. Inspect changes and due work, including replies, owner decisions, deadlines, session state, PR and CI changes, and timer health as applicable. Compare current content, revision or modification time. Generation alone can miss a late signal or edit. Reuse unchanged evidence, recheck required live state and locks, and finish silently if nothing changed or is due. Report the first relevant error with context and a reference.

Compare the entire scheduled instruction with `prompt` on existing ticks. At setup or an authorized update, leave an exact match alone. Before replacing any different text, verify and preserve all current restrictions and authority against the original decisions. Keep work and decisions at their sources. Replace stale exceptions and references in the private profile, and urgent steps and deadlines in the existing checkpoint. Replace the whole prompt with `prompt` and verify the host's saved text. If transfer is incomplete or editing is unauthorized, leave the old text intact and record drift once. Use the existing timer.

On a full agreed pause, stop both timers only when no operations, deadlines, expected machine results or uncertain effects remain. Preserve the owner decision and recovery route, and respect the verified profile's restrictions. Keep safeguards active while work remains.

## Milestone transitions

Check the next authorized issues before completing a milestone and at the boundary. Report verified results, risks and recovery steps. Accept on simulated evidence only within verified owner delegation and the agreed product scope. Continue when acceptance and transition are authorized and required gates pass. Park work that depends on a missing decision, and continue independently authorized work where allowed. Preserve explicit pauses, owner prohibitions, manual gates and existing holds.

Only the assigned controller requests a missing plan. Verify planning and messaging authority, check for an existing plan or handoff, then record the pending request in the existing checkpoint before sending once with the scope and original owner decision reference. Check receipt under [internal messaging](#internal-messaging), including after a timeout. After interruption with a pending checkpoint, send only if evidence confirms no attempt took place. The planner verifies delegated scope and replies when authorized with only the result link, including when no useful work remains.

Select and start new items from the plan only under verified original delegation to select, accept and start work in that scope. Verify the approved list, dependencies, limits and gates. Planning authority alone covers the plan. If the goal is complete, record completion. An empty board alone creates no decision or backlog.

## Owner decisions

Ask promptly when a human decision is needed. Verify the role and messaging authority, honor read-only checks, and check the designated chat for an existing question. Open with **🔴 DECISION NEEDED** (localize the label) and the project or issue. Include the question, recommendation, what is blocked or can continue, and where to reply. Workers ask in their own chat in an ordinary assistant message.

Only the controller and supervisor use the [alert claim](#incident-alerts). Both use `<project>:decision:<original gate or event ID>`, with a new ID for a distinct decision. On heartbeats use NOTIFY only after a successful claim. Keep repeated checks silent while the question is pending.

## Incident alerts

The controller reports incidents. While it handles an incident the supervisor stays silent. The supervisor may step in for a confirmed omission or a distinct risk requiring a different decision. Check both sessions for an earlier alert, including alerts before this version.

Immediately before an owner alert, run the following command with the current generation and your own actor and unique host turn ID. It records a decision separately from the work queue.

```json
{"action":"alert","project":"app","generation":12,"actor":"session-a","turn":"turn-7","incident":"app:missed-window:2026-12-23T15:40Z"}
```

Use `scope:risk-code:event-id`. Scope is the ticket number for a ticket-specific risk and the project key for a shared outage. For a shared schedule outage use `missed-window` and the first missed scheduled time in UTC minutes across the project. The command normalizes this code to project scope even if a ticket surfaced it. For a local monitor, both roles use `project:monitor:source:episode`, replacing project, source and episode with the verified profile key, monitor source and episode number. Independent sources keep separate keys even when episode numbers match. For independent ticket failures use `ticket-window` with the ticket number and its own scheduled time. Never key by detection time, role or message text. Reuse the original key until recovery. The supervisor supplies an `omission` evidence reference or a `risk` reference for a separate actionable risk.

Choose NOTIFY only on `notify:true`. A claim is not delivery proof. On a refusal refresh stale state. On an uncertain result or existing claim check the recorded turn and destination. Stay silent while active or uncertain. Only after confirming the recorded turn ended without notifying, retry with its exact `failed_turn` and an `omission` evidence reference in a new turn. Never use this for product announcements or worker messages.

## Local profile

Before enrollment, create a private profile. Use a lowercase project key with letters, digits, hyphens or underscores. Read `{"action":"profile","project":"app"}` at each handoff. Scheduled checks already include the resolved profile. Profiles and settings live beside the selected database. The private file `projects/app.json` (default `~/.orchestrator/projects/app.json`) contains the following fields. Keep owner decisions in the source. Store only operational restrictions and references in policy.

```json
{"schema":1,"plugin_major":1,"project":"app","source":"org/repo#1",
 "roles":{"controller":"session-a","supervisor":"session-b","planner":"session-c"},
 "schedules":{"controller":"timer-a","supervisor":"timer-b"},
 "settings":{"parallelism":"sequential"},"policy":[]}
```

The profile command applies `settings.json` (default `~/.orchestrator/settings.json`) if present, then project settings and optional task overrides. Validate profile identity against the host and current issue before each mutation. Never override CODEX_THREAD_ID. A project verifier may require a separate native lock. Mirror the same grant, owner, issue and expiry to that verifier before handoff. Remove only that exact lock after reconciliation and before final transfer. Retain the queue slot on mismatch. Never release or replace a legacy grant during migration. To replace a controller, pause the queue, reconcile all effects and disable its triggers. Update only the profile's controller. Have the outgoing controller run `transfer` with controller (verified successor ID) and evidence of approval. Verify the same key, assignments and pause before a fresh start decision. Pre-release schema 1 is read-only. Version 1.1 reads existing schema 2 queues without migration. The first post-release request temporarily marks the project as schema 3 so older writers refuse it. Use 1.1 or later for every role before starting that sequence. The marker returns to 2 when the last such assignment finishes.

## Transitions

1. `enroll` takes distinct controller, supervisor and planner session IDs plus source (roadmap reference). The new entry starts paused. `resume` and `pause` take decision (evidence reference) and decision_at (original decision or authorized trigger time in Unix milliseconds). Never substitute the retry time. Recheck newer holds. Keep schedules and the recorded pause consistent.
2. `claim` takes issue (lowercase owner/repository#number) and release_required (boolean). Reserve before launching. To migrate an existing assignment while paused, use `adopt` with issue, release_required, worker and evidence instead of claim and bind. For an already shipped task, include the verified release object in `adopt`. Resolve pending effects under the original lock first. After an uncertain launch, find the session by claim and issue or leave the claim parked. Never launch twice. Only after the owner cancels and a host lookup confirms no session was created, pause and `cancel` the unbound claim with issue, claim, decision and no_session_proof. Keep the evidence in the source. For `bind` and all following actions pass issue, claim and worker (session ID).
3. The worker numbers its requests from 1, increasing once per new request within the claim. Use that same integer `request` for request, withdraw and grant. Never substitute the latest number for a missing one. `request` takes operation, target and kind. Use `check` for verification, `shared` for protected work without deployment, `release` for the first deployment and `correction` for a new revision after a verified release. Treat an auto-deploying merge as a deployment. Record one pending request until `withdraw` or `grant`. Recheck readiness, permissions, base and dependencies before granting. Grants cover one scoped sequence on a named target. Keep the project's own verifier and lock synchronized before handoff. Different projects sharing a target must also use the target's common lock.
4. For a held slot supply grant on every transition. Before notifying the worker, `begin` with the exact operation and target. Request and grant one sequence for a preparatory check, the authorized action and immediate verification when they share an approved goal, target and grant boundary. Name the stop condition. Stop before a new effect, scope or target, or if a separate approval is needed, a required gate fails, or authority or readiness changes. Run all required gates and live checks at their required boundaries. Keep it in flight until the worker reports a safe outcome. A timeout, expiration, interruption, failed handoff or unresolved external effect freezes transfer. Verify external results before `settle` with evidence. If a release sequence stopped before any external change, include no_effect_proof referencing the independent verification. This exception ends at the first external effect. When the deployment is verified, include the release object below even for pending delivery. Read back pending and in_flight. While pending, the only recovery is another settle with the same revision and required destinations, preserving all SENT receipts. Number each destination's attempts from 1 using `attempt`. Only a new send after NOT_SENT increments it. Resolve UNKNOWN with the original attempt and a reconciliation evidence reference in that receipt. Never treat a successful state write as proof of delivery. A grant permits one begin. Use `renew` to rotate a settled grant before another attempt.
5. `yield` takes evidence of a safe stop. A verified release survives yield. Keep the claim for acceptance and use a new request number for each protected sequence. `done` takes evidence of acceptance, plus the same release object for release work. Only the matching grant can release the slot. Local completion needs no grant. Keep required publication receipts outside disposable worktrees. If the project has an unresolved effect, record the blocker in the issue and retain ownership until resolved.

## Shortest safe handoff

For a fresh, approved request on a free slot use `reserve` with the same fields as `request`, including the worker's request number. This performs request and grant in one transaction and advances generation once. Failure records neither. Reconcile on refusal or timeout. Never reserve a pending request again.

- Start with profile and status. Recheck authority, dependencies and readiness. Respect older pending work. Reserve, write and verify any project lock, then begin. If the lock write fails or the records disagree, keep the same unused grant. Do not begin or notify the worker. Reconcile under that grant before proceeding. Compare the final state with the lock before handoff.
- On return read fresh status, verify external evidence and settle. Inspect the returned slot. If safe, remove the matching project lock, then yield or finish. Verify the final result.
- Each write returns the committed state. Use its generation directly between steps. Keep fresh reads after interruptions and at handoff boundaries.

## After a verified release

After any post-release request, local `done` requires the last request number supplied by the worker, even after withdrawal. Never fill it in from the ledger. Use `check` for verification within project limits and `shared` for other approved operations that leave the deployed revision unchanged, such as a routing rollback. Neither can deploy, resend notices or replace the release record. Never count a rollback as acceptance of a failed change.

For an authorized fix verify the current deployment and release gates. Request `correction` on the same claim with `corrects` (current revision), `decision` (approval reference) and the new immutable `revision`. Verify the grant and repeat the revision at `begin`. Use full commit IDs for Git. The queue treats 4–64 hex digits as Git IDs, including old abbreviations. Prefix opaque identifiers that could match, such as `build-1234`. Reconcile ambiguous IDs first. Never redeploy an earlier revision.

If the commit ID depends on a merge, use the reviewed integration `tree` in place of `revision` at request and begin. This requires a separate deploy step. Stop if the merge can deploy automatically. Keep the grant through the merge. Before deployment the worker sends PIN once with the same grant and request number, the merged commit ID (`revision`), its full `tree` ID and evidence. The controller independently verifies the approved head, base, merged commit and matching tree, then records `pin` with those fields. The CLI compares IDs and stores the evidence reference. Wait for confirmation of the pinned revision and recheck ownership before deploying. Hold on any mismatch.

At `settle` supply the release object for that exact revision. Check only the new release range for notices. Never reuse an earlier delivery or notify the previous range again. Pending delivery holds the slot. On `yield` or `done` the new release replaces `release` and its predecessor moves to `previous_releases`. Complete with the latest release object.

## Recurring problems

Use existing reports to spot missed handoffs, duplicate wakes, repeated approvals or reads, corrective releases, identical requests or runs, PID polling during normal handoffs, disproved blockers, scope creep, measured excess cost and effective model mismatches. Account for overrides. Exclude required new-SHA checks, changed inputs, real deadlines, owner waits and approved scope changes. A wait, error, lock check or required verification can justify a reread. Count each operation once. Qualify two distinct operations with the same cause or one confirmed serious safety failure.

Optional private `control.json` beside the database keeps `host` and `center` for the existing route. Feedback adds the `maintenance` session, covered `projects`, owner `decision` reference and `proposal` scope reference. Verify direct owner approval for each hop, both endpoints and project scope. Legacy routes and project-only permission confer no feedback authority. Honor pauses and read-only checks.

The supervisor sends once per project and cause when the project meets the threshold. On a portfolio review, the center can combine two isolated observations with the same cause from existing reports across projects. One verified center handles observations sequentially and verifies the originals meet the threshold before forwarding once per cause. Before either send, check recipient history, open findings and pending sends. Keep the finding in the report if authority or history is uncertain. Record the pending send in the existing report before sending and apply [receipt checks](#internal-messaging). Send the plugin version, opaque operation references, impact and a regression case. Keep commands, raw logs, secrets and project data out of feedback. Use existing checks. Project management, access changes, wakes and releases require their own authority.

Maintenance verifies direct owner delegation, including scoped standing approval, before small plugin fixes. Architecture, default model, access, schedule and release policy changes need separate approval. Confirm the cause and replace the rule where it lives. Remove copies instead of appending to skills or prompts. Prefer deletion or mechanical checks. Keep examples synthetic and project data out of Git. Require regression coverage, independent review and normal PR and CI gates. Verify release and global update.

On its next ordinary check, the supervisor matches version and cause to the existing report. Compare equivalent operations for missed handoffs, duplicates, owner interventions and cost by effective model and override. Separate cached input, uncached input and output. Mark missing measurements unknown and keep the effect unknown until comparable live evidence exists. If a verified fix regresses, confirm the threshold again and update the same finding once through the same route. Stop after a failed attempt, report unresolved risks separately and require a new owner decision for another fix.

## Release evidence

The project release procedure owns announcements. Inspect its deployed range and policy before deciding which destinations are required. Compare each receipt with the actual deployment and approved chat and topic. Keep a stable one-to-one mapping between destinations and opaque aliases across releases. Verify the mapping against project records before accepting a receipt. A renamed alias can hide reuse of a message ID. Stop on any ambiguity. Pass a release object to settle and done. To check it without changing state send its fields with action set to acceptance.

```json
{"revision":"rev-a","deployed":"rev-a","verified":true,"proof":"deployment-42",
 "required":["updates"],"receipts":[{"revision":"rev-a","destination":"updates",
 "result":"SENT","message_id":123}]}
```

A missing receipt, NOT_SENT or UNKNOWN leaves delivery open. Show deployment success and outstanding delivery separately. Check the original destination before reconciling uncertainty. Only the project's sender can retry a confirmed failure under existing authority. Never repeat a deploy to recover delivery. For a release without required announcements use an empty required list and a skip_reason grounded in project policy. For multiple destinations require a receipt for each. Keep incident alerts and direct client messages separate.
