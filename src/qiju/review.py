import difflib
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from . import paths, profiles, search, util

ALLOWED_RULE_NAMES = {"AGENTS.md", "CLAUDE.md", "SKILL.md"}
EVENTS_DIR = "lessons"
EVENTS_NAME = "events.jsonl"


def register(sub):
    review = sub.add_parser("review", help="review lessons and rule proposals")
    rsub = review.add_subparsers(dest="review_command", required=True)
    _register_collect(rsub)
    _register_lesson(rsub)
    _register_list(rsub)
    _register_propose(rsub)
    _register_apply(rsub)
    _register_rollback(rsub)
    _register_verify(rsub)
    _register_reject(rsub)


def _register_collect(rsub):
    parser = rsub.add_parser("collect", help="collect review candidates")
    parser.add_argument("--since", required=True)
    parser.add_argument("--until", required=True)
    parser.add_argument("--scope", choices=["all", "current_project"], default="all")
    parser.set_defaults(func=_collect)


def _register_lesson(rsub):
    parser = rsub.add_parser("lesson", help="record a lesson observation")
    parser.add_argument("--target", required=True)
    parser.add_argument("--evidence", action="append", required=True)
    parser.add_argument("--project", help="Select the project for all evidence IDs")
    parser.add_argument("--summary", required=True)
    parser.add_argument("--exception", default=None)
    parser.set_defaults(func=_lesson)


def _register_list(rsub):
    parser = rsub.add_parser("list", help="list review lessons")
    parser.set_defaults(func=_list)


def _register_propose(rsub):
    parser = rsub.add_parser("propose", help="propose a rule change")
    parser.add_argument("id")
    parser.add_argument("--file", required=True)
    parser.add_argument("--before", required=True)
    parser.add_argument("--after", required=True)
    parser.add_argument("--owner", choices=["user", "third-party", "qiju"], default="qiju")
    parser.set_defaults(func=_propose)


def _register_apply(rsub):
    parser = rsub.add_parser("apply", help="apply a user owned proposal")
    parser.add_argument("id")
    parser.add_argument("--approve", action="store_true", required=True)
    parser.set_defaults(func=_apply)


def _register_rollback(rsub):
    parser = rsub.add_parser("rollback", help="rollback an applied proposal")
    parser.add_argument("id")
    parser.add_argument("--approve", action="store_true", required=True)
    parser.set_defaults(func=_rollback)


def _register_verify(rsub):
    parser = rsub.add_parser("verify", help="verify a lesson")
    parser.add_argument("id")
    parser.add_argument("--recurrence", action="store_true")
    parser.set_defaults(func=_verify)


def _register_reject(rsub):
    parser = rsub.add_parser("reject", help="reject a lesson or proposal")
    parser.add_argument("id")
    parser.set_defaults(func=_reject)


def _collect(args):
    p = _resolve(args)
    if profiles.tier(p.home) == "enterprise":
        raise ValueError("review collect refuses enterprise stores")
    since = _bound(args.since)
    until = _bound(args.until)
    entries = search.search_entries(scope=args.scope, since=since.isoformat(), until=until.isoformat())
    groups = {}
    by_use = {}
    seen = set()

    def used_objects(entry):
        values = []
        for field in ("used", "use", "uses", "used_object", "used_objects"):
            raw = entry.get(field)
            if isinstance(raw, (list, tuple)):
                values.extend(raw)
            elif isinstance(raw, str) and raw:
                values.append(raw)
        out = []
        for value in values:
            text = str(value).strip()
            if text and text not in out:
                out.append(text)
        return out

    for entry in entries or []:
        if not isinstance(entry, dict) or not _in_window(entry, since, until):
            continue
        key = str(entry.get("event_id") or entry.get("id") or util.record_key(entry))
        project = str(entry.get("project") or "unknown")
        if (project, key) in seen:
            continue
        seen.add((project, key))
        groups.setdefault(project, []).append(_collect_summary(entry))
        for used in used_objects(entry):
            by_use.setdefault(used, []).append(key)
    result = [{"project": project, "events": events} for project, events in sorted(groups.items())]
    return _out(
        {
            "ok": True,
            "scope": args.scope,
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": sum(len(group["events"]) for group in result),
            "by_use": {used: sorted(ids) for used, ids in sorted(by_use.items())},
            "groups": result,
        }
    )


def _lesson(args):
    p = _resolve(args)
    evidence_ids = []
    for item in args.evidence or []:
        text = str(item)
        if text and text not in evidence_ids:
            evidence_ids.append(text)
    if not evidence_ids:
        raise ValueError("at least one evidence id is required")
    evidence_entries = {}
    current_keys = {}
    for evidence_id in evidence_ids:
        entry = search.show_entry(evidence_id, project=getattr(args, "project", None))
        if not isinstance(entry, dict) or not entry:
            raise ValueError(f"evidence not found: {evidence_id}")
        key = entry.get("event_id") or entry.get("id")
        if not key:
            raise ValueError(f"evidence missing event id: {evidence_id}")
        evidence_entries[evidence_id] = entry
        current_keys[evidence_id] = str(key)
    project = str(evidence_entries[evidence_ids[0]].get("project") or "unknown")
    for evidence_id in evidence_ids[1:]:
        if str(evidence_entries[evidence_id].get("project") or "unknown") != project:
            raise ValueError("evidence entries span multiple projects")
    lesson_id = _stable_id(project, args.target, args.summary)
    now = util.utcish_now_iso()
    device = profiles.device(p.home)
    period = now[:10]
    path = _events_path(p.home)
    with util.exclusive_lock(p.home / ".qiju.lock"):
        rows = util.stable_unique(util.read_jsonl(path))
        lesson_rows = [row for row in rows if row.get("id") == lesson_id and row.get("kind") == "lesson"]
        latest = _latest_by_id(rows).get(lesson_id, {})
        existing_raw = []
        for row in lesson_rows:
            evidence = row.get("evidence") or []
            if isinstance(evidence, str):
                evidence = [evidence]
            if isinstance(evidence, list):
                for item in evidence:
                    text = str(item)
                    if text and text not in existing_raw:
                        existing_raw.append(text)
        canonical = dict(current_keys)
        terminal_states = {"adopted", "solidified", "archived", "rejected", "rolled_back"}
        preserved_state = latest.get("state") if isinstance(latest, dict) else None
        preserved_clean_count = None
        if preserved_state in terminal_states:
            raw_clean_count = latest.get("clean_count")
            if raw_clean_count is not None:
                try:
                    preserved_clean_count = max(0, int(raw_clean_count))
                except (TypeError, ValueError):
                    preserved_clean_count = None

        def accumulated_evidence(value):
            values = set()
            for item in value if isinstance(value, (list, tuple, set)) else ():
                values.add(str(item))
            return values

        latest_evidence = set()
        if isinstance(latest, dict):
            latest_evidence |= accumulated_evidence(latest.get("evidence"))
            latest_proposal = latest.get("proposal")
            if isinstance(latest_proposal, dict):
                latest_evidence |= accumulated_evidence(latest_proposal.get("evidence"))

        for raw in existing_raw:
            if raw in canonical:
                continue
            entry = search.show_entry(raw, project=project)
            if isinstance(entry, dict) and entry:
                key = entry.get("event_id") or entry.get("id")
                canonical[raw] = str(key) if key else raw
            else:
                canonical[raw] = raw
        existing_union = {canonical[raw] for raw in existing_raw if raw in canonical}
        current_union = set(current_keys.values())
        union = existing_union | current_union
        duplicate = bool(existing_union) and current_union <= existing_union
        if duplicate:
            return _out(
                {
                    "ok": True,
                    "id": lesson_id,
                    "state": latest.get("state", "candidate"),
                    "events": len(union),
                    "duplicate": True,
                }
            )
        count = len(union)
        high_impact = _high_impact_exception(args.exception)
        state = "proposed" if high_impact or count >= 2 else ("candidate" if count == 1 else "observing")
        if preserved_state in terminal_states:
            state = preserved_state
        evidence_record_ids = sorted(set(existing_raw) | set(evidence_ids) | latest_evidence)
        evidence_digest = _sha(
            json.dumps(sorted(union), sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        event_id = _sha(f"{lesson_id}:{evidence_digest}".encode("utf-8"))
        row = {
            "event_id": event_id,
            "id": lesson_id,
            "kind": "lesson",
            "state": state,
            "project": project,
            "target": args.target,
            "summary": args.summary,
            "evidence": evidence_record_ids,
            "exception": args.exception,
            "device_id": device,
            "period": period,
            "ts": now,
            "schema_version": 1,
        }
        if preserved_clean_count is not None:
            row["clean_count"] = preserved_clean_count
        util.append_jsonl(path, row)
    return _out({"ok": True, "id": lesson_id, "state": state, "events": count, "duplicate": False})


def _list(args):
    p = _resolve(args)
    rows = util.stable_unique(util.read_jsonl(_events_path(p.home)))
    lessons = []
    for lesson_id, event in sorted(_latest_by_id(rows).items()):
        proposal = event.get("proposal") if isinstance(event.get("proposal"), dict) else {}
        lessons.append(
            {
                "id": lesson_id,
                "state": event.get("state"),
                "project": event.get("project"),
                "target": event.get("target"),
                "summary": event.get("summary"),
                "owner": proposal.get("owner") or event.get("owner"),
                "evidence": event.get("evidence") or [],
            }
        )
    return _out({"ok": True, "count": len(lessons), "lessons": lessons})


def _propose(args):
    p = _resolve(args)
    lesson_id = str(args.id)
    file_path = _rule_path(args.file, p.project_root)
    raw, content = _read_rule_file(file_path)
    before = str(args.before)
    after = str(args.after)
    if not before or content.count(before) != 1:
        raise ValueError("before text must occur exactly once in the target file")
    updated = content.replace(before, after, 1)
    diff = "".join(
        difflib.unified_diff(
            content.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile="before",
            tofile="after",
        )
    )
    path = _events_path(p.home)
    now = util.utcish_now_iso()
    with util.exclusive_lock(p.home / ".qiju.lock"):
        rows = util.stable_unique(util.read_jsonl(path))
        latest = _latest_by_id(rows).get(lesson_id)
        if not latest:
            raise ValueError(f"unknown review id: {lesson_id}")
        if latest.get("state") != "proposed":
            raise ValueError("proposal requires a proposed review id")
        if latest.get("project") != p.project:
            raise ValueError("proposal requires a matching project")
        proposal = {
            "file": str(file_path),
            "before": before,
            "after": after,
            "owner": str(args.owner),
            "evidence": latest.get("evidence") or [],
            "target": latest.get("target"),
            "summary": latest.get("summary"),
            "diff": diff,
            "digest_before": _sha(before.encode("utf-8")),
            "digest_after": _sha(updated.encode("utf-8")),
            "file_digest": _sha(raw),
            "digest_diff": _sha(diff.encode("utf-8")),
        }
        row = {
            "id": lesson_id,
            "kind": "proposal",
            "state": "proposed",
            "ts": now,
            "project": latest.get("project"),
            "target": latest.get("target"),
            "summary": latest.get("summary"),
            "owner": proposal["owner"],
            "proposal": proposal,
            "schema_version": 1,
        }
        util.append_jsonl(path, row)
    return _out(
        {
            "ok": True,
            "id": lesson_id,
            "state": "proposed",
            "owner": proposal["owner"],
            "diff": diff,
            "advisory_only": proposal["owner"] != "user",
        }
    )


def _apply(args):
    p = _resolve(args)
    lesson_id = str(args.id)
    path = _events_path(p.home)
    with util.exclusive_lock(p.home / ".qiju.lock"):
        rows = util.stable_unique(util.read_jsonl(path))
        latest = _require_event(rows, lesson_id)
        if latest.get("state") != "proposed":
            raise ValueError("proposal must be in proposed state")
        if latest.get("project") != p.project:
            raise ValueError("apply project guard failed")
        proposal = _proposal_of(latest)
        if proposal.get("owner") != "user":
            raise ValueError("only user owned rules can be applied")
        file_path = _rule_path(proposal.get("file"), p.project_root)
        raw, content = _read_rule_file(file_path)
        if _sha(raw) != proposal.get("file_digest"):
            raise ValueError("proposal file digest guard failed")
        before = str(proposal.get("before"))
        after = str(proposal.get("after"))
        if not before or content.count(before) != 1:
            raise ValueError("before text must occur exactly once in the target file")
        updated = content.replace(before, after, 1)
        if _sha(updated.encode("utf-8")) != proposal.get("digest_after"):
            raise ValueError("proposal digest_after guard failed")
        preimage = _preimage_path(p.home, lesson_id)
        if preimage.is_symlink() or preimage.parent.is_symlink():
            raise ValueError("apply preimage must not be a symlink")
        util.write_text_atomic(preimage, content)
        try:
            os.chmod(preimage, 0o600)
        except OSError:
            pass
        util.write_text_atomic(file_path, updated)
        row = {
            "id": lesson_id,
            "kind": "apply",
            "state": "adopted",
            "ts": util.utcish_now_iso(),
            "project": latest.get("project"),
            "target": latest.get("target") or proposal.get("target"),
            "summary": latest.get("summary") or proposal.get("summary"),
            "evidence": proposal.get("evidence") or latest.get("evidence") or [],
            "proposal": proposal,
            "preimage": str(preimage),
            "file_digest_after": _sha(updated.encode("utf-8")),
            "schema_version": 1,
        }
        util.append_jsonl(path, row)
    return _out(
        {"ok": True, "id": lesson_id, "state": "adopted", "file": str(file_path), "preimage": str(preimage)}
    )


def _rollback(args):
    p = _resolve(args)
    lesson_id = str(args.id)
    path = _events_path(p.home)
    with util.exclusive_lock(p.home / ".qiju.lock"):
        rows = util.stable_unique(util.read_jsonl(path))
        proposal_index = -1
        apply_index = -1
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or str(row.get("id")) != lesson_id:
                continue
            if row.get("kind") == "proposal":
                proposal_index = index
            elif row.get("kind") == "apply":
                apply_index = index
        if proposal_index < 0:
            raise ValueError(f"unknown review id: {lesson_id}")
        if apply_index <= proposal_index:
            raise ValueError("rollback requires an apply after the latest proposal")
        proposal_row = rows[proposal_index]
        apply_row = rows[apply_index]
        if proposal_row.get("project") != p.project or apply_row.get("project") != p.project:
            raise ValueError("rollback project guard failed")
        proposal = _proposal_of(proposal_row)
        if proposal.get("owner") != "user":
            raise ValueError("only user owned rules can be rolled back")
        file_path = _rule_path(proposal.get("file"), p.project_root)
        if file_path.is_symlink():
            raise ValueError("rollback target must not be a symlink")
        raw, _ = _read_rule_file(file_path)
        expected_after = apply_row.get("file_digest_after") or proposal.get("digest_after")
        if _sha(raw) != expected_after:
            raise ValueError("rollback digest guard failed")
        preimage = _preimage_path(p.home, lesson_id)
        if not preimage.is_file():
            raise ValueError("rollback preimage is missing")
        if preimage.is_symlink():
            raise ValueError("rollback preimage must not be a symlink")
        original = preimage.read_bytes()
        if _sha(original) != proposal.get("file_digest"):
            raise ValueError("rollback backup tamper guard failed")
        try:
            original_text = original.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("rollback backup must be valid utf-8") from exc
        util.write_text_atomic(file_path, original_text)
        row = {
            "id": lesson_id,
            "kind": "rollback",
            "state": "rolled_back",
            "ts": util.utcish_now_iso(),
            "project": p.project,
            "proposal": proposal,
            "preimage": str(preimage),
            "schema_version": 1,
        }
        util.append_jsonl(path, row)
    return _out({"ok": True, "id": lesson_id, "state": "rolled_back", "file": str(file_path)})


def _verify(args):
    p = _resolve(args)
    lesson_id = str(args.id)
    path = _events_path(p.home)
    recurrence = bool(args.recurrence)
    now = util.utcish_now_iso()

    def iso_week_key(value):
        try:
            dt = util.parse_iso(str(value))
        except (TypeError, ValueError):
            return None
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.isocalendar()[:2]

    def clean_count_of(row):
        if not isinstance(row, dict):
            return 0
        try:
            return max(0, int(row.get("clean_count") or 0))
        except (TypeError, ValueError):
            return 0

    with util.exclusive_lock(p.home / ".qiju.lock"):
        rows = util.stable_unique(util.read_jsonl(path))
        latest = _require_event(rows, lesson_id)
        if latest.get("state") not in {"adopted", "solidified"} and not (
            recurrence and latest.get("state") == "archived"
        ):
            raise ValueError("verify requires an adopted or solidified review")
        if recurrence:
            new_clean = 0
            state = "observing"
            to_append = [_verify_row(lesson_id, latest, now, "observing", False, True, 0)]
        else:
            prior_clean_week = None
            for row in reversed(rows):
                if not isinstance(row, dict) or str(row.get("id")) != lesson_id:
                    continue
                if row.get("kind") != "verify":
                    continue
                if row.get("clean") is True:
                    prior_clean_week = iso_week_key(row.get("ts"))
                    break
            if prior_clean_week is not None and prior_clean_week == iso_week_key(now):
                raise ValueError("only one clean vote per week")
            new_clean = clean_count_of(latest) + 1
            state = "archived" if new_clean >= 3 else "solidified"
            to_append = [_verify_row(lesson_id, latest, now, state, True, False, new_clean)]
        for row in to_append:
            util.append_jsonl(path, row)
    return _out(
        {"ok": True, "id": lesson_id, "state": state, "recurrence": recurrence, "clean_count": new_clean}
    )


def _reject(args):
    p = _resolve(args)
    lesson_id = str(args.id)
    path = _events_path(p.home)
    with util.exclusive_lock(p.home / ".qiju.lock"):
        rows = util.stable_unique(util.read_jsonl(path))
        latest = _require_event(rows, lesson_id)
        row = {
            "id": lesson_id,
            "kind": "reject",
            "state": "rejected",
            "ts": util.utcish_now_iso(),
            "project": latest.get("project"),
            "target": latest.get("target"),
            "summary": latest.get("summary"),
            "schema_version": 1,
        }
        util.append_jsonl(path, row)
    return _out({"ok": True, "id": lesson_id, "state": "rejected"})


def _resolve(args):
    p = paths.resolve_paths(project=getattr(args, "project", None), cwd=getattr(args, "cwd", None))
    command = getattr(args, "review_command", None)
    if command in ("collect", "list"):
        profiles.manifest(p.home)
    else:
        profiles.manifest(p.home, write=True)
    return p


def _events_path(home):
    return Path(home) / EVENTS_DIR / EVENTS_NAME


def _preimage_path(home, lesson_id):
    digest = hashlib.sha256(str(lesson_id).encode("utf-8")).hexdigest()
    return Path(home) / "rollback" / f"{digest}.preimage"


def _bound(value):
    text = str(value)
    try:
        if len(text) == 10:
            dt = datetime.fromisoformat(text)
        else:
            dt = util.parse_iso(text)
    except ValueError as exc:
        raise ValueError(f"invalid date: {value}") from exc
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt


def _in_window(entry, since, until):
    raw = entry.get("ts")
    if raw is None:
        return since is None and until is None
    try:
        dt = util.parse_iso(str(raw))
    except ValueError:
        return False
    if dt.tzinfo is None:
        dt = dt.astimezone()
    if since is not None and dt < since:
        return False
    if until is not None and dt >= until:
        return False
    return True


def _collect_summary(entry):
    return {
        "id": entry.get("id"),
        "event_id": entry.get("event_id"),
        "project": entry.get("project"),
        "ts": entry.get("ts"),
        "agent": entry.get("agent"),
        "source": entry.get("source"),
        "title": entry.get("title"),
        "uses": entry.get("uses") or [],
    }


def _stable_id(project, target, summary):
    payload = {"project": project, "target": target, "summary": summary}
    return _sha(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))[:16]


def _high_impact_exception(text):
    return bool(str(text or "").strip())


def _rule_path(value, project_root):
    raw = Path(str(value)).expanduser()
    if ".." in raw.parts:
        raise ValueError("file path traversal is not allowed")
    candidate = raw if raw.is_absolute() else Path.cwd() / raw
    if candidate.is_symlink():
        raise ValueError("symlink file paths are not allowed")
    resolved = candidate.resolve(strict=False)
    if resolved.is_symlink():
        raise ValueError("symlink file paths are not allowed")
    roots = []
    try:
        roots.append(Path(project_root).resolve(strict=False))
    except OSError:
        pass
    roots.append((Path.home() / ".agents").resolve(strict=False))
    if not any(_is_under(resolved, root) for root in roots):
        raise ValueError("file must be inside the project or user .agents")
    if resolved.name not in ALLOWED_RULE_NAMES:
        raise ValueError("unsupported rule file name")
    if not resolved.is_file():
        raise ValueError("rule file does not exist")
    return resolved


def _is_under(path, root):
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _read_rule_file(path):
    raw = Path(path).read_bytes()
    try:
        return raw, raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("rule file must be valid utf-8") from exc


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _latest_by_id(rows):
    latest = {}
    evidence = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        lesson_id = str(row["id"])
        latest[lesson_id] = dict(row)
        seen = evidence.setdefault(lesson_id, set())
        for source in (row, row.get("proposal")):
            if isinstance(source, dict):
                values = source.get("evidence")
                if isinstance(values, list):
                    seen.update(str(item) for item in values)
    for lesson_id, latest_row in latest.items():
        latest_row["evidence"] = sorted(evidence[lesson_id])
    return latest


def _require_event(rows, lesson_id):
    latest = _latest_by_id(rows).get(str(lesson_id))
    if not latest:
        raise ValueError(f"unknown review id: {lesson_id}")
    return latest


def _proposal_of(event):
    proposal = event.get("proposal") if isinstance(event.get("proposal"), dict) else {}
    if not proposal:
        raise ValueError("review id has no proposal")
    return proposal


def _verify_row(lesson_id, latest, now, state, clean, recurrence, clean_count):
    row = {
        "id": lesson_id,
        "kind": "verify",
        "state": state,
        "ts": now,
        "project": latest.get("project"),
        "target": latest.get("target"),
        "summary": latest.get("summary"),
        "clean": clean,
        "recurrence": recurrence,
        "clean_count": clean_count,
        "schema_version": 1,
    }
    evidence = latest.get("evidence")
    if isinstance(evidence, (list, tuple, set)):
        row["evidence"] = sorted({str(item) for item in evidence})
    proposal = latest.get("proposal") if isinstance(latest.get("proposal"), dict) else None
    if proposal:
        row["proposal"] = proposal
    return row


def _out(value):
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))
    return 0
