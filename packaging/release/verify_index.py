"""Check the exact Qiju release on one index, without installing or executing it."""

import argparse
import hashlib
import http.client
import json
import re
import time
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path

INDICES = {
    "testpypi": ("test.pypi.org", "test-files.pythonhosted.org"),
    "pypi": ("pypi.org", "files.pythonhosted.org"),
}
SOURCE = "https://github.com/zhi-ai-lab/qiju-personal"


class Pending(Exception):
    """The exact version or one of its files has not appeared yet."""


def fetch(host: str, path: str, limit: int) -> bytes:
    # Use a fixed host and do not follow redirects, even to the other index.
    conn = http.client.HTTPSConnection(host, timeout=20)
    try:
        conn.request("GET", path, headers={"User-Agent": "qiju-release-verifier"})
        response = conn.getresponse()
        if response.status == 404:
            raise Pending(f"{host}{path} is not available")
        if response.status != 200:
            raise ValueError(f"{host} returned HTTP {response.status}")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError(f"oversized response for {path}")
        return data
    finally:
        conn.close()


def local_release(dist: Path) -> tuple[str, dict[str, bytes]]:
    wheels = list(dist.glob("*.whl"))
    if len(wheels) != 1:
        raise ValueError("expected one Qiju wheel")
    wheel = wheels[0]
    match = re.fullmatch(r"qiju-([0-9][0-9a-z.]*)-py3-none-any\.whl", wheel.name)
    if not match:
        raise ValueError("unexpected wheel filename")
    version = match[1]
    sdist = dist / f"qiju-{version}.tar.gz"
    if list(dist.glob("*.tar.gz")) != [sdist] or wheel.is_symlink() or sdist.is_symlink():
        raise ValueError("expected a regular wheel and matching source archive")
    with zipfile.ZipFile(wheel) as archive:
        metadata = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        if metadata != [f"qiju-{version}.dist-info/METADATA"]:
            raise ValueError("unexpected wheel metadata path")
        headers = BytesHeaderParser().parsebytes(archive.read(metadata[0]))
        if headers.get_all("Name") != ["qiju"] or headers.get_all("Version") != [version]:
            raise ValueError("wheel metadata does not match filename")
    return version, {file.name: file.read_bytes() for file in (wheel, sdist)}


def download(index: str, version: str, expected: dict[str, tuple[str, int]]) -> dict[str, bytes]:
    """Require the index metadata and the actual downloads to match trusted digests."""
    api, host = INDICES[index]
    payload = json.loads(fetch(api, f"/pypi/qiju/{version}/json", 2_000_000))
    info = payload["info"]
    if info["name"] != "qiju" or info["version"] != version:
        raise ValueError("unexpected project or version")
    if (info.get("project_urls") or {}).get("Source") != SOURCE:
        raise ValueError("unexpected Source link")

    files = {}
    for file in payload["urls"]:
        name = file["filename"]
        if name not in expected or name in files or file.get("yanked"):
            raise ValueError("unexpected, duplicate or yanked distribution")
        digest, size = expected[name]
        if file["digests"]["sha256"] != digest:
            raise ValueError(f"SHA-256 mismatch for {name}")
        url = file["url"]
        path = url.removeprefix(f"https://{host}")
        if path == url or not re.fullmatch(r"/packages/(?:[a-f0-9]+/)+" + re.escape(name), path):
            raise ValueError(f"unexpected download URL for {name}")
        data = fetch(host, path, size)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"downloaded bytes differ for {name}")
        files[name] = data
    if files.keys() != expected.keys():
        raise Pending("waiting for both distributions")
    return files


def check(index: str, version: str, local: dict[str, bytes]) -> None:
    expected = {name: (hashlib.sha256(data).hexdigest(), len(data)) for name, data in local.items()}
    if download(index, version, expected) != local:
        raise ValueError("downloaded files differ from local release")


def verify(index: str, dist: Path) -> None:
    version, local = local_release(dist)
    for attempt in range(12):
        try:
            check(index, version, local)
        except Pending:
            if attempt == 11:
                raise
            time.sleep(5)
        else:
            print(f"Verified qiju {version} on {index}: Source link, wheel and source archive")
            return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", choices=INDICES, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    try:
        verify(args.index, args.dist)
    except (Pending, OSError, ValueError, http.client.HTTPException, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
