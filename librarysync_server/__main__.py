"""CLI entry point for LibrarySync Server."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import uuid

from . import __version__
from .server import (
    DEFAULT_DEVICE_ID,
    DEFAULT_PORT,
    GiB,
    Library,
    QuotaExceededError,
    UnknownDeviceError,
    atomic_json,
    build_pairing_code,
    normalize_bind,
    normalize_server_config,
    resolve_urls,
    serve_forever,
)


def _env(name: str) -> str | None:
    val = os.environ.get(name)
    return val.strip() if val and val.strip() else None


def _fmt_bytes(num: int) -> str:
    val = float(max(0, num))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if val < 1024.0 or unit == "TiB":
            return f"{val:.2f} {unit}" if unit in ("GiB", "TiB") else f"{val:.1f} {unit}" if unit == "MiB" else f"{int(val)} {unit}"
        val /= 1024.0
    return f"{num} B"


def _resolve_config_path(args: argparse.Namespace) -> Path:
    raw = args.config or _env("LIBRARYSYNC_CONFIG") or "./server.json"
    return Path(raw).expanduser().resolve()


def _apply_overrides(cfg: dict, args: argparse.Namespace, config_path: Path) -> dict:
    out = dict(cfg)
    base_dir = config_path.parent

    lib_dir = getattr(args, "library_dir", None) or _env("LIBRARYSYNC_LIBRARY_DIR")
    if lib_dir:
        out["library_dir"] = str(Path(lib_dir).expanduser().resolve())
    elif not out.get("library_dir"):
        out["library_dir"] = str((base_dir / "library").resolve())

    sidecars_dir = getattr(args, "sidecars_dir", None) or _env("LIBRARYSYNC_SIDECARS_DIR")
    if sidecars_dir:
        out["sidecars_dir"] = str(Path(sidecars_dir).expanduser().resolve())

    cache_dir = getattr(args, "cache_dir", None) or _env("LIBRARYSYNC_CACHE_DIR")
    if cache_dir:
        out["cache_dir"] = str(Path(cache_dir).expanduser().resolve())

    bind_val = getattr(args, "host", None) or getattr(args, "bind", None) or _env("LIBRARYSYNC_BIND")
    if bind_val:
        out["bind"] = normalize_bind(bind_val)

    port_val = getattr(args, "port", None)
    if port_val is None and (env_port := _env("LIBRARYSYNC_PORT")):
        port_val = int(env_port)
    if port_val is not None:
        out["port"] = int(port_val)

    token_val = getattr(args, "token", None) or _env("LIBRARYSYNC_TOKEN")
    if token_val:
        out["token"] = token_val

    max_gb = getattr(args, "max_gb", None)
    if max_gb is None and (env_max := _env("LIBRARYSYNC_MAX_GB")):
        max_gb = float(env_max)
    if max_gb is not None:
        out["max_bytes"] = int(float(max_gb) * GiB)

    reserve_gb = getattr(args, "reserve_gb", None)
    if reserve_gb is None and (env_res := _env("LIBRARYSYNC_RESERVE_GB")):
        reserve_gb = float(env_res)
    if reserve_gb is not None:
        out["reserve_bytes"] = int(float(reserve_gb) * GiB)

    dev_name = getattr(args, "device_name", None) or _env("LIBRARYSYNC_DEVICE_NAME")
    if dev_name:
        out["device_name"] = dev_name

    lib_name = getattr(args, "library_name", None) or _env("LIBRARYSYNC_LIBRARY_NAME")
    if lib_name:
        out["library_name"] = lib_name

    # Propagate CLI/env device overrides to default device profile if already hydrated
    def_id = str(out.get("default_device_id") or DEFAULT_DEVICE_ID)
    if isinstance(out.get("devices"), dict) and isinstance(out["devices"].get(def_id), dict):
        def_dev = dict(out["devices"][def_id])
        if max_gb is not None:
            def_dev["max_bytes"] = out["max_bytes"]
        if reserve_gb is not None:
            def_dev["reserve_bytes"] = out["reserve_bytes"]
        if dev_name:
            def_dev["name"] = dev_name
        out["devices"] = dict(out["devices"])
        out["devices"][def_id] = def_dev

    return normalize_server_config(out, config_path)


def _create_initial_config(config_path: Path, args: argparse.Namespace) -> dict:
    seed = {
        "version": 1,
        "library_id": str(uuid.uuid4()),
        "token": secrets.token_hex(32),
        "bind": ["0.0.0.0"],
        "port": DEFAULT_PORT,
        "max_bytes": 40 * GiB,
        "reserve_bytes": 4 * GiB,
        "selected_paths": None,
        "parallel_downloads": 4,
    }
    cfg = _apply_overrides(seed, args, config_path)
    Path(cfg["library_dir"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["sidecars_dir"]).mkdir(parents=True, exist_ok=True, mode=0o700)
    Path(cfg["cache_dir"]).mkdir(parents=True, exist_ok=True, mode=0o750)
    atomic_json(config_path, cfg)
    return cfg


def _load_or_require_config(config_path: Path, args: argparse.Namespace, *, auto_init: bool = False) -> dict:
    if not config_path.is_file():
        if auto_init:
            return _create_initial_config(config_path, args)
        raise SystemExit(f"Config not found: {config_path} (run 'init' first)")
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Invalid config file {config_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise SystemExit(f"Config file must contain a JSON object: {config_path}")
    cfg = _apply_overrides(raw, args, config_path)
    if len(str(cfg.get("token", ""))) < 32 or str(cfg.get("token", "")).startswith("GENERATED"):
        raise SystemExit("Access token is uninitialized or too short (min 32 characters)")
    return cfg


def _cmd_init(args: argparse.Namespace, config_path: Path) -> int:
    if config_path.exists() and not args.force:
        raise SystemExit(f"Configuration already exists: {config_path} (use --force to overwrite)")
    cfg = _create_initial_config(config_path, args)
    urls = resolve_urls(cfg)
    pairing = build_pairing_code(urls, cfg["token"], parallel=cfg["parallel_downloads"])
    if args.write_client_json:
        out_path = Path(args.write_client_json).expanduser().resolve()
        atomic_json(out_path, {
            "version": 1,
            "library_id": cfg["library_id"],
            "base_urls": urls,
            "token": cfg["token"],
            "max_bytes": cfg["max_bytes"],
            "reserve_bytes": cfg["reserve_bytes"],
            "parallel_downloads": max(1, min(4, int(cfg["parallel_downloads"]))),
        })
        print(f"Wrote client.json : {out_path}")
    print(f"Config created    : {config_path}")
    print(f"Library dir       : {cfg['library_dir']}")
    print(f"Web UI            : {urls[0]}/")
    print(f"Access token      : {cfg['token']}")
    print(f"Quick setup code  : {pairing}")
    return 0


def _cmd_serve(args: argparse.Namespace, config_path: Path) -> int:
    cfg = _load_or_require_config(config_path, args, auto_init=True)
    Path(cfg["library_dir"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["sidecars_dir"]).mkdir(parents=True, exist_ok=True, mode=0o700)
    Path(cfg["cache_dir"]).mkdir(parents=True, exist_ok=True, mode=0o750)
    library = Library(cfg, config_path)
    urls = resolve_urls(library.config)
    pairing = build_pairing_code(urls, library.config["token"], parallel=library.config["parallel_downloads"])
    print(f"=== LibrarySync Server v{__version__} ===")
    print(f"Library           : {library.config['library_name']} ({library.canonical})")
    print(f"Config            : {config_path}")
    print(f"Web UI            : {urls[0]}/")
    print(f"Server URL(s)     : {', '.join(urls)}")
    if not args.quiet_token:
        print(f"Access token      : {library.config['token']}")
        print(f"Quick setup code  : {pairing}")
    print("Listening for KOReader & Web UI requests (Ctrl+C to stop)...")
    try:
        serve_forever(library)
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


def _cmd_status(args: argparse.Namespace, config_path: Path) -> int:
    cfg = _load_or_require_config(config_path, args)
    library = Library(cfg, config_path)
    try:
        ov = library.overview(device_id=args.device)
    except UnknownDeviceError as exc:
        raise SystemExit(str(exc)) from exc
    if args.json:
        print(json.dumps(ov, ensure_ascii=False, indent=2))
        return 0
    tx = ov["transfer"]
    print(f"=== {ov['library_name']} ({ov['device_name']} [{ov['device_id']}]) ===")
    print(f"  Library dir : {ov['library_dir']}")
    print(f"  Selected    : {ov['selected_files']}/{ov['total_library_files']} files · {_fmt_bytes(ov['selected_bytes'])} / {_fmt_bytes(ov['usable_bytes'])} usable (total {_fmt_bytes(ov['max_bytes'])})")
    print(f"  Transfer    : {tx['label']} ({tx['done_files']}/{tx['total_files']} files, {tx['pct']}%)")
    if tx.get("speed_str"):
        print(f"  Throughput  : {tx['speed_str']}" + (f" · ETA {tx['eta_str']}" if tx.get("eta_str") else ""))
    print(f"  Sidecars    : {ov['sidecars_count']} archive(s)")
    return 0


def _cmd_list(args: argparse.Namespace, config_path: Path) -> int:
    cfg = _load_or_require_config(config_path, args)
    library = Library(cfg, config_path)
    try:
        data = library.browse(args.path or "", device_id=args.device)
    except UnknownDeviceError as exc:
        raise SystemExit(str(exc)) from exc
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    ov = data["overview"]
    print(f"=== {ov['library_name']} [{ov['device_id']}] ({data['path'] or '/'}) ===")
    for it in data["items"]:
        mark = "✓" if it["sync_state"] == "selected" else ("◐" if it["sync_state"] == "partial" else " ")
        kind = "dir " if it["is_dir"] else it["ext"].ljust(4)
        print(f"  [{mark}] {kind} {it['name']:<44} {it['files']:>4} file(s)  {_fmt_bytes(it['bytes'])}")
    return 0


def _cmd_select(args: argparse.Namespace, config_path: Path) -> int:
    cfg = _load_or_require_config(config_path, args)
    library = Library(cfg, config_path)
    try:
        if args.all:
            res = library.update_selection(device_id=args.device, action="all", force=args.force)
        elif args.clear:
            res = library.update_selection(device_id=args.device, action="clear", force=args.force)
        elif args.json_paths is not None:
            parsed = json.loads(args.json_paths)
            res = library.update_selection(device_id=args.device, selected_paths=parsed, force=args.force)
        elif args.add or args.remove:
            res = None
            if args.add:
                res = library.update_selection(device_id=args.device, action="add", paths=args.add, force=args.force)
            if args.remove:
                res = library.update_selection(device_id=args.device, action="remove", paths=args.remove, force=args.force)
        elif args.path:
            res = library.update_selection(device_id=args.device, selected_paths=list(args.path), force=args.force)
        else:
            raise SystemExit("Specify --all, --clear, --path, --add, --remove, or --json-paths")
    except (QuotaExceededError, UnknownDeviceError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc
    print(f"Selection updated ({res['device_id']}): {res['selected_files']} file(s), {_fmt_bytes(res['selected_bytes'])}")
    if res.get("warning"):
        print(f"Warning: {res['warning']}")
    return 0


def _cmd_manifest(args: argparse.Namespace, config_path: Path) -> int:
    cfg = _load_or_require_config(config_path, args)
    library = Library(cfg, config_path)
    try:
        snap = library.manifest(device_id=args.device, force=True, enforce_limit=not args.no_limit)
    except UnknownDeviceError as exc:
        raise SystemExit(str(exc)) from exc
    if args.output:
        atomic_json(Path(args.output).expanduser().resolve(), snap)
    if args.full:
        print(json.dumps(snap, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({
            "device_id": snap["device_id"],
            "files": snap["total_files"],
            "bytes": snap["total_bytes"],
            "max_bytes": snap["max_bytes"],
            "snapshot_id": snap["snapshot_id"],
        }))
    return 0


def _cmd_hash(args: argparse.Namespace, config_path: Path) -> int:
    cfg = _load_or_require_config(config_path, args)
    library = Library(cfg, config_path)
    res = library.rebuild_index(force=args.force)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def _cmd_devices(args: argparse.Namespace, config_path: Path) -> int:
    cfg = _load_or_require_config(config_path, args)
    library = Library(cfg, config_path)
    data = library.list_devices()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(f"=== Configured Devices (default: {data['default_device_id']}) ===")
    for dev in data["devices"]:
        star = "*" if dev["is_default"] else " "
        tok_tag = "device-token" if dev["has_device_token"] else "master-token"
        print(
            f"  [{star}] {dev['id']:<18} {dev['name']:<22} "
            f"{dev['selected_files']:>4} file(s)  {_fmt_bytes(dev['selected_bytes']):>10} / {_fmt_bytes(dev['usable_bytes']):<10}  ({tok_tag})"
        )
    return 0


def _cmd_token(args: argparse.Namespace, config_path: Path) -> int:
    cfg = _load_or_require_config(config_path, args)
    library = Library(cfg, config_path)
    try:
        pair = library.pairing_info(device_id=args.device)
    except UnknownDeviceError as exc:
        raise SystemExit(str(exc)) from exc
    urls = pair["urls"]
    pairing = pair["pairing_code"]
    tok = pair["client_config"]["token"]
    web_ui = f"{urls[0]}/"
    if args.uri:
        print(pairing)
        return 0
    if args.json:
        print(json.dumps({
            "device_id": pair["device_id"],
            "device_name": pair["device_name"],
            "scope": pair["scope"],
            "web_ui": web_ui,
            "urls": urls,
            "token": tok,
            "pairing_code": pairing,
        }, ensure_ascii=False, indent=2))
        return 0
    print(f"Device            : {pair['device_name']} ({pair['device_id']}, {pair['scope']})")
    print(f"Web UI            : {web_ui}")
    print(f"Access token      : {tok}")
    print(f"Quick setup code  : {pairing}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="Path to server.json (env: LIBRARYSYNC_CONFIG)")
    common.add_argument("--library-dir", help="Library folder path (env: LIBRARYSYNC_LIBRARY_DIR)")
    common.add_argument("--sidecars-dir", help="Sidecar .sdr backup directory (env: LIBRARYSYNC_SIDECARS_DIR)")
    common.add_argument("--cache-dir", help="Cache directory (env: LIBRARYSYNC_CACHE_DIR)")
    common.add_argument("--bind", help="Bind IP(s), comma-separated (env: LIBRARYSYNC_BIND)")
    common.add_argument("--host", help="Alias for --bind")
    common.add_argument("--port", type=int, help="HTTP port (env: LIBRARYSYNC_PORT)")
    common.add_argument("--token", help="Bearer access token (env: LIBRARYSYNC_TOKEN)")
    common.add_argument("--max-gb", type=float, help="Device storage capacity in GiB (env: LIBRARYSYNC_MAX_GB)")
    common.add_argument("--reserve-gb", type=float, help="Device reserve in GiB (env: LIBRARYSYNC_RESERVE_GB)")
    common.add_argument("--device-name", help="Display device name (env: LIBRARYSYNC_DEVICE_NAME)")
    common.add_argument("--library-name", help="Display library name (env: LIBRARYSYNC_LIBRARY_NAME)")

    parser = argparse.ArgumentParser(
        prog="librarysync-server",
        description="Self-hosted HTTP/1.1 e-book & comic sync server for KOReader",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", parents=[common], help="Start HTTP server & Web UI")
    p_serve.add_argument("--quiet-token", action="store_true", help="Do not print token/pairing code on startup")

    p_init = sub.add_parser("init", parents=[common], help="Initialize server.json and directories")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing server.json")
    p_init.add_argument("--write-client-json", help="Also write KOReader client.json to this path")

    p_status = sub.add_parser("status", parents=[common], help="Show library and sync status")
    p_status.add_argument("--device", help="Target device ID (defaults to default_device_id)")
    p_status.add_argument("--json", action="store_true", help="Output JSON")

    p_list = sub.add_parser("list", parents=[common], help="List library folder contents")
    p_list.add_argument("--device", help="Target device ID (defaults to default_device_id)")
    p_list.add_argument("--path", default="", help="Relative subfolder path")
    p_list.add_argument("--json", action="store_true", help="Output JSON")

    p_select = sub.add_parser("select", parents=[common], help="Update synced paths selection")
    p_select.add_argument("--device", help="Target device ID (defaults to default_device_id)")
    p_select.add_argument("--all", action="store_true", help="Select entire library")
    p_select.add_argument("--clear", action="store_true", help="Clear all selections")
    p_select.add_argument("--path", action="append", default=[], help="Replace selection with specific path(s)")
    p_select.add_argument("--add", action="append", default=[], help="Add path(s) to selection")
    p_select.add_argument("--remove", action="append", default=[], help="Remove path(s) from selection (smart expansion)")
    p_select.add_argument("--json-paths", help="Set selected_paths from JSON string (null or array)")
    p_select.add_argument("--force", action="store_true", help="Allow exceeding usable capacity reserve")

    p_manifest = sub.add_parser("manifest", parents=[common], help="Build and inspect sync manifest")
    p_manifest.add_argument("--device", help="Target device ID (defaults to default_device_id)")
    p_manifest.add_argument("--output", help="Write manifest JSON to file")
    p_manifest.add_argument("--full", action="store_true", help="Print full manifest JSON")
    p_manifest.add_argument("--no-limit", action="store_true", help="Ignore max_bytes limit")

    p_hash = sub.add_parser("hash", parents=[common], help="Scan library and rebuild SHA-256 index")
    p_hash.add_argument("--force", action="store_true", help="Recompute hashes even if file stat is unchanged")

    p_devices = sub.add_parser("devices", parents=[common], help="List configured family devices")
    p_devices.add_argument("--json", action="store_true", help="Output JSON")

    p_token = sub.add_parser("token", parents=[common], help="Print Web UI URL, access token, and pairing URI")
    p_token.add_argument("--device", help="Target device ID (defaults to default_device_id)")
    token_fmt = p_token.add_mutually_exclusive_group()
    token_fmt.add_argument("--uri", action="store_true", help="Print only the lsync:// pairing URI")
    token_fmt.add_argument("--json", action="store_true", help="Output JSON")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config_path = _resolve_config_path(args)

    if args.command == "init":
        return _cmd_init(args, config_path)
    if args.command == "serve":
        return _cmd_serve(args, config_path)
    if args.command == "status":
        return _cmd_status(args, config_path)
    if args.command == "list":
        return _cmd_list(args, config_path)
    if args.command == "select":
        return _cmd_select(args, config_path)
    if args.command == "manifest":
        return _cmd_manifest(args, config_path)
    if args.command == "hash":
        return _cmd_hash(args, config_path)
    if args.command == "devices":
        return _cmd_devices(args, config_path)
    if args.command == "token":
        return _cmd_token(args, config_path)
    return 1


if __name__ == "__main__":
    sys.exit(main())
