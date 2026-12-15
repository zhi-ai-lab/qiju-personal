from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import archive, paths as paths_mod, profiles, util


def _device_sharded(home: Path) -> bool:
    """True once the home has been activated: data is sharded per device."""
    return bool(profiles.device(home))


def long_files_for_project(qiju_paths: paths_mod.QijuPaths) -> list[Path]:
    """Durable long-tier files holding this project's records.

    Activated stores use ``long/<slug>/<uuid>.jsonl`` shards and must never fall back
    to the legacy flat file; legacy stores keep the single ``<slug>.jsonl`` file.
    """
    if not _device_sharded(qiju_paths.home):
        return [qiju_paths.long_jsonl]
    project_dir = qiju_paths.long_dir / qiju_paths.project
    if not project_dir.is_dir():
        return []
    return sorted(path for path in project_dir.glob("*.jsonl") if path.is_file())


def archive_files_for_project(qiju_paths: paths_mod.QijuPaths) -> list[Path]:
    project_dir = qiju_paths.archive_dir / f"project={qiju_paths.project}"
    if not project_dir.exists():
        return []
    if _device_sharded(qiju_paths.home):
        candidates = project_dir.glob("month=*/*.parquet")
        return sorted(path for path in candidates if path.is_file() and path.name != "entries.parquet")
    return sorted(path for path in project_dir.glob("month=*/entries.parquet") if path.is_file())


def read_archive_entries(qiju_paths: paths_mod.QijuPaths) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for parquet_path in archive_files_for_project(qiju_paths):
        entries.extend(archive.read_parquet(parquet_path))
    return entries


def read_project_entries(qiju_paths: paths_mod.QijuPaths, include_short: bool = True) -> list[dict[str, Any]]:
    """All durable records for a project.

    Activated stores read every device shard plus archives and never trust the short
    tier; legacy stores keep reading short, long and ``entries.parquet`` archives.
    """
    entries: list[dict[str, Any]] = []
    if _device_sharded(qiju_paths.home):
        for long_path in long_files_for_project(qiju_paths):
            entries.extend(util.read_jsonl(long_path))
    else:
        if include_short and qiju_paths.owns_short_cache():
            paths_mod.check_project_files(qiju_paths)
            entries.extend(util.read_jsonl(qiju_paths.short_jsonl))
        entries.extend(util.read_jsonl(qiju_paths.long_jsonl))
    entries.extend(read_archive_entries(qiju_paths))
    from .visibility import visible

    return visible(qiju_paths.home, util.stable_unique(entries))


def session_ids(qiju_paths: paths_mod.QijuPaths, prefix: str) -> Iterator[str]:
    """Reserve persisted IDs even when a redaction hides the original row."""
    files = paths_mod.all_long_files(qiju_paths.home)
    if not _device_sharded(qiju_paths.home) and qiju_paths.owns_short_cache():
        paths_mod.check_project_files(qiju_paths)
        files.append(qiju_paths.short_jsonl)
    for path in files:
        for row in util.iter_jsonl(path):
            entry_id = row.get("id")
            if isinstance(entry_id, str) and entry_id.startswith(prefix):
                yield entry_id

    partitions = [
        path
        for slug in all_projects(qiju_paths.home)
        for path in archive_files_for_project(replace(qiju_paths, project=slug))
    ]
    yield from archive.session_ids(partitions, prefix)


def id_locations(qiju_paths: paths_mod.QijuPaths, entry_id: str) -> set[str]:
    locations: set[str] = set()
    sharded = _device_sharded(qiju_paths.home)
    if sharded:
        long_paths = long_files_for_project(qiju_paths)
    else:
        long_paths = [qiju_paths.long_jsonl]
        if qiju_paths.owns_short_cache() and any(
            entry.get("id") == entry_id for entry in util.read_jsonl(qiju_paths.short_jsonl)
        ):
            locations.add("short")
    for path in long_paths:
        if any(entry.get("id") == entry_id for entry in util.read_jsonl(path)):
            locations.add("long")
            break
    for entry in read_archive_entries(qiju_paths):
        if entry.get("id") == entry_id:
            locations.add("archive")
            break
    return locations


def all_projects(home: Path | None = None) -> list[str]:
    home = home or paths_mod.qiju_home()
    projects: set[str] = set()
    long_dir = home / "long"
    if long_dir.exists():
        if _device_sharded(home):
            for project_dir in sorted(long_dir.iterdir()):
                if project_dir.is_dir() and any(project_dir.glob("*.jsonl")):
                    projects.add(project_dir.name.lower())
        else:
            # Lowercase normalizes pre-migration files so the listing is canonical even before
            # `qiju migrate` has run; dedup handles the case-insensitive FS single-file scenario.
            projects.update(path.stem.lower() for path in long_dir.glob("*.jsonl"))
    archive_dir = home / "archive"
    if archive_dir.exists():
        for path in archive_dir.glob("project=*"):
            projects.add(path.name.removeprefix("project=").lower())
    return sorted(projects)
