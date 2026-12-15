#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys


from importlib.metadata import PackageNotFoundError, version as _pkg_version
from pathlib import Path

from . import capture, cleanup as cleanup_mod, init_cmd, maintain as maintain_mod, migrate as migrate_mod, paths as paths_mod, retro_redact, schema, search, staging, storage, update_cmd as update_mod, util


def get_version() -> str:
    try:
        return _pkg_version("qiju")
    except PackageNotFoundError:
        return "0.0.0+local"


def _print_json(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _parse_fields(spec: str | None) -> list[str] | None:
    if not spec:
        return None
    fields = [field.strip() for field in spec.split(",") if field.strip()]
    return fields or None


def _project_entry(entry: dict, fields: list[str] | None) -> dict:
    if not fields:
        return entry
    return {field: entry.get(field) for field in fields}


def _cell(value) -> str:
    if isinstance(value, (list, tuple)):
        return "; ".join(_cell(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = "" if value is None else str(value)
    return " ".join(text.split())


def _print_table(rows: list[dict], columns: list[str]) -> None:
    widths = {column: len(column) for column in columns}
    rendered: list[dict[str, str]] = []
    for row in rows:
        cells = {column: _cell(row.get(column)) for column in columns}
        for column in columns:
            widths[column] = max(widths[column], len(cells[column]))
        rendered.append(cells)

    def _line(values: dict[str, str]) -> str:
        # Do not pad the final column, to avoid trailing whitespace bloat.
        return "  ".join(
            values[column].ljust(widths[column]) if i < len(columns) - 1 else values[column]
            for i, column in enumerate(columns)
        )

    print(_line({column: column for column in columns}))
    print(_line({column: "-" * widths[column] for column in columns}))
    for cells in rendered:
        print(_line(cells))


def _ask_to_record(project: paths_mod.QijuPaths) -> bool:
    prompt = f"Save the first Qiju record in '{project.project_root}' as project '{project.project}'? [y/N] "
    if sys.stdin.isatty():
        print(prompt, file=sys.stderr, end="", flush=True)
        answer = sys.stdin.readline()
    elif sys.stderr.isatty():
        # With a piped record, use the controlling terminal for the answer.
        device = "CONIN$" if os.name == "nt" else "/dev/tty"
        try:
            with open(device, encoding="utf-8") as terminal:
                print(prompt, file=sys.stderr, end="", flush=True)
                answer = terminal.readline()
        except OSError:
            answer = None
    else:
        answer = None
    if answer is None:
        raise ValueError(
            f"confirm the project directory '{project.project_root}' and name '{project.project}' "
            "before logging. After confirmation, retry with --confirm-project-root <directory> --project <name>."
        )
    return answer.strip().lower() in {"y", "yes"}


def cmd_log(args: argparse.Namespace) -> int:
    try:
        raw = capture.read_entry(args.body)
        entry_id = capture.log_entry(
            raw,
            source=args.source,
            project=args.project,
            agent=args.agent,
            model=getattr(args, "model", None),
            model_effort=getattr(args, "model_effort", None),
            session_id=args.session_id,
            confirmed_root=args.confirm_project_root,
            confirm=_ask_to_record,
        )
        print(entry_id)
        if args.cleanup:
            deleted, reason = staging.safe_cleanup(args.body, project=args.project, cwd=None)
            if not deleted and reason:
                print(f"qiju log: --cleanup skipped: {reason}", file=sys.stderr)
        return 0
    except (ValueError, schema.ValidationError, OSError, json.JSONDecodeError) as exc:
        print(f"qiju log: {exc}", file=sys.stderr)
        return 1


def cmd_temp_entry(args: argparse.Namespace) -> int:
    try:
        path = staging.allocate_staging(project=args.project, cwd=None, agent=args.agent)
        print(path)  # bare path only, no decoration (design §3.1)
        return 0
    except Exception as exc:
        print(f"qiju temp-entry: {exc}", file=sys.stderr)
        return 1


def _print_init_result(results: list[dict], *, mode: str) -> None:
    print(f"qiju init ({mode})")
    for result in results:
        print()
        project = result.get("project")
        header = f"[{result['host']}]"
        print(f"{header} project: {project}" if project else header)
        if result.get("project_root"):
            print(f"  root: {result['project_root']}")
        print(f"  home: {result['qiju_home']}")
        files = result.get("files") or []
        if files:
            print("  Files:")
            for path in files:
                print(f"    {path}")
        for message in result.get("messages") or []:
            print(f"  note: {message}")
    print()
    hosts = ", ".join(result["host"] for result in results)
    total_files = sum(len(result.get("files") or []) for result in results)
    plural = "host" if len(results) == 1 else "hosts"
    print(f"Summary: {len(results)} {plural} wired ({hosts}), {total_files} files written")


def cmd_init(args: argparse.Namespace) -> int:
    try:
        mode = args.place or ("global" if args.global_init else "local")
        if args.global_init and (args.local_init or args.place == "local"):
            raise ValueError("--global conflicts with --local/--place local")
        if args.local_init and args.place == "global":
            raise ValueError("--local conflicts with --place global")
        # Empty host -> single auto-detected init; "all"/comma list -> one init per host.
        hosts: tuple[str | None, ...] = init_cmd.parse_hosts(args.host) or (None,)
        results = [
            init_cmd.init_qiju(mode=mode, project=args.project, agent=host).as_dict()
            for host in hosts
        ]
        if args.json:
            _print_json(results[0] if len(results) == 1 else results)
        else:
            _print_init_result(results, mode=mode)
            if mode == "global":
                from . import personal_setup

                personal_setup.first_run()
        return 0
    except Exception as exc:
        print(f"qiju init: {exc}", file=sys.stderr)
        return 1


def cmd_doctor(args: argparse.Namespace) -> int:
    from . import hosts

    try:
        results, warnings = hosts.report(init_cmd.parse_hosts(args.host), fix=args.fix)
        for path, status in results:
            print(f"{status}: {path}")
        for warning in warnings:
            print(f"qiju doctor: {warning}", file=sys.stderr)
        return int(any(status == "conflict" for _, status in results))
    except (ValueError, OSError) as exc:
        print(f"qiju doctor: {exc}", file=sys.stderr)
        return 1


def cmd_whoami(_args: argparse.Namespace) -> int:
    agent = init_cmd.runtime_agent()
    if agent:
        print(agent)
        return 0
    print("qiju whoami: could not identify the current host; pass --agent explicitly", file=sys.stderr)
    return 1


def cmd_search(args: argparse.Namespace) -> int:
    try:
        if args.scope == "current_project":
            paths_mod.check_project_files(paths_mod.resolve_paths())
            marker = paths_mod.nearest_marker_slug()
            if marker is not None:
                marker_root, marker_project = marker
                short_path = marker_root / paths_mod.MARKER_REL.parent / "short.jsonl"
                conflicting = sorted({
                    paths_mod.slugify_project(str(entry.get("project")))
                    for entry in util.read_jsonl(short_path)
                    if isinstance(entry.get("project"), str)
                    and entry.get("project").strip()
                    and paths_mod.slugify_project(str(entry["project"])) != marker_project
                })
                if conflicting:
                    print(
                        "qiju search: warning: local short tier contains records for "
                        f"conflicting project slug(s) {', '.join(conflicting)}; marker "
                        f"project is '{marker_project}'. Run with --scope all to inspect "
                        f"them, then run `qiju migrate --retag-from <wrong-slug>` from {marker_root}.",
                        file=sys.stderr,
                    )
        results = search.search_entries(
            scope=args.scope,
            query=args.query,
            session=args.session,
            project=args.project,
            tags=args.tags or [],
            since=args.since,
            until=args.until,
            source=args.source,
            agent=args.agent,
            model=getattr(args, "model", None),
            model_effort=getattr(args, "model_effort", None),
            limit=args.limit,
            ids_only=args.ids_only,
            regex=args.regex,
            sort=args.sort,
            order=args.order,
        )
        fields = _parse_fields(args.fields)
        if args.format == "actions":
            for text, source in search.rollup_next_steps(results):
                date = _cell(source.get("ts"))[:10]
                title = _cell(source.get("title"))
                print(f'- [ ] {_cell(text)}  (from: {date} "{title}")')
        elif args.format == "table":
            _print_table(results, fields or ["ts", "id", "title"])
        elif args.format == "jsonl":
            for entry in results:
                print(json.dumps(_project_entry(entry, fields), ensure_ascii=False, sort_keys=True))
        elif args.format == "summary":
            for entry in results:
                print(f"{entry.get('ts', '')} {entry.get('project', '')} {entry.get('id', '')} {entry.get('title', '')}")
        else:
            _print_json([_project_entry(entry, fields) for entry in results] if fields else results)
        return 0
    except Exception as exc:
        print(f"qiju search: {exc}", file=sys.stderr)
        return 1


def cmd_show(args: argparse.Namespace) -> int:
    entry = search.show_entry(args.id, project=args.project)
    if entry is None:
        if ":" not in args.id:
            print(
                f"qiju show: record not found: {args.id}\n"
                f"  Hint: ids carry a :N suffix (e.g. {args.id}:1). "
                f"Run 'qiju search' to find the exact id.",
                file=sys.stderr,
            )
        else:
            print(
                f"qiju show: record not found: {args.id}\n"
                f"  Hint: Run 'qiju search' to find the exact id.",
                file=sys.stderr,
            )
        return 1
    _print_json(_project_entry(entry, _parse_fields(args.fields)))
    return 0


def cmd_redact(args: argparse.Namespace) -> int:
    if not args.value or not args.value.strip():
        print(
            "qiju redact: --value must be a non-empty, non-whitespace string; "
            "an empty value would corrupt every record",
            file=sys.stderr,
        )
        return 1
    try:
        event = retro_redact.redact_value_everywhere(
            value=args.value,
            reason=args.reason,
            placeholder=args.placeholder,
            project=args.project,
        )
        _print_json(event)
        return 0
    except Exception as exc:
        print(f"qiju redact: {exc}", file=sys.stderr)
        return 1


def cmd_maintain(args: argparse.Namespace) -> int:
    try:
        result = maintain_mod.maintain(project=args.project, dry_run=args.dry_run)
        _print_json(result)
        return 0
    except Exception as exc:
        print(f"qiju maintain: {exc}", file=sys.stderr)
        return 1


def _print_uninstall_result(result: cleanup_mod.CleanupResult) -> None:
    label = "dry-run" if result.dry_run else "uninstall"
    print(f"qiju {label}")
    print()
    if result.actions:
        print("Removed:")
        for action in result.actions:
            if action.executed or result.dry_run:
                verb = {"remove_file": "file", "remove_dir": "dir", "remove_qiju_block": "block"}.get(action.action, action.action)
                print(f"  [{verb}] {action.path}")
    else:
        print("  (nothing to remove)")
    if result.preserved:
        print()
        print("Preserved:")
        for item in result.preserved:
            print(f"  {item['path']}")
            print(f"    reason: {item['reason']}")
    if result.warnings:
        print()
        print("Warnings:")
        for warning in result.warnings:
            print(f"  {warning}")
    print()
    removed = sum(1 for a in result.actions if a.executed or result.dry_run)
    print(f"Summary: {removed} removed, {len(result.preserved)} preserved")


def _print_update_result(result: update_mod.UpdateResult) -> None:
    label = "dry-run" if result.dry_run else "update"
    print(f"qiju {label}")
    print()
    if result.notes:
        for note in result.notes:
            print(f"  note: {note}")
        print()
    if not result.projects and not result.global_hosts:
        if result.warnings:
            for warning in result.warnings:
                print(warning)
        else:
            print("  (nothing to update)")
        return
    for proj in result.projects:
        hosts_str = ", ".join(proj["hosts"]) if proj["hosts"] else "(no matching hosts)"
        print(f"  {proj['path']:<50}  {hosts_str}  →  {proj['status']}")
    for gh in result.global_hosts:
        print(f"  global {gh['host']:<44}  →  {gh['status']}")
    if result.warnings:
        print()
        print("Warnings:")
        for warning in result.warnings:
            print(f"  {warning}")
    print()
    updated_projects = sum(1 for p in result.projects if p["status"] in ("updated", "would update"))
    updated_global = len(result.global_hosts)
    verb = "would update" if result.dry_run else "updated"
    print(f"Summary: {updated_projects} project(s), {updated_global} global host(s) {verb}.")
    extra_counts = [
        (label, sum(1 for p in result.projects if p["status"] == label))
        for label in ("unchanged", "skipped", "missing", "failed")
    ]
    extra = ", ".join(f"{count} {label}" for label, count in extra_counts if count)
    if extra:
        print(f"  ({extra})")
    if result.dry_run:
        print("(dry run — nothing written)")


def cmd_update(args: argparse.Namespace) -> int:
    try:
        hosts = cleanup_mod.parse_hosts(args.host)
        result = update_mod.update(
            project_root=".",
            hosts=hosts,
            scan_projects=bool(args.scan_projects),
            scan_roots=args.scan_root,
            scan_depth=args.scan_depth,
            dry_run=args.dry_run,
        )
        if getattr(args, "json", False):
            _print_json(result.as_dict())
        else:
            _print_update_result(result)
        return 0
    except Exception as exc:
        print(f"qiju update: {exc}", file=sys.stderr)
        return 1


def cmd_uninstall(args: argparse.Namespace) -> int:
    try:
        purge = getattr(args, "purge_data", False)
        if purge and not args.dry_run:
            confirmed = getattr(args, "yes", False)
            if not confirmed:
                answer = input("Type 'yes' to permanently delete all Qiju session records: ")
                if answer.strip().lower() != "yes":
                    print("Aborted — records were not deleted.", file=sys.stderr)
                    return 1
            report = cleanup_mod.purge_data(dry_run=False)
            _print_json(report)
            return 0
        if purge and args.dry_run:
            report = cleanup_mod.purge_data(dry_run=True)
            _print_json(report)
            return 0

        user = not args.project_only
        project_root = None if args.user_only else (args.project_root or ".")
        scan_projects = bool(args.scan_projects) and not args.user_only
        result = cleanup_mod.cleanup(
            user=user,
            project_root=project_root,
            project=args.project,
            hosts=cleanup_mod.parse_hosts(args.hosts),
            bin_dir=args.bin_dir,
            install_root=args.install_root,
            scan_projects=scan_projects,
            scan_roots=args.scan_root,
            scan_depth=args.scan_depth,
            dry_run=args.dry_run,
        )
        _print_uninstall_result(result)
        return 0
    except Exception as exc:
        print(f"qiju uninstall: {exc}", file=sys.stderr)
        return 1


def cmd_migrate(args: argparse.Namespace) -> int:
    try:
        if getattr(args, "from_kedu", False):
            report = migrate_mod.migrate_from_kedu(
                project_root=args.project_root or os.getcwd(),
                dry_run=args.dry_run,
            )
        elif getattr(args, "retag_from", None):
            if args.project_root:
                raise ValueError("--project-root is only valid with --from-kedu; retag target is inferred from the current project's .qiju/config.json")
            report = migrate_mod.retag_project(
                args.retag_from,
                cwd=os.getcwd(),
                dry_run=args.dry_run,
            )
        else:
            report = migrate_mod.migrate_project_names(
                project=args.project,
                dry_run=args.dry_run,
            )
        _print_json(report)
        return 0
    except Exception as exc:
        print(f"qiju migrate: {exc}", file=sys.stderr)
        return 1


def cmd_projects(args: argparse.Namespace) -> int:
    try:
        projects = storage.all_projects(paths_mod.qiju_home())
        for project in projects:
            print(project)
        return 0
    except Exception as exc:
        print(f"qiju projects: {exc}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qiju")
    parser.add_argument("--version", action="version", version=f"qiju {get_version()}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Enable Qiju for a host; project-local by default")
    init_parser.add_argument("--host", help="Host(s) to wire: claude, kiro, codex, cursor; 'all'; or a comma list, e.g. claude,codex")
    init_parser.add_argument("--global", dest="global_init", action="store_true", help="Install user-level host defaults instead of project-local files")
    init_parser.add_argument("--local", dest="local_init", action="store_true", help="Explicitly install project-local files")
    init_parser.add_argument("--place", choices=("local", "global"), help="Alias for selecting local or global init")
    init_parser.add_argument("--project", help="Project slug override")
    init_parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON instead of the human-readable summary")
    init_parser.set_defaults(func=cmd_init)

    doctor_parser = subparsers.add_parser("doctor", help="Check user-level Qiju skills and project identity")
    doctor_parser.add_argument("--fix", action="store_true", help="Install or repair the shared user-level Qiju skills")
    doctor_parser.add_argument("--host", help="Host(s) to configure, e.g. claude,codex")
    doctor_parser.set_defaults(func=cmd_doctor)

    subparsers.add_parser("whoami", help="Identify the current host from the runtime environment").set_defaults(func=cmd_whoami)

    log_parser = subparsers.add_parser("log", help="Capture a structured Qiju record")
    log_parser.add_argument("--source", required=True, choices=schema.VALID_SOURCES)
    log_parser.add_argument("--agent", help="Agent/host identity, e.g. claude-code, codex, kiro")
    log_parser.add_argument("--model", help="Exact model identifier; omit when unknown")
    log_parser.add_argument("--model-effort", dest="model_effort", help="Exact model effort label; omit when unknown")
    log_parser.add_argument("--project")
    log_parser.add_argument("--confirm-project-root", type=Path, help="Record the approved directory on first log in an ordinary folder (requires --project)")
    log_parser.add_argument("--body", help="Path to JSON entry. Reads stdin when omitted.")
    log_parser.add_argument("--cleanup", action="store_true", help="After a successful log, delete the --body file if it is a Qiju-managed staging file")
    log_parser.add_argument("--session-id")
    log_parser.set_defaults(func=cmd_log)

    temp_parser = subparsers.add_parser("temp-entry", help="Allocate a unique workspace-local staging file for qiju log")
    temp_parser.add_argument("--agent", help="Agent/host label for the staging filename (defaults to the detected host)")
    temp_parser.add_argument("--project")
    temp_parser.set_defaults(func=cmd_temp_entry)

    search_parser = subparsers.add_parser("search", help="Find candidate Qiju records")
    search_parser.add_argument("--scope", default="current_project")
    search_parser.add_argument("--project")
    search_parser.add_argument("--query")
    search_parser.add_argument("--session", help="Filter to all records with the given session UUID prefix")
    search_parser.add_argument("--tags", action="append")
    search_parser.add_argument("--since")
    search_parser.add_argument("--until")
    search_parser.add_argument("--source", choices=schema.VALID_SOURCES)
    search_parser.add_argument("--agent", help="Filter by agent/host identity")
    search_parser.add_argument("--model", help="Filter by exact model identifier")
    search_parser.add_argument("--model-effort", dest="model_effort", help="Filter by exact model effort label")
    search_parser.add_argument("--limit", type=int)
    search_parser.add_argument("--ids-only", action="store_true")
    search_parser.add_argument("--regex", action="store_true")
    search_parser.add_argument("--fields", help="Comma-separated fields to keep, e.g. title,ts,next_steps")
    search_parser.add_argument("--sort", default="ts", help="Field to sort by (default: ts)")
    search_parser.add_argument("--order", choices=("asc", "desc"), default="desc", help="Sort order (default: desc)")
    search_parser.add_argument("--format", choices=("json", "jsonl", "summary", "table", "actions"), default="json")
    search_parser.set_defaults(func=cmd_search)

    show_parser = subparsers.add_parser("show", help="Hydrate one Qiju record by id")
    show_parser.add_argument("id")
    show_parser.add_argument("--project")
    show_parser.add_argument("--fields", help="Comma-separated fields to keep, e.g. title,ts,next_steps")
    show_parser.set_defaults(func=cmd_show)

    redact_parser = subparsers.add_parser("redact", help="Retroactively scrub a literal value")
    redact_parser.add_argument("--value", required=True)
    redact_parser.add_argument("--reason", required=True)
    redact_parser.add_argument("--placeholder", default="[REDACTED:manual]")
    redact_parser.add_argument("--project")
    redact_parser.set_defaults(func=cmd_redact)

    maintain_parser = subparsers.add_parser("maintain", help="Rotate short tier and archive long tier")
    maintain_parser.add_argument("--project")
    maintain_parser.add_argument("--dry-run", action="store_true")
    maintain_parser.set_defaults(func=cmd_maintain)

    update_parser = subparsers.add_parser("update", help="Refresh Qiju skill files in all registered projects after an upgrade")
    update_parser.add_argument("--host", default="all")
    update_parser.add_argument("--dry-run", action="store_true")
    update_parser.add_argument(
        "--scan-projects", action=argparse.BooleanOptionalAction, default=False,
        help="Also scan project roots and backfill the registry (default: off; registry-first). "
             "Use this once to migrate an existing install.",
    )
    update_parser.add_argument("--scan-root", action="append")
    update_parser.add_argument("--scan-depth", type=int, default=cleanup_mod.DEFAULT_SCAN_DEPTH)
    update_parser.add_argument("--json", action="store_true")
    update_parser.set_defaults(func=cmd_update)

    uninstall_parser = subparsers.add_parser("uninstall", help="Remove Qiju installation files without deleting records")
    uninstall_scope = uninstall_parser.add_mutually_exclusive_group()
    uninstall_scope.add_argument("--user-only", action="store_true", help="Remove only user-level install files and global host integrations")
    uninstall_scope.add_argument("--project-only", action="store_true", help="Remove only project-local Qiju integration")
    uninstall_parser.add_argument("--dry-run", action="store_true", help="Preview actions without removing files")
    uninstall_parser.add_argument("--project-root", "--project-path", dest="project_root", help="Project root to clean; defaults to the current directory")
    uninstall_parser.add_argument("--project", help="Project slug override")
    uninstall_parser.add_argument("--hosts", default="all", help="all or comma list: claude,kiro,codex,cursor")
    uninstall_parser.add_argument("--scan-projects", action=argparse.BooleanOptionalAction, default=True, help="Scan common project roots and clean ALL discovered Qiju-enabled projects (default: on). Use --no-scan-projects to clean only the current project.")
    uninstall_parser.add_argument("--scan-root", action="append", help="Root to scan for Qiju-enabled projects; can be repeated")
    uninstall_parser.add_argument("--scan-depth", type=int, default=cleanup_mod.DEFAULT_SCAN_DEPTH, help="Maximum scan depth for project discovery")
    uninstall_parser.add_argument("--bin-dir", help="Qiju shim directory, default: ~/.local/bin")
    uninstall_parser.add_argument("--install-root", help="Installed Qiju engine path, default: ~/.qiju/qiju")
    uninstall_parser.add_argument("--purge-data", action="store_true", dest="purge_data", help="Permanently delete all session records from ~/.qiju/long and archive (requires confirmation)")
    uninstall_parser.add_argument("--yes", "-y", action="store_true", dest="yes", help="Skip confirmation prompt (use with --purge-data)")
    uninstall_parser.set_defaults(func=cmd_uninstall)

    migrate_parser = subparsers.add_parser("migrate", help="Normalize project names or repair a fragmented project slug")
    migrate_mode = migrate_parser.add_mutually_exclusive_group()
    migrate_mode.add_argument("--project", help="Limit lowercase normalization to one project slug")
    migrate_mode.add_argument("--from-kedu", dest="from_kedu", action="store_true", help="One-time brand migration: copy the legacy ~/.kedu store into ~/.qiju, rewriting kedu->qiju in every record (slugs, tags, bodies). The legacy store is preserved as a backup.")
    migrate_mode.add_argument("--retag-from", help="Retag one wrong slug to the current root's .qiju/config.json project")
    migrate_parser.add_argument("--project-root", dest="project_root", help="With --from-kedu, the project root whose local .kedu dir to migrate (defaults to cwd)")
    migrate_parser.add_argument("--dry-run", action="store_true", help="Report planned changes without writing anything")
    migrate_parser.set_defaults(func=cmd_migrate)

    projects_parser = subparsers.add_parser("projects", help="List known project slugs")
    projects_parser.set_defaults(func=cmd_projects)

    from . import hosts, portable, review, personal_setup

    for module in (hosts, portable, review, personal_setup):
        module.register(subparsers)

    return parser


def _force_utf8_io() -> None:
    """Emit UTF-8 regardless of the console/locale encoding.

    On Windows a redirected/piped stdout defaults to the locale codec (e.g. cp1252),
    which raises UnicodeEncodeError on the non-ASCII text Qiju records routinely hold.
    Reconfiguring to UTF-8 with errors="replace" makes output safe on every platform.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def main(argv: list[str] | None = None) -> int:
    from . import hosts, profiles

    _force_utf8_io()
    args = build_parser().parse_args(argv)
    try:
        home = paths_mod.qiju_home()
        if getattr(args, "scope", None) == "org":
            raise ValueError("--scope org requires a non-personal profile")
        profile = getattr(args, "profile", None)
        if profile is not None and profile != "default":
            raise ValueError("named profiles are not supported")
        if profiles.tier(home) != "personal" or profiles.name(home) != "default":
            raise ValueError("qiju only supports the default personal profile")
        if args.command == "migrate" and profiles.device(home):
            raise ValueError("migrate is unavailable on a device-sharded alpha home")
        if args.command in {"log", "init"}:
            try:
                hosts.refresh()
            except OSError:
                pass
        return args.func(args)
    except (ValueError, RuntimeError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
