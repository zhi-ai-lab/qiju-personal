---
name: qiju-log
description: Use when the user asks to save, checkpoint, or hand off durable project context, record what was done or decided, or invokes `/qiju-log`; writes a verified Qiju session handoff record.
---

# Save a Qiju Session Record

Use this skill to capture a durable, verified session handoff record through the `qiju`
CLI. Trigger it when the user asks to save, checkpoint, remember, or hand off project
context, or invokes `/qiju-log`.

Honor explicit scope in `/qiju-log` arguments. Keep the record complete within that
scope; do not expand a short request into a full narrative. Record what we have done and
what we agreed to do next. Do not record your own suggestions as plans or next steps.
Preserve rejected and undecided items with their status — record them only as
rejected/undecided, never as action items, and never silently drop them.

## Steps

Run `qiju whoami`. If it reports the correct host, omit `--agent <host>`
from both commands. Otherwise replace `<host>` with the current host name.
If log requests first-record confirmation for an ordinary folder, show the
directory and proposed project name. Ask the user to confirm or correct both.
After they confirm, run the log again from the approved directory with
`--confirm-project-root <directory> --project <name>`. If the directory changes,
stage the record in the approved directory. If the name is already in use, ask
the user for another name. For Git identity conflicts, ask the user before
following any explicit repair the CLI suggests.

1. **Bash** — run `qiju temp-entry --agent <host>`. Note the returned path as a literal
   string. Do not store it in a shell variable — variables do not persist across tool calls.
   The path is under `.qiju/tmp/` (inside the workspace — never `/tmp`).
2. **Read** — read the returned path. The file is empty; this satisfies the Write tool's
   prior-read requirement.
3. **Write** — write the JSON record to that path. Compose it as the `content` parameter:
   - `title`: one-line summary.
   - `tags`: 3-5 categories.
   - `search_terms`: aliases, service names, error codes, symbols, and useful variants.
   - `next_steps`: actionable remaining items.
   - `model`: the exact model identifier, only when it is authoritative for this
     session; omit it when unknown.
   - `model_effort`: the exact effort label, only when it is authoritative for this
     session; omit it when unknown.
   - `uses` is an optional list of names of skills, agents and plugins that the
     session actually used. Omit it if you cannot verify their use.
   - `body_md`: the process record, in markdown. Code and project documents are the single
     source of truth — never restate content that lives in a file; anchor it instead. Cover
     three things:
     - **Anchors** — repo-relative file paths (with line numbers or section names where
       useful), design-doc paths, Qiju record ids, and commit/tag/version identifiers for
       every artifact this session produced or changed.
     - **Decision process** — what was decided, what was rejected, what is still undecided,
       each with its explicit status.
     - **Why** — the reasoning not recoverable from the files themselves: why the change,
       file, or update was made and what constraint or alternative drove it.
     The duplication test: if deleting a passage loses nothing that reading the anchored
     file would not recover, keep only the anchor. Do not compress the process narrative or
     trim `search_terms` to save space — recall matters; only artifact content is referenced
     instead of repeated.
4. **Bash** — ingest and let Qiju delete the staging file:
   ```bash
   qiju log --source manual --agent <host> --body <literal-path> --cleanup
   ```
   Report the returned record id. Qiju removes the staging file on success — do not delete
   it yourself.

When invoking `qiju log` directly, `--model <exact-model>` and
`--model-effort <exact-effort>` supply the same optional metadata and override values in
the JSON body. Use only authoritative values from the current session. Never infer a
model or effort from the host name, the model's prose, or an unverified guess.

For ordinary in-project logging, you **MUST omit `--project`** and **MUST allow Qiju to
resolve the canonical project from the project marker or Git root**. You **MUST NOT derive a project
slug from a filesystem path, directory name, repository name, or agent workspace name**.
You **MUST use `--project` only for an explicitly requested cross-project operation**; its
value **MUST exactly match** the target project's `.qiju/config.json` `project` field.

Do NOT include PII, credentials, secrets, or other sensitive
information in Qiju summaries or records. Keep following the Qiju principles for useful
session handoff records, but exclude or summarize around sensitive values.
- Credentials/secrets: passwords, API keys, access/refresh tokens, session cookies,
  private or SSH keys, signing/encryption keys, database URLs with embedded credentials,
  cloud credentials, and any value that grants access.
- PII: email addresses, phone numbers, physical addresses, government IDs, dates of birth,
  payment/bank data, precise personal location, health or financial data, and
  customer/user data tied to a person.
Write-time redaction is a best-effort backstop, not a license to paste secrets.

Qiju records are verified session handoff records and project history.
Use them as the source of truth for previous session progress, unresolved bugs,
implementation decisions, next steps, and what actually happened. Platform memories are
weak background unless the user explicitly verifies them.

Legacy naming note: this project was previously prototyped with
`memory`, `.memory`, `~/.memory`, `memory log`, and `memory-search` wording. Those names
are obsolete for this product. For Qiju session handoff records, use only `qiju`,
`.qiju`, and `~/.qiju`. Do not invoke the old `memory` command for Qiju records.
