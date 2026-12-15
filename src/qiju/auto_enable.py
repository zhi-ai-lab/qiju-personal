from __future__ import annotations

import hashlib
import json
import re
import tempfile
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

from . import paths, profiles, register, storage, util


@dataclass(frozen=True)
class GitIdentity:
    common_dir: Path
    remote: str | None


def git_common_dir(root: Path) -> Path | None:
    value = paths.git_value(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return (root / value).resolve() if value else None


def _remote_fingerprint(root: Path) -> str | None:
    value = paths.git_value(root, "remote", "get-url", "origin")
    if not value:
        return None
    # SSH and HTTPS share one repository identity. Ignore user info, query and
    # fragment. Never persist or report the configured URL.
    scp = re.fullmatch(r"(?:[^@/]+@)?([^:/]+):([^/].*)", value)
    if scp and not Path(value).is_absolute():
        key = f"{scp[1].lower()}/{scp[2]}"
    elif "://" in value:
        try:
            parsed = urlsplit(value)
            host = parsed.hostname
            port = parsed.port
        except ValueError:
            return None
        if parsed.scheme == "file":
            key = str(Path(parsed.path).resolve())
        elif host and parsed.path.strip("/"):
            endpoint = f"{host}:{port}" if port and port not in {22, 80, 443} else host
            key = f"{endpoint}/{parsed.path.lstrip('/')}"
        else:
            return None
    else:
        key = str((root / value).resolve())
    key = key.rstrip("/").removesuffix(".git")
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _git_identity(root: Path) -> GitIdentity | None:
    if paths._git_toplevel(root) != root:
        return None
    common = git_common_dir(root)
    return GitIdentity(common, _remote_fingerprint(root)) if common else None


def _object(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object in {path}")
    return value


def _identity_path(home: Path) -> Path:
    return home / "project-identities.json"


def _bindings(home: Path) -> dict:
    bindings = _object(_identity_path(home))
    if any(not isinstance(entry, dict) or not isinstance(entry.get("id"), str) for entry in bindings.values()):
        raise ValueError("invalid Qiju project identity map; inspect project-identities.json")
    return bindings


def _temporary_project(root: Path) -> bool:
    ephemeral = {Path(tempfile.gettempdir()).resolve(), Path("/tmp").resolve(), Path("/var/tmp").resolve()}
    return any(root.is_relative_to(directory) for directory in ephemeral) or bool(
        set(root.parts) & {".tmp", ".cache", "Caches", "scratchpad"}
    )


def check_auto_enable(project: paths.QijuPaths) -> None:
    root = project.project_root
    if _temporary_project(root):
        raise ValueError("automatic project setup is disabled in temporary or cache directories; run `qiju init` to opt in")
    user_disabled = _object(project.home / "config.json").get("auto_enable") is False
    if user_disabled or (project.project_qiju_dir / "disabled").exists():
        raise ValueError("automatic project setup is disabled; run `qiju init` to opt in explicitly")


def _binding(project: paths.QijuPaths, git: GitIdentity, bindings: dict, *, explicit: bool) -> tuple[str, str | None]:
    slug = project.project
    matches = {name for name, entry in bindings.items() if git.remote and entry.get("remote") == git.remote}
    unverified = set()
    conflicting = set()
    registered = register.read_registry(migrate=False, home=project.home)
    profile = profiles.name(project.home)
    worktrees = paths.git_value(project.project_root, "worktree", "list", "--porcelain", "-z") or ""
    for field in worktrees.split("\0"):
        if field.startswith("worktree "):
            root = Path(field.removeprefix("worktree ")).resolve()
            if root == project.project_root:
                continue
            marker_slug = paths._read_marker_slug(root)
            if marker_slug:
                marker = _object(root / paths.MARKER_REL)
                worktree_slug = paths.slugify_project(marker_slug)
                marker_profile = marker.get("profile") or "default"
                if marker_profile == profile:
                    registered[str(root)] = worktree_slug
    for directory, name in registered.items():
        root = Path(directory)
        if root == project.project_root or not (root / paths.MARKER_REL).is_file():
            if root != project.project_root:
                unverified.add(name)
            continue
        other = _git_identity(root)
        if other and (other.common_dir == git.common_dir or (git.remote and git.remote == other.remote)):
            matches.add(name)
        elif other and other.remote and git.remote:
            conflicting.add(name)
        else:
            unverified.add(name)
    if len(matches) > 1:
        raise ValueError("Git repository matches multiple Qiju slugs; inspect them before using `qiju migrate --retag-from <slug>`")
    if matches:
        matched = next(iter(matches))
        if explicit and slug != matched:
            raise ValueError(f"Git repository is already bound to '{matched}'; use that slug or repair the existing binding")
        slug = matched
    existing = bindings.get(slug, {})
    if slug in conflicting or (existing.get("remote") and git.remote and existing["remote"] != git.remote):
        raise ValueError(f"project '{slug}' is bound to a different Git remote; choose another slug with `qiju init --project <slug>`")
    if not explicit and not matches and (existing or slug in unverified or slug in storage.all_projects(project.home)):
        raise ValueError(f"cannot verify ownership of existing Qiju project '{slug}'; confirm it with `qiju init --project {slug}` or choose a new slug")
    return slug, existing.get("id")


def read_project(project: paths.QijuPaths) -> paths.QijuPaths:
    paths.check_project_files(project)
    if (project.project_root / paths.MARKER_REL).exists():
        _bound_project(project)
        return project
    if project.root_origin != "git":
        return project
    git = _git_identity(project.project_root)
    if git is None:
        raise ValueError("unverified git project identity")
    slug, _ = _binding(project, git, _bindings(project.home), explicit=False)
    return replace(project, project=slug)


def bind_project(project: paths.QijuPaths, *, explicit: bool) -> tuple[paths.QijuPaths, str | None, str | None]:
    """Select project identity under the caller's shared store lock."""
    git = _git_identity(project.project_root)
    if git is None:
        if not explicit:
            raise ValueError("could not verify the Git root; run `qiju init` in the intended project")
        return project, None, None
    bindings = _bindings(project.home)
    slug, project_id = _binding(project, git, bindings, explicit=explicit)
    project = replace(project, project=slug)
    project_id = project_id or str(uuid.uuid4())
    return project, project_id, f"associated with existing project '{slug}'" if slug in bindings or slug in storage.all_projects(project.home) else None


def matches_legacy_history(project: paths.QijuPaths, local: list[dict]) -> bool:
    """An unmarked root needs matching records, not just a familiar directory name."""
    if not local or profiles.device(project.home):
        return False
    cached = {util.record_key(row) for row in local if row.get("project") == project.project and row.get("id")}
    if not cached:
        return False
    durable = storage.read_project_entries(project, include_short=False)
    return cached.issubset(util.record_key(row) for row in durable)


def bind_plain_project(project: paths.QijuPaths) -> str:
    """Bind a confirmed directory under the shared store lock."""
    slug = project.project
    registry = register.read_registry(migrate=False, home=project.home)
    if slug in _bindings(project.home) or any(name == slug and Path(root) != project.project_root for root, name in registry.items()):
        raise ValueError(f"Qiju project name '{slug}' is already in use; choose a different name")
    local = util.read_jsonl(project.short_jsonl)
    if any(str(row.get("project", "")).lower() != slug for row in local):
        raise ValueError("local records contain a different project name; choose that name or repair the existing records")
    if slug in storage.all_projects(project.home):
        # Older explicit writes could leave local and durable records without a marker.
        if not matches_legacy_history(project, local):
            raise ValueError(f"Qiju project name '{slug}' is already in use; choose a different name")
    return str(uuid.uuid4())


def _registry_roots_for_slug(slug: str, home: Path) -> set[str]:
    roots: set[str] = set()
    for root, name in register.read_registry(migrate=False, home=home).items():
        if name != slug:
            continue
        try:
            roots.add(str(Path(root).resolve()))
        except OSError:
            roots.add(root)
    return roots


def _bound_project(project: paths.QijuPaths) -> tuple[dict, dict] | None:
    marker_path = project.project_root / paths.MARKER_REL
    if not marker_path.is_file():
        return None
    marker = _object(marker_path)
    raw_name = marker.get("project")
    if not isinstance(raw_name, str) or not raw_name.strip():
        raise ValueError("invalid .qiju/config.json; repair the project marker")
    try:
        marker_slug = paths.slugify_project(raw_name)
    except ValueError as exc:
        raise ValueError("invalid .qiju/config.json; repair the project marker") from exc
    if marker_slug != project.project:
        raise ValueError("project marker name does not match the resolved project; repair .qiju/config.json")
    bindings = _bindings(project.home)
    existing = bindings.get(project.project, {})
    root = project.project_root
    remote = _remote_fingerprint(root) if paths._git_toplevel(root) == root else None
    project_id = marker.get("project_id")
    if project_id is not None and (not isinstance(project_id, str) or not project_id):
        raise ValueError("invalid Qiju project marker; inspect project_id")
    if existing and (not isinstance(existing.get("id"), str) or not existing.get("id")):
        raise ValueError("invalid Qiju project identity map; inspect project-identities.json")
    if project_id:
        if existing and (existing.get("id") != project_id or (remote and existing.get("remote") not in (None, remote))):
            raise ValueError(f"project '{project.project}' conflicts with its stored identity; inspect the project marker and Git remote")
        return bindings, {"id": project_id, "remote": remote or existing.get("remote")}
    if existing:
        existing_id = existing["id"]
        if existing.get("remote") and remote and existing["remote"] != remote:
            raise ValueError(f"project '{project.project}' is bound to a different Git remote; choose another slug with `qiju init --project {project.project}`")
        if remote and existing.get("remote") == remote:
            return bindings, {"id": existing_id, "remote": remote}
        if str(root.resolve()) in _registry_roots_for_slug(project.project, project.home):
            return bindings, {"id": existing_id, "remote": remote or existing.get("remote")}
        raise ValueError(f"cannot verify ownership of existing Qiju project '{project.project}'; confirm it with `qiju init --project {project.project}` or choose a new slug")
    return bindings, {"id": None, "remote": remote}


def remember_project(project: paths.QijuPaths) -> None:
    bound = _bound_project(project)
    if bound is None:
        return
    bindings, entry = bound
    project_id = entry.get("id")
    if not isinstance(project_id, str) or not project_id:
        project_id = str(uuid.uuid4())
        entry = {**entry, "id": project_id}
    marker_path = project.project_root / paths.MARKER_REL
    if marker_path.is_file():
        marker = _object(marker_path)
        updated = {
            **marker,
            "project_id": project_id,
            "profile": profiles.name(project.home),
            "default_space": marker.get("default_space") or "personal",
        }
        if marker != updated:
            util.write_text_atomic(marker_path, json.dumps(updated, indent=2, sort_keys=True) + "\n")
    if bindings.get(project.project) != entry:
        bindings[project.project] = entry
        util.write_text_atomic(_identity_path(project.home), json.dumps(bindings, indent=2, sort_keys=True) + "\n")
