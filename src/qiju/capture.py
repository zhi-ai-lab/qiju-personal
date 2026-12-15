from __future__ import annotations

import json
import os
import sys


from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from . import auto_enable, id_gen, init_cmd, maintain, paths as paths_mod, profiles, redact, schema, storage, util
from .storage import id_locations


def read_entry(body_path: str | None = None, stdin_text: str | None = None) -> dict[str, Any]:
    if body_path:
        try:
            text = Path(body_path).read_text(encoding="utf-8")
        except FileNotFoundError:
            raise ValueError(f"body file not found: {body_path}") from None
        if not text.strip():
            raise ValueError(f"body file is empty: {body_path}")
        source = f"body file {body_path}"
    else:
        text = stdin_text if stdin_text is not None else sys.stdin.read()
        if not text.strip():
            raise ValueError("requires a JSON record via --body or stdin")
        source = "stdin"
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{source} is not valid JSON: {exc}") from None
    if not isinstance(value, dict):
        raise ValueError(f"{source} must contain a JSON object")
    return value


def prepare_entry(
    raw: dict[str, Any],
    *,
    source: str,
    project: str,
    agent: str | None,
    entry_id: str | None,
    model: str | None = None,
    model_effort: str | None = None,
) -> dict[str, Any]:
    entry = schema.normalize_entry(raw)
    entry["schema_version"] = schema.SCHEMA_VERSION
    entry["source"] = source
    entry["project"] = project
    entry["agent"] = agent or os.environ.get("QIJU_AGENT") or raw.get("agent") or init_cmd.runtime_agent() or "unknown"
    # CLI metadata is authoritative when explicitly supplied. An omitted flag leaves
    # body metadata untouched; absent values stay absent so unknown session metadata is
    # never inferred or serialized as null.
    if model is not None:
        entry["model"] = model
    if model_effort is not None:
        entry["model_effort"] = model_effort
    # Qiju is lossless: a missing OR malformed ts must not fail or drop the log.
    # Coerce anything unparseable to "now" so the persisted entry always has a valid ts.
    if util.try_parse_iso(entry.get("ts")) is None:
        entry["ts"] = util.utcish_now_iso()
    if entry_id:
        entry["id"] = entry_id
    else:
        entry.pop("id", None)
    redacted, _ = redact.redact_entry(entry)
    validation_entry = dict(redacted)
    if not validation_entry.get("id"):
        validation_entry["id"] = "__pending_id__"
    schema.validate(validation_entry)
    return redacted


def _resolve_log_paths(
    project: str | None, cwd: str | Path | None, confirmed_root: Path | None, *, allow_unconfirmed: bool = False
) -> paths_mod.QijuPaths:
    # An explicit slug is allowed for deliberate cross-project work only.  It must not
    # silently bypass the canonical identity established by the nearest init marker.
    qiju_paths = paths_mod.resolve_paths(project=project, cwd=cwd)
    paths_mod.check_project_files(qiju_paths)
    marker_root = qiju_paths.project_root
    marker = paths_mod._read_marker_slug(marker_root)
    if confirmed_root is not None:
        if not project:
            raise ValueError("--confirm-project-root requires the confirmed --project name")
        if confirmed_root != marker_root or not confirmed_root.is_dir():
            raise ValueError(f"confirmed directory {confirmed_root} does not match the project root {marker_root}")
        if qiju_paths.root_origin not in {"cwd", "marker"}:
            raise ValueError("--confirm-project-root applies to ordinary directories; log from the intended directory without an override")
    if project and marker:
        marker_project = paths_mod.slugify_project(marker)
        explicit_project = paths_mod.slugify_project(project)
        if explicit_project != marker_project:
            raise ValueError(
                f"explicit --project '{explicit_project}' conflicts with the nearest "
                f".qiju/config.json project '{marker_project}' at {marker_root}. "
                "Omit --project for ordinary in-project logging, or use the marker's "
                "exact project value."
            )
    # Refuse to mint a new project identity from a wandered cwd. This fires only when the
    # root fell through to the cwd fallback (no QIJU_PROJECT_ROOT, no init marker found by
    # walking up, no git toplevel) and the caller did not name a project explicitly.
    if (
        qiju_paths.root_origin == "cwd"
        and not project
        and not allow_unconfirmed
        and not (qiju_paths.project_qiju_dir / "config.json").is_file()
    ):
        raise SystemExit(
            "qiju log: could not determine the project root, so refusing to create a new "
            f"identity from {qiju_paths.project_root}.\n"
            "Run `qiju init` in your project root, pass --project <slug>, or set "
            "QIJU_PROJECT_ROOT."
        )
    if marker is None and (qiju_paths.project_root / paths_mod.MARKER_REL).exists():
        raise ValueError("invalid .qiju/config.json; repair the project marker before logging")
    return qiju_paths


def _raw_has_valid_ts(raw: dict[str, Any]) -> bool:
    value = raw.get("ts")
    if not value:
        return False
    try:
        util.parse_iso(str(value))
    except Exception:
        return False
    return True


def _retry_equivalent(existing: dict[str, Any], candidate: dict[str, Any], compare_ts: bool) -> bool:
    """Retry is idempotent; timestamps only matter when the caller supplied a valid one."""
    keys = set(existing) | set(candidate)
    if not compare_ts:
        keys.discard("ts")
    return util.record_key({key: existing.get(key) for key in keys}) == util.record_key(
        {key: candidate.get(key) for key in keys}
    )



def log_entry(
    raw: dict[str, Any],
    *,
    source: str,
    project: str | None = None,
    agent: str | None = None,
    model: str | None = None,
    model_effort: str | None = None,
    cwd: str | Path | None = None,
    session_id: str | None = None,
    confirmed_root: str | Path | None = None,
    confirm: Callable[[paths_mod.QijuPaths], bool] | None = None,
) -> str:
    confirmed = Path(confirmed_root).expanduser().resolve() if confirmed_root is not None else None
    qiju_paths = _resolve_log_paths(project, cwd, confirmed, allow_unconfirmed=confirm is not None)
    explicit_entry_id = str(raw.get("id", "")).strip() if raw.get("id") else None
    compare_ts = _raw_has_valid_ts(raw)
    entry = prepare_entry(
        raw,
        source=source,
        project=qiju_paths.project,
        agent=agent,
        model=model,
        model_effort=model_effort,
        entry_id=explicit_entry_id,
    )
    if confirm is not None and project is None and qiju_paths.root_origin == "cwd":
        if not confirm(qiju_paths):
            raise ValueError("project confirmation declined; record was not saved")
        project, confirmed = qiju_paths.project, qiju_paths.project_root

    qiju_paths.require_own_cache()

    initial_home = qiju_paths.home
    with util.exclusive_lock(qiju_paths.lock_file):
        qiju_paths = _resolve_log_paths(project, cwd, confirmed)
        if qiju_paths.home != initial_home:
            raise ValueError("qiju home changed during capture; retry")
        if profiles.tier(qiju_paths.home) == "enterprise":
            raise ValueError("enterprise profiles are handled by a separate module")

        if qiju_paths.root_origin == "git":
            auto_enable.check_auto_enable(qiju_paths)
        manifest = profiles.manifest(qiju_paths.home, write=True)
        device_id = profiles.device(qiju_paths.home)
        if manifest and not device_id:
            raise ValueError("activated qiju store has no device id")
        active = bool(device_id)

        project_id: str | None = None
        notice = ""
        if qiju_paths.root_origin == "git":
            qiju_paths, project_id, notice = auto_enable.bind_project(qiju_paths, explicit=project is not None)
            local = util.read_jsonl(qiju_paths.short_jsonl)
            if any(str(row.get("project", "")).lower() != qiju_paths.project for row in local):
                raise ValueError("local records contain a different project slug; initialize or repair the project explicitly")
            history = storage.read_project_entries(qiju_paths)
            recent = maintain.recent_entries(history, datetime.now().astimezone())
            init_cmd.init_project_qiju(
                qiju_paths, entry["agent"], project_id=project_id, automatic=True,
                initial_short=util.stable_unique(local + recent) if recent else None,
            )
            if notice:
                print(f"qiju log: {notice}", file=sys.stderr)
        elif (confirmed is not None and qiju_paths.root_origin == "cwd") or (
            qiju_paths.root_origin == "env"
            and project is None
            and not (qiju_paths.project_root / paths_mod.MARKER_REL).exists()
        ):
            # An explicitly selected root can be bound on first use. An explicit
            # project name may instead be a one-off cross-project write.
            project_id = auto_enable.bind_plain_project(qiju_paths)
            init_cmd.init_project_qiju(qiju_paths, entry["agent"], project_id=project_id, automatic=True)
        auto_enable.remember_project(qiju_paths)
        paths_mod.ensure_base_dirs(qiju_paths)
        if active and (qiju_paths.project_root / paths_mod.MARKER_REL).exists():
            from . import register
            if not qiju_paths.short_jsonl.exists() or not util.read_jsonl(qiju_paths.short_jsonl):
                util.write_jsonl_atomic(
                    qiju_paths.short_jsonl,
                    maintain.recent_entries(
                        storage.read_project_entries(qiju_paths, include_short=False),
                        datetime.now().astimezone(),
                    ),
                )
            if str(qiju_paths.project_root.resolve()) not in register.read_registry(migrate=False, home=qiju_paths.home):
                register.register_project(
                    qiju_paths.project_root,
                    qiju_paths.project,
                    home=qiju_paths.home,
                )
        entry["project"] = qiju_paths.project
        if active:
            entry["device_id"] = str(device_id)
        entry_id = explicit_entry_id or id_gen.make_id(qiju_paths, explicit_session_uuid=session_id)
        entry["id"] = entry_id
        schema.validate(entry)

        if explicit_entry_id:
            if any(
                row.get("id") == entry_id and _retry_equivalent(row, entry, compare_ts)
                for row in storage.read_project_entries(qiju_paths, include_short=False)
            ):
                return entry_id
        elif id_locations(qiju_paths, entry_id):
            raise RuntimeError(f"generated duplicate Qiju id: {entry_id}")

        util.append_jsonl(qiju_paths.long_jsonl, entry)
        short_rows = util.read_jsonl(qiju_paths.short_jsonl)
        if not any(row.get("id") == entry_id and _retry_equivalent(row, entry, compare_ts) for row in short_rows):
            util.append_jsonl(qiju_paths.short_jsonl, entry)

    return entry_id
