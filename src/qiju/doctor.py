from __future__ import annotations

import hashlib
import os
import re
import shutil
import uuid
from pathlib import Path

from . import auto_enable, init_cmd, paths, util


SKILLS = ("qiju-log", "qiju-search", "qiju-review")
MARKER = "\n<!-- qiju-managed-sha256: "


def shared_root() -> Path:
    return Path(os.environ.get("AGENT_HOME", "~")).expanduser().resolve() / ".agents" / "skills"


def host_root(host: str) -> Path:
    if host in {"codex", "grok"} or (host == "cursor" and not os.environ.get("CURSOR_HOME")):
        return shared_root()
    home = os.environ.get(f"{host.upper()}_HOME")
    if home is None and host == "claude":
        home = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(home or f"~/.{host}").expanduser().resolve() / "skills"


def _digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _managed(content: str) -> bool:
    body, marker, tail = content.rpartition(MARKER)
    return bool(marker and re.fullmatch(r"(?:version=[A-Za-z0-9.+-]+ )?" + _digest(body) + r" -->\n", tail) is not None)


def shared_installed() -> bool:
    skill = shared_root() / "qiju-log/SKILL.md"
    return skill.is_file() and _managed(skill.read_text(encoding="utf-8"))


def _install(path: Path, content: str, legacy: set[str], *, fix: bool) -> str:
    from .cli import get_version

    file = path / "SKILL.md"
    expected = f"{content}{MARKER}version={get_version()} {_digest(content)} -->\n"
    if path.is_symlink() or file.is_symlink() or (path.exists() and not path.is_dir()):
        return "conflict"
    if file.exists():
        current = file.read_text(encoding="utf-8")
        if current == expected:
            return "ready"
        if current not in legacy and not _managed(current):
            return "conflict"
    if fix:
        util.write_text_atomic(file, expected)
        return "installed"
    return "needs setup"


def _host_skill(target: Path, source: Path, content: str, legacy: set[str], *, fix: bool) -> str:
    if target == source:
        return "ready"
    if target.is_symlink():
        return "linked" if target.resolve() == source else "conflict"
    if not fix:
        file = target / "SKILL.md"
        if file.is_file() and not file.is_symlink() and file.read_text(encoding="utf-8") == (source / "SKILL.md").read_text(encoding="utf-8"):
            return "copied"
        return "needs setup"
    if target.exists():
        file = target / "SKILL.md"
        if not target.is_dir() or list(target.iterdir()) != [file] or file.is_symlink():
            return "conflict"
        current = file.read_text(encoding="utf-8")
        if current not in legacy and not _managed(current):
            return "conflict"
        if current == (source / "SKILL.md").read_text(encoding="utf-8"):
            return "copied"
        # Back up the exact generated directory before replacing it with a link.
        backup = target.parent.parent / "qiju-skill-backups" / uuid.uuid4().hex / target.name
        backup.parent.mkdir(parents=True, exist_ok=True)
        target.rename(backup)
        try:
            return _host_skill(target, source, content, legacy, fix=True)
        except OSError:
            if not target.exists():
                backup.rename(target)
            raise
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.symlink_to(source, target_is_directory=True)
        return "linked"
    except OSError:
        status = _install(target, content, legacy, fix=True)
        return "copied" if status == "installed" else status


def skills_report(hosts: tuple[str, ...], *, fix: bool) -> list[tuple[Path, str]]:
    root = shared_root()
    contents = (init_cmd.shared_log_skill(), init_cmd._qiju_search_skill(), init_cmd._qiju_review_skill())
    legacy_log = {init_cmd._qiju_log_skill(host) for host in init_cmd.KNOWN_AGENTS}
    results = []
    for name, content in zip(SKILLS, contents, strict=True):
        legacy = legacy_log if name == "qiju-log" else {content}
        source = root / name
        status = _install(source, content, legacy, fix=fix)
        results.append((source, status))
        if status in {"ready", "installed"}:
            for host in hosts:
                target = host_root(host) / name
                if target == source:
                    continue
                if host == "workbuddy":
                    results.append((target, _install(target, content, legacy, fix=fix)))
                else:
                    results.append((target, _host_skill(target, source, content, legacy, fix=fix)))
    return results


def diagnose(hosts: tuple[str, ...], *, fix: bool) -> tuple[list[tuple[Path, str]], list[str]]:
    hosts = hosts or tuple(host for host in init_cmd.KNOWN_AGENTS if host_root(host).parent.exists() or shutil.which(host))
    if fix:
        with util.exclusive_lock(paths.qiju_home() / ".qiju.lock"):
            results = skills_report(hosts, fix=True)
    else:
        results = skills_report(hosts, fix=False)
    project = paths.resolve_paths()
    warnings = []
    try:
        auto_enable.read_project(project)
    except ValueError as exc:
        warnings.append(str(exc))
    for host in hosts:
        dot_host = ".agents" if host == "codex" else f".{host}"
        for name in SKILLS:
            copy = project.project_root / dot_host / "skills" / name / "SKILL.md"
            if copy.is_file() and copy.resolve() != (shared_root() / name / "SKILL.md").resolve():
                warnings.append(f"existing project skill: {copy}")
    return results, warnings
