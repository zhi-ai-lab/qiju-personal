import os
import re
import subprocess
import tempfile

_HOSTED = re.compile(
    r"git@(?:github\.com|bitbucket\.org):"
    r"([A-Za-z0-9][A-Za-z0-9_.-]{0,98})/([A-Za-z0-9][A-Za-z0-9_.-]{0,98})\.git"
)
_POINT = re.compile(r"[0-9a-f]{40}")
_REF = "refs/heads/qiju-backups"
_TIMEOUT = 120
_SSH = "core.sshCommand=ssh -o BatchMode=yes -o StrictHostKeyChecking=yes"
_HOOKS = f"core.hooksPath={os.devnull}"


def _valid_name(name: str) -> bool:
    return (
        bool(name)
        and ".." not in name
        and name[0] != "."
        and name[-1] != "."
        and all(ch.isalnum() or ch in "_.-" for ch in name)
    )


def validate_target(target: str) -> bool:
    if not isinstance(target, str) or not target:
        raise ValueError("target must be a non-empty string")
    match = _HOSTED.fullmatch(target)
    if match:
        if not (_valid_name(match.group(1)) and _valid_name(match.group(2))):
            raise ValueError("invalid hosted repository name")
        return True
    if not os.path.isabs(target):
        raise ValueError("target must be a hosted git URL or an absolute local bare repository path")
    if any(part in ("", ".", "..") for part in target.split(os.sep)[1:]):
        raise ValueError("invalid local target path")
    return False


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Qiju Backup",
            "GIT_AUTHOR_EMAIL": "backup@qiju.invalid",
            "GIT_COMMITTER_NAME": "Qiju Backup",
            "GIT_COMMITTER_EMAIL": "backup@qiju.invalid",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    return env


def _run(
    args: list[str],
    cwd: str,
    data: bytes | None = None,
    ok_codes: tuple[int, ...] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    codes = ok_codes if ok_codes is not None else ((0, 2) if args[:1] == ["ls-remote"] else (0,))
    cmd = ["git", "-c", _HOOKS, "-c", _SSH, *args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=_env(),
            timeout=_TIMEOUT,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("git executable not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("git operation timed out") from exc
    except OSError as exc:
        raise RuntimeError("failed to launch git") from exc
    if proc.returncode not in codes:
        raise RuntimeError(f"git {args[0] if args else 'command'} failed with exit {proc.returncode}")
    return proc


def _oid(data: bytes) -> str:
    value = data.decode("ascii", "replace").strip()
    if not value or not _POINT.fullmatch(value):
        raise RuntimeError("git returned an empty or invalid oid")
    return value


def _ls_remote(target: str, cwd: str) -> str | None:
    proc = _run(["ls-remote", "--exit-code", "--", target, _REF], cwd)
    if proc.returncode == 2:
        return None
    out = proc.stdout.decode("ascii", "replace").strip()
    if not out:
        raise RuntimeError("backup ref lookup returned no oid")
    return _oid(out.split()[0].encode())


def _check_local(path: str) -> None:
    real = os.path.realpath(path)
    if not os.path.isdir(real):
        raise ValueError("local target does not exist")
    proc = _run(["rev-parse", "--is-bare-repository"], cwd=real, ok_codes=(0, 128))
    out = proc.stdout.decode("ascii", "replace").strip().lower()
    if proc.returncode != 0 or out != "true":
        raise ValueError("local target is not a bare git repository")


def _init_workspace(cwd: str) -> None:
    _run(["init", "--bare", "--quiet", "."], cwd)


def _fetch_ref(target: str, cwd: str) -> None:
    _run(["fetch", "--quiet", "--", target, f"{_REF}:{_REF}"], cwd)


def _resolve(target: str, cwd: str, point: str | None = None) -> tuple[str, str]:
    head = _ls_remote(target, cwd)
    if head is None:
        raise ValueError(
            "no backups exist for this target"
            if point is None
            else "requested point is not on the backup branch"
        )
    if point is not None:
        if not isinstance(point, str) or not _POINT.fullmatch(point):
            raise ValueError("point must be a full 40-character lowercase hex sha")
    _fetch_ref(target, cwd)
    if point is None:
        return head, head
    proc = _run(["cat-file", "-t", point], cwd, ok_codes=(0, 128))
    if proc.returncode != 0 or proc.stdout.decode("ascii", "replace").strip() != "commit":
        raise ValueError("point is not a commit on the backup branch")
    proc = _run(["merge-base", "--is-ancestor", point, head], cwd, ok_codes=(0, 1))
    if proc.returncode != 0:
        raise ValueError("requested point is not an ancestor of the backup branch")
    return point, head


def push(target: str, data: bytes) -> str:
    if not isinstance(data, bytes):
        raise ValueError("data must be bytes")
    if not validate_target(target):
        _check_local(target)
    with tempfile.TemporaryDirectory() as cwd:
        _init_workspace(cwd)
        parent = _ls_remote(target, cwd)
        if parent is not None:
            _fetch_ref(target, cwd)
        blob = _oid(_run(["hash-object", "-w", "--stdin"], cwd, data=data).stdout)
        tree_input = f"100644 blob {blob}\tsnapshot\n".encode()
        tree = _oid(_run(["mktree"], cwd, data=tree_input).stdout)
        args = ["commit-tree", tree]
        if parent is not None:
            args += ["-p", parent]
        args += ["-m", "qiju backup"]
        commit = _oid(_run(args, cwd).stdout)
        if not blob or not tree or not commit:
            raise RuntimeError("refusing to push empty commit")
        _run(["push", "--", target, f"{commit}:{_REF}"], cwd)
        return commit


def fetch(target: str, point: str | None = None) -> tuple[str, bytes]:
    if not validate_target(target):
        _check_local(target)
    if point is not None and not isinstance(point, str):
        raise ValueError("point must be a string")
    with tempfile.TemporaryDirectory() as cwd:
        _init_workspace(cwd)
        commit, _head = _resolve(target, cwd, point)
        proc = _run(["cat-file", "blob", f"{commit}:snapshot"], cwd)
        return commit, proc.stdout
