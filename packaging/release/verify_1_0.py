"""Check the stable pair against the reviewed TestPyPI RC, then exercise each installation."""
import argparse
import base64
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile

from verify_index import download, local_release

# Public commit 664ec080d9ace8aecf0f3c295a7e2935acde5273, run 49467338322.
RC = "1.0.0rc1"
PINS = {
    "qiju-1.0.0rc1-py3-none-any.whl": (
        "db25e98a15f40eb8c6b8cb34678945faae051964674e0f73210155fbcd14fbf0", 108_523,
    ),
    "qiju-1.0.0rc1.tar.gz": (
        "42d980047a24142b72dce5039482e8f32a6dbe53587218fa683a979919b25e11", 96_062,
    ),
}
WHEEL = "qiju-1.0.0-py3-none-any.whl"
SOURCE = "qiju-1.0.0.tar.gz"


def stable_metadata(data: bytes, *, project=False) -> bytes:
    line = b'version = "1.0.0rc1"\n' if project else b"Version: 1.0.0rc1\n"
    lines = data.splitlines(keepends=True)
    if lines.count(line) != 1:
        raise ValueError("unexpected candidate version field")
    lines[lines.index(line)] = line.replace(b"rc1", b"")
    return b"".join(lines)


def wheel_files(raw: bytes, *, candidate: bool) -> dict:
    # RECORD contains paths, hashes and sizes. Recompute it for each input,
    # including the versioned metadata, before comparing the remaining files.
    files = {}
    rows = []
    prefix = "qiju-1.0.0rc1.dist-info/" if candidate else "qiju-1.0.0.dist-info/"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if archive.comment:
            raise ValueError("unexpected wheel comment")
        for item in archive.infolist():
            name = item.filename
            if name in files or item.comment or item.extra or item.is_dir():
                raise ValueError(f"unexpected or duplicate wheel entry {name}")
            data = archive.read(item)
            files[name] = (item.external_attr, data)
            if name == prefix + "RECORD":
                rows.append(f"{name},,\n")
            else:
                digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
                rows.append(f"{name},sha256={digest},{len(data)}\n")
    mode, record = files[prefix + "RECORD"]
    if record != "".join(rows).encode():
        raise ValueError("invalid wheel RECORD")
    files[prefix + "RECORD"] = (mode, b"")
    if candidate:
        mode, data = files[prefix + "METADATA"]
        files[prefix + "METADATA"] = (mode, stable_metadata(data))
        files = {name.replace(prefix, "qiju-1.0.0.dist-info/", 1): item for name, item in files.items()}
    return files


def source_files(raw: bytes, *, candidate: bool) -> dict:
    root = "qiju-1.0.0rc1" if candidate else "qiju-1.0.0"
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for item in archive:
            top, _, name = item.name.partition("/")
            if (top != root or name in files or not (item.isfile() or item.isdir())
                    or item.uid or item.gid or item.uname or item.gname or item.pax_headers):
                raise ValueError(f"unexpected source entry {item.name}")
            data = archive.extractfile(item).read() if item.isfile() else None
            if candidate and name in {"PKG-INFO", "src/qiju.egg-info/PKG-INFO", "pyproject.toml"}:
                data = stable_metadata(data, project=name == "pyproject.toml")
            files[name] = (item.type, item.mode, data)
    return files


def compare(stable: dict[str, bytes]) -> None:
    rc = download("testpypi", RC, PINS)
    for name, inspect in [(WHEEL, wheel_files), (SOURCE, source_files)]:
        expected = inspect(rc[name.replace("1.0.0", RC)], candidate=True)
        actual = inspect(stable[name], candidate=False)
        if actual != expected:
            changed = sorted(n for n in actual.keys() | expected.keys() if actual.get(n) != expected.get(n))
            raise ValueError(f"{name} differs from the approved candidate at {changed}")
        print(f"Matched {name} to pinned {RC} ({len(actual)} entries)", flush=True)


def smoke(package: Path, wheel: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="qiju-stable-") as tmp:
        # macOS may supply /var while the process working directory is under /private/var.
        root = Path(tmp).resolve()
        python = root / "env/bin/python"
        subprocess.run(["uv", "venv", "--no-config", "--python", sys.executable, root / "env"], check=True)
        subprocess.run(["uv", "pip", "install", "--no-config", "--no-cache", "--python", python,
                        f"qiju[encryption] @ {package.as_uri()}"], check=True, cwd=root)
        env = {"HOME": tmp, "AGENT_HOME": tmp, "QIJU_HOME": str(root / "data"),
               "QIJU_PROJECT_ROOT": tmp, "PATH": os.defpath}
        script = Path(__file__).resolve().with_name("smoke_1_0.py")
        subprocess.run([python, "-I", script, wheel], check=True, cwd=root, env=env)
        print(f"Installed and verified {package.name}", flush=True)


def verify(dist: Path) -> None:
    version, files = local_release(dist)
    if version != "1.0.0" or files.keys() != {WHEEL, SOURCE}:
        raise ValueError("the TestPyPI exception only applies to qiju 1.0.0")
    compare(files)
    for name in (WHEEL, SOURCE):
        smoke(dist / name, dist / WHEEL)
    for name, data in files.items():
        if (dist / name).read_bytes() != data:
            raise ValueError(f"{name} changed during verification")
        print(hashlib.sha256(data).hexdigest(), name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    verify(parser.parse_args().dist.resolve())
