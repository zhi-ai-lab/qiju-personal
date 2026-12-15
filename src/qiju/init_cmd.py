from __future__ import annotations

import json
import os
import shutil


from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import paths as paths_mod, util


INIT_SCHEMA_VERSION = 1
KNOWN_AGENTS = ("claude", "kiro", "codex", "cursor", "grok", "workbuddy")
SHARED_ONLY_AGENTS = frozenset({"grok", "workbuddy"})

class AgentDetectionError(ValueError):
    pass


@dataclass
class InitResult:
    mode: str
    host: str
    project: str | None
    project_root: str | None
    qiju_home: str
    files: list[str]
    messages: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "host": self.host,
            "project": self.project,
            "project_root": self.project_root,
            "qiju_home": self.qiju_home,
            "files": self.files,
            "messages": self.messages,
        }


def canonical_agent(agent: str | None) -> str | None:
    if not agent:
        return None
    normalized = agent.strip().lower().replace("_", "-")
    aliases = {
        "claude-code": "claude",
        "claude-cli": "claude",
        "claude": "claude",
        "kiro-cli": "kiro",
        "kiro": "kiro",
        "codex-desktop": "codex",
        "codex-cli": "codex",
        "codex": "codex",
        "cursor": "cursor",
    }
    resolved = aliases.get(normalized, normalized)
    if resolved not in KNOWN_AGENTS:
        raise AgentDetectionError(f"unsupported agent: {agent}")
    return resolved


def parse_hosts(value: str | None) -> tuple[str, ...]:
    """Expand a --host value into canonical agent names.

    Accepts "all", a single host or alias, or a comma-separated list. Returns an
    empty tuple for an empty/None value so callers can fall back to auto-detection.
    """
    if not value:
        return ()
    if value.strip().lower() == "all":
        return KNOWN_AGENTS
    hosts: list[str] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        host = canonical_agent(part)
        if host not in hosts:
            hosts.append(host)
    return tuple(hosts)


def detect_current_agent(project_root: Path | None = None) -> str:
    env_agent = canonical_agent(os.environ.get("QIJU_AGENT"))
    if env_agent:
        return env_agent

    strong: list[str] = []
    if os.environ.get("CLAUDE_SESSION_ID") or os.environ.get("CLAUDECODE"):
        strong.append("claude")
    if os.environ.get("KIRO_SESSION_ID") or os.environ.get("KIRO_HOME"):
        strong.append("kiro")
    if os.environ.get("CODEX_SESSION_ID") or os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_HOME"):
        strong.append("codex")
    if os.environ.get("CURSOR_SESSION_ID") or os.environ.get("CURSOR_HOME"):
        strong.append("cursor")
    if os.environ.get("GROK_SESSION_ID"):
        strong.append("grok")
    if os.environ.get("WORKBUDDY_SESSION_ID"):
        strong.append("workbuddy")
    strong = sorted(set(strong))
    if len(strong) == 1:
        return strong[0]
    if len(strong) > 1:
        raise AgentDetectionError(f"multiple agent environments detected: {', '.join(strong)}; pass --host")

    if project_root is not None:
        weak: list[str] = []
        if (project_root / ".kiro").exists():
            weak.append("kiro")
        if (project_root / ".cursor").exists():
            weak.append("cursor")
        if (project_root / "AGENTS.md").exists():
            weak.append("codex")
        if (project_root / "CLAUDE.md").exists():
            weak.append("claude")
        weak = sorted(set(weak))
        if len(weak) == 1:
            return weak[0]

    raise AgentDetectionError("could not detect current host; run inside a supported agent or pass --host claude|kiro|codex|cursor")


def runtime_agent() -> str | None:
    try:
        return detect_current_agent()
    except AgentDetectionError:
        return None


def _timestamp() -> str:
    return util.utcish_now_iso().replace(":", "").replace("+", "")


def _write_file(path: Path, content: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    if path.exists():
        shutil.copy2(path, path.with_name(f"{path.name}.bak.{_timestamp()}"))
    path.write_text(content, encoding="utf-8")
    return True


def _read_skill(name: str) -> str:
    """Read a packaged skill document shipped under skills/<name>/SKILL.md."""
    from importlib import resources

    resource = resources.files("qiju").joinpath("skills", name, "SKILL.md")
    try:
        return resource.read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError):
        # Running from a source checkout without installed package data.
        return (Path(__file__).resolve().parents[2] / "skills" / name / "SKILL.md").read_text(
            encoding="utf-8"
        )


def _qiju_log_skill(agent: str) -> str:
    """Legacy per-host compatibility: pin the shared log skill to one host."""
    return _read_skill("qiju-log").replace("<host>", agent)


def shared_log_skill() -> str:
    return _read_skill("qiju-log")


def _qiju_search_skill() -> str:
    return _read_skill("qiju-search")


def _qiju_review_skill() -> str:
    return _read_skill("qiju-review")


def ensure_qiju_home() -> list[str]:
    home = paths_mod.qiju_home()
    files: list[str] = []
    for directory in ("long", "archive", "adapters", "agents"):
        path = home / directory
        path.mkdir(parents=True, exist_ok=True)
        files.append(str(path))
    return files


def init_global_agent(agent: str) -> tuple[list[str], list[str]]:
    from . import doctor

    if doctor.shared_installed() or agent in SHARED_ONLY_AGENTS:
        with util.exclusive_lock(paths_mod.qiju_home() / ".qiju.lock"):
            results = doctor.skills_report((agent,), fix=True)
        conflicts = [str(path) for path, status in results if status == "conflict"]
        if conflicts:
            raise ValueError(f"custom Qiju skill files require review: {', '.join(conflicts)}")
        return [str(path) for path, _ in results], [f"global {agent} Qiju integration enabled"]

    files = ensure_qiju_home()
    messages: list[str] = []
    home = paths_mod.qiju_home()

    if agent == "claude":
        claude_home = Path(os.environ.get("CLAUDE_HOME", "~/.claude")).expanduser()
        log_skill = _qiju_log_skill("claude")
        search_skill = _qiju_search_skill()
        review_skill = _qiju_review_skill()
        targets = {
            claude_home / "skills" / "qiju-log" / "SKILL.md": log_skill,
            claude_home / "skills" / "qiju-search" / "SKILL.md": search_skill,
            claude_home / "skills" / "qiju-review" / "SKILL.md": review_skill,
            home / "agents" / "claude-qiju-log-skill.md": log_skill,
            home / "agents" / "claude-qiju-search-skill.md": search_skill,
            home / "agents" / "claude-qiju-review-skill.md": review_skill,
        }
    elif agent == "kiro":
        kiro_home = Path(os.environ.get("KIRO_HOME", "~/.kiro")).expanduser()
        log_skill = _qiju_log_skill("kiro")
        search_skill = _qiju_search_skill()
        review_skill = _qiju_review_skill()
        targets = {
            kiro_home / "skills" / "qiju-log" / "SKILL.md": log_skill,
            kiro_home / "skills" / "qiju-search" / "SKILL.md": search_skill,
            kiro_home / "skills" / "qiju-review" / "SKILL.md": review_skill,
            home / "agents" / "kiro-qiju-log-skill.md": log_skill,
            home / "agents" / "kiro-qiju-search-skill.md": search_skill,
            home / "agents" / "kiro-qiju-review-skill.md": review_skill,
        }
    elif agent == "codex":
        agent_home = Path(os.environ.get("AGENT_HOME", "~")).expanduser()
        log_skill = _qiju_log_skill("codex")
        search_skill = _qiju_search_skill()
        review_skill = _qiju_review_skill()
        targets = {
            agent_home / ".agents" / "skills" / "qiju-log" / "SKILL.md": log_skill,
            agent_home / ".agents" / "skills" / "qiju-search" / "SKILL.md": search_skill,
            agent_home / ".agents" / "skills" / "qiju-review" / "SKILL.md": review_skill,
            home / "agents" / "codex-qiju-log-skill.md": log_skill,
            home / "agents" / "codex-qiju-search-skill.md": search_skill,
            home / "agents" / "codex-qiju-review-skill.md": review_skill,
        }
    elif agent == "cursor":
        cursor_home = Path(os.environ.get("CURSOR_HOME", "~/.cursor")).expanduser()
        log_skill = _qiju_log_skill("cursor")
        search_skill = _qiju_search_skill()
        review_skill = _qiju_review_skill()
        targets = {
            cursor_home / "skills" / "qiju-log" / "SKILL.md": log_skill,
            cursor_home / "skills" / "qiju-search" / "SKILL.md": search_skill,
            cursor_home / "skills" / "qiju-review" / "SKILL.md": review_skill,
            home / "agents" / "cursor-qiju-log-skill.md": log_skill,
            home / "agents" / "cursor-qiju-search-skill.md": search_skill,
            home / "agents" / "cursor-qiju-review-skill.md": review_skill,
        }
    else:  # pragma: no cover
        raise AgentDetectionError(f"unsupported agent: {agent}")

    for path, content in targets.items():
        _write_file(path, content)
        files.append(str(path))

    messages.append(f"global {agent} Qiju integration enabled")
    return sorted(dict.fromkeys(files)), messages


def add_git_info_exclude(project_root: Path) -> str | None:
    from .auto_enable import git_common_dir

    common = git_common_dir(project_root)
    exclude = (common or project_root / ".git") / "info" / "exclude"
    if common is None and not exclude.is_file():
        return None
    content = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if ".qiju/" not in content.splitlines():
        util.write_text_atomic(exclude, content + ("\n" if content and not content.endswith("\n") else "") + ".qiju/\n")
    return str(exclude)


def init_project_qiju(
    qiju_paths: paths_mod.QijuPaths,
    agent: str,
    *,
    project_id: str | None = None,
    automatic: bool = False,
    initial_short: list[dict[str, Any]] | None = None,
) -> list[str]:
    qiju_paths.require_own_cache()
    paths_mod.check_project_files(qiju_paths)
    exclude = add_git_info_exclude(qiju_paths.project_root)
    paths_mod.ensure_base_dirs(qiju_paths)
    files = [str(qiju_paths.project_qiju_dir)]
    if initial_short is not None or not qiju_paths.short_jsonl.exists():
        util.write_jsonl_atomic(qiju_paths.short_jsonl, initial_short or [])
        files.append(str(qiju_paths.short_jsonl))

    config_path = qiju_paths.project_qiju_dir / "config.json"
    now = util.utcish_now_iso()
    from . import profiles
    profile = profiles.name(qiju_paths.home)
    existing: dict[str, Any] = {}
    if config_path.exists():
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except json.JSONDecodeError:
            pass
    enabled_agents = set()
    for existing_agent in existing.get("enabled_agents", []):
        if isinstance(existing_agent, str):
            enabled_agents.add(existing_agent)
    if not automatic:
        enabled_agents.add(agent)
    config = {
        **existing,
        "schema_version": INIT_SCHEMA_VERSION,
        "project": qiju_paths.project,
        "qiju_home": str(qiju_paths.home),
        "profile": profile,
        "default_space": existing.get("default_space", "personal"),
        "enabled_agents": sorted(enabled_agents),
        "default_agent": existing.get("default_agent", agent),
        "created_at": existing.get("created_at", now),
        "updated_at": now,
    }
    if project_id is not None:
        config["project_id"] = project_id

    try:
        from . import register as register_mod
    except ImportError:  # pragma: no cover
        import register as register_mod  # type: ignore
    register_mod.register_project(qiju_paths.project_root, qiju_paths.project, home=qiju_paths.home)

    if exclude:
        files.append(exclude)
    util.write_text_atomic(config_path, json.dumps(config, ensure_ascii=False, indent=2) + "\n")
    files.append(str(config_path))
    return files


def init_local_agent(agent: str, *, project: str | None = None, cwd: str | Path | None = None) -> tuple[paths_mod.QijuPaths, list[str], list[str]]:
    from . import auto_enable, profiles

    qiju_paths = paths_mod.resolve_paths(project=project, cwd=cwd)
    with util.exclusive_lock(qiju_paths.lock_file):
        marker = paths_mod.nearest_marker_slug(cwd)
        qiju_paths = paths_mod.resolve_paths(project=project, cwd=cwd)
        profiles.manifest(qiju_paths.home, write=True)
        project_id = None
        if marker and marker[1] != qiju_paths.project:
            config = json.loads((marker[0] / paths_mod.MARKER_REL).read_text(encoding="utf-8"))
            if config.get("project_id"):
                raise ValueError(f"project already has a stable identity for '{marker[1]}'; keep that slug or use a separate checkout")
        if not marker and qiju_paths.root_origin == "git":
            qiju_paths, project_id, _ = auto_enable.bind_project(qiju_paths, explicit=project is not None)
        files = init_project_qiju(qiju_paths, agent, project_id=project_id)
        auto_enable.remember_project(qiju_paths)
    messages: list[str] = []

    if agent == "claude":
        skills_dir = qiju_paths.project_root / ".claude" / "skills"
        log_skill = skills_dir / "qiju-log" / "SKILL.md"
        search_skill = skills_dir / "qiju-search" / "SKILL.md"
        review_skill = skills_dir / "qiju-review" / "SKILL.md"
        _write_file(log_skill, _qiju_log_skill("claude"))
        _write_file(search_skill, _qiju_search_skill())
        _write_file(review_skill, _qiju_review_skill())
        files.extend([str(log_skill), str(search_skill), str(review_skill)])
    elif agent == "kiro":
        skills_dir = qiju_paths.project_root / ".kiro" / "skills"
        log_skill = skills_dir / "qiju-log" / "SKILL.md"
        search_skill = skills_dir / "qiju-search" / "SKILL.md"
        review_skill = skills_dir / "qiju-review" / "SKILL.md"
        _write_file(log_skill, _qiju_log_skill("kiro"))
        _write_file(search_skill, _qiju_search_skill())
        _write_file(review_skill, _qiju_review_skill())
        files.extend([str(log_skill), str(search_skill), str(review_skill)])
    elif agent == "codex":
        skills_dir = qiju_paths.project_root / ".agents" / "skills"
        log_skill = skills_dir / "qiju-log" / "SKILL.md"
        search_skill = skills_dir / "qiju-search" / "SKILL.md"
        review_skill = skills_dir / "qiju-review" / "SKILL.md"
        _write_file(log_skill, _qiju_log_skill("codex"))
        _write_file(search_skill, _qiju_search_skill())
        _write_file(review_skill, _qiju_review_skill())
        files.extend([str(log_skill), str(search_skill), str(review_skill)])
    elif agent == "cursor":
        skills_dir = qiju_paths.project_root / ".cursor" / "skills"
        log_skill = skills_dir / "qiju-log" / "SKILL.md"
        search_skill = skills_dir / "qiju-search" / "SKILL.md"
        review_skill = skills_dir / "qiju-review" / "SKILL.md"
        _write_file(log_skill, _qiju_log_skill("cursor"))
        _write_file(search_skill, _qiju_search_skill())
        _write_file(review_skill, _qiju_review_skill())
        files.extend([str(log_skill), str(search_skill), str(review_skill)])
    else:  # pragma: no cover
        raise AgentDetectionError(f"unsupported agent: {agent}")

    messages.append(f"local {agent} Qiju integration enabled for {qiju_paths.project}")
    return qiju_paths, sorted(dict.fromkeys(files)), messages


def init_qiju(
    *,
    mode: str,
    agent: str | None = None,
    project: str | None = None,
    cwd: str | Path | None = None,
) -> InitResult:
    if mode not in {"local", "global"}:
        raise ValueError("mode must be local or global")

    project_root = paths_mod.project_root(cwd) if mode == "local" else None
    resolved_agent = canonical_agent(agent) if agent else detect_current_agent(project_root)

    if mode == "global":
        files, messages = init_global_agent(resolved_agent)
        return InitResult(
            mode=mode,
            host=resolved_agent,
            project=None,
            project_root=None,
            qiju_home=str(paths_mod.qiju_home()),
            files=files,
            messages=messages,
        )

    qiju_paths, files, messages = init_local_agent(resolved_agent, project=project, cwd=cwd)
    return InitResult(
        mode=mode,
        host=resolved_agent,
        project=qiju_paths.project,
        project_root=str(qiju_paths.project_root),
        qiju_home=str(qiju_paths.home),
        files=files,
        messages=messages,
    )
