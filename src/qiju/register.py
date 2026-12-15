from __future__ import annotations

import contextlib
import hashlib
import json
import os
import uuid


from pathlib import Path

from . import paths as paths_mod
from . import util


REGISTER_SCHEMA_VERSION = 1
LEGACY_REGISTER_FILENAME = "project-register.json"
REGISTRY_DIR_NAME = "registry.d"


def registry_dir(home: Path | None = None) -> Path:
    return (home if home is not None else paths_mod.qiju_home()) / REGISTRY_DIR_NAME


def register_path(home: Path | None = None) -> Path:
    """Back-compat name. The registry is now a directory of per-project files."""
    return registry_dir(home)


def _entry_filename(resolved_path: str) -> str:
    digest = hashlib.sha256(resolved_path.encode("utf-8")).hexdigest()[:32]
    return f"{digest}.json"


def _entry_path(resolved_path: str, home: Path | None = None) -> Path:
    return registry_dir(home) / _entry_filename(resolved_path)


def _write_entry(resolved_path: str, slug: str, home: Path | None = None) -> None:
    """Atomically publish one project entry to its own file.

    Each writer targets a filename derived from its own resolved path and stages
    through a process/uuid-unique temp file, so concurrent writers never share a
    temp path and never read-modify-write a shared structure. No lock needed.
    """
    registry_dir(home).mkdir(parents=True, exist_ok=True)
    target = _entry_path(resolved_path, home)
    data = {
        "schema_version": REGISTER_SCHEMA_VERSION,
        "path": resolved_path,
        "slug": slug,
    }
    tmp = target.with_name(f"{target.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        util.replace_atomic(tmp, target)
    finally:
        # If the replace ultimately failed, don't leave a staging file behind.
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()


def _migrate_legacy_if_needed(home: Path | None = None) -> None:
    """One-time, lazy import of the old single-file registry into per-project files.

    Best-effort and idempotent: guarded by renaming the legacy file to
    ``*.migrated`` and by per-entry existence checks, so a concurrent
    double-migration is harmless.
    """
    base = home if home is not None else paths_mod.qiju_home()
    legacy = base / LEGACY_REGISTER_FILENAME
    if not legacy.exists():
        return
    try:
        loaded = json.loads(legacy.read_text(encoding="utf-8"))
        projects = loaded.get("projects", {}) if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError):
        projects = {}
    if not isinstance(projects, dict):
        projects = {}
    registry_dir(home).mkdir(parents=True, exist_ok=True)
    for path_str, slug in projects.items():
        if isinstance(path_str, str) and isinstance(slug, str):
            if not _entry_path(path_str, home).exists():
                _write_entry(path_str, slug, home)
    try:
        legacy.rename(legacy.with_name(legacy.name + ".migrated"))
    except OSError:  # pragma: no cover - already moved by a concurrent migrator
        pass


def read_registry(*, migrate: bool = True, home: Path | None = None) -> dict[str, str]:
    base = home if home is not None else paths_mod.qiju_home()
    if migrate:
        _migrate_legacy_if_needed(home)
    out: dict[str, str] = {}
    if not migrate:
        legacy = base / LEGACY_REGISTER_FILENAME
        try:
            projects = json.loads(legacy.read_text(encoding="utf-8")).get("projects", {})
            out.update({path: slug for path, slug in projects.items() if isinstance(slug, str)})
        except (OSError, ValueError, AttributeError):
            pass
    d = registry_dir(home)
    if not d.is_dir():
        return out
    for entry in d.iterdir():
        if entry.suffix != ".json" or not entry.is_file():
            continue  # skip *.tmp leftovers and unrelated files
        try:
            loaded = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # skip an unreadable/corrupt entry, never crash the read
        if not isinstance(loaded, dict):
            continue
        path = loaded.get("path")
        slug = loaded.get("slug")
        if isinstance(path, str) and isinstance(slug, str):
            out[path] = slug
    return out


def register_project(project_root: str | Path, slug: str, *, home: Path | None = None) -> None:
    key = str(Path(project_root).expanduser().resolve())
    _migrate_legacy_if_needed(home)
    _write_entry(key, slug, home)


def unregister_project(project_root: str | Path, *, home: Path | None = None) -> bool:
    key = str(Path(project_root).expanduser().resolve())
    _migrate_legacy_if_needed(home)
    try:
        _entry_path(key, home).unlink()
        return True
    except FileNotFoundError:
        return False


def registered_roots(*, prune: bool = True, home: Path | None = None) -> tuple[list[Path], list[str]]:
    projects = read_registry(home=home)
    live: list[Path] = []
    pruned: list[str] = []
    for path_str in projects:
        root = Path(path_str)
        if (root / ".qiju" / "config.json").exists():
            live.append(root)
        else:
            pruned.append(path_str)
            if prune:
                try:
                    _entry_path(path_str, home).unlink()  # remove only this entry's file
                except FileNotFoundError:
                    pass
    return live, pruned
