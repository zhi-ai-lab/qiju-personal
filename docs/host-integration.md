# Qiju Host Integration

Qiju supports existing coding agents by installing portable Agent Skills. The
skills tell the agent when and how to call the `qiju` CLI. The CLI writes and
retrieves records.

Qiju is not an agent framework and does not orchestrate hosts.

## Host paths

The [preview registry](../plugins/hosts.json) lists shared paths and the
enable command for six host names. Entries marked `validated: false` still
need a live host check. The table below also covers earlier local installs.
Use `qiju doctor --host <name>` before `qiju enable <name>`. Disabling a
host leaves skills shared by other hosts in place.

The plugin also checks for a matching standalone version under
`~/.local/share/qiju/`. Use `qiju setup` to choose the number of
computers and optional Git backups. Without setup the defaults
are one computer and local storage. See [recovery](cli-reference.md#memory-and-recovery).

| Host | Local skill location | Global skill location | Invocation |
| --- | --- | --- | --- |
| Claude Code | `.claude/skills/<skill>/SKILL.md` | `~/.claude/skills/<skill>/SKILL.md` | `/qiju-log`, `/qiju-search`, `/qiju-review` |
| Codex | `.agents/skills/<skill>/SKILL.md` | `~/.agents/skills/<skill>/SKILL.md` | `$qiju-log`, `$qiju-search`, `$qiju-review` |
| Kiro | `.kiro/skills/<skill>/SKILL.md` | `~/.kiro/skills/<skill>/SKILL.md` | `/qiju-log`, `/qiju-search`, `/qiju-review` |
| Cursor | `.cursor/skills/<skill>/SKILL.md` | `~/.cursor/skills/<skill>/SKILL.md` | `/qiju-log`, `/qiju-search`, `/qiju-review` |

Installed skills:

- `qiju-log` - write a verified session handoff record;
- `qiju-search` - retrieve previous decisions, unresolved work, and next steps;
- `qiju-review` - review recent records for lessons and prompt improvements.

## Install from a plugin

Add the [Qiju Personal marketplace](https://github.com/zhi-ai-lab/qiju-personal)
and run setup once in each host. You can also give the marketplace command
the absolute path of a local checkout in place of the GitHub repository.

### Claude Code

```bash
claude plugin marketplace add zhi-ai-lab/qiju-personal
claude plugin install qiju@qiju-plugins
```

Open Claude Code in your project and invoke `/qiju:setup`.

### Codex

```bash
codex plugin marketplace add zhi-ai-lab/qiju-personal
codex plugin add qiju@qiju-plugins
```

In a Codex session for your project, select `setup` from the Qiju plugin's skills.
In Codex desktop, you can also install Qiju from the `qiju-plugins` marketplace and
run its setup action. If the app was open while you added the marketplace, restart
it to refresh the plugin list.

### Install or upgrade the CLI

Ask the setup skill to install or upgrade Qiju Personal to 1.0.0. On macOS
and Linux the plugin uses [uv](https://docs.astral.sh/uv/getting-started/installation/)
to install `qiju[encryption]==1.0.0` or replace an older uv-managed Qiju.
It refuses to overwrite an unmanaged executable or downgrade a newer tool.
The explicit installation command from the checkout root is

```sh
plugins/qiju/bin/qiju --install-cli
qiju --version
```

If the shell cannot find `qiju`, add the directory shown by `uv tool dir --bin`
to PATH and restart the host. On Windows use the [uv installation
instructions](../README.md#installation). Ordinary plugin commands can use
a matching local CLI, a matching standalone build, or a temporary uvx tool.

The plugin pins the CLI to its own version. To move to a later version,
update the plugin and request an upgrade in setup, or switch to a tracking
installation with `uv tool install 'qiju[encryption]'`. Existing users who
installed the unpinned PyPI package can continue with `uv tool upgrade qiju`.

After setup finishes, open a fresh session to use `qiju-log`, `qiju-search`, and
`qiju-review`. Shared skills apply across projects. The first log in a new
Git project creates its project marker.

## Enable shared skills

```bash
qiju setup
qiju doctor --fix --host claude,codex
```

A local Git repository can start recording without a Git remote if its slug is
available. Existing project markers and linked worktrees keep their identity.
If the slug is already taken and Qiju cannot verify the repository identity, use
`qiju init --host <host> --project <slug>` to choose a slug explicitly. Qiju will
refuse a slug bound to a different Git remote.

In a plain folder, start in the folder you want to use. The first log asks
for confirmation of the directory and project name. In Claude Code or Codex,
the agent asks in the conversation. A confirmed write sets up the folder for
subsequent logs.

## Wiring a project explicitly

```bash
cd /path/to/project
qiju init --host claude
qiju init --host codex
```

Or wire multiple hosts at once:

```bash
qiju init --host claude,codex
qiju init --host all
```

`qiju init` creates `.qiju/config.json`, `.qiju/short.jsonl`, host-specific skill
files, and a project registry entry under `~/.qiju/registry.d/`.

## Updating skills after an upgrade

```bash
uv tool upgrade qiju
qiju update --dry-run
qiju update
```

For older installs that predate the registry:

```bash
qiju update --scan-projects
```

Use `--host claude`, `--host codex`, `--host kiro`, `--host cursor`, or a comma
list to refresh only selected hosts.

## Removing integration files

```bash
qiju uninstall --dry-run
qiju uninstall --hosts codex --project-only
qiju uninstall --user-only
```

Default uninstall behavior preserves records. It removes integration/runtime
files, prunes generated project metadata, and preserves `.qiju/short.jsonl`,
`~/.qiju/long`, `~/.qiju/archive`, and `~/.qiju/redaction_log.jsonl` when present.

Use `qiju uninstall --purge-data` only when you explicitly want to delete durable
record history.

