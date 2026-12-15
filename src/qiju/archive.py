from __future__ import annotations

import json
import os
import tempfile
from collections import Counter
from datetime import date, datetime


from pathlib import Path
from typing import Any

try:
    import duckdb
except ImportError:  # pragma: no cover
    duckdb = None  # type: ignore

from . import util

RAW_RECORD_COLUMN = "_qiju_record_json"


def _sql_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def session_ids(files: list[Path], prefix: str) -> list[str]:
    """Scan just the ID column across legacy and current partitions in one connection."""
    if not files:
        return []
    if duckdb is None:
        raise RuntimeError("duckdb is required to read Parquet archives")
    try:
        with duckdb.connect(":memory:") as con:
            rows = con.execute(
                "SELECT id FROM read_parquet(?, hive_partitioning=false, union_by_name=true) "
                "WHERE starts_with(id, ?)",
                [[str(path) for path in files], prefix],
            ).fetchall()
    except duckdb.Error as exc:
        raise RuntimeError(f"cannot check archived record IDs: {exc}") from exc
    return [row[0] for row in rows]


def read_parquet(path: Path, *, hive_partitioning: bool = True) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    if duckdb is None:
        raise RuntimeError("duckdb is required to read Parquet archives")
    con = duckdb.connect(":memory:")
    try:
        hive_option = "true" if hive_partitioning else "false"
        rows = con.execute(
            f"SELECT * FROM read_parquet({_sql_quote(str(path))}, hive_partitioning={hive_option})"
        ).fetchall()
        columns = [desc[0] for desc in con.description]
        entries: list[dict[str, Any]] = []
        for row in rows:
            entry = dict(zip(columns, row))
            raw = entry.pop(RAW_RECORD_COLUMN, None)
            if raw is not None:
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise ValueError("archived JSON record must be an object")
                entries.append(value)
                continue
            # Legacy archives may contain pre-metadata records alongside newer rows. DuckDB
            # exposes absent optional fields as NULL in that mixed schema; remove those
            # keys on read so archive hydration preserves the old record shape instead of
            # retrofitting null metadata into history. Strip synthetic hive placement too.
            entry.pop("month", None)
            for field in ("model", "model_effort"):
                if entry.get(field) is None:
                    entry.pop(field, None)
            ts = entry.get("ts")
            if not isinstance(ts, str) and isinstance(ts, (date, datetime)):
                entry["ts"] = ts.isoformat()
            entries.append(entry)
        return entries
    finally:
        con.close()


def write_parquet_atomic(path: Path, entries: list[dict[str, Any]]) -> None:
    if duckdb is None:
        raise RuntimeError("duckdb is required to write Parquet archives")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, json_tmp = tempfile.mkstemp(prefix=".entries.", suffix=".jsonl", dir=path.parent)
    os.close(fd)
    json_tmp_path = Path(json_tmp)
    parquet_tmp_path = path.with_name(f".{path.name}.tmp")
    try:
        source_entries: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise TypeError("archive entries must be objects")
            if RAW_RECORD_COLUMN in entry:
                raise ValueError(f"entry uses reserved archive column {RAW_RECORD_COLUMN}")
            source = dict(entry)
            source[RAW_RECORD_COLUMN] = json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            source_entries.append(source)
        util.write_jsonl_atomic(json_tmp_path, source_entries)
        con = duckdb.connect(":memory:")
        try:
            con.execute(
                f"""
                COPY (
                    SELECT * FROM read_json_auto(
                        {_sql_quote(str(json_tmp_path))},
                        sample_size=-1,
                        convert_strings_to_integers=false
                    )
                )
                TO {_sql_quote(str(parquet_tmp_path))}
                (FORMAT PARQUET, COMPRESSION ZSTD)
                """
            )
        finally:
            con.close()
        validated = read_parquet(parquet_tmp_path)
        expected_records = Counter(util.record_key(entry) for entry in entries)
        actual_records = Counter(util.record_key(entry) for entry in validated)
        if len(validated) != len(entries) or expected_records != actual_records:
            raise RuntimeError(
                f"Parquet validation failed for {parquet_tmp_path}: "
                "full content mismatch (including timestamps)"
            )
        util.replace_atomic(parquet_tmp_path, path)
    finally:
        for tmp in (json_tmp_path, parquet_tmp_path):
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass
