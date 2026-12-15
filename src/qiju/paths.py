from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

# Only a project marker can anchor a non-Git root. Staging directories never do.
MARKER_REL = Path(".qiju") / "config.json"


def qiju_home(cwd: str | Path | None = None) -> Path:
    from . import profiles

    home = profiles.select(resolve_root(cwd)[0])
    profiles.manifest(home)
    return Path(home)


def _find_root_marker(start: Path) -> Path | None:
    """Nearest ancestor (including start) that contains the init marker."""
    for parent in (start, *start.parents):
        if (parent / MARKER_REL).is_file():
            return parent
    return None


def git_value(start: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=start,
            check=True,
            capture_output=True,
            text=True,
        )
        return proc.stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        pass
    return None


def _git_toplevel(start: Path) -> Path | None:
    root = git_value(start, "rev-parse", "--show-toplevel")
    return Path(root).resolve() if root else None


def resolve_root(cwd: str | Path | None = None) -> tuple[Path, str]:
    """Resolve the project root and report its origin.

    Precedence: QIJU_PROJECT_ROOT env > nearest `.qiju/config.json` marker > git
    toplevel > cwd fallback. The origin lets callers (notably `qiju log`) refuse to
    silently mint a new identity from a wandered cwd.
    """
    start = Path(cwd or os.getcwd()).resolve()
    env = os.environ.get("QIJU_PROJECT_ROOT")
    if env:
        return Path(env).expanduser().resolve(), "env"
    marker = _find_root_marker(start)
    if marker == start:
        return marker, "marker"
    git = _git_toplevel(start)
    if marker is not None and (git is None or marker.is_relative_to(git)):
        return marker, "marker"
    if git is not None:
        return git, "git"
    return start, "cwd"


def project_root(cwd: str | Path | None = None) -> Path:
    return resolve_root(cwd)[0]


def _read_marker_slug(root: Path) -> str | None:
    """Canonical slug recorded in the root's init marker, if present and valid."""
    marker = root / MARKER_REL
    if marker.is_symlink() or marker.parent.is_symlink():
        return None
    try:
        loaded = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    project = loaded.get("project") if isinstance(loaded, dict) else None
    return project if isinstance(project, str) and project else None


def nearest_marker_slug(cwd: str | Path | None = None) -> tuple[Path, str] | None:
    """Return the authoritative valid marker's root and canonical project slug.

    ``QIJU_PROJECT_ROOT`` has the same precedence as root resolution. If it names a
    markerless root, do not fall back to a nested marker: explicit cross-project capture
    is allowed and all resulting paths remain anchored to that environment root.
    """
    marker_root, _origin = resolve_root(cwd)
    marker_slug = _read_marker_slug(marker_root)
    if marker_slug is None:
        return None
    return marker_root, slugify_project(marker_slug)


_WINDOWS_RESERVED_NAMES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def slugify_project(value: str) -> str:
    # Lowercase is part of the canonical project identity: a casing slip would fork a
    # project's history into a silently unretrievable shadow set.
    value = value.strip()
    if not value:
        raise ValueError("project name cannot be empty")
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-").lower()
    # Windows silently strips trailing dots/spaces from filenames, which would fork a
    # project's identity from its on-disk name; drop them before they reach the filesystem.
    slug = slug.rstrip(". ").strip("-") or "project"
    # Windows reserves these device names; a `nul.jsonl` etc. is an illegal filename.
    if slug in _WINDOWS_RESERVED_NAMES:
        slug = f"{slug}-x"
    return slug


def project_slug(project: str | None = None, cwd: str | Path | None = None) -> str:
    if project:
        return slugify_project(project)
    root, _origin = resolve_root(cwd)
    # The resolved root is authoritative regardless of how it was selected. In
    # particular, QIJU_PROJECT_ROOT may itself contain the canonical init marker.
    marker_slug = _read_marker_slug(root)
    return slugify_project(marker_slug) if marker_slug else slugify_project(root.name)


@dataclass(frozen=True)
class QijuPaths:
    project: str
    project_root: Path
    home: Path
    root_origin: str = "cwd"

    @property
    def project_qiju_dir(self) -> Path:
        return self.project_root / ".qiju"

    @property
    def short_jsonl(self) -> Path:
        return self.project_qiju_dir / "short.jsonl"

    def owns_short_cache(self) -> bool:
        """Return whether the project short cache belongs to this Qiju home."""
        config_path = self.project_qiju_dir / "config.json"
        try:
            if config_path.is_symlink():
                return False
            if not config_path.is_file():
                return True
            import json

            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(config, dict):
            return True
        pinned = config.get("qiju_home")
        if not isinstance(pinned, str) or not pinned:
            return True
        try:
            return Path(pinned).expanduser().resolve() == self.home.resolve()
        except OSError:
            return False

    def require_own_cache(self) -> None:
        if not self.owns_short_cache():
            raise ValueError(
                "project is linked to a different QIJU_HOME; use its original data directory or a new project folder"
            )

    @property
    def tmp_dir(self) -> Path:
        return self.project_qiju_dir / "tmp"

    @property
    def long_dir(self) -> Path:
        return self.home / "long"

    @property
    def long_jsonl(self) -> Path:
        from . import profiles

        device = profiles.device(self.home)
        if device:
            return self.long_dir / self.project / f"{device}.jsonl"
        return self.long_dir / f"{self.project}.jsonl"

    @property
    def archive_dir(self) -> Path:
        return self.home / "archive"

    @property
    def redaction_log(self) -> Path:
        return self.home / "redaction_log.jsonl"

    @property
    def lock_file(self) -> Path:
        return self.home / ".qiju.lock"

    def archive_partition(self, month: str) -> Path:
        from . import profiles

        partition = self.archive_dir / f"project={self.project}" / f"month={month}"
        device = profiles.device(self.home)
        return partition / f"{device}.parquet" if device else partition / "entries.parquet"


def resolve_paths(project: str | None = None, cwd: str | Path | None = None) -> QijuPaths:
    root, origin = resolve_root(cwd)
    if project:
        slug = slugify_project(project)
    else:
        # Prefer the slug recorded at init so it stays stable across directory renames;
        # fall back to the directory name only when no marker is present.
        marker_slug = _read_marker_slug(root)
        slug = slugify_project(marker_slug) if marker_slug else slugify_project(root.name)
    return QijuPaths(project=slug, project_root=root, home=qiju_home(cwd), root_origin=origin)


def ensure_base_dirs(paths: QijuPaths) -> None:
    paths.project_qiju_dir.mkdir(parents=True, exist_ok=True)
    paths.tmp_dir.mkdir(parents=True, exist_ok=True)
    paths.long_dir.mkdir(parents=True, exist_ok=True)
    paths.archive_dir.mkdir(parents=True, exist_ok=True)


def check_project_files(project: QijuPaths) -> None:
    marker = project.project_root / MARKER_REL
    for path in (project.project_qiju_dir, marker, project.short_jsonl, project.tmp_dir):
        if path.is_symlink():
            raise ValueError(f"Qiju project metadata must stay inside the checkout: {path}")


def all_long_files(home: Path | None = None) -> list[Path]:
    selected_home = home or qiju_home()
    long_dir = selected_home / "long"
    if not long_dir.exists():
        return []
    from . import profiles

    if profiles.device(selected_home):
        return sorted(path for path in long_dir.glob("*/*.jsonl") if path.is_file())
    return sorted(long_dir.glob("*.jsonl"))
