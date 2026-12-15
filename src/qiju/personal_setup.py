import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import paths, util
from .git_backup import validate_target

_CONFIG_NAME = "personal.json"
_LOCK_NAME = ".qiju.lock"
_DEFAULTS = {"machines": 1, "git": None}
_KEYS = frozenset(_DEFAULTS)


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("machines must be a positive integer") from None
    if number <= 0:
        raise argparse.ArgumentTypeError("machines must be a positive integer")
    return number


def _note(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def read(home: Path) -> dict[str, Any]:
    path = home / _CONFIG_NAME
    if path.is_symlink():
        raise ValueError("invalid Qiju configuration")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return dict(_DEFAULTS)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError("invalid Qiju configuration") from exc
    if not isinstance(data, dict) or set(data) != _KEYS:
        raise ValueError("invalid Qiju configuration")
    machines = data["machines"]
    if isinstance(machines, bool) or not isinstance(machines, int) or machines <= 0:
        raise ValueError("invalid machine count")
    git = data["git"]
    if git is not None:
        if not isinstance(git, str):
            raise ValueError("invalid Git backup target")
        validate_target(git)
    return {"machines": machines, "git": git}


def _write(home: Path, settings: dict[str, Any]) -> None:
    home.mkdir(parents=True, exist_ok=True)
    path = home / _CONFIG_NAME
    text = json.dumps(settings, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with util.exclusive_lock(home / _LOCK_NAME):
        if path.is_symlink():
            raise ValueError("invalid Qiju configuration")
        util.write_text_atomic(path, text)


def _interactive() -> bool:
    try:
        return bool(sys.stdin.isatty() and sys.stderr.isatty())
    except (AttributeError, ValueError):
        return False


def _prompt(text: str) -> str | None:
    print(text, file=sys.stderr, end="", flush=True)
    try:
        return input()
    except (EOFError, KeyboardInterrupt, OSError):
        return None


def _ask_machines(default: int) -> int | None:
    while True:
        answer = _prompt(f"How many computers do you use? [{default}]")
        if answer is None:
            return None
        answer = answer.strip()
        if not answer:
            return default
        try:
            machines = int(answer)
        except ValueError:
            _note("Enter a positive whole number.")
            continue
        if machines <= 0:
            _note("Enter a positive whole number.")
            continue
        return machines


def _ask_git(existing_git: str | None) -> str | bool | None:
    _note("Qiju keeps machines independent; Git backup/transfer is manual and does not sync working files.")
    _note(
        "Hosted backups use private SSH repositories, e.g. git@github.com:you/repo.git or git@bitbucket.org:you/repo.git; encrypted hosted backups require a passphrase."
    )
    default = "Y/n" if existing_git else "y/N"
    while True:
        answer = _prompt(f"Use Git for manual backups and transfers? [{default}]")
        if answer is None:
            return None
        answer = answer.strip().lower()
        if not answer:
            return existing_git if existing_git else False
        if answer in {"y", "yes"}:
            return True
        if answer in {"n", "no"}:
            return False
        _note("Enter y or n.")


def _ask_target() -> str | None:
    while True:
        answer = _prompt("Git backup target (SSH URL or absolute local bare path): ")
        if answer is None:
            return None
        target = answer.strip()
        if not target:
            _note("Enter a valid private SSH repository URL or absolute local bare path.")
            continue
        try:
            validate_target(target)
        except ValueError:
            _note("Enter a valid private SSH repository URL or absolute local bare path.")
            continue
        return target


def _wizard(existing: dict[str, Any]) -> dict[str, Any] | None:
    try:
        machines = _ask_machines(int(existing.get("machines", _DEFAULTS["machines"])))
        if machines is None:
            return None
        answer = _ask_git(existing.get("git"))
        if answer is None:
            return None
        if answer is True:
            target = _ask_target()
            if target is None:
                return None
            git: str | None = target
        elif answer is False:
            git = None
        else:
            git = answer
        return {"machines": machines, "git": git}
    except (KeyboardInterrupt, EOFError):
        return None


def first_run() -> None:
    home = paths.qiju_home()
    path = home / _CONFIG_NAME
    if path.exists() or path.is_symlink():
        return
    if not _interactive():
        return
    settings = _wizard(read(home))
    if settings is not None:
        _write(home, settings)


def register(sub: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = sub.add_parser("setup", help="configure personal Qiju settings")
    parser.add_argument("--machines", type=_positive_int, metavar="N", help="number of personal computers")
    backup = parser.add_mutually_exclusive_group()
    backup.add_argument(
        "--git", metavar="TARGET", help="use a private SSH repository or absolute local bare repository"
    )
    backup.add_argument("--local", action="store_true", help="disable Git backup/transfer")
    parser.add_argument("--show", action="store_true", help="show settings without writing")
    parser.set_defaults(func=_command)
    return parser


def _command(args: argparse.Namespace) -> int:
    home = paths.qiju_home()
    machines = getattr(args, "machines", None)
    git = getattr(args, "git", None)
    local = bool(getattr(args, "local", False))
    show = bool(getattr(args, "show", False))
    explicit = machines is not None or git is not None or local
    if show and explicit:
        raise ValueError("--show cannot be combined with a settings change")
    existing = read(home)
    if show:
        settings = existing
    elif explicit:
        settings = dict(existing)
        if machines is not None:
            if isinstance(machines, bool) or not isinstance(machines, int) or machines <= 0:
                raise ValueError("machines must be a positive integer")
            settings["machines"] = machines
        if local:
            settings["git"] = None
        elif git is not None:
            if not isinstance(git, str):
                raise ValueError("invalid Git backup target")
            validate_target(git)
            settings["git"] = git
        _write(home, settings)
    elif _interactive():
        settings = _wizard(existing)
        if settings is None:
            _note("setup cancelled; no settings saved.")
            return 0
        _write(home, settings)
    else:
        path = home / _CONFIG_NAME
        if not path.exists() and not path.is_symlink():
            settings = dict(_DEFAULTS)
            _write(home, settings)
        else:
            settings = existing
    print(json.dumps(settings, ensure_ascii=False, sort_keys=True))
    return 0
