"""Run inside the clean installation created by verify_1_0.py on the release runner."""
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import cryptography
import qiju
from qiju import archive


def main(wheel: Path) -> None:
    root = Path.cwd()
    data = root / "data"
    if (Path(os.environ["QIJU_HOME"]) != data or data.exists()
            or Path(sys.prefix) != root / "env" or not sys.flags.isolated):
        raise RuntimeError("expected a fresh isolated installation")
    package = Path(qiju.__file__).parent
    if not package.is_relative_to(sys.prefix):
        raise RuntimeError("imported qiju outside the installation")
    with ZipFile(wheel) as z:
        for name in z.namelist():
            if name.startswith("qiju/") and (package.parent / name).read_bytes() != z.read(name):
                raise ValueError(f"installed payload differs at {name}")
    print("Encryption dependency", cryptography.__version__)

    def cli(*args, entry=None):
        return subprocess.run([root / "env/bin/qiju", *args], check=True, input=entry,
                              stdout=subprocess.PIPE, text=True).stdout.strip()

    if cli("--version") != "qiju 1.0.0":
        raise ValueError("incorrect installed version")
    cli("init", "--host", "codex", "--project", "release-check")
    cli("log", "--source", "manual", "--agent", "codex", "--session-id", "live",
        entry=json.dumps({"title": "Install check", "body_md": "Synthetic record", "tags": ["qa"]}))
    live = Path("long/release-check.jsonl")
    row = json.loads((data / live).read_text())
    if row["id"] != "live:1":
        raise ValueError("unexpected log result")
    month = Path("archive/project=release-check/month=2021-02/entries.parquet")
    old = dict(row, id="past:1", ts="2021-02-12T10:00:00+00:00", title="Archive check")
    archive.write_parquet_atomic(data / month, [old])
    cli("backup", "--local")
    snapshot, = (data / "backups").glob("*.json")
    restored = root / "restored"
    cli("restore", str(snapshot), "--into", str(restored))
    if json.loads((restored / live).read_text()) != row or archive.read_parquet(restored / month) != [old]:
        raise ValueError("restored JSONL or monthly archive differs")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
