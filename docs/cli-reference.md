# Qiju CLI Reference

Run `qiju --help` for the live command list.

```text
qiju init
qiju doctor
qiju whoami
qiju log
qiju temp-entry
qiju search
qiju show
qiju redact
qiju maintain
qiju update
qiju uninstall
qiju migrate
qiju projects
qiju setup
qiju export
qiju backup
qiju restore
qiju review
qiju enable
qiju disable
```

## Memory and recovery

One system account has one local memory directory. The default is
`~/.qiju`. Use the same `QIJU_HOME` for every agent on that machine.
Personal 1.0 reads 0.7 JSONL files and Parquet archives in place.
The project marker retains its project name. No conversion is required.

### First use

Open a terminal and run `qiju setup`. Enter the number of computers and
choose whether to use Git for manual backups. The count is informational.
An unattended installation works with one computer and local storage.
`qiju setup --show` inspects the current settings. To change them later,
run setup again. The following choices keep all transfers manual.

```bash
qiju setup --machines 1 --local
qiju backup --local
qiju export "$HOME/memory-copy.json"
```

Both commands create a local JSON snapshot. Export accepts a new filename.
A backup goes into the data directory's `backups` folder. Keep local
copies private. Backups are retained by default. Use `--keep DAYS` only
when you want to prune verified local snapshots by backup day. Git history
is unaffected. A snapshot includes durable records from all projects,
archives, project identities, review events and redaction history.
Project files, agent configuration, local backup preferences and project
short-term caches stay on this computer.

New backups and exports use snapshot format 2. Recovery writes long-term
records back to JSONL and archived records to their original monthly Parquet
partitions. Even records from the same month can belong to different files.
Qiju checks the records in each recovered file before making the new directory
available. File encoding and compression can change when Qiju rewrites a file.
Redactions on either computer still apply. The reported count covers distinct
recovered records, including those present in more than one file.

Format 1 snapshots lack the original file locations. Qiju can still restore
their records into long-term JSONL. Running `qiju maintain` later applies the
current archiving rules. Upgrade the receiving computer to a version that
reads format 2 before transferring a new backup.

### Manual transfer

Choose a dedicated private repository. Set up SSH access and verify the
host outside Qiju. Install the Python extra `qiju[encryption]` for hosted
backups. The macOS standalone build includes it. Qiju accepts SSH paths
in the forms `git@github.com:OWNER/REPO.git` and
`git@bitbucket.org:WORKSPACE/REPO.git`. Repository visibility is your
responsibility. The backup payload is encrypted locally. Enter the
passphrase in a terminal and keep it separately. A lost passphrase
makes that snapshot inaccessible. Repository and commit metadata remain
visible. A local bare repository specified using its absolute path uses
compressed plaintext, for offline use on trusted disks only.

On the original computer, configure a destination and explicitly back up.

```bash
qiju setup --machines 2 --git git@github.com:OWNER/REPO.git
qiju backup
```

Save the returned commit ID. Only the dedicated `qiju-backups` branch
receives a snapshot. A local JSON backup is also created. Old snapshots
can retain text later redacted from working records.

On the receiving computer, supply the same Git address. To select an
older snapshot, add `--point` and the full commit ID. For a local file,
pass its filename instead of `--git`. A configured target also works
with `qiju restore --into NEW_DIR`.

```bash
qiju restore --git git@github.com:OWNER/REPO.git --into "$HOME/qiju-restored"
QIJU_HOME="$HOME/qiju-restored" qiju search --scope all --limit 5
```

Use a new directory outside your current memory store with an existing
parent. After verifying records,
set `QIJU_HOME` to the restored directory in the environment of each
agent. The recovered copy is writable. To return to the original, select
the previous data directory. Changes on either machine stay independent.
A project marker tied to another data
directory prevents writes and excludes that project's short cache. To
resume work, start from a folder without the other computer's `.qiju`
directory. For a project in a different folder, use `qiju init --host codex --project SLUG`
to confirm the original name before appending.

### Local review

`qiju review collect --since 2026-12-01 --until 2026-12-08` groups evidence
by project and use. Add an observation with `qiju review lesson --target
<skill> --summary <text> --evidence <id>`. Add `--project <slug>` to select
the project for all evidence IDs when older projects share an ID.
Inspect the ledger with
`qiju review list`. A proposed lesson can supply a diff through
`qiju review propose <id> --file <path> --before <text> --after <text>
--owner user`. Review the diff before approving it.
`qiju review apply <id> --approve` writes the change and saves a preimage.
Use `qiju review verify <id>` to record a clean check, add `--recurrence`
if the problem returns, or use `qiju review rollback <id> --approve`.

## init

Enable Qiju for a supported host. Project-local is the default.

```bash
qiju init --host claude
qiju init --host claude,codex
qiju init --host all
qiju init --host codex --global
qiju init --host cursor --json
```

Options include `--host`, `--global`, `--local`, `--place local|global`,
`--project`, and `--json`.

Supported hosts are `claude`, `codex`, `kiro`, and `cursor`.

## doctor

Check shared skill files and report project identity or legacy skill conflicts.

```bash
qiju doctor
qiju doctor --fix --host claude,codex
```

`--fix` installs shared skills under `~/.agents/skills` and connects the selected
hosts to them. Use `qiju whoami` to check which host the CLI detects from the
runtime environment.

## log

Capture a structured Qiju record. Replace the example path with the exact
path returned by `qiju temp-entry --agent codex` after filling in that file.

```bash
qiju log --source manual --agent codex --body "PATH_FROM_TEMP_ENTRY" --cleanup
```

Options include `--source manual|agent`, `--agent`, `--project`, `--body`,
`--cleanup`, and `--session-id`. When `--body` is omitted, `qiju log` reads JSON
from stdin.

For ordinary in-project logging, omit `--project`; Qiju resolves the canonical slug from
the authoritative root's `.qiju/config.json` (`QIJU_PROJECT_ROOT` first, then the nearest
marker within the Git root). On the first valid write in a new Git repository it resolves
or creates the identity, initializes `.qiju/`, and registers the project. `qiju search`
does not initialize the project. An explicit `--project` that conflicts with a marker is
rejected before any record is written.

In an ordinary folder, the first `qiju log` prompts for confirmation of the
directory and project name when a terminal is available. To pass a choice
already confirmed by the user, run from that directory.

```bash
qiju log --source manual --body record.json \
  --confirm-project-root /path/to/project --project my-project
```

Use the confirmation flags to choose a different name or to record from a host
without an interactive terminal. Later logs use the saved project marker.

With `QIJU_PROJECT_ROOT` set, the first log without `--project` binds the
selected directory. An explicit `--project` on an unmarked root allows
one-off writes without binding it. A read alone never creates a marker.
For an unmarked 0.7 root, default search checks that the project's cached
records match durable rows. If that cache is gone or inconsistent, use `qiju search --scope <slug>`
and confirm the correct name with `qiju init --host codex --project <slug>`.

To turn off automatic setup for new projects, set `"auto_enable": false` in
`~/.qiju/config.json` or place an empty `.qiju/disabled` file in the intended
project. Use `qiju init` to explicitly set up a temporary Git workspace.

## temp-entry

Allocate a unique workspace-local staging file for `qiju log`.

```bash
qiju temp-entry --agent claude
```

The returned path is under `.qiju/tmp/`.

## search

Find candidate records.

```bash
qiju search --scope current_project --query "auth cookie"
qiju search --scope all --tags security --since 2026-01-01 --format summary
qiju search --query "token.*expiry" --regex --ids-only
qiju search --format actions
```

Options include `--scope`, `--project`, `--query`, `--session`, `--tags`,
`--since`, `--until`, `--source`, `--agent`, `--limit`, `--ids-only`,
`--regex`, `--fields`, `--sort`, `--order`, and `--format`.

Formats are `json`, `jsonl`, `summary`, `table`, and `actions`.

With `--scope current_project`, Qiju writes a stderr warning when local short-tier
records have a different project slug than the marker. Inspect the fragmented records
with `--scope all`, then repair them with `qiju migrate --retag-from <wrong-slug>`.

A date-only `--until` is inclusive at that date's midnight. To search an inclusive final
calendar day, pass the following calendar date as `--until`; review workflows ignore a
record exactly at that upper-bound midnight when calculating the report window.

## show

Hydrate one record by exact ID.

```bash
qiju show '<uuid>:1'
qiju show '<uuid>:1' --project my-project
qiju show '<uuid>:1' --fields title,next_steps,body_md
```

Pass the ID exactly as `qiju search` prints it, including the `:N` suffix.
Within a single `QIJU_HOME`, automatic IDs continue the same session's
sequence across projects, including archived entries. Explicit IDs and
older records keep their original values. If an ID matches several projects,
use `qiju search --scope all --ids-only` to find the project name and pass
`--project` to `show`. Multiple distinct versions within one project remain
ambiguous. Use `qiju search --scope <slug> --session <uuid>` to inspect them.

## maintain

Rotate short-tier records, sweep stale staging files, and archive old durable
records.

```bash
qiju maintain --dry-run
qiju maintain --project my-project
```

## redact

Retroactively scrub a known literal value.

```bash
qiju redact --value "secret-value" --reason "leaked in session"
```

Options include `--value`, `--reason`, `--placeholder`, and `--project`.

Redaction is best-effort. Avoid recording secrets in the first place.

## migrate

Normalize stored project names, or copy a legacy Kedu store into Qiju.

```bash
qiju migrate --dry-run
qiju migrate --project MyProject
qiju migrate --from-kedu --project-root /path/to/project --dry-run
qiju migrate --retag-from wrong-project-slug --dry-run
qiju migrate --retag-from wrong-project-slug
```

The Kedu migration copies from `~/.kedu` to `~/.qiju` and preserves the legacy
store as a backup.

`--retag-from` infers its target only from the current root's valid
`.qiju/config.json`; no arbitrary target argument is accepted. It validates source
records and archive layout before writing, merges the three tiers, preserves record IDs,
and emits a machine-readable JSON report. Use `--dry-run` first.

## update

Refresh Qiju skill files in registered projects after upgrading the CLI.

```bash
uv tool upgrade qiju
qiju update --dry-run
qiju update
qiju update --host claude
qiju update --scan-projects
```

By default, `qiju update` is registry-first and uses `~/.qiju/registry.d/`.
Use `--scan-projects` once to discover existing Qiju projects and backfill the
registry.

## uninstall

Remove integration files without deleting records by default.

```bash
qiju uninstall --dry-run
qiju uninstall --hosts kiro
qiju uninstall --hosts kiro,cursor --project-only
qiju uninstall --no-scan-projects
qiju uninstall --user-only
```

`--purge-data` is a separate destructive path that deletes durable records under
`~/.qiju/long` and `~/.qiju/archive`; it requires confirmation unless `--yes` is
provided.

## projects

List known project slugs.

```bash
qiju projects
```
