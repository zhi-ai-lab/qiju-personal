from __future__ import annotations

import json
import os
import re
import urllib.parse
import uuid
from pathlib import Path

from . import paths, util

_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
_HOST = re.compile(r"[a-z0-9][a-z0-9.-]*")
_NUM = re.compile(r"\d+(?:\.\d+)*")
_TIERS = ("personal", "multi", "enterprise")
_CUR = (1, 0, 0)


def _abs(p):
    q = Path(p).expanduser()
    if not q.is_absolute():
        q = Path.cwd() / q
    return Path(os.path.normpath(str(q)))


def _slug(v):
    s = str(v).strip()
    if not _NAME.fullmatch(s):
        raise ValueError(f"invalid profile name: {v!r}")
    return s


def _ver(v):
    if isinstance(v, bool) or (isinstance(v, int) and v < 0):
        raise ValueError("invalid version")
    if isinstance(v, int):
        return (v,)
    s = str(v)
    if not _NUM.fullmatch(s):
        raise ValueError(f"invalid version: {v!r}")
    return tuple(int(x) for x in s.split("."))


def _writable(path):
    p = path if path.exists() else path.parent
    while not p.exists():
        p = p.parent
    if not os.access(p, os.W_OK):
        raise ValueError(f"profile is not writable: {p}")


def base():
    s = os.environ.get("QIJU_HOME", "").strip() or str(Path.home() / ".qiju")
    return _abs(s)


def name(home):
    p = _abs(home)
    if p == base():
        return "default"
    return _slug(p.name)


def tier(home):
    rule = _rules(base()).get(name(home))
    return str(rule["tier"]) if rule else "personal"


def device(home):
    return manifest(home).get("device_id")


def manifest(home, write=False):
    home = Path(home)
    path = home / "store.json"
    if path.is_symlink():
        raise ValueError("store.json must not be a symlink")
    if not path.exists():
        if write:
            _writable(home)
        return {}
    if not path.is_file():
        raise ValueError("invalid store.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("invalid store.json") from exc
    if not isinstance(data, dict):
        raise ValueError("invalid store.json")
    need = {"version", "min_reader", "min_writer", "device_id", "created_at", "readonly"} - data.keys()
    if need:
        raise ValueError("store.json missing keys: " + ",".join(sorted(need)))
    did = str(data["device_id"])
    try:
        uid = str(uuid.UUID(did))
    except ValueError as exc:
        raise ValueError("invalid store.json device_id") from exc
    if uid != did:
        raise ValueError("non-canonical store.json device_id")
    util.parse_iso(str(data["created_at"]))
    if not isinstance(data["readonly"], bool):
        raise ValueError("invalid store.json readonly")
    sv, mr, mw = _ver(data["version"]), _ver(data["min_reader"]), _ver(data["min_writer"])
    if sv < (1,) or sv > _CUR or mr > _CUR or (write and mw > _CUR):
        raise ValueError("incompatible store version")
    if write:
        if data["readonly"]:
            raise ValueError("store.json is readonly")
        _writable(path)
    return dict(data, device_id=uid)


def _legacy(home):
    if not home.is_dir():
        return False
    return any(home.glob("long/*.jsonl")) or any(home.glob("archive/project=*/month=*/entries.parquet"))


def activate(home, *, readonly=False, migrated=False):
    home = Path(home)
    if home.is_symlink():
        raise ValueError("profile must not be a symlink")
    path = home / "store.json"
    if path.exists():
        man = manifest(home)
        if bool(man.get("readonly")) != bool(readonly):
            raise ValueError("conflicting profile activation")
        if not readonly and not os.access(home, os.W_OK):
            raise ValueError("profile home is not writable")
        return man
    if home.exists() and not home.is_dir():
        raise ValueError("profile path is not a directory")
    if _legacy(home) and not migrated:
        raise ValueError("legacy data present; pass migrated=True")
    manifest(home, write=True)
    man = {
        "version": 1,
        "min_reader": "1.0.0",
        "min_writer": "1.0.0",
        "device_id": str(uuid.uuid4()),
        "created_at": util.utcish_now_iso(),
        "readonly": bool(readonly),
    }
    util.write_text_atomic(path, json.dumps(man, indent=2, sort_keys=True) + "\n")
    return man


def _git_host(s):
    if "://" in s:
        try:
            h = urllib.parse.urlparse(s).hostname
        except ValueError:
            return None
        return h.lower() if h else None
    m = re.fullmatch(r"(?:[^/@:]+@)?([^:/]+):(.*)", s)
    return m.group(1).lower() if m and m.group(1) else None


def _host(v):
    s = str(v).strip()
    h = _git_host(s) or s.lower()
    if not _HOST.fullmatch(h):
        raise ValueError(f"invalid host: {v!r}")
    return h


def _prefix(v):
    p = Path(str(v)).expanduser()
    if not p.is_absolute():
        raise ValueError("prefixes must be absolute paths")
    return str(Path(os.path.normpath(str(p))).resolve())


def _rule(n, rule):
    n = _slug(n)
    if not isinstance(rule, dict):
        raise ValueError(f"invalid rule for {n}")
    ps = [_prefix(x) for x in rule.get("prefixes") or []]
    hs = [_host(x) for x in rule.get("hosts") or []]
    t = str(rule.get("tier") or "personal")
    if t not in _TIERS:
        raise ValueError("invalid profile tier")
    return {"prefixes": list(dict.fromkeys(ps)), "hosts": list(dict.fromkeys(hs)), "tier": t}


def _rules(root):
    p = Path(root) / "profiles.json"
    if not p.exists():
        return {}
    if p.is_symlink():
        raise ValueError("profiles.json must not be a symlink")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("invalid profiles.json") from exc
    if not isinstance(data, dict):
        raise ValueError("invalid profiles.json")
    return {_slug(k): _rule(k, v) for k, v in data.items()}


def _origin(root):
    try:
        url = paths.git_value(root, "remote", "get-url", "origin")
    except Exception:
        return None
    return _git_host(str(url).strip()) if url else None


def _under(child, parent):
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _matches(rule, root, host):
    return any(_under(root, Path(p)) for p in rule["prefixes"]) or (
        host is not None and host in rule["hosts"]
    )


def _marker(root):
    qdir = root / ".qiju"
    marker = qdir / "config.json"
    if qdir.is_symlink() or marker.is_symlink():
        raise ValueError("refusing symlink marker inside the checkout")
    if not marker.exists():
        return None
    if not marker.is_file():
        raise ValueError("invalid .qiju/config.json")
    raw = marker.read_text(encoding="utf-8")
    if not raw.strip():
        raise ValueError("empty .qiju/config.json")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError("invalid .qiju/config.json") from exc
    if not isinstance(data, dict):
        raise ValueError("invalid .qiju/config.json")
    if "profile" not in data:
        return "default"
    v = data["profile"]
    if not isinstance(v, str) or not _NAME.fullmatch(v.strip()):
        raise ValueError("invalid profile in .qiju/config.json")
    return v.strip()


def _selected(b, n):
    if n == "default":
        return b
    rules = _rules(b)
    if n not in rules:
        raise ValueError("unknown profile")
    d = _profile_dir(b, n)
    return d


def _profile_dir(b, n, create=False):
    root = b / "profiles"
    if root.is_symlink():
        raise ValueError("profiles must not be a symlink")
    d = root / n
    if d.is_symlink():
        raise ValueError("profile must not be a symlink")
    if create:
        if d.exists() and not d.is_dir():
            raise ValueError("profile path is not a directory")
        d.mkdir(parents=True, exist_ok=True)
    elif not d.is_dir():
        raise ValueError("unknown profile")
    return d


def select(root):
    b = base()
    root = _abs(root)
    env = os.environ.get("QIJU_PROFILE", "").strip()
    pinned = _marker(root)
    if pinned is not None:
        if env and env != pinned:
            raise ValueError("QIJU_PROFILE conflicts with profile marker")
        return _selected(b, pinned)
    if env:
        return _selected(b, _slug(env))
    rules = _rules(b)
    host = _origin(root) if any(r["hosts"] for r in rules.values()) else None
    hits = [n for n, r in rules.items() if _matches(r, root, host)]
    if len(hits) > 1:
        raise ValueError("ambiguous profile: " + ",".join(sorted(hits)))
    return _selected(b, hits[0]) if hits else b


def _emit(value):
    print(json.dumps(value, indent=2, sort_keys=True))
    return 0


def _add(args):
    b = base()
    n = _slug(getattr(args, "name", None))
    if n == "default":
        raise ValueError("'default' is a reserved profile name")
    ps = [_prefix(x) for x in getattr(args, "prefix", None) or []]
    hs = [_host(x) for x in getattr(args, "host", None) or []]
    t = getattr(args, "tier", None) or "personal"
    if t not in _TIERS:
        raise ValueError("invalid profile tier")
    with util.exclusive_lock(b / ".qiju.lock"):
        rules = _rules(b)
        if n in rules:
            rule = rules[n]
        else:
            rule = _rule(n, {"prefixes": ps, "hosts": hs, "tier": t})
            _profile_dir(b, n, create=True)
            new = dict(rules)
            new[n] = rule
            util.write_text_atomic(b / "profiles.json", json.dumps(new, indent=2, sort_keys=True) + "\n")
        d = _profile_dir(b, n, create=True)
    return _emit(
        {
            "name": n,
            "tier": rule["tier"],
            "prefixes": rule["prefixes"],
            "hosts": rule["hosts"],
            "path": str(d),
        }
    )


def _entry(b, n, rule, registered, exists):
    d = b if n == "default" else b / "profiles" / n
    return {
        "name": n,
        "path": str(d),
        "tier": rule.get("tier", "personal"),
        "prefixes": list(rule.get("prefixes", [])),
        "hosts": list(rule.get("hosts", [])),
        "registered": registered,
        "exists": exists,
    }


def _list(args):
    b = base()
    rules = _rules(b)
    entries = [_entry(b, "default", rules.get("default", {}), "default" in rules, True)]
    root = b / "profiles"
    if root.is_dir() and not root.is_symlink():
        for d in sorted(root.iterdir()):
            if d.is_symlink() or not _NAME.fullmatch(d.name):
                continue
            entries.append(_entry(b, d.name, rules.get(d.name, {}), d.name in rules, True))
    for n, r in rules.items():
        if n != "default" and all(e["name"] != n for e in entries):
            d = b / "profiles" / n
            entries.append(_entry(b, n, r, True, d.is_dir() and not d.is_symlink()))
    return _emit({"profiles": sorted(entries, key=lambda e: e["name"])})


def _current(args):
    p = paths.resolve_paths(project=getattr(args, "project", None), cwd=getattr(args, "cwd", None))
    home = Path(p.home)
    return _emit({"home": str(home), "name": name(home), "tier": tier(home), "device_id": device(home)})


def register(sub):
    parser = sub.add_parser("profile", help="manage profiles")
    sp = parser.add_subparsers(dest="profile_command", required=True)
    add = sp.add_parser("add", help="add profile rules")
    add.add_argument("name")
    add.add_argument("--prefix", action="append")
    add.add_argument("--host", action="append")
    add.add_argument("--tier", choices=_TIERS)
    add.set_defaults(func=_add)
    lst = sp.add_parser("list", help="list profiles")
    lst.set_defaults(func=_list)
    cur = sp.add_parser("current", help="show current profile")
    cur.add_argument("--project")
    cur.add_argument("--cwd")
    cur.set_defaults(func=_current)
