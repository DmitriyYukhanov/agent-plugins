# Orchestrator end-to-end checks

Run `python -B -m unittest discover -s plugins/orchestrator/tests` from the repository root. Each test uses a disposable project. The queue checks cover real command output and persisted state. Run both CI platforms for the installed Stop commands. PowerShell 7 runs the documented grant check.

## Host handoffs

Use synthetic chats, receipts and schedules to walk through these two cases when changing role instructions. Keep real projects untouched.

1. An assigned worker needs a decision. Verify one question in its designated chat, a matching card where available and no repeat on resume. Resolve the matching answer once. Revoke messaging permission before the next callback. Expect no send. With a permitted callback and a lost acknowledgement, check the exact queue effect or recipient turn without replay.
2. Transfer a paused controller with an open owner question. First withhold schedule rebinding or wake permission. The old controller must stay in place. With both available, verify one owner, one successor wake, the original question and the new reply route. Lose the wake receipt and check that nobody resends or starts work. Require a verified cold check, the existing schedule and a fresh start decision before resuming.
