"""Check Qiju package identity before either registry receives the build."""
import gzip
import hashlib
import sys
import tarfile
import tomllib
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path

from verify_index import SOURCE, local_release


def normalize_sdist(source: Path, dest: Path) -> None:
    """Copy file contents only. No workstation owner, group, times or extended headers."""
    with tarfile.open(source) as src, dest.open("xb") as raw:
        with gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as out:
                for item in src:
                    if not (item.isfile() or item.isdir()) or item.name.startswith("/") or ".." in Path(item.name).parts:
                        raise ValueError("Invalid source archive member")
                    clean = tarfile.TarInfo(item.name)
                    if item.isdir():
                        clean.type = tarfile.DIRTYPE
                        clean.mode = 0o755
                        out.addfile(clean)
                    else:
                        clean.mode = 0o755 if item.mode & 0o111 else 0o644
                        clean.size = item.size
                        out.addfile(clean, src.extractfile(item))


def validate_urls(wheel: Path, sdist: Path, expected: str) -> None:
    version = wheel.name.split("-")[1]
    with zipfile.ZipFile(wheel) as archive:
        names = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        if names != [f"qiju-{version}.dist-info/METADATA"]:
            raise ValueError("Expected one wheel METADATA")
        meta = archive.read(names[0])
    with tarfile.open(sdist) as archive:
        for item in archive.getmembers():
            if item.uid or item.gid or item.uname or item.gname or item.pax_headers:
                raise ValueError("Unexpected source archive owner or extended metadata")
        members = [m for m in archive if m.name.count("/") == 1 and m.name.endswith("/PKG-INFO")]
        if len(members) != 1 or members[0].name != f"qiju-{version}/PKG-INFO" or not members[0].isfile():
            raise ValueError("Expected one sdist PKG-INFO")
        pkg = archive.extractfile(members[0]).read()
    for label, raw in (("wheel", meta), ("sdist", pkg)):
        headers = BytesHeaderParser().parsebytes(raw)
        if headers.get_all("Name") != ["qiju"] or headers.get_all("Version") != [version]:
            raise ValueError(f"{label} identity mismatch")
        sources = []
        for value in headers.get_all("Project-URL", []):
            name, sep, url = value.partition(",")
            if not sep:
                raise ValueError(f"{label} malformed project link")
            if name.strip().lower() == "source":
                sources.append(url.strip())
        if sources != [expected]:
            raise ValueError(f"{label} Source URL mismatch")


if __name__ == "__main__":
    dist = Path(sys.argv[1])
    if len(sys.argv) == 3:
        source = Path(sys.argv[2])
        normalize_sdist(source, dist / source.name)
        sys.exit(0)
    version, payload = local_release(dist)
    if version != tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]:
        raise SystemExit("Version differs from pyproject.toml")
    validate_urls(next(dist.glob("*.whl")), next(dist.glob("*.tar.gz")), SOURCE)
    checksums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(payload.items()))
    with (dist / "SHA256SUMS").open("x") as output:
        output.write(checksums)
