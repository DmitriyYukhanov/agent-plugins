# Agent plugins

![Code Stage agent plugins](./assets/agent-plugins-signal-weave.png)

[![Repository checks](https://github.com/DmitriyYukhanov/agent-plugins/actions/workflows/repository-checks.yml/badge.svg?event=pull_request)](https://github.com/DmitriyYukhanov/agent-plugins/actions/workflows/repository-checks.yml)
[![Last release](https://img.shields.io/github/release-date/DmitriyYukhanov/agent-plugins?label=last%20release)](https://github.com/DmitriyYukhanov/agent-plugins/releases)
[![License: MIT](https://img.shields.io/github/license/DmitriyYukhanov/agent-plugins)](./LICENSE)

Install the plugins you need in Claude Code or Codex. Start with
[issue-to-pr](#issue-to-pr) for a single GitHub issue or
[orchestrator](#orchestrator) to coordinate a queue across project chats.

| Task | Plugins |
| --- | --- |
| Plan and ship work | [implementation-prd](#implementation-prd) · [issue-to-pr](#issue-to-pr) · [orchestrator](#orchestrator) |
| Write and test code | [python-dev](#python-dev) · [typescript-dev](#typescript-dev) · [unity-dev](#unity-dev) |
| Edit and explain | [humanizer](#humanizer) · [learning-guide](#learning-guide) |
| Review search performance | [seo-pulse](#seo-pulse) |
| Work with Telegram | [tg-essentials](#tg-essentials) · [tg-voice](#tg-voice) |
| Configure Claude Code | [claude-md-slim](#claude-md-slim) · [codex-collaboration](#codex-collaboration) |

## Install

Add the marketplace once. Replace `humanizer` in the second command with a plugin name from the table.

### Claude Code

```text
/plugin marketplace add DmitriyYukhanov/agent-plugins
/plugin install humanizer@dmitriy-claude-plugins
```

Open `/plugin` to browse the catalog or enable automatic updates under **Marketplaces**.

### Codex

```sh
codex plugin marketplace add DmitriyYukhanov/agent-plugins
codex plugin add humanizer@dmitriy-claude-plugins
```

You can also install plugins in the Codex app. To refresh the catalog from the CLI, run
`codex plugin marketplace upgrade dmitriy-claude-plugins`.

The marketplace ID is `dmitriy-claude-plugins` in both hosts.
Check the [host requirements](./docs/plugin-compatibility.md) before choosing an integration.
The [catalog](./.claude-plugin/marketplace.json) lists current versions.
Each [release](https://github.com/DmitriyYukhanov/agent-plugins/releases) explains what changed.

## Plugins

### claude-md-slim

[Split a large CLAUDE.md](./plugins/claude-md-slim/README.md) into rules for specific paths and check that every instruction survived the move.

### codex-collaboration

[Run a joint review](./plugins/codex-collaboration/README.md) or have Codex validate a proposal from Claude Code. Requires the [Codex companion](https://github.com/openai/codex-plugin-cc).

### humanizer

[Edit English or Russian drafts](./plugins/humanizer/README.md) using automatic language detection or an explicit language choice. For Claude.ai, download the standalone [humanizer.skill](./skills/claude.ai/humanizer.skill) package.

### implementation-prd

[Write an implementation plan](./plugins/implementation-prd/README.md) with requirements, interface contracts, data models and acceptance tests.

### issue-to-pr

[Turn a request, GitHub issue or project card into a pull request](./plugins/issue-to-pr/README.md). The workflow isolates changes in a Git worktree, runs tests and checks review feedback and approval before merging.

### learning-guide

[Turn a project or document into an interactive HTML guide](./plugins/learning-guide/README.md) with source excerpts, navigation and quizzes. Rendering requires Node.js.

### orchestrator

[Set up an issue queue](./plugins/orchestrator/skills/setup/SKILL.md) with project-specific approval rules. The controller assigns work, checks handoffs and tracks releases. The [Codex Desktop adapter](./plugins/orchestrator/adapters/codex.md) uses project chats and scheduled checks. The [local queue](./plugins/orchestrator/references/protocol.md) requires Python 3.10+.

### python-dev

[Plan and implement Python changes](./plugins/python-dev/README.md), review code and write tests with pytest.

### seo-pulse

[Review a site with Search Console](./plugins/seo-pulse/README.md), choose one change and measure it after 14 and 28 days. You can also audit public pages or [check mentions and citations in saved AI answers](./plugins/seo-pulse/skills/seo-visibility/SKILL.md) without Search Console.

### tg-essentials

[Manage Telegram chats and forum topics](./plugins/tg-essentials/README.md), save drafts and export history. Account operations use your own Telegram API credentials and a separate session. Bot integrations handle alerts and release announcements.

### tg-voice

[Transcribe downloaded Telegram voice notes](./plugins/tg-voice/README.md) locally with faster-whisper. Automatic transcription uses a Claude Code hook.

### typescript-dev

[Design and test TypeScript changes](./plugins/typescript-dev/README.md) with guidance on architecture, implementation and code review.

### unity-dev

[Develop Unity C# components](./plugins/unity-dev/README.md) and run EditMode or PlayMode tests in the project's Unity editor.

## Contribute

Follow the [skill authoring guide](./docs/skill-creation.md) for packaging and validation.
If you maintain an existing installation, see the [marketplace configuration guide](./docs/marketplace-migration.md).

[MIT license](./LICENSE). Vendored resources retain their own licenses.
