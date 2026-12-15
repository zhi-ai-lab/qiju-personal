from __future__ import annotations

import os
import uuid

from . import storage


def session_uuid(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    for key in ("QIJU_SESSION_ID", "CLAUDE_SESSION_ID", "CODEX_SESSION_ID", "KIRO_SESSION_ID"):
        value = os.environ.get(key)
        if value:
            return value
    return str(uuid.uuid4())


def next_seq(paths, session_id: str) -> int:
    """The caller holds the home write lock through allocation and append."""
    prefix = f"{session_id}:"
    max_seq = 0
    for entry_id in storage.session_ids(paths, prefix):
        suffix = entry_id[len(prefix) :]
        if suffix.isdecimal():
            max_seq = max(max_seq, int(suffix))
    return max_seq + 1


def make_id(paths, explicit_session_uuid: str | None = None, explicit_seq: int | None = None) -> str:
    sid = session_uuid(explicit_session_uuid)
    seq = explicit_seq if explicit_seq is not None else next_seq(paths, sid)
    return f"{sid}:{seq}"
