from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable

from . import util


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_redactions(home: Path) -> list[dict]:
    """The redaction log is the single source of truth (never a synthetic sidecar)."""
    return [row for row in util.read_jsonl(home / "redaction_log.jsonl") if isinstance(row, dict)]


def _superseded(events: Iterable[dict]) -> set[str]:
    out: set[str] = set()
    for event in events:
        for digest in event.get("superseded") or []:
            if isinstance(digest, str) and digest:
                out.add(digest)
    return out


def visible(home: Path, rows: Iterable[dict]) -> list[dict]:
    """Rows whose canonical key has not been superseded by a redaction event."""
    hidden = _superseded(_load_redactions(home))
    if not hidden:
        return list(rows)
    return [row for row in rows if _sha(util.record_key(row).encode("utf-8")) not in hidden]


def _same_space(space, entry):
    return (entry.get("space") or space) == space


def _same_project(project, entry):
    return not entry.get("project") or entry["project"] == project


def _find(entries, rid):
    matches = [entry for entry in entries if entry.get("id") == rid]
    if len(matches) > 1:
        raise ValueError("ambiguous id: %s" % rid)
    return matches[0] if matches else None


def _typed(entries, space, kind):
    return [entry for entry in entries if entry.get("kind") == kind and _same_space(space, entry)]


def _events(entries, space):
    return [entry for entry in _typed(entries, space, "handoff") if entry.get("reply_to")]


def _source_hash(entry):
    return hashlib.sha256(util.record_key(entry).encode("utf-8")).hexdigest()


def _withdrawn(space, entries, target_id):
    return any(
        event.get("status") == "done"
        and "withdrawn" in (event.get("tags") or [])
        and event.get("reply_to") == target_id
        for event in _events(entries, space)
    )


def _version(entries, page):
    seen, version, current = set(), 1, page
    while current.get("reply_to"):
        parent = _find(entries, current["reply_to"])
        if parent is None or parent.get("kind") != "wiki" or parent["id"] in seen:
            break
        seen.add(parent["id"])
        current, version = parent, version + 1
    return version


def _page_key(entries, space, page):
    return (util.parse_iso(page["ts"]), _version(entries, page), page["id"])


def _wiki_state(home, project, entries, space, page):
    page_id = page["id"]
    if _withdrawn(space, entries, page_id):
        return "withdrawn"
    pointers, fingerprints = page.get("pointers") or [], page.get("fingerprints") or []
    if not pointers or not fingerprints or len(pointers) != len(fingerprints):
        return "stale"
    for source_id, fingerprint in zip(pointers, fingerprints):
        source = _find(entries, source_id)
        if source is None or not _same_project(project, source) or not _same_space(space, source):
            return "suspended"
        if _withdrawn(space, entries, source_id):
            return "suspended"
        if _source_hash(source) != fingerprint:
            return "stale"
    page_hash = _source_hash(page)
    for event in _events(entries, space):
        if (
            event.get("status") == "done"
            and "wiki-approved" in (event.get("tags") or [])
            and event.get("reply_to") == page_id
            and event.get("fingerprints") == [page_hash]
        ):
            return "verified"
    return "proposed"


def _selection(home, project, entries, space):
    best = {}
    for page in _typed(entries, space, "wiki"):
        if _wiki_state(home, project, entries, space, page) != "verified":
            continue
        topic = page.get("title") or ""
        if topic not in best or _page_key(entries, space, page) > _page_key(entries, space, best[topic]):
            best[topic] = page
    return best


def public_rows(p, entries):
    spaces = []
    for entry in entries:
        if isinstance(entry, dict):
            space = entry.get("space")
            if space is not None and space not in spaces:
                spaces.append(space)

    visible = {}
    for space in spaces:
        try:
            visible[space] = [
                page
                for page in _selection(p.home, p.project, entries, space).values()
                if isinstance(page, dict)
            ]
        except ValueError:
            visible[space] = []

    rows = []
    for entry in entries:
        if not isinstance(entry, dict):
            rows.append(entry)
            continue

        kind = entry.get("kind")
        if kind is None:
            kind = entry.get("type")
        if kind != "wiki":
            rows.append(entry)
            continue

        if entry in visible.get(entry.get("space"), []):
            rows.append(entry)

    return rows
