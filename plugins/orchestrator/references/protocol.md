# Operating a project queue

Resolve resources from the installed plugin root, two levels above each skill directory. Use the [Codex Desktop adapter](../adapters/codex.md) or equivalent capabilities on another host. Use the same host and private database for all sessions in a project. The controller is the only writer. The local ledger coordinates cooperative sessions. It cannot authenticate callers, enforce production access or override the project's locks.

## Read and write

Run Python 3.10+ with the absolute path to `scripts/queue.py`. Send one JSON object on stdin. The command returns JSON with version and result. It exits 1 on refusal. The default database is ~/.orchestrator/state.sqlite. Use --db with the same absolute path for a separate installation. Keep it outside repositories. Store opaque IDs and evidence references only. Never pass secrets, message bodies or personal data.

- Read with `{"action":"status"}` or include a project key. Check live sessions, issues and external operations before acting on a snapshot. Missing state for a known deployment requires reconciliation.
- Resolve defaults with `{"action":"settings","layers":[]}`. Supply overrides in order from private global settings, project configuration and task decisions. Omit missing layers. The included model map targets the Codex adapter. Other hosts supply their own mapping.
- For each mutation include action, project (stable local profile key), actor (actual controller session ID) and generation from the latest read. Use 0 for enrollment. A rejected or uncertain write requires a fresh read and a check of the actual effect. Never replay a launch, merge, deploy or message based on an error alone.
- Verify plugin version at each handoff. Finish an operation under the rules it started with. On a major or schema change, stop new dispatch until the owner approves migration. A marketplace refresh alone does not establish which version a session loaded.

## Local profile

Before enrollment, create a private profile. Use a lowercase project key with letters, digits, hyphens or underscores. Read `{"action":"profile","project":"app"}` at each handoff and timer tick. Profiles and settings live beside the selected database. The private file `projects/app.json` (default `~/.orchestrator/projects/app.json`) contains the following fields. Keep owner decisions in the source. Store only operational restrictions and references in policy.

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
4. For a held slot supply grant on every transition. Before notifying the worker, `begin` with the exact operation and target. Group related checks and the authorized release in a single sequence. Keep it in flight until the worker reports a safe outcome. A timeout, expiration, interruption, failed handoff or unresolved external effect freezes transfer. Verify external results before `settle` with evidence. If a release sequence stopped before any external change, include no_effect_proof referencing the independent verification. This exception ends at the first external effect. When the deployment is verified, include the release object below even for pending delivery. Read back pending and in_flight. While pending, the only recovery is another settle with the same revision and required destinations, preserving all SENT receipts. Number each destination's attempts from 1 using `attempt`. Only a new send after NOT_SENT increments it. Resolve UNKNOWN with the original attempt and a reconciliation evidence reference in that receipt. Never treat a successful state write as proof of delivery. A grant permits one begin. Use `renew` to rotate a settled grant before another attempt.
5. `yield` takes evidence of a safe stop. A verified release survives yield. Keep the claim for acceptance and use a new request number for each protected sequence. `done` takes evidence of acceptance, plus the same release object for release work. Only the matching grant can release the slot. Local completion needs no grant. Keep required publication receipts outside disposable worktrees. If the project has an unresolved effect, record the blocker in the issue and retain ownership until resolved.

## After a verified release

After any post-release request, local `done` requires the last request number supplied by the worker, even after withdrawal. Never fill it in from the ledger. For acceptance use `check`. For an approved routing rollback that leaves the deployed revision unchanged use `shared`. Neither can deploy, resend notices or replace the release record. Never count a rollback as acceptance of a failed change.

For a separate authorized fix verify the current deployment and release gates first. Use `correction` on the same claim. Include `corrects` (current revision), `revision` (new immutable revision) and `decision` (approval reference) in the request. Use full commit IDs for Git. Stop and reconcile any match to an earlier abbreviated commit before requesting a correction. If a merge creates an unknown revision, separate the merge from deployment only when the project allows it and the merge cannot deploy. Otherwise stop until the exact candidate is known.

Verify the grant against that request. Repeat the new revision at `begin` and in the release object at `settle`. Check only the new release range for notices. Never reuse an earlier delivery or trigger a new one for the previous range. Pending delivery holds the slot. On `yield` or `done` the latest verified release replaces `release` and its predecessor moves to `previous_releases`. Use the latest release object for completion. Never redeploy an earlier revision under this claim.

## Release evidence

The project release procedure owns announcements. Inspect its deployed range and policy before deciding which destinations are required. Compare each receipt with the actual deployment and approved chat and topic. Map destinations to opaque aliases. Pass a release object to settle and done. To check it without changing state send its fields with action set to acceptance.

```json
{"revision":"rev-a","deployed":"rev-a","verified":true,"proof":"deployment-42",
 "required":["updates"],"receipts":[{"revision":"rev-a","destination":"updates",
 "result":"SENT","message_id":123}]}
```

A missing receipt, NOT_SENT or UNKNOWN leaves delivery open. Show deployment success and outstanding delivery separately. Check the original destination before reconciling uncertainty. Only the project's sender can retry a confirmed failure under existing authority. Never repeat a deploy to recover delivery. For a release without required announcements use an empty required list and a skip_reason grounded in project policy. For multiple destinations require a receipt for each. Keep incident alerts and direct client messages separate.
