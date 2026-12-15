"""Portable snapshot import/export helpers for Qiju 1.0."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import archive, paths, profiles, schema, storage, util, visibility

_SEPARATORS = (",", ":")


def _assert_snapshot_input_links(home: Path) -> None:
    def check(path: Path) -> None:
        if path.is_symlink():
            raise ValueError(f"symlink in snapshot inputs: {path}")

    def data(directory: Path, suffix: str) -> list[Path]:
        return [p for pat in (f"*{suffix}", f".*{suffix}") for p in sorted(directory.glob(pat))]

    def dirs(directory: Path) -> list[Path]:
        return [p for pat in ("*", ".*") for p in sorted(directory.glob(pat))]

    def scan(directory: Path, suffix: str, depth: int) -> None:
        if not directory.is_dir():
            return
        for path in data(directory, suffix):
            check(path)
        if depth:
            for path in dirs(directory):
                check(path)
                if path.is_dir():
                    scan(path, suffix, depth - 1)

    for rel in ("project-identities.json", "lessons", "lessons/events.jsonl", "redaction_log.jsonl"):
        check(home / rel)
    for path in (home / "long", home / "archive"):
        check(path)
    scan(home / "long", ".jsonl", 1)
    scan(home / "archive", ".parquet", 2)


def _assert_snapshot_input_slugs(home: Path, slugs: list[str]) -> None:
    known = set(slugs)
    errors: list[str] = []
    long_dir = home / "long"
    if long_dir.is_dir():
        with os.scandir(long_dir) as entries:
            for entry in entries:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    slug = entry.name
                    if slug not in known:
                        errors.append(f"non-canonical long path {entry.path}")
                elif entry.name.endswith(".jsonl"):
                    slug = entry.name.removesuffix(".jsonl")
                    if slug not in known:
                        errors.append(f"non-canonical long path {entry.path}")

    archive_dir = home / "archive"
    if archive_dir.is_dir():
        with os.scandir(archive_dir) as entries:
            for project in entries:
                if not project.name.startswith("project="):
                    continue
                if project.is_symlink() or not project.is_dir(follow_symlinks=False):
                    continue
                slug = project.name.split("=", 1)[1]
                if slug not in known:
                    errors.append(f"non-canonical archive path {project.path}")
    if errors:
        raise ValueError("snapshot input path slug is not canonical: " + ", ".join(sorted(set(errors))))


def _checked_project_records(records: list[dict], slug: str, source: object) -> list[dict]:
    checked = []
    for index, record in enumerate(records):
        if isinstance(record, dict) and "project" in record and record["project"] != slug:
            raise ValueError(
                f"record {index} from {source} has project mismatch: expected {slug}, got {record['project']!r}"
            )
        checked.append(record)
    return checked


def _source_files(project: paths.QijuPaths):
    """Keep physical placement even when live and archived rows have the same month."""
    for path in storage.long_files_for_project(project):
        if path.is_file():
            yield path, None, util.read_jsonl(path)
    for path in storage.archive_files_for_project(project):
        month = path.parent.name.removeprefix("month=")
        yield path, month, archive.read_parquet(path, hive_partitioning=False)


def snapshot(home):
    """Build a portable snapshot of the profile at home."""
    home = pathlib.Path(home)
    _assert_snapshot_input_links(home)
    slugs = storage.all_projects(home)
    _assert_snapshot_input_slugs(home, slugs)
    records = []
    layout = []
    manifest = profiles.manifest(home)
    for slug in slugs:
        qiju_paths = paths.QijuPaths(slug, home, home)
        positions = {}
        for path, month, rows in _source_files(qiju_paths):
            checked = _checked_project_records(rows, slug, path)
            # One logical record can be present in both files during rotation.
            # Store its content once and retain membership in each file.
            indices = []
            for row in visibility.visible(home, checked):
                key = util.record_key(row)
                if key not in positions:
                    positions[key] = len(records)
                    records.append(row)
                indices.append(positions[key])
            if indices or (month is None and not rows):
                layout.append({
                    "project": slug, "device": path.stem if manifest else None,
                    "month": month, "indices": indices,
                })
    identity_path = home / "project-identities.json"
    identities = json.loads(identity_path.read_text(encoding="utf-8")) if identity_path.exists() else {}
    return {
        "format": 2,
        "layout": layout,
        "profile": profiles.name(home),
        "records": records,
        "identities": identities,
        "lessons": util.read_jsonl(home / "lessons" / "events.jsonl"),
        "redactions": util.read_jsonl(home / "redaction_log.jsonl"),
        "manifest": manifest,
    }


def _layout_files(data):
    """Resolve validated record references into locally constructed relative paths."""
    parts = data.get("layout")
    if not isinstance(parts, list):
        raise ValueError("missing or invalid snapshot layout")
    records = data["records"]
    files = {}
    referenced = set()
    for part in parts:
        if not isinstance(part, dict) or set(part) != {"project", "device", "month", "indices"}:
            raise ValueError("invalid snapshot layout fields")
        slug = _canonical_slug(part["project"])
        device, month, indices = part["device"], part["month"], part["indices"]
        if not isinstance(indices, list) or any(type(i) is not int or not 0 <= i < len(records) for i in indices):
            raise ValueError("invalid snapshot layout index")
        if data["manifest"]:
            if not isinstance(device, str) or str(uuid.UUID(device)) != device:
                raise ValueError("invalid snapshot layout device")
        elif device is not None:
            raise ValueError("unexpected snapshot layout device")
        if month is None:
            relative = Path("long") / f"{slug}.jsonl"
            if device:
                relative = Path("long") / slug / f"{device}.jsonl"
        else:
            if not indices or not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
                raise ValueError("invalid snapshot archive month")
            name = f"{device}.parquet" if device else "entries.parquet"
            relative = Path("archive") / f"project={slug}" / f"month={month}" / name
        if relative in files:
            raise ValueError("duplicate snapshot layout destination")
        rows = [records[i] for i in indices]
        if any(row["project"] != slug or (device and row.get("device_id") != device) for row in rows):
            raise ValueError("snapshot layout does not match project or device")
        files[relative] = rows
        referenced.update(indices)
    if len(referenced) != len(records):
        raise ValueError("incomplete snapshot layout")
    return files


def _canonical_slug(value):
    if not isinstance(value, str) or not value.strip() or paths.slugify_project(value) != value:
        raise ValueError("non-canonical project slug")
    return value


def validate(data, home):
    """Raise ValueError unless data is a mergeable snapshot for home."""
    profile_name = profiles.name(home)
    if not isinstance(data, dict):
        raise ValueError("snapshot must be a JSON object")
    snapshot_format = data.get("format")
    if type(snapshot_format) is not int or snapshot_format not in (1, 2):
        raise ValueError("unsupported snapshot format")
    if snapshot_format == 1 and "layout" in data:
        raise ValueError("unexpected layout in format 1")
    if data.get("profile") != profile_name:
        raise ValueError("snapshot profile mismatch")
    if profiles.tier(home) == "enterprise":
        raise ValueError("enterprise profiles reject portable snapshots")

    manifest = data.get("manifest")
    if not isinstance(manifest, dict):
        raise ValueError("incompatible manifest")
    if manifest:
        version = manifest.get("version")
        if isinstance(version, bool) or version != 1:
            raise ValueError("incompatible manifest")
        if manifest.get("profile", profile_name) != profile_name:
            raise ValueError("manifest profile mismatch")
        manifest_format = manifest.get("format", 1)
        if isinstance(manifest_format, bool) or manifest_format != 1:
            raise ValueError("manifest format mismatch")
        minimum = profiles._ver("1.0.0")
        for field in ("min_reader", "min_writer"):
            declared = manifest.get(field, "1.0.0")
            if not isinstance(declared, str):
                raise ValueError("incompatible manifest")
            try:
                declared_version = profiles._ver(declared)
            except Exception as exc:
                raise ValueError("incompatible manifest") from exc
            if declared_version > minimum:
                raise ValueError("incompatible manifest")

    for key in ("records", "lessons", "redactions"):
        rows = data.get(key)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"{key} must be a list of objects")

    for event in data["redactions"]:
        if "superseded" not in event:
            continue
        values = event["superseded"]
        if not isinstance(values, list) or any(
            isinstance(value, bool)
            or not isinstance(value, str)
            or len(value) != 64
            or any(char not in "0123456789abcdef" for char in value)
            for value in values
        ):
            raise ValueError("superseded must be a list of objects or lowercase SHA256 strings")

    def canonical_hex64(value):
        return (
            isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)
        )

    identities = data.get("identities")
    if not isinstance(identities, dict):
        raise ValueError("identities must be an object")
    for slug, ident in identities.items():
        _canonical_slug(slug)
        if not isinstance(ident, dict):
            raise ValueError(f"identity for {slug} must be an object")
        identity_id = ident.get("id")
        if not isinstance(identity_id, str) or not identity_id.strip():
            raise ValueError(f"identity for {slug} must carry a nonempty id string")
        remote = ident.get("remote")
        if remote is not None and not canonical_hex64(remote):
            raise ValueError(f"identity for {slug} must carry a canonical remote")

    for row in data["records"]:
        # 0.7 permitted free-form status metadata on untyped records. Validate
        # the remaining fields without altering the stored row or its redaction key.
        if "kind" not in row and "type" not in row and isinstance(row.get("status"), str):
            schema.validate({k: v for k, v in row.items() if k != "status"})
        else:
            schema.validate(row)
        _canonical_slug(row.get("project"))

    if snapshot_format == 2:
        _layout_files(data)

    for rows in (data["records"], data["lessons"], data["redactions"]):
        for source in rows:
            device_id = source.get("device_id")
            if device_id is not None and (
                not isinstance(device_id, str) or str(uuid.UUID(device_id)) != device_id
            ):
                raise ValueError("non-canonical device_id")
    return True


def merge(home, data, *, dry_run=False):
    """Merge a validated snapshot into the profile; caller holds the lock."""
    home = pathlib.Path(home)
    validate(data, home)
    profile_name = profiles.name(home)

    def no_symlinks(*items):
        for item in items:
            path = pathlib.Path(item)
            for component in (path, *path.parents):
                if component.is_symlink():
                    raise ValueError(
                        f"refusing symlinked path component {component}; "
                        f"expected a non-symlink path under {home}"
                    )
                if component == home:
                    break

    root = pathlib.Path(home)
    no_symlinks(
        root,
        root / "project-identities.json",
        root / "lessons" / "events.jsonl",
        root / "lessons",
        root / "redaction_log.jsonl",
        root / "long",
        root / "archive",
    )

    manifest = profiles.manifest(home, write=not dry_run)
    if not isinstance(manifest, dict):
        raise ValueError("incompatible local store")
    if manifest:
        version = manifest.get("version")
        if isinstance(version, bool) or version != 1:
            raise ValueError("incompatible local store")
        if manifest.get("profile", profile_name) != profile_name:
            raise ValueError("local manifest profile mismatch")

    local_slugs = [str(slug) for slug in storage.all_projects(home)]
    slugs = set(local_slugs) | set(data["identities"])
    slugs.update(row["project"] for row in data["records"])
    for slug in slugs:
        no_symlinks(home / slug, home / "long" / slug)

    local = snapshot(home)
    device_id = profiles.device(home)

    def canonical_slug(value):
        if (
            not isinstance(value, str)
            or value in ("", ".", "..")
            or any(char in value for char in ("/", "\\", "\0"))
        ):
            raise ValueError("non-canonical project slug")
        try:
            slug = paths.slugify_project(value)
        except Exception as exc:
            raise ValueError("non-canonical project slug") from exc
        if slug != value:
            raise ValueError("non-canonical project slug")
        return value

    def canonical_hex64(value):
        return (
            isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)
        )

    identities = {}
    identities_changed = False
    for slug, ident in local["identities"].items():
        canonical_slug(slug)
        if not isinstance(ident, dict):
            raise ValueError(f"invalid existing identity for {slug}")
        identity_id = ident.get("id")
        if not isinstance(identity_id, str) or not identity_id.strip():
            raise ValueError(f"invalid existing identity for {slug}")
        remote = ident.get("remote")
        if remote is not None and not canonical_hex64(remote):
            raise ValueError(f"invalid existing remote for {slug}")
        identities[slug] = dict(ident)

    for slug, ident in data["identities"].items():
        current = identities.get(slug)
        if current is None:
            identities[slug] = dict(ident)
            identities_changed = True
            continue
        if current.get("id") != ident["id"]:
            raise ValueError(f"identity conflict for project {slug}")
        current_remote = current.get("remote")
        incoming_remote = ident.get("remote")
        if current_remote and incoming_remote and current_remote != incoming_remote:
            raise ValueError(f"identity conflict for project {slug}")
        if not current_remote and incoming_remote:
            identities[slug] = dict(current, remote=incoming_remote)
            identities_changed = True

    if not dry_run and not manifest:
        manifest = profiles.manifest(home, write=True)

    if device_id is not None and (not isinstance(device_id, str) or str(uuid.UUID(device_id)) != device_id):
        raise ValueError("non-canonical device_id")
    if device_id is None and not dry_run:
        profiles.activate(home)
        device_id = profiles.device(home)
    if device_id is not None and (not isinstance(device_id, str) or str(uuid.UUID(device_id)) != device_id):
        raise ValueError("non-canonical device_id")
    if device_id is None:
        device_id = str(uuid.uuid4())

    suppressed = {
        digest.lower()
        for event in [*local["redactions"], *data["redactions"]]
        for digest in (event.get("superseded") or [])
        if canonical_hex64(digest)
    }
    seen = {util.record_key(row) for row in local["records"]}
    incoming = []
    for row in data["records"]:
        row = dict(row)
        if not row.get("device_id"):
            row["device_id"] = device_id
        key = util.record_key(row)
        digest = hashlib.sha256(key.encode()).hexdigest()
        if key in seen or digest in suppressed:
            continue
        seen.add(key)
        incoming.append(row)

    groups = {}
    for row in incoming:
        groups.setdefault((row["project"], row["device_id"]), []).append(row)
    target_paths = {
        (slug, shard_device): home / "long" / slug / f"{shard_device}.jsonl"
        for (slug, shard_device) in groups
    }
    no_symlinks(*target_paths.values())

    merged_lessons = list(util.stable_unique([*local["lessons"], *data["lessons"]]))
    merged_redactions = list(util.stable_unique([*local["redactions"], *data["redactions"]]))
    lessons_changed = merged_lessons != local["lessons"]
    redactions_changed = merged_redactions != local["redactions"]

    added = 0
    updates = []
    for (slug, shard_device), rows in groups.items():
        target = target_paths[(slug, shard_device)]
        existing = util.read_jsonl(target) if target.exists() else []
        existing_keys = {util.record_key(row) for row in existing}
        fresh = [row for row in rows if util.record_key(row) not in existing_keys]
        if not fresh:
            continue
        merged = util.stable_unique([*existing, *fresh])
        if list(merged) != list(existing):
            added += len(fresh)
            updates.append((target, merged))

    if not dry_run:
        if lessons_changed:
            util.write_jsonl_atomic(home / "lessons" / "events.jsonl", merged_lessons)
        if redactions_changed:
            util.write_jsonl_atomic(home / "redaction_log.jsonl", merged_redactions)
        if identities_changed:
            util.write_text_atomic(
                home / "project-identities.json",
                json.dumps(identities, sort_keys=True, indent=2),
            )
        for target, rows in updates:
            util.write_jsonl_atomic(target, rows)

    return {
        "dry_run": bool(dry_run),
        "records_added": added,
        "records_local": len(local["records"]),
        "records_total": len(local["records"]) + added,
        "identities": len(identities),
        "lessons": len(merged_lessons),
        "redactions": len(merged_redactions),
    }


def save(path, data):
    """Write data as a checksum-sealed portable file."""
    payload = json.dumps(data, sort_keys=True, separators=_SEPARATORS, ensure_ascii=False)
    checksum = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    blob = json.dumps(
        {"payload": data, "checksum": checksum},
        sort_keys=True,
        separators=_SEPARATORS,
        ensure_ascii=False,
    )
    util.write_text_atomic(pathlib.Path(path), blob)
    return checksum


def load(path):
    """Read a checksum-sealed portable file, verifying integrity."""
    blob = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    if not isinstance(blob, dict) or "checksum" not in blob or "payload" not in blob:
        raise ValueError("portable file must carry payload and checksum")
    checksum = blob["checksum"]
    if not isinstance(checksum, str):
        raise ValueError("invalid checksum")
    payload = json.dumps(blob["payload"], sort_keys=True, separators=_SEPARATORS, ensure_ascii=False)
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != checksum:
        raise ValueError("checksum mismatch")
    return blob["payload"]


def _safe_json(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _safe_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_json(v) for v in value]
    if isinstance(value, set):
        return sorted(_safe_json(v) for v in value)
    return value


def _emit(result=None) -> int:
    print(json.dumps(_safe_json(result or {}), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def _snapshot_validated(home: Path) -> dict:
    data = snapshot(home)
    validate(data, home)
    return data


def _backup_path(home: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return home / "backups" / f"backup-{stamp}-{uuid.uuid4().hex[:8]}.json"


def _digest(records) -> str:
    digest = hashlib.sha256()
    for record in records:
        digest.update(util.record_key(record).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _stage_records(root: Path, groups, legacy=False) -> dict:
    expected, kept = {}, 0
    for slug in sorted(groups):
        if legacy:
            records = [row for devices in groups[slug].values() for row in devices]
            relative = Path("long") / f"{slug}.jsonl"
            expected[relative] = records
        else:
            for device, records in sorted(groups[slug].items()):
                relative = Path("long") / slug / f"{device}.jsonl"
                expected[relative] = records
        kept += sum(len(rows) for rows in groups[slug].values())
    for relative, records in expected.items():
        util.write_jsonl_atomic(root / relative, records)
    return expected


def _verify(root: Path, expected: dict) -> None:
    for relative, records in expected.items():
        path = root / relative
        if not path.is_file():
            raise ValueError(f"missing restored file: {relative}")
        if relative.suffix == ".parquet":
            actual = archive.read_parquet(path, hive_partitioning=False)
        else:
            actual = util.read_jsonl(path)
        if len(actual) != len(records) or _digest(actual) != _digest(records):
            raise ValueError(f"restored shard verification failed: {relative}")


def _stage_layout(child, data, writable, hidden):
    if data["manifest"]:
        # Keep historical shards, but give the recovering computer its own writer.
        profiles.activate(child, readonly=not writable)
    expected = {}
    for relative, original in _layout_files(data).items():
        rows = [row for row in original if not hidden(row)]
        if original and not rows:
            continue
        path = child / relative
        if relative.suffix == ".parquet":
            archive.write_parquet_atomic(path, rows)
            path.chmod(0o600)
        else:
            util.write_jsonl_atomic(path, rows)
        expected[relative] = rows
    return expected


def _stage_flat_records(child, data, writable, legacy, hidden):
    if legacy:
        device_id = str(uuid.uuid4())
    else:
        device_id = profiles.activate(child, readonly=not writable)["device_id"]

    groups = {}
    for source_row in data["records"]:
        if hidden(source_row):
            continue
        row = dict(source_row)
        if row.get("device_id") is None:
            row_device_id = device_id
            if not legacy:
                row["device_id"] = device_id
        else:
            row_device_id = row["device_id"]
        groups.setdefault(row["project"], {}).setdefault(row_device_id, []).append(row)

    return _stage_records(child, groups, legacy=legacy)


def _stage(child, data, writable, legacy=False, *, migrating=False):
    superseded = {key for event in data["redactions"] for key in (event.get("superseded") or [])}

    def hidden(row):
        return bool(superseded) and hashlib.sha256(util.record_key(row).encode()).hexdigest() in superseded

    if data["format"] == 2 and not migrating:
        expected = _stage_layout(child, data, writable, hidden)
    else:
        # Old backups have no placement information. Device migration deliberately
        # rewrites the legacy store into new JSONL shards.
        expected = _stage_flat_records(child, data, writable, legacy, hidden)
    util.write_text_atomic(
        child / "project-identities.json",
        json.dumps(data["identities"]),
    )
    util.write_jsonl_atomic(child / "lessons" / "events.jsonl", data["lessons"])
    util.write_jsonl_atomic(child / "redaction_log.jsonl", data["redactions"])
    _verify(child, expected)
    return expected


def restore(home, data, into, writable=False, legacy=False):
    target, _ = _restore_snapshot(home, data, into, writable=writable, legacy=legacy)
    return target


def _restore_snapshot(home, data, into, *, writable, legacy):
    validate(data, home)
    target = Path(into)
    parent = target.parent
    resolved_target = target.resolve()
    resolved_home = Path(home).resolve()
    if legacy and (resolved_target == resolved_home or resolved_home in resolved_target.parents):
        raise ValueError(f"restore target must not be inside home: {target}")
    for relative in ("long", "archive", "lessons", "profiles"):
        protected = (resolved_home / relative).resolve()
        if (
            resolved_target == protected
            or protected in resolved_target.parents
            or resolved_target in protected.parents
        ):
            raise ValueError(f"restore target overlaps protected path {protected}")
    if os.path.lexists(target):
        raise FileExistsError(f"restore target already exists: {target}")
    if not parent.is_dir():
        raise NotADirectoryError(f"restore parent does not exist: {parent}")

    restore_data = dict(data)
    restore_data["redactions"] = util.stable_unique(
        [*data.get("redactions", []), *util.read_jsonl(Path(home) / "redaction_log.jsonl")]
    )

    if not legacy:
        backup(home, 30)
    with tempfile.TemporaryDirectory(prefix=".qiju-restore-", dir=parent) as temporary:
        child = Path(temporary) / "child"
        child.mkdir(mode=0o700)
        expected = _stage(child, restore_data, writable, legacy=legacy)
        count = len({util.record_key(row) for rows in expected.values() for row in rows})
        child.rename(target)
    return target, count


def migrate_devices(home, dry_run=False):
    if profiles.manifest(home):
        return {"status": "already_active"}

    if dry_run:
        data = _snapshot_validated(home)
        return {"status": "dry_run", "records": len(data["records"])}

    with util.exclusive_lock(home / ".qiju.lock"):
        if profiles.manifest(home):
            return {"status": "already_active"}

        data = _snapshot_validated(home)
        backup_path = backup(home)
        record_count = len(data["records"])

        with tempfile.TemporaryDirectory(prefix=".qiju-migrate-", dir=home) as temporary:
            child = Path(temporary) / "child"
            child.mkdir(mode=0o700)
            expected = _stage(child, data, True, migrating=True)

            for relative in expected:
                destination = home / relative
                if os.path.lexists(destination):
                    raise FileExistsError(f"migration destination already exists: {destination}")
                current = home
                for part in relative.parts[:-1]:
                    current = current / part
                    if current.is_symlink():
                        raise RuntimeError(f"migration path contains a symlink: {current}")
                    if current.exists() and not current.is_dir():
                        raise NotADirectoryError(f"migration path parent is not a directory: {current}")

            for relative, rows in expected.items():
                util.write_jsonl_atomic(home / relative, rows)
            _verify(home, expected)

            os.replace(child / "store.json", home / "store.json")

    return {
        "status": "migrated",
        "backup": str(backup_path),
        "records": record_count,
    }


def backup(home: Path, keep: int | None = None) -> Path:
    import os
    import re
    from datetime import datetime, timezone

    if keep is not None and keep < 0:
        raise ValueError("keep must be non-negative")
    destination = _backup_path(home)
    directory = destination.parent
    if directory.is_symlink():
        raise NotADirectoryError(f"backup directory is a symlink: {directory}")
    if os.path.lexists(destination):
        raise FileExistsError(f"backup path already exists: {destination}")

    save(destination, _snapshot_validated(home))
    load(destination)
    if keep is None:
        return destination

    pattern = re.compile(r"backup-(\d{8}T\d{6}\d{6}Z)-[0-9a-f]{8}\.json")
    verified: list[tuple[Path, object]] = []
    verified_days: set[object] = set()
    with os.scandir(directory) as entries:
        for entry in entries:
            if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                continue
            match = pattern.fullmatch(entry.name)
            if match is None:
                continue
            path = Path(entry.path)
            try:
                load(path)
            except Exception:
                continue
            try:
                day = datetime.strptime(match.group(1), "%Y%m%dT%H%M%S%fZ").date()
            except ValueError:
                continue
            verified.append((path, day))
            verified_days.add(day)

    today = datetime.now(timezone.utc).date()
    retained = set(sorted(verified_days, reverse=True)[:keep])
    retained.add(today)
    for path, day in verified:
        if day != today and day not in retained:
            path.unlink()
    return destination


def _export(args) -> int:
    import os

    home = paths.qiju_home()
    with util.exclusive_lock(home / ".qiju.lock"):
        destination = Path(args.path)
        if os.path.lexists(destination):
            raise FileExistsError(f"export path already exists: {destination}")
        save(destination, _snapshot_validated(home))
    return _emit({"ok": True, "path": destination})


def _backup(args) -> int:
    import gzip

    home = paths.qiju_home()
    target = None
    if args.git is not None:
        target = str(args.git).strip()
        if not target:
            raise ValueError("--git requires a target")
    elif not args.local:
        from . import personal_setup

        target = personal_setup.read(home)["git"]
        if target is not None and not target.strip():
            raise ValueError("configured Git backup target is empty")
    if target is not None:
        from . import git_backup, seal

        hosted = git_backup.validate_target(target)
    with util.exclusive_lock(home / ".qiju.lock"):
        destination = backup(home, args.keep)
        raw = destination.read_bytes()
        data = load(destination)
    point = None
    if target is not None:
        packed = gzip.compress(raw)
        if hosted:
            packed = seal.seal(packed)
        point = git_backup.push(target, packed)
    return _emit(
        {
            "ok": True,
            "path": destination,
            "records": len(data["records"]),
            "point": point,
            "hint": f"restore with: qiju restore {destination.resolve()} --into NEW_DIR",
        }
    )


def _restore(args) -> int:
    import gzip
    import zlib

    home = paths.qiju_home()
    source_path = args.path
    point = args.point
    target = args.git
    if point is not None:
        point = str(point).strip()
        if not point:
            raise ValueError("--point requires a full commit")
        if source_path is not None:
            raise ValueError("--point requires a Git backup and no positional path")
    if source_path is not None and target is not None:
        raise ValueError("positional path and --git are mutually exclusive")
    into = args.into
    if into.exists() or into.is_symlink():
        raise ValueError("restore target must not exist")
    if source_path is not None:
        if source_path.is_symlink():
            raise ValueError("backup source must not be a symlink")
        data = load(source_path)
        point = None
    else:
        if target is not None:
            target = str(target).strip()
            if not target:
                raise ValueError("--git requires a target")
        else:
            from . import personal_setup

            target = personal_setup.read(home)["git"]
        if target is None:
            raise ValueError("restore requires a path, --git TARGET, or a configured Git backup")
        if not target.strip():
            raise ValueError("Git backup target is empty")
        from . import git_backup, seal

        hosted = git_backup.validate_target(target)
        fetched_point, blob = git_backup.fetch(target, point)
        try:
            raw = gzip.decompress(seal.unseal(blob) if hosted else blob)
        except (OSError, EOFError, zlib.error) as exc:
            raise ValueError("invalid Git backup payload") from exc
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "backup.json"
            source.write_bytes(raw)
            data = load(source)
        point = fetched_point if fetched_point is not None else point
    with util.exclusive_lock(home / ".qiju.lock"):
        restored, count = _restore_snapshot(home, data, into, writable=True, legacy=True)
    return _emit(
        {
            "ok": True,
            "path": restored,
            "records": count,
            "point": point,
            "hint": f"set QIJU_HOME={restored.resolve()}",
        }
    )


def register(sub) -> None:
    parser = sub.add_parser("export", help="export the selected profile")
    parser.add_argument("path", type=Path)
    parser.set_defaults(func=_export)
    parser = sub.add_parser("backup", help="create a timestamped backup")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local", action="store_true", help="disable configured Git backup")
    mode.add_argument("--git", metavar="TARGET", help="push to a Git backup target")
    parser.add_argument("--keep", type=int, default=None, metavar="DAYS")
    parser.set_defaults(func=_backup)
    parser = sub.add_parser("restore", help="restore into a new profile directory")
    parser.add_argument("path", type=Path, nargs="?", help="portable backup file")
    parser.add_argument("--git", metavar="TARGET", help="fetch from a Git backup target")
    parser.add_argument("--point", metavar="FULL_COMMIT", help="restore a specific Git commit")
    parser.add_argument(
        "--into",
        required=True,
        type=Path,
        metavar="NEW_DIR",
        help="restore into a new personal memory folder",
    )
    parser.set_defaults(func=_restore)
