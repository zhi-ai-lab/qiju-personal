# Qiju · 起居

> **Qiju Personal 1.0.0** · Install with the [Codex plugin](#codex-plugin),
> [Claude Code plugin](#claude-code-plugin) or [uv](#uv-cli).
> [Upgrade from 0.7](#update-qiju) · [Check or repair skills](#qiju-doctor) · [Back up or move to another computer](docs/cli-reference.md#memory-and-recovery)

<div align="center">
  <img src="https://raw.githubusercontent.com/zhi-ai-lab/qiju-personal/main/assets/logo.svg" alt="Qiju logo" width="440">
</div>

<p align="center">
  <strong>Your coding agent forgot. Qiju kept the record.</strong>
</p>

<p align="center">
  Local-first, structured session records that let Claude Code, Codex, Kiro,
  Cursor, and future agents continue from verifiable development history.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-216C83.svg" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-475A60.svg" alt="Platform: macOS | Linux">
  <a href="LICENSE"><img src="https://img.shields.io/pypi/l/qiju.svg" alt="License: Apache-2.0"></a>
  <img src="https://img.shields.io/badge/version-1.0.0-27644A.svg" alt="Qiju Personal 1.0.0">
  <a href="https://discord.com/channels/1529020921518624950/1529020922734968884"><img src="https://img.shields.io/badge/discord-community-5865F2.svg" alt="Discord community"></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> ·
  <a href="#how-to-use">How to Use</a> ·
  <a href="#common-scenarios">Common Scenarios</a> ·
  <a href="docs/overview.md">In Depth</a> ·
  <a href="README.zh.md">中文</a>
</p>

Qiju is your secretary. You are the boss — you run the projects and make the
calls; say what's worth keeping: history, handoffs, where the docs live. Qiju
never copies what's already in your files — the code says what the project is;
Qiju records how it grew from nothing into something great. Ask later, and Qiju
remembers everything — no matter which agent you are using.

**What Qiju can do:**

- **One sentence becomes a record** — say "record the handoff" and a structured
  record (title, tags, next steps, the full story) is written for you.
- **Answers like it was there** — "what did we do yesterday?", "why didn't we
  use xyz?" — ask in plain words, get back the actual record, not a guess.
- **Memory across projects** — search this project, another project by name, or
  everything you have ever recorded; a feature you built last month is one
  question away from being reused.
- **Finds the gold** — `/qiju-review` turns last week's records into concrete
  improvements for the next round of development.

**The trait that matters most:** your records outlive everything — the session,
the compacted context window, even the agent vendor. They are plain local files
on your machine. Only an explicit backup can send a snapshot to a configured Git host.

**Across platforms:** one record store, every agent. Qiju installs the same
three skills into Claude Code, Codex, Kiro, and Cursor — record in one, ask in
another, and nothing is lost when you switch.

> [!NOTE]
> Curious about the design, the record format, the storage architecture, and the
> current status? Read [Qiju in depth](docs/overview.md).

## RAG, CAG, or Qiju?

RAG fetches context when you ask. CAG carries it in the prompt. Qiju keeps a
verifiable record of what happened across sessions, projects, and agents.

![Animated comparison of RAG, CAG, and Qiju session continuity](https://raw.githubusercontent.com/zhi-ai-lab/qiju-personal/main/assets/qiju-rag-cag-animation-en.gif)

## Try the demo

Two minutes, nothing to install — a simulated session where **Claude Code**
writes the record and **Codex** picks it up:

**[▶ Play the interactive demo](https://claude.ai/code/artifact/4394e12e-677b-4ccf-af11-477e38c3e0e7)** ·
[中文版演示](https://claude.ai/code/artifact/4802c293-90e2-48d6-94c9-e6684d3eb1d6)

## Installation

First [install uv](https://docs.astral.sh/uv/getting-started/installation/), then choose a method below.
On macOS and Linux, both plugins use uv to install the shared Qiju CLI with
encrypted backup support. Already using Qiju? See [Update Qiju](#update-qiju).

### Codex plugin

Run in Terminal with the Codex CLI installed.

```bash
codex plugin marketplace add zhi-ai-lab/qiju-personal
codex plugin add qiju@qiju-plugins
```

If Codex Desktop was already open, restart it to refresh the plugin list.
Open your project, select the Qiju plugin's **setup** skill and ask it to
install Qiju Personal.

### Claude Code plugin

Run in Terminal with Claude Code installed.

```bash
claude plugin marketplace add zhi-ai-lab/qiju-personal
claude plugin install qiju@qiju-plugins
```

Open Claude Code in your project and run `/qiju:setup` in the chat.
Ask it to install Qiju Personal. If you use both hosts, run setup in each
and reuse the CLI on the second one.

### uv CLI

To install directly, run these commands in Terminal. On Windows, use this path.

```bash
uv tool install qiju
qiju setup
qiju doctor --fix --host claude,codex
```

Use just `--host codex` or `--host claude` if you only use one.
For encrypted Git backups, use `uv tool install 'qiju[encryption]'` in the first step.
See [other installation methods](docs/overview.md#install-alternatives-and-source-install).

### Verify setup

Setup asks how many computers you use and whether to enable manual Git backups.
One computer and local storage are the defaults. You can run `qiju setup` again
to change them. Run `qiju backup --local` to create a local snapshot.
[Encrypted transfers](docs/cli-reference.md#memory-and-recovery) use a dedicated
private GitHub or Bitbucket repository and run only on request.

```bash
qiju --version
qiju doctor
```

For this release, expect `qiju 1.0.0`. Check the [doctor results](#qiju-doctor)
on **each computer** you use. If your shell cannot find the command, add the directory
shown by `uv tool dir --bin` to your PATH and restart the host.
See [host setup](docs/host-integration.md#install-from-a-plugin) for details.

<details>
<summary>Move your records to another computer</summary>

Configure the same private backup repository on both computers with
`qiju setup`. Run `qiju backup` on the original computer. On the new one,
use Bash or Zsh to restore into a new directory and check the records.

```bash
qiju restore --into "$HOME/qiju-restored"
QIJU_HOME="$HOME/qiju-restored" qiju search --scope all --limit 5
```

After checking, point your agents at that `QIJU_HOME` and keep the original
project names. The two computers record independently.

</details>

<a id="start-with-project"></a>

## Your first session

Open a **fresh session** in your project. Try these prompts in the chat.

| Task | Codex | Claude Code |
| --- | --- | --- |
| Save a handoff | `$qiju-log Save today's handoff` | `/qiju-log Save today's handoff` |
| Find it later | `$qiju-search Find today's handoff` | `/qiju-search Find today's handoff` |
| Review your work | `$qiju-review Review this week` | `/qiju-review Review this week` |

The first log registers a new Git project automatically. In a plain folder,
confirm the directory and project name on the first log. Hosts using the same
local store can search each other's records.

## Update Qiju

Back up your data first. Qiju Personal 1.0 reads existing 0.7 records and
monthly Parquet archives in place.

> [!IMPORTANT]
> **Installed 1.0.0 from TestPyPI?** The earlier test build reports the same
> version but cannot restore format 2 backups. Before restoring, reinstall the
> [official 1.0.0 wheel](https://github.com/zhi-ai-lab/qiju-personal/releases/tag/v1.0.0)
> explicitly. For a uv-managed installation, run the following command.
>
> ```bash
> uv tool install --reinstall 'qiju[encryption] @ https://github.com/zhi-ai-lab/qiju-personal/releases/download/v1.0.0/qiju-1.0.0-py3-none-any.whl'
> ```

**Installed through a plugin?** The plugin pins the CLI version. Update the plugin in your
host, run its setup again and ask it to upgrade Qiju.

**Installed with `uv tool install qiju`?** If you left the version unpinned, run these commands.

```bash
uv tool upgrade qiju
qiju --version
```

For a uv installation pinned to 0.7, use `uv tool install 'qiju[encryption]==1.0.0'`
or request the upgrade in [plugin setup](docs/host-integration.md#install-or-upgrade-the-cli).

Installed with pipx or pip? See
[Qiju in depth](docs/overview.md#install-alternatives-and-source-install).

### Check skills after every upgrade

Upgrading the CLI with uv leaves your skill files in place. On **each computer**,
check the hosts you use, even if the CLI already reports the expected version.
For Claude Code, run this in your project directory.

```bash
qiju doctor --host claude
```

If a skill shows `needs setup`, install or refresh it and check again.

```bash
qiju doctor --fix --host claude
qiju doctor --host claude
```

For Codex, use `--host codex` throughout. For both, use `--host claude,codex`.
See [qiju doctor](#qiju-doctor) for other hosts and conflicts.
Open a **fresh session** and try `/qiju-search` in Claude Code or `$qiju-search`
in Codex. To check an existing record in the terminal, run
`qiju search --scope current_project --limit 1`.

## Update projects

If you only use shared skills, the checks above are enough. If you also use
project-local skills, preview the update before refreshing them.

```bash
qiju update --dry-run   # preview what would change
qiju update             # refresh enabled project skills
```

`qiju update` skips projects without enabled local hosts. It can also refresh
existing user-level installations. For projects that predate the registry,
run `qiju update --scan-projects` once to discover and register them.

## qiju doctor

Run `qiju doctor` in a project to check user-level skills and project identity.
Use `--fix` to install or repair user-level skills. It leaves project-local
skills and records in place.

| Command | What it does |
| --- | --- |
| `qiju doctor` | Check shared skills and automatically detected hosts. |
| `qiju doctor --fix` | Install or repair skills for automatically detected hosts. |
| `qiju doctor --host claude` | Check shared skills and Claude Code's access to them. |
| `qiju doctor --fix --host claude,codex` | Set up Claude Code and Codex together. |
| `qiju doctor --host all` | Check every supported host, including ones you don't use. Add `--fix` only if you want to set up all of them. |
| `qiju doctor -h` or `qiju doctor --help` | Show command help. |

Without `--host`, Qiju looks for each host's settings directory or executable.
To choose explicitly, pass one name, a comma-separated list or `all`.
The shared directory defaults to `~/.agents/skills/`. Qiju checks
`qiju-log`, `qiju-search` and `qiju-review` there before checking host paths.

| `--host` | Default skill location | How Qiju installs the skills |
| --- | --- | --- |
| `codex`, `cursor`, `grok` | `~/.agents/skills/` | Use the shared files directly. |
| `claude` | `~/.claude/skills/` | Link each skill to the shared directory, or copy it if linking fails. |
| `kiro` | `~/.kiro/skills/` | Link or copy each skill. |
| `workbuddy` | `~/.workbuddy/skills/` | Write a separate copy. |

Aliases include `claude-code` and `claude-cli` for `claude`, `codex-desktop`
and `codex-cli` for `codex`, and `kiro-cli` for `kiro`.

**Claude Code can't find a skill?** Look for a Claude entry for each skill.
If only the shared files are ready, run `qiju doctor --fix --host claude`
and open a new session. With a custom configuration, check the paths printed
by doctor. Qiju uses `CLAUDE_HOME` first, then `CLAUDE_CONFIG_DIR`, then
`~/.claude`. `AGENT_HOME` changes the parent of `.agents/`. If set,
`CURSOR_HOME`, `KIRO_HOME` and `WORKBUDDY_HOME` select the respective host's
`skills/` directory.

### Read the results

| Status | Meaning and next step |
| --- | --- |
| `ready` | The file matches the current Qiju version. |
| `installed` | Qiju just wrote or updated the file. Check again for `ready`. |
| `linked` or `copied` | The host has a link to the shared skill or a matching copy. Both work. |
| `needs setup` | A file is missing or differs. Run `--fix` with the same host selection, then check again. |
| `conflict` | Qiju left the conflicting path untouched. Inspect it and preserve any custom work before retrying. |

Read the status lines even if the command succeeds. `needs setup` and warnings
alone can return exit code 0. A conflict returns 1. An `existing project skill`
warning points to a separate project copy that may appear alongside shared skills.
Check missing project paths or project identity warnings separately.

`backup=local` or `backup=manual-git` shows the configured backup mode.
`version=` describes the record store and can be `None` without a store manifest.
Use `qiju --version` for the CLI version.

## How to use

The examples below use Claude Code's `/` prefix. In Codex, use `$` instead,
as in `$qiju-search`.

### `/qiju-log` — tell it what to record

Say what you want kept, the way you would tell a person:

```text
/qiju-log handoff record
/qiju-log sum up our discussion
/qiju-log record that we will do xyz tomorrow
```

The agent turns your words into a structured record — title, tags, search terms,
next steps, and a full Markdown body — and verifies it landed in the store.

Records may also carry the exact `model` and `model_effort` used for the session. Add
those optional JSON fields, or pass `--model <exact-model>` and
`--model-effort <exact-effort>` to `qiju log`; command-line values override the JSON
body. Use only authoritative session values, omit unknowns, and never infer them from a
host name or prose.

> [!TIP]
> Treat Qiju as your secretary: just tell it what you want to record, and Qiju
> will do it for you.

### `/qiju-search` — just ask

Anything that was recorded, you can get back by asking:

```text
/qiju-search what did we do yesterday?
/qiju-search why did we use (or not use) xyz?
/qiju-search I remember we developed this feature in my project Y — what are the related files?
```

Search the current project, a named project, or all your projects. Within one
`QIJU_HOME`, automatic IDs count up across projects in the same session.
Use `qiju show '<uuid>:1'` for a unique match. If older records share an ID,
`qiju search --scope all --ids-only` lists their project names. Pick one with
`qiju show '<uuid>:1' --project my-project`. Existing IDs stay unchanged.

For exact metadata retrieval, use `qiju search --model <exact-model>` or
`--model-effort <exact-effort>`. Text search includes present metadata, and
`--fields model,model_effort` returns the optional fields. An explicit metadata filter
does not match older records that omit that field.

> [!TIP]
> Qiju is your secretary — if it was recorded, just ask. You can even ask:
> `/qiju-search I want to build project X, it is about Y — what existing features
> in my projects can be reused?`

### `/qiju-review` — find the gold mine in your records

A powerful skill: it reads your recent project and global records, extracts the
mistakes, lessons, and repeated friction hiding in them, and proposes concrete
improvements to how you work next. It only recommends — it does not edit any
files unless you ask.

```text
/qiju-review read the last 7 days of records — anything we can optimize in the
following development?
```

## Common scenarios

The fastest way to get value from Qiju is to make two moments a habit: the end
of a session and the start of the next one.

| Moment | What you say to the agent |
| --- | --- |
| Ending a working session | `/qiju-log Record what we did today, what we decided, and what's next.` |
| Starting the next morning | `/qiju-search What did we do yesterday, and what's still pending?` |
| Switching agents mid-task | In Codex: `$qiju-search token refresh decision` — same record store, different host. |
| Before retrying something | `/qiju-search Did we already try caching the auth token? What happened?` |
| After a release | `/qiju-log Record: released 1.0.0 to PyPI, all gates green, skills refreshed in all projects.` |
| Recording a decision | `/qiju-log Record the decision: keep 0.5.9, monitor record quality; R1/R2 rejected.` |
| Weekly self-improvement | `/qiju-review What lessons from this week should change how we work?` |
| Following up on a recorded change | `I just updated skill X — check record <uuid>:1, then test skill X in this project.` |

## Contributing

Qiju is small on purpose, but the handoff problem is large. Useful contributions
include broken host workflows, real handoff cases, Linux verification, docs
clarity, and tests for record durability.

Try Qiju on one real coding session. Switch agents, search the record, and tell
us where the handoff still breaks — in an issue, or on
[Discord](https://discord.com/channels/1529020921518624950/1529020922734968884).

## License

Licensed under the [Apache License 2.0](LICENSE). Copyright 2026 Jason Shen.
