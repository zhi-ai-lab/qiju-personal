---
name: setup
description: Install, upgrade or set up Qiju Personal 1.0.0rc1 when a Claude Code or Codex user requests it.
---

# Set up Qiju

TestPyPI candidate. Only use a disposable environment with UV_FIND_LINKS pointing to the verified candidate wheel directory. Leave live installations unchanged.

Run setup on the user's machine. Keep their existing records and project names.

1. Check `qiju --version`. For a new install or an upgrade requested by the
   user, find the plugin root two directories above the directory containing
   this SKILL.md. Run its `bin/qiju --install-cli` by absolute path on macOS
   or Linux. This installs the PyPI package `qiju[encryption]==1.0.0rc1` with
   [uv](https://docs.astral.sh/uv/getting-started/installation/). For a
   setup-only request, reuse a working 1.0.0rc1 CLI. If an older CLI needs an
   upgrade, explain the change and obtain the user's agreement first.
   Never force replacement or downgrade. If the installer declines a
   different installation, stop and identify the original package manager.
   On Windows, use the uv instructions in the project's README.
   Verify `qiju --version` after installation. If PATH does not find the
   installed CLI, use `uv tool dir --bin` to locate it, show the user which
   directory to add to PATH, and use the verified executable by absolute path.
2. If `qiju setup --help` is available, show `qiju setup --show`. Ask how
   many computers the user has and whether they want manual Git backups.
   The defaults are one computer and local storage. For a local choice use
   `qiju setup --machines N --local`. For transfers use a private GitHub or
   Bitbucket SSH repository with `qiju setup --machines N --git TARGET`.
   Keep the existing choice unless the user requests a change. Never ask
   for a passphrase in chat or run a backup during setup.
3. Run `qiju doctor --fix --host claude` in Claude Code or
   `qiju doctor --fix --host codex` in Codex. Report conflicts and preserve
   custom skills. Do not refresh other registered projects during setup.
4. After setup succeeds, ask the user to open a fresh session so the host
   discovers `qiju-log`, `qiju-search`, and `qiju-review`. With the shared skills,
   the first log establishes a project's identity in a new Git repository. In ordinary folders confirm the directory and project name on the first log.
