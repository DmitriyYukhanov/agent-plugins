# Changelog

## [1.39.0] - 2027-01-02

### Changed

- Default to GPT-6.2 Sol Medium for Codex control centers, controllers, supervisors and workers diagnosing isolated bugs.

## [1.38.0] - 2027-01-02

### Added

- Flag unexplained stops and escalate persistent gaps across controller and supervisor checks.
- Show the controller’s status and skip unchanged lists of completed assignments.

### Fixed

- Keep paused and blocked work on hold even after the last acceptance check passes.

## [1.37.0] - 2027-01-02

### Changed

- Correct completed work in the original issue and chat while preserving earlier results.
- Check visual changes on the rendered result and reuse evidence only for unchanged inputs.
- Keep project findings in local reports and stop forwarding them to plugin maintainers.

## [1.36.0] - 2027-01-02

### Changed

- Skip repeat reviews of verified idle queues until something changes or a check falls due.
- Check controller recovery before waiting and measure the cost of scheduled supervision.

## [1.35.0] - 2027-01-01

### Changed

- Carry the agreed criteria from assignment through review and reject results for an outdated specification.
- Defer interrupted work while the shared slot is busy and show the next checks when it clears.

## [1.34.1] - 2026-12-31

### Changed

- Shorten the end-to-end checks for handoffs, recovery and releases.

## [1.34.0] - 2026-12-31

### Changed

- Send a short grant reference and read the approved steps from the queue.
- Skip unchanged project rules on routine checks and flag repeated reviews.
- Finish open handoffs before switching controllers.

## [1.33.0] - 2026-12-31

### Changed

- Reuse queue results for the current decision.
- Let idle controllers finish when they can resume safely.
- Group related checks under one grant.
- Show the actual length and limit when a report field is too long.

## [1.32.0] - 2026-12-31

### Added

- Check the model and reasoning effort of each new Codex worker before it starts a task.

## [1.31.0] - 2026-12-31

### Added

- Stop a verified pre-merge release without losing the record of a push or pull request.

## [1.30.0] - 2026-12-31

### Changed

- Prioritize incident recovery within the useful window and verify the outcome at the destination.

## [1.29.0] - 2026-12-30

### Changed

- Record the next step and any blocker in structured YIELD handoffs.
- Let owners answer decision and acceptance questions in chat or on a card.

### Fixed

- Flag missing or stale chat indicators before pausing automation.

## [1.28.0] - 2026-12-30

### Changed

- Reuse approvals within their scope and ask once per decision across chats.

## [1.27.0] - 2026-12-30

### Changed

- Allow a check series while other workers have no pending slot requests.

## [1.26.0] - 2026-12-30

### Added

- Run related checks under one grant, record receipts locally and yield when another worker needs the slot.

## [1.25.0] - 2026-12-29

### Added

- Generate compact handoffs and show workers the queue state they need for their assignment.
- Summarize local test logs with the exit status, test counts and first error when detected.
- Plan independently acceptable tasks and report measured usage across authorized delegation.

## [1.24.0] - 2026-12-29

### Added

- Track expected results for local handoffs and allow one verified recovery when a worker stops without reporting back.

### Fixed

- Distinguish an interrupted worker from a worker waiting for the owner and show green only during verified work.

## [1.23.0] - 2026-12-29

### Added

- Track agreed acceptance checks and their evidence for each assignment.
- Flag missing checks before yielding a shared slot and carry unresolved checks into the next work session.
- Flag repeated partial acceptance handoffs for supervisor review.

### Fixed

- Clear stale green worker titles when an assignment waits for the owner's decision.

## [1.22.2] - 2026-12-29

### Fixed

- Clear stale green worker titles after verifying that work has stopped.
- Continue approved work after a check or record what it is waiting for.

## [1.22.1] - 2026-12-29

### Fixed

- Stop protected actions when the queue check fails.

## [1.22.0] - 2026-12-29

### Added

- Resume a verified correction after expiry without repeating the merge.
- Show supervisors recent handoff times, corrections and measured usage.

### Changed

- Shorten routine queue replies and limit planning reads to the question.
- Use Astra 6.3 Medium for ordinary development unless overridden.

### Fixed

- Reject stale completion reports after a worker releases its slot.
- Confirm assignments before work and check the next plan when eligible work runs out.

## [1.21.0] - 2026-12-29

### Added

- Verify project permissions during setup and offer optional feedback through an existing route.

### Fixed

- Continue approved planner handoffs and milestone transitions without asking again for verified permissions.

## [1.20.0] - 2026-12-28

### Changed

- Reserve red chat titles for required questions awaiting an answer in that chat.

## [1.19.0] - 2026-12-28

### Fixed
- Clear resolved worker and project-wide decision marks when the owner answers.

## [1.18.0] - 2026-12-28

### Added
- Show worker status in chat titles and flag when the queue needs an owner decision.

## [1.17.0] - 2026-12-28

### Fixed
- Keep an open owner decision from triggering more work in the waiting chat.

## [1.16.0] - 2026-12-28

### Fixed
- Keep Codex heartbeats in their role chats and verify the first scheduled results after setup.

## [1.15.0] - 2026-12-28

### Added
- Mark Codex role chats that are waiting for an owner decision.
- Surface queue conditions and summarize measured observations from existing reports.

## [1.14.0] - 2026-12-28

### Added
- Review finished task branches and remove them only with explicit permission and a verified revision.

## [1.13.0] - 2026-12-28

### Fixed
- Continue across milestone boundaries when acceptance and transition are delegated, and flag decisions that still need the owner.

## [1.12.0] - 2026-12-28

### Fixed
- Keep worker chat access out of planning and route operational requests to the controller.

## [1.11.0] - 2026-12-27

### Added
- Read the project profile, brief queue state and canonical heartbeat prompt in one check.

### Changed
- Track recurring problems through approved feedback and verify whether fixes help.

## [1.10.0] - 2026-12-27

### Fixed
- Recheck deferred worker closure before stopping an idle queue's timers.

## [1.9.0] - 2026-12-27

### Added
- Offer a shorter queue response for routine checks.

### Changed
- Group authorized steps under one grant and keep routine progress updates local.

## [1.8.0] - 2026-12-27

### Added
- Offer standing permission for internal coordination during project setup.

### Changed
- Verify worker cleanup and archival separately from task completion.

## [1.7.0] - 2026-12-27

### Changed
- Confirm worker handoffs at the controller and recover missed callbacks without duplicate grants.

## [1.6.0] - 2026-12-27

### Changed
- Name planner, controller and supervisor chats by role in the owner's language during setup, including reused chats.

## [1.5.0] - 2026-12-26

### Changed
- Default Codex planners to Astra 6.3 Medium.
- Ask one read-only advisor when a plan depends on an architecture decision.

## [1.4.0] - 2026-12-26

### Added
- Offer an opt-in incident workflow.

### Changed
- Choose models by task complexity and constraints.
- Pause both timers on a full agreed pause and resume through the owner.
- Reduce repeated checks and group related protected actions.

## [1.3.0] - 2026-12-24

### Fixed
- Prevent the controller and supervisor from alerting the owner twice about the same incident.

## [1.2.0] - 2026-12-23

### Added
- Reserve a free slot for an approved request in one step.
- Flag recurring coordination problems across projects during existing checks.

### Changed
- Reuse the queue state between consecutive handoff steps.

## [1.1.0] - 2026-12-23

### Added
- Track corrective releases on the same assignment and keep earlier delivery receipts.

### Fixed
- Allow workers to reserve a slot for acceptance and operational recovery after deployment.

## [1.0.0] - 2026-12-22

### Added
- Coordinate issue work in separate sessions and recover missed handoffs.
- Track deployment and announcement results separately across retries.
