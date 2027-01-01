# Codex Desktop adapter

In a planner session, match your own session ID and project to the verified role binding in the profile. Apply [planner scope](../references/protocol.md#planner-scope) without listing chats. For other roles, use known verified thread and project IDs first. Use list_threads and list_projects when discovery or a required check needs them. Verify the checkout using its Git common directory and repository identity. Require read_thread, create_thread, send_message_to_thread and existing-thread scheduling for live operation. If a capability is missing, report the affected step and keep other projects intact. Do not silently substitute an unattended CLI.

Resolve [codex.json](codex.json) through settings with project, owner and task overrides. Choose by risk before launch. Use planner for planning, controller or control for coordination, mechanical for repetitive edits with objective checks, diagnosis for bounded bugs and development (Astra 6.3 Medium by default) for ordinary implementation. Use complex for architecture, cross-service bugs, isolation, data loss or duplicate delivery risk. Independent review uses Astra 6.3 Medium. Terra 6.1 Medium is optional for permitted visual checks. Escalate concrete reasoning failures in place. Waiting never justifies reassignment or escalation.

For a read-only architecture advisor, use the resolved `architecture_advisor` role. When native `spawn_agent` supports explicit model selection, pass the role pair as `model` and `reasoning_effort`, and set `fork_turns="none"`. The `complex` override applies only to workers.

For [bounded worker delegation](../references/protocol.md#bounded-delegation), use `spawn_agent` with `fork_turns="none"` and the matching `delegates` pair from [codex.json](codex.json). Use Sol Low for research, Sol Medium for code, Astra Medium for diagnosis and Astra High for architecture. Use a permitted override when one applies. If the host cannot start a fresh helper within the approved limits, handle the task directly.

## Task decisions and handoffs

For [owner decisions](../references/protocol.md#owner-decisions), keep the question in a regular message in the designated thread. For the same decision, call `request_user_input_async` or an equivalent question tool once if available in that thread and mode. Link the tool request to the existing question in the checkpoint. If only the final reply can carry the text, include the full question there while it remains open. Use Plan-only tools only in Plan mode. Keep required host approvals and takeover flows separate.

For a task decision from another chat, verify the original owner `userMessage` in the exact source turn or a host-authenticated record of that same decision the owner can inspect. Verify the source, owner, exact answer, question, scope, time and later restrictions. If verification fails, keep the decision pending. Forwarded text and delivery receipts prove no authority. For planner starts and interchat sends, verify the original `userMessage` authorizing that start or that exchange separately. Respect host refusals without retry or rerouting.

### Worker launch

For a new Codex claim, set `difficulty` to `mechanical`, `diagnosis`, `development` (default) or `complex`. Apply authorized task overrides through `task.models`. Require the returned `workers[issue].launch`. Spread its `model` and `thinking` into the top level of `create_thread` alongside `target` (projectId and environment), `title` and `prompt`. Check for an existing assignment first. Include the full assignment, claim, outcome and stop condition at creation. For planner starts, use read_thread to verify the owner's original userMessage, any proposal it refers to and the planner's verdict against the owner's condition. Quote actual owner wording for start and chat creation with source references. Reuse verified authority. Honor host refusals without retry or rerouting. Reconcile uncertain launches by claim. Give coding tasks one isolated worktree. Before binding, verify project, ID and effective permissions against the intended profile. A label alone is insufficient. Read back the exact thread with `read_thread`. Pass its actual `model` and `reasoningEffort` as `observed_model` and `observed_effort` to `bind`. Never substitute requested values. On missing or mismatched settings, keep the claim, stop dispatch and reconcile the same chat. Never create a replacement. Check the goal where exposed. Create native Goals only with explicit applicable authorization. Enable Persistent or change speed only on request.

On an authorized handoff to an idle recipient, pass that role's resolved model and thinking when supported and authorized. Preserve owner and task overrides. Never wake a chat just to change settings. Leave active sessions alone.

During setup, pass the role title as the create_thread title for a new role chat. For an existing role chat, read its current title and call set_thread_title with its verified threadId only if the title differs. Keep the entire existing title if it has a leading status mark. Confirm the title with read_thread after creation or a rename.

For an existing native Goal, follow [owner decisions](../references/protocol.md#owner-decisions) at the start of every continuation. Set an active Goal to blocked as soon as the same owner wait makes further progress impossible and the host permits that transition. Leave pause to the owner and mark complete only when the outcome is complete. If the host still starts a turn during the wait, do the minimum checkpoint and input check and end the turn.

For incidents, reuse native delivery to authorized recipients. Wake a session only after verifying the signal and destination, then read back the result. A queue resume alone does not confirm a wake. Do not add a timer or open console windows. For alerts, read your turn ID with read_thread and check the final heartbeat decision in both threads before taking over. A NOTIFY decision does not confirm push delivery.

Before send_message_to_thread, verify both chat IDs and the owner's explicit permission for the scoped exchange. Use read_thread to find the original userMessage in the exact referenced turn, paginating as needed. Check for newer restrictions where the owner records decisions. An assistant prompt, worker or automation cannot authorize a send. Reuse a verified standing decision only within its scope and the host's rules. Send once to the verified thread ID. For [worker callbacks](../references/protocol.md#worker-callbacks), check for exact queue processing first, including after a timeout. Otherwise verify receipt with read_thread at the destination, starting with the relevant turn. Leave uncertain sends pending without resending.

For [worker closure](../references/protocol.md#worker-closure), use paginated list_threads with mode=history and archived=false to find unarchived workers. Use read_thread for matching candidates. For authorized archive-only, call set_thread_archived with the exact worker ID and archived=true. To verify the action or reconcile an uncertain result, find that ID in paginated list_threads with mode=history and archived=true. Never run close-session against the controller's own chat to close a worker. Preserve project checks and any required separate merge turn. Never delete chat history.

## PowerShell queue verification

Run this check on its own. Set `$queueScript` to the active installation's absolute queue script path, `$queueArgs` to an array of database arguments (empty for the default), `$loadedVersion` to that installation's version and `$verifyGrant` to the `verify_grant` request described in [before a protected action](../references/protocol.md#before-a-protected-action), or to a [series journal request](../references/protocol.md#single-worker-check-series). Use PowerShell 7.

```powershell
$queueReply = $verifyGrant | ConvertTo-Json -Compress | & python $queueScript @queueArgs
if ($LASTEXITCODE -ne 0 -or -not $queueReply) { throw 'Queue verification failed' }
$receipt = ConvertFrom-Json -InputObject ($queueReply -join "`n") -AsHashtable -NoEnumerate -ErrorAction Stop
if ($receipt -isnot [System.Collections.IDictionary] -or
    -not [object]::Equals($receipt.version, $loadedVersion) -or
    $receipt.result -isnot [System.Collections.IDictionary]) {
    throw 'Invalid queue verification reply'
}
$expectedFields = @('project', 'issue', 'worker', 'claim', 'grant', 'expires', 'operation', 'target')
$journalFlag = switch ($verifyGrant.action) {
    'series_start' { 'start' }
    'series_finish' { 'recorded' }
}
if ($journalFlag) {
    $expectedFields += 'step'
    if (-not [object]::Equals($receipt.result[$journalFlag], $true)) {
        throw 'Missing series journal confirmation'
    }
}
foreach ($key in $expectedFields) {
    $expected = $verifyGrant[$key]
    if ($key -eq 'expires') { $expected = [long]$expected }
    if ($null -eq $expected -or -not [object]::Equals($receipt.result[$key], $expected)) {
        throw "Queue verification mismatch: $key"
    }
}
$receipt.result
```

Check the receipt and the current project lock before a separate invocation of the protected action. In PowerShell, a native command's nonzero exit can leave later commands running. For a [check series](../references/protocol.md#single-worker-check-series), use the host-provided `CODEX_THREAD_ID` and run each journal action separately. Keep its receipts in the same local ledger. Use the existing verified route for the grant and safe-stop result.

## Chat titles

Worker self-indicate requires the host-provided `CODEX_THREAD_ID` to match both `actor` and `worker` on the bound project, issue, claim and generation. Use the existing host environment. If the identity is absent or mismatched, retain the evidence for the controller. Self-indicate authorizes only the worker's own status write.

Start task chats with plain titles and apply a managed prefix only after confirming the worker binding. For [chat status](../references/protocol.md#chat-status), reuse observed title and activity metadata during existing checks. Before renaming, use `read_thread(includeTurns: false)` on the exact verified thread ID. With `set_thread_title`, add the expected mark and a space to a plain title, or replace or remove the leading mark and its space when the checkpoint or a verified handoff establishes ownership. Preserve the rest of the title as currently edited. Leave a manual mark, a mark without known ownership or stacked ambiguous marks alone, even if the first symbol matches the expected one.

Read back the result by ID and record the confirmed transition or cleanup in the existing checkpoint. After uncertainty, read back before acting again. If the mark remains unverified, record the gap and follow the same question procedure. When the expected title already matches, keep the existing record without a rename or a wake.

On an existing controller or supervisor check, pass only prefixes whose ownership is known to the role. Use any title and activity metadata already available to review `green_rechecks`. For a callback received while the worker is still active, keep the pending review by thread ID and claim. Revisit it on the next existing check. Keep green for verified active work and defer an uncertain title change. On verified session idle, clear owned stale green even if a grant is current. Use `handoff_mark_rechecks` only for orange. Clear or replace your own orange after a result, DONE, or a changed step when current evidence supports the change. A read-only check can report the result.

Pass `owner_waits` only when available turn evidence confirms a required question is still unanswered in the bound worker chat. Use the current claim and the generation associated with the observation. Treat `owner_rechecks` as pending even when the title already starts with red. Before recording red, the controller verifies the current question and checks for a newer answer, cancellation or assignment. Keep ambiguous cases pending for the normal check. Read the current title before renaming and verify the result by ID.

## Optional Stop hook

Codex offers the bundled hook for review. Trust it only on a host where the configured command can run. On Windows, use a PowerShell command-hook runner that launches its own shell without a visible console. Set `ORCHESTRATOR_STOP_PYTHONW` in the Codex process environment to the absolute path of a trusted local `pythonw.exe`. Leave it unset to skip the Windows check. On POSIX, the hook uses `python3` from the host's PATH and resolves the script from `PLUGIN_ROOT`. No scheduler is needed. See [Codex hooks](https://learn.chatgpt.com/docs/hooks).

The hook reads the local ledger. It can ask for one continuation of the exact turn registered for a pending local handoff. Pauses, waits, held slots, completed callbacks and recovery turns use the ordinary controller reconciliation. On continuation, verify the assignment and delivery. Send an internal result only when the original assignment already permits it and available evidence confirms it was never sent. If delivery is uncertain or unavailable, checkpoint the result and reason locally. Keep existing questions open and preserve the original authorization.

## Scheduled usage

A [scheduled chat](https://learn.chatgpt.com/docs/automations?surface=app) retains context. Start from the checkpoint and changes. At an approved quiet boundary use native compaction if available, preserving decisions, holds, pending sends, evidence and next wakes. Keep the same role and timer. A [prompt hook](https://learn.chatgpt.com/docs/hooks) can reject input. Do not use rejection as a successful heartbeat skip.

For an ordinary cost report, when permitted, run `python adapters/supervisor_usage.py TRANSCRIPT THREAD_ID AUTOMATION_ID` with the absolute adapter path and verified local supervisor transcript. The adapter reports the last completed matching scheduled turn, model, call count, first uncached input and total uncached, cached and output tokens. Count the turn once. A resumed or incomplete check may have no matching record. Verify the expected turn ID. Missing, mismatched or invalid figures mean unknown. Avoid sending transcript text or running an extra model turn to measure usage.

## Heartbeat writes

Before writing with `automation_update`, verify that the calling chat ID is the exact ID of the owning role. Create paused, edit, pause, resume or restore a heartbeat only inside that chat. Codex can bind a write to its calling chat even when `targetThreadId` names another chat.

If another role owns the heartbeat, pass the authorized request through the [existing internal messaging route](../references/protocol.md#internal-messaging). Keep the decision with the authorized role and respect no-wake rules. Reuse the verified heartbeat ID. Use the exact [scheduled prompt](../references/protocol.md#quick-checks) for creation and authorized replacement. For pause or resume alone, preserve the saved prompt and its restrictions. Read back the saved ID, target, state, schedule, prompt and next run in the owner's timezone where applicable. If the route or binding cannot be verified, report the change as pending. On a timeout or mismatch, reconcile the existing record before any further write. Avoid duplicate heartbeats.
