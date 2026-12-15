# Qiju in depth

Companion to the [README](../README.md): the design, record format, storage
architecture, and current status behind Qiju.

## One session ends. The record remains.

```mermaid
flowchart LR
    A["Claude Code investigates a bug"] -->|"user invokes qiju-log"| B["Structured Qiju record"]
    B --> C["Project hot tier<br/>.qiju/short.jsonl"]
    B --> D["Durable history<br/>~/.qiju/long/project.jsonl"]
    D --> E["Parquet archive<br/>~/.qiju/archive/..."]
    C --> F["qiju search"]
    D --> F
    E --> F
    F --> G["Codex / Kiro / Cursor / next session"]
```

The important part is not that an AI gets "more memory." The important part is
that the decisions, evidence, failed paths, and next steps survive the session
that produced them.

| AI coding without Qiju | AI coding with Qiju |
| --- | --- |
| Context disappears with the thread or compaction. | Important work is written into durable local records. |
| The next agent gets a lossy summary. | The next agent can search and inspect the saved record. |
| Decisions and failed approaches are rediscovered. | Decisions, evidence, failed paths, and next steps can be preserved. |
| History is tied to one AI vendor. | Records are plain local files usable across supported agents. |
| Removing a tool may remove its state. | Qiju integrations can be removed while records remain. |

## What ships in Qiju

| Layer | Capability | Evidence |
| --- | --- | --- |
| Capture | Intentional structured session logging | `qiju temp-entry`, `qiju log` |
| Handoff | Portable skills for Claude Code, Codex, Kiro, and Cursor | `qiju init --host ...` |
| Retrieval | Project, time, source, agent, tag, keyword, regex, and session filters | `qiju search`, `qiju show` |
| Durability | Project hot tier plus durable user-level history | `.qiju/short.jsonl`, `~/.qiju/long/*.jsonl` |
| Archive | Local DuckDB/Parquet archive created by maintenance | `qiju maintain` |
| Safety | Write-time and retroactive best-effort redaction | `qiju redact`, `redaction_log.jsonl` |
| Lifecycle | Project registry and skill refresh after upgrade | `qiju update`, `~/.qiju/registry.d/` |
| Migration | Normalization, safe slug repair, and Kedu-to-Qiju copy migration | `qiju migrate` |
| Removal | Integration cleanup while preserving records by default | `qiju uninstall` |

## What a record looks like

Qiju stores structured handoff records, not raw chat transcripts. Shortened example:

```json
{
  "schema_version": 2,
  "id": "9b8b8df9-9d67-47de-b96d-91de7e5b7c4c:1",
  "project": "checkout-service",
  "agent": "claude",
  "source": "manual",
  "title": "Selected token refresh strategy",
  "tags": ["auth", "architecture"],
  "search_terms": ["refresh token", "401 retry", "session expiry"],
  "next_steps": ["implement bounded retry", "add expiry regression test"],
  "redactions": [],
  "body_md": "Decision, evidence, rejected alternatives, and handoff notes..."
}
```

The body is human-readable Markdown. The metadata makes the record filterable,
auditable, and useful to a later agent.

## How it works

### Local by design

| Tier | Location | Purpose |
| --- | --- | --- |
| Hot | `<project>/.qiju/short.jsonl` | Recent project context, kept near the repo |
| Durable | `~/.qiju/long/<project>.jsonl` | Complete retained record for that project |
| Archive | `~/.qiju/archive/project=<name>/month=<YYYY-MM>/entries.parquet` | Efficient long-term history after maintenance |

Records stay on the developer's machine. Qiju has no hosted service requirement,
does not send records to an embedding API, and does not require a vector database.
Project-local records can travel with the repository if the developer chooses to
commit them. External AI agents may still send content to their own providers;
Qiju does not change those providers' data-handling policies.

### Search first. Let the model reason second.

Qiju retrieval is deliberately two-phase:

1. `qiju search` applies explicit project, time, source, agent, tag, keyword,
   regex, or session filters.
2. Search returns candidate record IDs.
3. `qiju show '<uuid>:N'` hydrates the selected full record.
4. The agent decides which record is relevant and how to use it.

There are no embeddings, hidden similarity scores, or external embedding services.
The trade-off is honest: Qiju does not currently provide semantic similarity
search, so useful keywords, tags, or patterns matter.

## Architecture at a glance

Qiju anchors records to a deterministic project identity:

1. `QIJU_PROJECT_ROOT`
2. nearest `.qiju/config.json` marker
3. Git root
4. current directory fallback where safe

Project names are normalized into lowercase slugs so casing mistakes do not split
history. Reads merge the hot, durable, and archive tiers. Identical rows
appear once. Different records remain searchable even when their IDs match.

For ordinary logging, omit `--project`: Qiju uses the authoritative `.qiju/config.json`
marker (`QIJU_PROJECT_ROOT` first, then the nearest marker). A conflicting explicit slug is rejected before writing. If older records were
fragmented under a wrong slug, inspect them with `qiju search --scope all` and repair
them safely with:

```bash
qiju migrate --retag-from wrong-project-slug --dry-run
qiju migrate --retag-from wrong-project-slug
```

The target is always the current marker's project. The repair merges short, long, and
archive tiers while preserving IDs.

## Built for a record that outlives one session

- **Maintain** - rotate the recent project tier, sweep stale staging files, and
  archive older durable records into Parquet.
- **Migrate** - normalize existing project names and copy legacy Kedu stores into
  Qiju without deleting the old store.
- **Redact** - remove known sensitive literals across JSONL and Parquet tiers, with
  an audit record.
- **Update** - refresh Qiju skill files across registered projects after a CLI
  upgrade.
- **Uninstall safely** - remove integration files while preserving records by
  default. `--purge-data` is a separate explicit path that requires confirmation.

## A record layer, not another memory layer

| Qiju is | Qiju is not |
| --- | --- |
| Intentional structured records | Automatic transcript capture |
| Deterministic retrieval | Vector similarity search |
| Local files the developer owns | Vendor-hosted memory |
| A handoff layer for existing agents | An agent framework |
| Evidence and next-step preservation | A replacement for Git |

Git records how the code changed. Qiju records the development context that
explains what was decided, what evidence was used, and what should happen next.
It records documented rationale and handoff notes, not hidden model reasoning.

Presentation and session-sharing tools can help humans review one session. Qiju
preserves structured local records so a later agent can search and continue the
work. The workflows are complementary.

## Why "Qiju"?

In imperial China, the 起居郎 recorded important words, actions, and decisions so
those who came later could examine what happened.

Qiju gives AI-assisted development the same kind of durable record:

> The agent does the work. Qiju keeps the record.

## What `qiju init` sets up

Run from the root of a project, `qiju init`:

- anchors the project's identity (a `.qiju/config.json` marker);
- registers the project in `~/.qiju/registry.d/`;
- installs the three Qiju skills into the hosts you selected.

Use `--host all` for Claude Code, Codex, Kiro, and Cursor. Use
`qiju init --host codex --global` only when you want user-level host defaults
instead of a per-project setup.

The skills are the whole interface: there is no query language to learn and no
form to fill in — you use natural language to tell the agent what you want
recorded or found, and the skill turns it into calls against the local record
store.

## Supported agents

Current support means Qiju installs portable Agent Skills. Qiju does not run,
schedule, or orchestrate the agent.

| Host | Project wiring | Skills | Invocation |
| --- | --- | --- | --- |
| Claude Code | Supported | `qiju-log`, `qiju-search`, `qiju-review` | `/qiju-log`, `/qiju-search`, `/qiju-review` |
| Codex | Supported | `qiju-log`, `qiju-search`, `qiju-review` | `$qiju-log`, `$qiju-search`, `$qiju-review` |
| Kiro | Supported | `qiju-log`, `qiju-search`, `qiju-review` | `/qiju-log`, `/qiju-search`, `/qiju-review` |
| Cursor | Supported | `qiju-log`, `qiju-search`, `qiju-review` | `/qiju-log`, `/qiju-search`, `/qiju-review` |

Natural-language requests such as "search Qiju for the auth decision" can also
trigger the installed skills in hosts that support skill discovery. Host interfaces
may change; Qiju keeps the record store host-independent.

## Install alternatives and source install

```bash
pipx install qiju          # if you use pipx
pip install qiju           # inside an active virtual environment
uvx qiju --help            # one-off run
```

Upgrading when installed this way:

```bash
pipx upgrade qiju          # if installed with pipx
pip install -U qiju        # inside the same virtual environment
```

The package-manager install covers normal use. Use the source installer when
working on Qiju itself or when installing the optional macOS launchd maintenance job:

```bash
git clone https://github.com/zhi-ai-lab/qiju-personal.git
cd qiju-personal
bash install.sh
bash install.sh --install-launchd   # optional macOS scheduled maintenance
```

Check the source installation with `qiju --version`.

## Community

Qiju is young, and the handoff problem is best mapped by people using it on real
projects. Join the Discord to share how you use Qiju, report broken host
workflows, and shape what gets built next:

**[Qiju community on Discord](https://discord.com/channels/1529020921518624950/1529020922734968884)**

## Current status

Qiju v0.5.x is a developer preview.

Working and tested today:

- session record ingestion;
- deterministic search and exact retrieval;
- local hot and durable storage tiers;
- DuckDB/Parquet archival;
- project identity and registry;
- Claude Code, Codex, Kiro, and Cursor skill wiring;
- maintenance;
- migration;
- update;
- best-effort redaction;
- safe integration uninstall by default.

Known limits:

- intentional capture only;
- no automatic transcript ingestion;
- no semantic search;
- macOS and Linux only;
- CLI and record formats may still evolve.

## Documentation

- [README](../README.md)
- [Architecture](architecture.md)
- [Storage and retention](architecture.md#storage-and-retention)
- [Record schema](architecture.md#record-schema)
- [Retrieval](architecture.md#retrieval)
- [Redaction and privacy](redaction-and-privacy.md)
- [Agent host setup](host-integration.md)
- [CLI reference](cli-reference.md)
- [中文版](overview.zh.md)
- [Releases](https://github.com/zhi-ai-lab/qiju-personal/releases)
