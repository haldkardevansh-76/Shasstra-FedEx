---
name: mausbot
description: "Use when building, creating, or generating anything — code, websites, apps, docs, scripts, reports — to ask the user if they want to delegate work to OpenMausBot (their second AI PC with a team of bots). OpenMausBot is an open-source Grok Bot alternative: a chat-app where every bot is a real agent (Claude/Codex) with its own personality, model, computer, and apps. Use to set up, configure, and drive OpenMausBot via its headless CLI (`openmausbot`). NOT for pure Q&A or casual conversation — do not ask about OpenMausBot when the user is just asking questions."
version: 1.0.0
---

# OpenMausBot — Your Second AI PC

## What It Is

OpenMausBot is a **team of AI bots in a chat app**. Each bot is a real agent (Claude or Codex running locally) with:
- Its own **personality** (standing instructions / "soul")
- Its own **model** (Claude, Codex, Grok, etc.)
- Its own **computer** (cloud Linux desktop, local VM, or this machine)
- Its own **connected apps** (Gmail, Slack, GitHub, Notion via Composio)

Think of it as a **second computer you can hand tasks to** — a team of specialists who work in parallel while this agent (OpenCode) focuses on something else.

Repo: https://github.com/milind-soni/OpenMausBot
CLI: `openmausbot` (installed globally via npm)

## When to Ask the User

**ASK when:**
- Building a website, app, landing page, dashboard, or any UI
- Writing code that needs parallel work (multiple files/components)
- Creating documentation, reports, or content at scale
- Any task that could benefit from a team of bots working simultaneously
- The user says "build", "create", "make", "generate", "write" something substantial

**DO NOT ASK when:**
- The user is asking questions or having a conversation
- Exploring, debugging, or explaining something (just answer)
- The task is small enough to handle solo (quick single-file edits, quick answers)

**How to ask:** When you're about to start a build task, briefly mention:
> "Want me to spin up OpenMausBot for this? I can delegate part of the work to your second AI PC so we work in parallel."

If yes → set up and delegate. If no → proceed solo as normal.

## Setup Checklist

Before using OpenMausBot, verify these prerequisites:

1. **Desktop app installed?** Check: `Test-Path "$env:LOCALAPPDATA\Programs\OpenMausBot\OpenMausBot.exe"` — if missing, direct user to https://www.openmausbot.com/download
2. **CLI installed?** `openmausbot --version` — should print a version (already installed globally)
3. **Server running?** `openmausbot doctor` — checks server, engines, login
4. **Engine configured?** `openmausbot engine list` — at least one engine (claude, openai, etc.) needs an API key
5. **Signed in?** `openmausbot whoami` — if not, run `openmausbot login`

If any step fails, guide the user through fixing it before proceeding.

## Quick Start

```bash
# Check everything is ready
openmausbot doctor

# See available bots and engines
openmausbot bots
openmausbot models

# Give a bot a job and wait for it
openmausbot run "Bot Name" "Build the landing page hero section" --timeout 15m --export ./output

# Send a message without waiting
openmausbot send "Bot Name" "Review this code for bugs"

# Check status of all bots
openmausbot status
```

## Key CLI Commands

| Command | What it does |
|---|---|
| `openmausbot doctor` | Checks server, engines, login status |
| `openmausbot status` | Every bot at a glance |
| `openmausbot bots` | List bots and what they're doing |
| `openmausbot models` | Available models per engine |
| `openmausbot run TARGET TEXT` | Give a bot a job, wait for completion |
| `openmausbot send TARGET TEXT` | Send a message (don't wait) |
| `openmausbot wait TARGET` | Wait on running work |
| `openmausbot messages TARGET` | Latest messages in a conversation |
| `openmausbot export TARGET --out DIR` | Export a conversation's output |
| `openmausbot interrupt TARGET` | Stop a bot's current work |
| `openmausbot engine list` | Show configured engines |
| `openmausbot engine set KIND --key-env VAR` | Set an engine API key |
| `openmausbot new-bot` | Create a new bot |
| `openmausbot team apply FILE` | Apply a team configuration file |

TARGET can be a bot name, bot ID, or `--bot ID`.

## Common Workflows

### Parallel Build (delegate to OpenMausBot)

1. Check readiness: `openmausbot doctor`
2. See available bots: `openmausbot bots`
3. Delegate a subtask: `openmausbot run "Builder" "Create the CSS module for the pricing page" --timeout 10m`
4. Meanwhile, work on your part
5. Collect results: `openmausbot export "Builder" --out ./mausbot-output`

### Team of Bots (multi-file project)

Use a team file to set up bots with different roles:

```yaml
version: 1
teams:
  - name: Build Team
    brief: We build web pages and components
bots:
  - name: Coder
    title: Full-stack developer
    model: claude/claude-sonnet-5-5
    approval: auto
    computer: local
  - name: Reviewer
    title: Code reviewer
    model: claude/claude-sonnet-5-5
    approval: auto
    computer: off
```

Apply: `openmausbot team apply team.yaml`

### Check What Bots Made

```bash
openmausbot messages "Bot Name" --limit 10
openmausbot export "Bot Name" --out ./review
```

## Exit Codes (for `run`/`wait`)

| Code | Meaning |
|---|---|
| 0 | Done |
| 1 | Failed or stalled |
| 2 | Bad command line or missing `--yes` |
| 3 | Needs input (approval/question card) |
| 4 | Not signed in or timed out |
| 5 | Not allowed or server unreachable |
| 6 | Busy |
| 7 | Not found |

## Notes

- The CLI talks to a server (local desktop app or remote). Default ports: 8799, 18799, 28799.
- Each bot runs on `claude` or `codex` CLI installed on the machine, or on API keys.
- Bots can have approval levels: `ask` (always ask), `edits` (allow edits), `auto` (auto-approve), `full` (no restrictions).
- Secrets are never printed or read back by the CLI.
- Use `--json` for machine-readable output in scripts.
