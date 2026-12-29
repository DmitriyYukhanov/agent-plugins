# Plugin compatibility

Use this guide to check what a plugin needs before you install it. A shared skill
can use the tools its host provides. Hooks, account access and desktop controls
depend on the host and its configuration.

## Host requirements

| Plugin | Where to run it | What to check |
| --- | --- | --- |
| `claude-md-slim` | Claude Code configuration | The scripts can run in another shell. Claude Code determines when to load `CLAUDE.md` and path-specific rules. |
| `codex-collaboration` | Claude Code with the Codex companion | Check authentication for both models, handoff and cancellation. |
| `humanizer` | Shared editing skills | Keep the bundled English and Russian rules with the skill. The Russian scanner is optional. |
| `implementation-prd` | Shared planning skills | The scaffold needs Bash. Check the target folder before generating files. |
| `issue-to-pr` | Claude Code or Codex | Requires Bash, Git and an authenticated GitHub CLI. Check repository permissions and merge rules before starting. |
| `learning-guide` | Shared guide workflow | Rendering needs Node.js. Diagrams use the CDN listed in the renderer guide. |
| `orchestrator` | Codex Desktop with Python 3.10+ | Check access to project chats and scheduling. Install `issue-to-pr` for development assignments. See the [desktop adapter](../plugins/orchestrator/adapters/codex.md). |
| `python-dev` | Shared development skills | Use the project environment for pytest. A host without the Claude reviewer can follow the review instructions directly. |
| `seo-pulse` | Shared search and visibility skills | Search reporting needs Search Console access. Weekly reports and public-page checks use Python 3.11+. You can review saved answers without Search Console. Verify which URLs the project owns before classifying citations. |
| `tg-essentials` | Shared Telegram workflows | Account tools need Python 3.12, your own Telegram API credentials and a separate login. Bot alerts and announcements require their own destinations and permissions. |
| `tg-voice` | Claude Code download hook | The local helper needs Python, faster-whisper and a model. Check the hook with a downloaded voice note before relying on automatic transcription. |
| `typescript-dev` | Shared development skills | Use the project's test runner. Follow the review steps directly if the host lacks a reviewer adapter. |
| `unity-dev` | Shared Unity workflows | Running tests requires Bash, the Unity project and its matching editor. Claude agent adapters are optional. |

## Other hosts

For hosts that support [Agent Skills](https://agentskills.io/specification), install the
skill directory with its scripts, references and assets. Check which tools and
permissions the host exposes before starting work. GitHub Copilot CLI
[accepts marketplace manifests](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference#marketplacejson).
We haven't verified this collection in Copilot.

For host-specific packaging, see [Claude Code plugins](https://code.claude.com/docs/en/plugins-reference)
and [Codex plugins](https://developers.openai.com/plugins/build/plugins).
Review hook commands and trust settings separately on each host.

## Verify an installation

1. Confirm the installed version and ask the host to select a skill for a typical task.
2. Check that the selected skill can open its bundled resources and complete a read-only example.
3. Repeat the request and try one outside the skill's scope. Check for duplicate actions and incorrect selection.
4. Use an authorized test destination for any live action. Verify the result there and record the host, version and remaining limits.

The [catalog tests](../scripts/tests/test_catalog.py) check the files in this repository.
They can't confirm host discovery, access to a live service or delivery of a message.
