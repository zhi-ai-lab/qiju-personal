from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from . import archive, paths as paths_mod, redact, storage, util


def _rewrite_jsonl(path: Path, value: str, placeholder: str) -> tuple[int, list[str]]:
    entries = util.read_jsonl(path)
    changed_entries = []
    superseded: list[str] = []
    changed_count = 0
    for entry in entries:
        changed_entry, changed = redact.replace_literal_in_entry(entry, value, placeholder)
        changed_entries.append(changed_entry)
        if changed:
            superseded.append(
                hashlib.sha256(util.record_key(entry).encode("utf-8")).hexdigest()
            )
            changed_count += 1
    if changed_count:
        util.write_jsonl_atomic(path, changed_entries)
    return changed_count, superseded


def redact_value_everywhere(
    *,
    value: str,
    reason: str,
    placeholder: str = "[REDACTED:manual]",
    project: str | None = None,
    cwd: str | Path | None = None,
) -> dict[str, Any]:
    if not value or not value.strip():
        raise ValueError(
            "redact value must be a non-empty, non-whitespace string; an empty value is "
            "'contained' in every string and would inject the placeholder between every "
            "character of every field, corrupting all records"
        )
    qiju_paths = paths_mod.resolve_paths(project=project, cwd=cwd)
    from . import profiles

    qiju_paths.require_own_cache()
    profiles.manifest(qiju_paths.home, write=True)
    paths_mod.ensure_base_dirs(qiju_paths)
    changes: list[dict[str, Any]] = []
    superseded: list[str] = []
    with util.exclusive_lock(qiju_paths.lock_file):
        short_count, short_hashes = _rewrite_jsonl(qiju_paths.short_jsonl, value, placeholder)
        superseded.extend(short_hashes)
        if short_count:
            changes.append({"tier": "short", "path": str(qiju_paths.short_jsonl), "entries": short_count})

        for long_path in paths_mod.all_long_files(qiju_paths.home):
            count, hashes = _rewrite_jsonl(long_path, value, placeholder)
            superseded.extend(hashes)
            if count:
                changes.append({"tier": "long", "path": str(long_path), "entries": count})

        for slug in storage.all_projects(qiju_paths.home):
            for parquet_path in storage.archive_files_for_project(paths_mod.QijuPaths(slug,qiju_paths.project_root,qiju_paths.home)):
                entries = archive.read_parquet(parquet_path)
                changed_entries = []
                changed_count = 0
                for entry in entries:
                    changed_entry, changed = redact.replace_literal_in_entry(entry, value, placeholder)
                    changed_entries.append(changed_entry)
                    if changed:
                        changed_count += 1
                        superseded.append(
                            hashlib.sha256(util.record_key(entry).encode()).hexdigest()
                        )
                if changed_count:
                    archive.write_parquet_atomic(parquet_path, changed_entries)
                    changes.append({"tier": "archive", "path": str(parquet_path), "entries": changed_count})

        event = {
            "ts": util.utcish_now_iso(),
            "reason": reason,
            "placeholder": placeholder,
            "change_count": sum(item["entries"] for item in changes),
            "changes": changes,
        }
        redacted_event, _ = redact.redact_value(event, "redaction_log")
        redacted_event["superseded"] = sorted(set(superseded))
        util.append_jsonl(qiju_paths.redaction_log, redacted_event)
    return event
