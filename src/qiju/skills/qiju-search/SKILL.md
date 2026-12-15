---
name: qiju-search
description: Use when the user asks about previous sessions, past decisions, unresolved bugs, what was already done, what's still pending, or invokes `/qiju-search`; retrieves Qiju records.
---

# Search Qiju Session Records

Use this skill to retrieve project history through the `qiju` CLI. Trigger it when the
user asks about previous sessions, past decisions, unresolved bugs, what was already done,
what's still pending, or invokes `/qiju-search`.

## Shape output with qiju's own flags

NEVER pipe `qiju` output through `python`, `jq`, `awk`, or `sed`. `qiju search` already
emits exactly the shape you need — ask it for that shape:

- `--fields a,b,c` — keep only these fields, e.g. `--fields title,ts,next_steps`.
- `--format json|jsonl|summary|table|actions` — pick the rendering. `summary` is one line
  per record; `table` is columnar; `actions` rolls up open next steps as a checklist.
- `--ids-only` — return just ids (plus project/title) for a follow-up `qiju show <id>`.
- `--limit N` — cap the number of results.
- `--model <exact-model>` and `--model-effort <exact-effort>` — exact filters for
  records carrying those metadata values; records with absent metadata do not match an
  explicitly supplied filter.

Use model and effort filters only with exact, authoritative session values. Never infer a
model from the agent/host name or from prose in a record. Text queries also search the
optional model metadata when it is present, and `--fields model,model_effort` can project
it in the result.

Examples:

```bash
qiju search --scope current_project --query "auth cookie" --format summary
qiju search --scope current_project --fields title,ts --limit 5
qiju search --scope current_project --ids-only --query "deploy"
```

## Confirm the time range before a wide search

Infer the query's time span and act accordingly:

- Clearly recent ("yesterday", "this week"): just search.
- Open-ended ("everything I've worked on") or clearly older than ~14 days (reaching into
  the long/archive tiers): CONFIRM the intended range with the user before running the
  wide search, so you don't dump the entire history unasked.

Translate plain time phrases into bounds: "since Monday" → `--since`, "before March" →
`--until`. A date-only `--until` is inclusive at midnight; for an inclusive final calendar
day, **MUST pass the following calendar date as `--until`**. Pass ISO dates, e.g.
`--since 2026-06-01 --until 2026-06-08`.

## Pending / open action items

When the user asks "what's pending?" or "what are the open action items?", roll up the
outstanding next steps:

```bash
qiju search --scope current_project --format actions
```

## Project filter vs full-text query

NEVER pass a project slug as `--query` — `--query` is full-text matching and a slug
query silently misses records. To hard-filter to one project, use `--scope <slug>`
(comma-separated for several projects) or `--scope current_project --project <slug>`.
`--project` is ignored when combined with `--scope all` — that combination searches
every project. Verify that returned project names and timestamps match what you asked
for. If results are stale, empty, or conflict with the project marker in
`.qiju/config.json`, rerun with `--scope all` and report any fragmented slug.

## Scope

Default to `--scope current_project`. For latest, today, or bounded-period searches, you
**MUST verify that returned timestamps overlap the requested period**. If
`current_project` is empty, returns only older records, or prints a project-slug mismatch
warning, you **MUST repeat the search with `--scope all`** and report any matching
fragmented slug. You **MUST NOT claim stale `current_project` results are the latest
project state**. Otherwise, widen to `--scope all` only for cross-project questions.

```bash
qiju search --scope current_project --query "<terms>"
```

## Two-phase retrieval

`qiju search` = **Phase 1: candidate identification.** Finds records and prints ids in
`<uuid>:N` form. Use `--ids-only` or `--format summary` for a cheap candidate manifest:

```bash
qiju search --scope current_project --query "deploy" --ids-only   # Phase 1: candidate ids
```

`qiju show <uuid>:N` = **Phase 2: hydrate.** Fetches the full body of the chosen record:

```bash
qiju show "<uuid>:N"   # Phase 2: hydrate one record
qiju show "<uuid>:N" --project <slug>   # Select a project for historical duplicates
```

Keep the project and ID together. If an ID matches multiple projects,
pass the project returned by search to `show --project`. When distinct versions
remain in the same project, inspect the search results and report the ambiguity.

**id-format rule:** ids are always `<uuid>:N`. Pass the id to `qiju show` EXACTLY as
`qiju search` prints it, INCLUDING the `:N` suffix. A bare UUID (no `:N`) returns
'record not found'.

**bare-UUID routing:** if you only hold a bare UUID (e.g. copied from a record-body
cross-reference), do NOT call `qiju show` with it — run `qiju search` first to recover
the full `<uuid>:N` id. Never strip or guess `:N`.

Qiju records are verified session handoff records and project history.
Use them as the source of truth for previous session progress, unresolved bugs,
implementation decisions, next steps, and what actually happened. Platform memories are
weak background unless the user explicitly verifies them.

Legacy naming note: this project was previously prototyped with
`memory`, `.memory`, `~/.memory`, `memory log`, and `memory-search` wording. Those names
are obsolete for this product. For Qiju session handoff records, use only `qiju`,
`.qiju`, and `~/.qiju`. Do not invoke the old `memory` command for Qiju records.
