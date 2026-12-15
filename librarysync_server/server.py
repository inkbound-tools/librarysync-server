"""Core LibrarySync HTTP/1.1 server, manifest builder, multi-device selection manager, and sidecar store."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import fnmatch
import gzip
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import socket
import subprocess
import tarfile
import tempfile
import threading
import time
from urllib.parse import parse_qs, quote, unquote, urlsplit
import uuid

from . import __version__
from .covers import (
    BOOK_EXTS,
    CUSTOM_FOLDER_COVER_NAMES,
    CoverCache,
    IMAGE_EXTS,
    has_custom_folder_cover,
    list_comic_pages,
    natural_sort_key,
    normalize_rel_path,
    read_comic_page,
    resolve_under_root,
)
from .epub import (
    _EpubHtmlSanitizer,
    _extract_epub_preview,
    _extract_html_heading,
    _parse_epub_book,
    _resolve_zip_href,
    _sanitize_epub_html,
    extract_epub_preview,
    parse_epub_book,
    sanitize_epub_html,
)
from .gokapi import resolve_gokapi_settings, share_paths_via_gokapi
from .notebooks import (
    NOTEBOOK_EXTS,
    NOTEBOOK_EXPORT_FORMATS,
    export_notebook_pdf,
    export_notebook_png_zip,
    export_notebook_xopp,
    get_notebook_page_count,
    normalize_notebook_export_format,
)

GiB = 1024 ** 3
FORMATS = BOOK_EXTS
SIDECAR_LIMIT = 64 * 1024 * 1024
MAX_JSON_BODY = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 2 * GiB
MAX_COVER_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_EPUB_CHAPTER_BYTES = 8 * 1024 * 1024
SEARCH_MAX_RESULTS = 200
_PREVIEWABLE_EXTS = {".pdf", ".cbz", ".cbr", ".epub", ".txt", ".png", ".jpg", ".jpeg", ".webp"} | NOTEBOOK_EXTS
DEFAULT_PORT = 8093
DEFAULT_DEVICE_ID = "default"
_DEVICE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_GZIP_MIN_BYTES = 512

_STATIC_WHITELIST: dict[str, str] = {
    "styles.css": "text/css; charset=utf-8",
    "i18n.js": "application/javascript; charset=utf-8",
    "reader.js": "application/javascript; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
}

DEVICE_PRESETS: dict[str, dict[str, object]] = {
    "kindle-scribe-64": {
        "brand": "kindle",
        "label": "Kindle Scribe (64 GB)",
        "device_name": "Kindle Scribe",
        "max_bytes": 54 * GiB,
        "reserve_bytes": 4 * GiB,
    },
    "kindle-scribe-32": {
        "brand": "kindle",
        "label": "Kindle Scribe (32 GB)",
        "device_name": "Kindle Scribe",
        "max_bytes": 27 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "kindle-scribe-16": {
        "brand": "kindle",
        "label": "Kindle Scribe (16 GB)",
        "device_name": "Kindle Scribe",
        "max_bytes": 13 * GiB,
        "reserve_bytes": 2 * GiB,
    },
    "kindle-pw-32": {
        "brand": "kindle",
        "label": "Kindle Paperwhite Signature (32 GB)",
        "device_name": "Kindle Paperwhite",
        "max_bytes": 28 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "kindle-pw-16": {
        "brand": "kindle",
        "label": "Kindle Paperwhite (16 GB)",
        "device_name": "Kindle Paperwhite",
        "max_bytes": 13 * GiB,
        "reserve_bytes": 2 * GiB,
    },
    "kindle-colorsoft-32": {
        "brand": "kindle",
        "label": "Kindle Colorsoft (32 GB)",
        "device_name": "Kindle Colorsoft",
        "max_bytes": 27 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "kindle-basic-16": {
        "brand": "kindle",
        "label": "Kindle Basic (16 GB)",
        "device_name": "Kindle",
        "max_bytes": 13 * GiB,
        "reserve_bytes": 2 * GiB,
    },
    "kindle-oasis-32": {
        "brand": "kindle",
        "label": "Kindle Oasis (32 GB)",
        "device_name": "Kindle Oasis",
        "max_bytes": 27 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "kobo-libra-32": {
        "brand": "kobo",
        "label": "Kobo Libra Colour / 2 (32 GB)",
        "device_name": "Kobo Libra Colour",
        "max_bytes": 29 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "kobo-clara-16": {
        "brand": "kobo",
        "label": "Kobo Clara BW / Colour (16 GB)",
        "device_name": "Kobo Clara",
        "max_bytes": 14 * GiB,
        "reserve_bytes": 2 * GiB,
    },
    "kobo-elipsa-32": {
        "brand": "kobo",
        "label": "Kobo Elipsa 2E / Sage (32 GB)",
        "device_name": "Kobo Elipsa",
        "max_bytes": 29 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "boox-64": {
        "brand": "boox",
        "label": "Boox Note / Go / Page (64 GB)",
        "device_name": "Boox E-Reader",
        "max_bytes": 54 * GiB,
        "reserve_bytes": 4 * GiB,
    },
    "boox-32": {
        "brand": "boox",
        "label": "Boox Palma / Poke (32 GB)",
        "device_name": "Boox Palma",
        "max_bytes": 26 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "pocketbook-32": {
        "brand": "pocketbook",
        "label": "PocketBook Era / InkPad (32 GB)",
        "device_name": "PocketBook Era",
        "max_bytes": 29 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "pocketbook-16": {
        "brand": "pocketbook",
        "label": "PocketBook Verse (16 GB)",
        "device_name": "PocketBook Verse",
        "max_bytes": 14 * GiB,
        "reserve_bytes": 2 * GiB,
    },
    "custom": {
        "brand": "custom",
        "label": "Custom / Other E-Reader",
        "device_name": "E-Reader",
        "max_bytes": 40 * GiB,
        "reserve_bytes": 4 * GiB,
    },
}

_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".epub": "application/epub+zip",
    ".cbz": "application/vnd.comicbook+zip",
    ".cbr": "application/vnd.comicbook-rar",
    ".txt": "text/plain; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".scribe": "application/octet-stream",
    ".xopp": "application/x-xopp",
}


class QuotaExceededError(ValueError):
    """Raised when a selection exceeds usable e-reader capacity."""

    def __init__(self, message: str, *, total_bytes: int, usable_bytes: int, max_bytes: int, reserve_bytes: int):
        super().__init__(message)
        self.total_bytes = total_bytes
        self.usable_bytes = usable_bytes
        self.max_bytes = max_bytes
        self.reserve_bytes = reserve_bytes


class UnknownDeviceError(FileNotFoundError):
    """Raised when a requested device_id does not exist."""


class DeviceConflictError(ValueError):
    """Raised when a device operation conflicts with state constraints (e.g., last device)."""


def _is_device_backup_rel(rel_path: str) -> bool:
    norm = (rel_path or "").strip("/")
    return norm == "Quaderni Kindle" or norm.startswith("Quaderni Kindle/")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def atomic_write_bytes(path: Path, payload: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
    with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as out:
        out.write(payload)
        out.flush()
        os.fsync(out.fileno())
        temp = Path(out.name)
    os.chmod(temp, mode)
    os.replace(temp, path)


def atomic_json(path: Path, data: object, mode: int = 0o600) -> None:
    encoded = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    atomic_write_bytes(path, encoded, mode=mode)


def fingerprint(path: Path) -> list[int]:
    info = path.stat()
    return [info.st_size, info.st_mtime_ns, info.st_ino, info.st_ctime_ns]


def compute_sha256(path: Path) -> str:
    before = fingerprint(path)
    value = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            value.update(block)
    if before != fingerprint(path):
        raise ValueError("File changed while computing SHA-256")
    return value.hexdigest()


def normalize_bind(raw: object) -> list[str]:
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, list):
        items = [str(part).strip() for part in raw if str(part).strip()]
    else:
        items = []
    return list(dict.fromkeys(items)) or ["0.0.0.0"]


def _validate_ignore_pattern(raw: object) -> str:
    if not isinstance(raw, str):
        raise ValueError("ignore_paths entries must be strings")
    cleaned = raw.strip()
    if any(ord(c) < 32 for c in cleaned) or "\\" in cleaned:
        raise ValueError(f"Unsafe ignore pattern: {raw!r}")
    if cleaned.startswith("/") or PurePosixPath(cleaned).is_absolute():
        raise ValueError(f"Absolute paths are not allowed in ignore_paths: {raw!r}")
    cleaned = cleaned.rstrip("/")
    if not cleaned:
        raise ValueError(f"Empty ignore pattern: {raw!r}")
    for part in cleaned.split("/"):
        if not part or part in (".", ".."):
            raise ValueError(f"Unsafe path component in ignore_paths: {raw!r}")
    return cleaned


def normalize_ignore_paths(raw: object) -> list[str]:
    """Validate and deduplicate relative ignore patterns (list of strings or newline-separated string)."""
    if raw is None:
        return []
    if isinstance(raw, str):
        items: list[object] = raw.splitlines()
        skip_comments = True
    elif isinstance(raw, list):
        items = raw
        skip_comments = False
    else:
        raise ValueError("ignore_paths must be a list of relative patterns or a newline-separated string")

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            raise ValueError("ignore_paths entries must be strings")
        stripped = item.strip()
        if not stripped:
            continue
        if skip_comments and stripped.startswith("#"):
            continue
        norm = _validate_ignore_pattern(stripped)
        if norm not in seen:
            seen.add(norm)
            cleaned.append(norm)
    return cleaned


def _load_ignore_rules(config: dict | None, library_dir: Path | str) -> list[str]:
    """Load merged, deduplicated ignore rules from server config and optional .librarysyncignore."""
    rules: list[str] = []
    seen: set[str] = set()
    if isinstance(config, dict) and config.get("ignore_paths") is not None:
        for pat in normalize_ignore_paths(config.get("ignore_paths")):
            if pat not in seen:
                seen.add(pat)
                rules.append(pat)

    lib_root = Path(library_dir)
    ignore_file = lib_root / ".librarysyncignore"
    try:
        if ignore_file.is_file():
            resolved_root = lib_root.resolve(strict=True)
            resolved_file = ignore_file.resolve(strict=True)
            if resolved_file.is_relative_to(resolved_root):
                for line in resolved_file.read_text(encoding="utf-8", errors="replace").splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#"):
                        continue
                    try:
                        norm = _validate_ignore_pattern(stripped)
                    except ValueError:
                        continue
                    if norm not in seen:
                        seen.add(norm)
                        rules.append(norm)
    except OSError:
        pass
    return rules


def _is_ignored_rel(rel_path: str, rules: list[str] | tuple[str, ...]) -> bool:
    """Return True if a library-relative path matches any ignore rule."""
    if not rules:
        return False
    rel = rel_path.strip().strip("/")
    if not rel:
        return False
    parts = rel.split("/")
    for raw_pat in rules:
        pat = raw_pat.strip().rstrip("/")
        if not pat:
            continue
        if "/" not in pat:
            if any(part == pat or fnmatch.fnmatchcase(part, pat) for part in parts):
                return True
        else:
            if rel == pat or rel.startswith(pat + "/") or fnmatch.fnmatchcase(rel, pat):
                return True
            acc = parts[0]
            for part in parts[1:]:
                acc = f"{acc}/{part}"
                if fnmatch.fnmatchcase(acc, pat):
                    return True
    return False


def detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return "127.0.0.1"


def detect_tailscale_ip() -> str | None:
    try:
        proc = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=2)
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                cand = line.strip()
                if re.fullmatch(r"100\.\d+\.\d+\.\d+", cand):
                    return cand
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def resolve_urls(config: dict, request_host: str | None = None, request_scheme: str | None = None) -> list[str]:
    port = int(config.get("port", DEFAULT_PORT))
    bind = normalize_bind(config.get("bind"))
    urls: list[str] = []

    if request_host:
        clean_host = request_host.strip()
        if clean_host and not re.search(r"[\s/\\@]", clean_host):
            if clean_host.startswith("127.") or clean_host.startswith("localhost"):
                pass
            else:
                req_sch = (request_scheme or "").strip().lower()
                scheme = "https" if (req_sch == "https" or (clean_host.endswith(".ts.net") and ":" not in clean_host)) else "http"
                candidate = f"{scheme}://{clean_host}"
                urls.append(candidate)

    if any(addr in ("0.0.0.0", "::", "") for addr in bind):
        ts_ip = detect_tailscale_ip()
        lan_ip = detect_lan_ip()
        if ts_ip:
            u = f"http://{ts_ip}:{port}"
            if u not in urls:
                urls.append(u)
        if lan_ip != "127.0.0.1":
            u = f"http://{lan_ip}:{port}"
            if u not in urls:
                urls.append(u)
    else:
        for addr in bind:
            if addr == "127.0.0.1" and len(bind) > 1:
                continue
            u = f"http://{addr}:{port}"
            if u not in urls:
                urls.append(u)

    if not urls:
        urls.append(f"http://127.0.0.1:{port}")
    return urls


def build_pairing_code(urls: list[str], token: str, *, parallel: int | None = None) -> str:
    data: dict[str, object] = {"u": urls, "t": token}
    if parallel is not None:
        data["p"] = max(1, min(4, int(parallel)))
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    encoded = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    return "lsync://" + encoded


def load_frontend_bytes(filename: str) -> bytes:
    pkg_file = Path(__file__).with_name("frontend") / filename
    if pkg_file.is_file():
        return pkg_file.read_bytes()
    return resources.files("librarysync_server").joinpath("frontend", filename).read_bytes()


def load_web_ui_html() -> str:
    return load_frontend_bytes("index.html").decode("utf-8")


def _fmt_duration(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return f"{sec}s"
    mins, s = divmod(sec, 60)
    if mins < 60:
        return f"{mins}m {s}s"
    hours, m = divmod(mins, 60)
    return f"{hours}h {m}m"


def _fmt_speed(bps: float) -> str:
    if bps >= 1024 * 1024:
        return f"{bps / (1024 * 1024):.2f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.1f} KB/s"
    return f"{int(bps)} B/s"


def _usable_bytes(max_bytes: int, reserve_bytes: int) -> int:
    if max_bytes > reserve_bytes >= 0:
        return max_bytes - reserve_bytes
    return max_bytes


def _slugify_device_id(name: str, existing: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:36] or "device"
    if base == "all":
        base = "device"
    cand = base
    idx = 2
    while cand in existing:
        suffix = f"-{idx}"
        cand = base[: max(1, 48 - len(suffix))] + suffix
        idx += 1
    return cand


def _normalize_device_entry(
    dev_id: str,
    raw_dev: dict,
    *,
    is_default: bool,
    fallback: dict,
    legacy_symlink_mode: bool,
) -> dict:
    tok_raw = raw_dev.get("token")
    tok = str(tok_raw).strip() if isinstance(tok_raw, str) and tok_raw.strip() else None
    max_b = int(raw_dev.get("max_bytes") or fallback["max_bytes"])
    res_b = int(raw_dev["reserve_bytes"]) if raw_dev.get("reserve_bytes") is not None else int(fallback["reserve_bytes"])
    entry: dict[str, object] = {
        "id": dev_id,
        "name": str(raw_dev.get("name") or raw_dev.get("device_name") or fallback["device_name"]),
        "preset": str(raw_dev.get("preset") or fallback["preset"]),
        "max_bytes": max_b,
        "reserve_bytes": res_b,
        "parallel_downloads": max(1, min(8, int(raw_dev.get("parallel_downloads") or fallback["parallel_downloads"]))),
        "token": tok,
        "created_at": str(raw_dev.get("created_at") or _utc_now_iso()),
    }
    if "selected_paths" in raw_dev:
        sel = raw_dev.get("selected_paths")
        entry["selected_paths"] = list(sel) if isinstance(sel, list) else sel
    elif not (is_default and legacy_symlink_mode):
        entry["selected_paths"] = list(fallback["selected_paths"]) if isinstance(fallback.get("selected_paths"), list) else fallback.get("selected_paths")
    return entry


def normalize_server_config(raw: dict, config_path: Path) -> dict:
    """Normalize config dict while preserving backward-compatible keys and multi-device profiles."""
    cfg = dict(raw)
    base_dir = config_path.resolve().parent
    cfg.setdefault("version", 1)
    if not cfg.get("library_id"):
        cfg["library_id"] = str(uuid.uuid4())
    if not cfg.get("token") or str(cfg.get("token", "")).startswith("GENERATED"):
        cfg["token"] = secrets.token_hex(32)

    if not cfg.get("library_dir"):
        cfg["library_dir"] = str((base_dir / "library").resolve())

    # Backward compatibility: accept sidecar_backup_dir or sidecars_dir
    sidecars = cfg.get("sidecars_dir") or cfg.get("sidecar_backup_dir")
    if not sidecars:
        sidecars = str((base_dir / "sidecars").resolve())
    cfg["sidecars_dir"] = str(sidecars)
    if "sidecar_backup_dir" in raw:
        cfg["sidecar_backup_dir"] = str(sidecars)

    cache_dir = cfg.get("cache_dir") or str((base_dir / "cache").resolve())
    cfg["cache_dir"] = str(cache_dir)

    cfg["bind"] = normalize_bind(cfg.get("bind"))
    cfg["port"] = int(cfg.get("port") or DEFAULT_PORT)
    cfg["max_bytes"] = int(cfg.get("max_bytes") or (40 * GiB))
    cfg["reserve_bytes"] = int(cfg.get("reserve_bytes") if cfg.get("reserve_bytes") is not None else (4 * GiB))
    cfg["device_name"] = str(cfg.get("device_name") or "E-Reader")
    cfg["library_name"] = str(cfg.get("library_name") or "LibrarySync")
    cfg["parallel_downloads"] = max(1, min(8, int(cfg.get("parallel_downloads") or 4)))
    cfg["preset"] = str(cfg.get("preset") or "custom")
    cfg["ignore_paths"] = normalize_ignore_paths(cfg.get("ignore_paths"))
    cfg["notebook_export_format"] = normalize_notebook_export_format(cfg.get("notebook_export_format"), allow_ask=True)
    legacy_symlink_mode = bool(cfg.get("selection_dir")) and "selected_paths" not in raw
    if "selected_paths" not in cfg and not legacy_symlink_mode:
        cfg["selected_paths"] = None

    raw_devices = cfg.get("devices")
    default_id = str(cfg.get("default_device_id") or DEFAULT_DEVICE_ID).strip() or DEFAULT_DEVICE_ID
    if not _DEVICE_ID_RE.fullmatch(default_id):
        default_id = DEFAULT_DEVICE_ID

    top_fallback = {
        "device_name": cfg["device_name"],
        "preset": cfg["preset"],
        "max_bytes": cfg["max_bytes"],
        "reserve_bytes": cfg["reserve_bytes"],
        "parallel_downloads": cfg["parallel_downloads"],
        "selected_paths": cfg.get("selected_paths"),
    }

    devices: dict[str, dict] = {}
    if isinstance(raw_devices, dict) and raw_devices:
        if default_id not in raw_devices:
            if DEFAULT_DEVICE_ID in raw_devices:
                default_id = DEFAULT_DEVICE_ID
            else:
                first_valid = next((str(k) for k in raw_devices if _DEVICE_ID_RE.fullmatch(str(k))), None)
                if first_valid:
                    default_id = first_valid

        for k, v in raw_devices.items():
            did = str(k).strip()
            if not _DEVICE_ID_RE.fullmatch(did) or not isinstance(v, dict):
                continue
            is_def = did == default_id
            fb = top_fallback if is_def else {
                "device_name": "E-Reader",
                "preset": "custom",
                "max_bytes": 40 * GiB,
                "reserve_bytes": 4 * GiB,
                "parallel_downloads": 4,
                "selected_paths": [],
            }
            devices[did] = _normalize_device_entry(
                did, v, is_default=is_def, fallback=fb, legacy_symlink_mode=legacy_symlink_mode,
            )

    if default_id not in devices:
        devices[default_id] = _normalize_device_entry(
            default_id,
            {
                "id": default_id,
                "name": cfg["device_name"],
                "preset": cfg["preset"],
                "max_bytes": cfg["max_bytes"],
                "reserve_bytes": cfg["reserve_bytes"],
                "parallel_downloads": cfg["parallel_downloads"],
                "token": None,
                **({"selected_paths": cfg["selected_paths"]} if "selected_paths" in cfg else {}),
            },
            is_default=True,
            fallback=top_fallback,
            legacy_symlink_mode=legacy_symlink_mode,
        )

    cfg["default_device_id"] = default_id
    cfg["devices"] = devices

    # Mirror default device back to top-level fields for 100% backward compatibility
    def_dev = devices[default_id]
    cfg["device_name"] = def_dev["name"]
    cfg["preset"] = def_dev["preset"]
    cfg["max_bytes"] = int(def_dev["max_bytes"])
    cfg["reserve_bytes"] = int(def_dev["reserve_bytes"])
    cfg["parallel_downloads"] = int(def_dev["parallel_downloads"])
    if "selected_paths" in def_dev:
        sel = def_dev["selected_paths"]
        cfg["selected_paths"] = list(sel) if isinstance(sel, list) else sel
    return cfg


class Library:
    """Thread-safe library scanner, multi-device manifest builder, selection manager, and state store."""

    def __init__(self, config: dict, config_path: Path):
        self.config_path = config_path.resolve()
        self.config = normalize_server_config(config, self.config_path)
        self._disk_path_values: dict[str, str] = {}
        if self.config_path.is_file():
            try:
                raw_disk = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(raw_disk, dict):
                    for k in ("library_dir", "sidecars_dir", "sidecar_backup_dir", "cache_dir"):
                        v = raw_disk.get(k)
                        if isinstance(v, str) and v.strip() and v != self.config.get(k):
                            self._disk_path_values[k] = v
            except (OSError, ValueError):
                pass
        self._config_mtime_ns: int | None = self._read_config_mtime()
        self.canonical = Path(self.config["library_dir"]).resolve()
        self.selection = Path(self.config["selection_dir"]).resolve() if self.config.get("selection_dir") else self.canonical
        self.cache_dir = Path(self.config["cache_dir"]).resolve()
        self.sidecars_dir = Path(self.config["sidecars_dir"]).resolve()
        self.index_path = self.cache_dir / "index.json"
        self.legacy_hashes_path = self.config_path.parent / "cache" / "hashes.json"
        self.state_path = self.cache_dir / "transfer_state.json"
        self.lock = threading.RLock()

        self._entries: dict[str, dict[str, dict]] = {}
        self._last_scans: dict[str, float] = {}
        self._snapshots: dict[str, dict] = {}
        # Backward-compatible mirrors for default device
        self.entries: dict[str, dict] = {}
        self.last_scan = 0.0
        self.snapshot: dict | None = None

        self.covers = CoverCache(self.canonical, self.cache_dir, is_ignored=self.is_ignored_rel)
        self._ignore_file_sig: tuple[int, int, int] | None = self._read_ignore_sig()

        self.hashes: dict[str, dict] = {}
        for cand_index in (self.index_path, self.legacy_hashes_path):
            if cand_index.is_file():
                try:
                    loaded = json.loads(cand_index.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        self.hashes = loaded
                        break
                except (OSError, ValueError):
                    pass

        self.transfer_state: dict = {}
        if self.state_path.is_file():
            try:
                loaded_st = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(loaded_st, dict):
                    self.transfer_state = loaded_st
            except (OSError, ValueError):
                pass
        self._init_transfer_state()

    @property
    def default_device_id(self) -> str:
        return str(self.config.get("default_device_id") or DEFAULT_DEVICE_ID)

    def _read_config_mtime(self) -> int | None:
        try:
            return self.config_path.stat().st_mtime_ns if self.config_path.is_file() else None
        except OSError:
            return None

    def _read_ignore_sig(self) -> tuple[int, int, int] | None:
        ignore_file = self.canonical / ".librarysyncignore"
        try:
            if ignore_file.is_file():
                st = ignore_file.stat()
                return (st.st_ino, st.st_mtime_ns, st.st_size)
        except OSError:
            pass
        return None

    def _ignore_rules(self) -> list[str]:
        return _load_ignore_rules(self.config, self.canonical)

    def is_ignored_rel(self, rel_path: str) -> bool:
        with self.lock:
            self._maybe_reload_config()
            return _is_ignored_rel(rel_path, self._ignore_rules())

    def _prune_ignored_hashes(self) -> None:
        rules = self._ignore_rules()
        if not self.hashes:
            return
        pruned: dict[str, dict] = {}
        for phys_str, entry in self.hashes.items():
            try:
                rel = Path(phys_str).relative_to(self.canonical).as_posix()
            except ValueError:
                continue
            if not _is_ignored_rel(rel, rules):
                pruned[phys_str] = entry
        if len(pruned) != len(self.hashes):
            self.hashes = pruned
            atomic_json(self.index_path, self.hashes)

    def _resolve_library_target(self, rel_path: str, *, require_file: bool = False) -> tuple[str, Path, Path]:
        norm = normalize_rel_path(rel_path)
        if _is_ignored_rel(norm, self._ignore_rules()):
            raise FileNotFoundError(f"Path not found: {norm}")
        target = resolve_under_root(self.canonical, norm)
        phys = target.resolve(strict=True)
        if require_file and not phys.is_file():
            raise FileNotFoundError(f"File not found: {norm}")
        return norm, target, phys

    def resolve_file_target(self, rel_path: str) -> tuple[str, Path, Path]:
        with self.lock:
            self._maybe_reload_config()
            return self._resolve_library_target(rel_path, require_file=True)

    def get_cover(self, rel_path: str) -> tuple[bytes, str, str]:
        with self.lock:
            self._maybe_reload_config()
            norm, _, _ = self._resolve_library_target(rel_path)
            covers = self.covers
        return covers.get_cover(norm)

    def _invalidate_cover_and_ancestors(self, norm_rel: str) -> None:
        cur = norm_rel
        while cur:
            self.covers.invalidate_path(cur)
            if "/" not in cur:
                break
            cur = cur.rsplit("/", 1)[0]

    def set_folder_cover(self, rel_dir: str, payload: bytes) -> dict:
        ext = _detect_cover_ext(payload)
        if ext is None:
            raise ValueError("Invalid cover image (expected JPEG, PNG, or WebP)")
        with self.lock:
            self._maybe_reload_config()
            norm, _, phys = self._resolve_library_target(rel_dir)
            if not phys.is_dir():
                raise ValueError(f"Not a directory: {norm}")
            dest = phys / f".cover{ext}"
            atomic_write_bytes(dest, payload, mode=0o644)
            for old_name in CUSTOM_FOLDER_COVER_NAMES:
                if old_name != dest.name:
                    (phys / old_name).unlink(missing_ok=True)
            self._invalidate_cover_and_ancestors(norm)
            return {"ok": True, "path": norm, "has_custom_cover": True}

    def delete_folder_cover(self, rel_dir: str) -> dict:
        with self.lock:
            self._maybe_reload_config()
            norm, _, phys = self._resolve_library_target(rel_dir)
            if not phys.is_dir():
                raise ValueError(f"Not a directory: {norm}")
            for cover_name in CUSTOM_FOLDER_COVER_NAMES:
                (phys / cover_name).unlink(missing_ok=True)
            self._invalidate_cover_and_ancestors(norm)
            return {"ok": True, "path": norm, "has_custom_cover": False}

    def preview_comic_page(self, rel_path: str, page_idx: int) -> tuple[bytes, str, int] | None:
        with self.lock:
            self._maybe_reload_config()
            _, _, phys = self._resolve_library_target(rel_path, require_file=True)
        return read_comic_page(phys, page_idx)

    def _init_transfer_state(self) -> None:
        def_id = self.default_device_id
        devs = self.transfer_state.get("devices")
        if not isinstance(devs, dict):
            devs = {}
            migrated = {
                k: v for k, v in self.transfer_state.items()
                if k != "devices"
            }
            devs[def_id] = migrated
            self.transfer_state["devices"] = devs
        for did in list(devs.keys()):
            if not isinstance(devs[did], dict):
                devs[did] = {}
            devs[did]["active_streams"] = {}
            devs[did]["active_file"] = None
        devs.setdefault(def_id, {"active_streams": {}, "active_file": None})
        self._mirror_default_transfer_state()

    def _mirror_default_transfer_state(self) -> None:
        def_id = self.default_device_id
        devs = self.transfer_state.setdefault("devices", {})
        def_st = devs.setdefault(def_id, {})
        mirror_keys = (
            "session_started_at", "served_digests", "served_bytes", "bytes_sent",
            "last_file", "active_file", "active_streams", "client_ip", "snapshot_id",
            "total_files", "total_bytes", "last_manifest_at", "last_activity_at",
            "client_report", "last_sidecar_at", "last_sidecar_files",
            "last_completed_snapshot_id", "last_completed_at",
        )
        for k in mirror_keys:
            if k in def_st:
                self.transfer_state[k] = def_st[k]
            else:
                self.transfer_state.pop(k, None)

    def _device_tx(self, device_id: str | None = None) -> dict:
        did = self._resolve_device_id(device_id)
        devs = self.transfer_state.setdefault("devices", {})
        return devs.setdefault(did, {"active_streams": {}, "active_file": None})

    def _sync_default_mirrors(self) -> None:
        def_id = self.default_device_id
        def_dev = self.config["devices"][def_id]
        self.config["device_name"] = def_dev["name"]
        self.config["preset"] = def_dev["preset"]
        self.config["max_bytes"] = int(def_dev["max_bytes"])
        self.config["reserve_bytes"] = int(def_dev["reserve_bytes"])
        self.config["parallel_downloads"] = int(def_dev["parallel_downloads"])
        if "selected_paths" in def_dev:
            sel = def_dev["selected_paths"]
            self.config["selected_paths"] = list(sel) if isinstance(sel, list) else sel
        self.config["ignore_paths"] = normalize_ignore_paths(self.config.get("ignore_paths"))
        self.snapshot = self._snapshots.get(def_id)
        self.entries = self._entries.get(def_id, {})
        self.last_scan = self._last_scans.get(def_id, 0.0)

    def _maybe_reload_config(self) -> None:
        cur_ignore_sig = self._read_ignore_sig()
        ignore_changed = cur_ignore_sig != self._ignore_file_sig
        if ignore_changed:
            self._ignore_file_sig = cur_ignore_sig

        cur_mtime = self._read_config_mtime()
        config_changed = (
            cur_mtime is not None
            and self._config_mtime_ns is not None
            and cur_mtime != self._config_mtime_ns
        )
        if config_changed:
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = None
            if isinstance(raw, dict):
                def_id = str(raw.get("default_device_id") or self.default_device_id)
                raw_devs = raw.get("devices")
                old_devs = self.config.get("devices", {})
                if isinstance(raw_devs, dict) and def_id in raw_devs and isinstance(raw_devs[def_id], dict) and def_id in old_devs:
                    old_def = old_devs[def_id]
                    new_def = raw_devs[def_id]
                    for top_k, dev_k in (
                        ("selected_paths", "selected_paths"),
                        ("device_name", "name"),
                        ("preset", "preset"),
                        ("max_bytes", "max_bytes"),
                        ("reserve_bytes", "reserve_bytes"),
                        ("parallel_downloads", "parallel_downloads"),
                    ):
                        if raw.get(top_k) != self.config.get(top_k) and new_def.get(dev_k) == old_def.get(dev_k):
                            new_def[dev_k] = raw.get(top_k)
                self.config = normalize_server_config(raw, self.config_path)
                self._config_mtime_ns = cur_mtime

        if config_changed or ignore_changed:
            self._snapshots.clear()
            self._entries.clear()
            self._last_scans.clear()
            self._sync_default_mirrors()

    def _resolve_device_id(self, device_id: str | None = None) -> str:
        did = (device_id or "").strip() or self.default_device_id
        if did not in self.config["devices"]:
            raise UnknownDeviceError(f"Unknown device: {did}")
        return did

    def _resolve_device(self, device_id: str | None = None) -> tuple[str, dict]:
        did = self._resolve_device_id(device_id)
        return did, self.config["devices"][did]

    def _device_library_id(self, device_id: str) -> str:
        base_id = str(self.config["library_id"])
        if device_id == self.default_device_id:
            return base_id
        return f"{base_id}:{device_id}"

    def _sidecars_dir_for(self, device_id: str | None = None) -> Path:
        did = self._resolve_device_id(device_id)
        if did == self.default_device_id:
            return self.sidecars_dir
        if not _DEVICE_ID_RE.fullmatch(did):
            raise ValueError(f"Unsafe device id: {did!r}")
        sub = (self.sidecars_dir / did).resolve()
        if not sub.is_relative_to(self.sidecars_dir) or sub == self.sidecars_dir:
            raise ValueError(f"Unsafe sidecars directory for device {did!r}")
        return sub

    def _uses_json_selection(self, device_id: str | None = None) -> bool:
        _, dev = self._resolve_device(device_id)
        return "selected_paths" in dev

    def _parse_selection(self, device_id: str | None = None) -> tuple[bool, bool, list[str]]:
        did, dev = self._resolve_device(device_id)
        if not self._uses_json_selection(did):
            return False, False, []
        raw = dev.get("selected_paths")
        if raw is None or raw == ["*"]:
            return True, True, []
        if not isinstance(raw, list):
            raise ValueError("selected_paths must be null or a list of relative paths")
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in raw:
            norm = normalize_rel_path(item)
            if norm not in seen:
                seen.add(norm)
                cleaned.append(norm)
        return True, False, cleaned

    @staticmethod
    def _path_matches(rel: str, selected_list: list[str]) -> bool:
        return any(rel == sel or rel.startswith(sel + "/") for sel in selected_list)

    @staticmethod
    def _subtree_needed(rel: str, selected_list: list[str]) -> bool:
        return any(rel == sel or rel.startswith(sel + "/") or sel.startswith(rel + "/") for sel in selected_list)

    def _save_config(self) -> None:
        self._sync_default_mirrors()
        if "sidecar_backup_dir" in self.config:
            self.config["sidecar_backup_dir"] = self.config["sidecars_dir"]
        to_write = dict(self.config)
        for k, v in getattr(self, "_disk_path_values", {}).items():
            if k in to_write or k != "sidecar_backup_dir":
                to_write[k] = v
        atomic_json(self.config_path, to_write)
        self._config_mtime_ns = self._read_config_mtime()

    def _save_state(self) -> None:
        self._mirror_default_transfer_state()
        atomic_json(self.state_path, self.transfer_state)

    def authenticate_bearer(self, header_val: str | None) -> tuple[str, str | None] | None:
        """Return ('master', None), ('device', dev_id), or None if unauthorized."""
        if not header_val or not header_val.startswith("Bearer "):
            return None
        supplied = header_val[7:].encode("utf-8")
        with self.lock:
            self._maybe_reload_config()
            master = str(self.config.get("token") or "").encode("utf-8")
            if master and hmac.compare_digest(supplied, master):
                return ("master", None)
            for did, dev in self.config.get("devices", {}).items():
                dtok = dev.get("token")
                if isinstance(dtok, str) and dtok:
                    if hmac.compare_digest(supplied, dtok.encode("utf-8")):
                        return ("device", did)
        return None

    def manifest(self, device_id: str | None = None, force: bool = False, enforce_limit: bool = True) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did, dev = self._resolve_device(device_id)
            cached_snap = self._snapshots.get(did)
            last_scan = self._last_scans.get(did, 0.0)
            if not force and enforce_limit and cached_snap is not None and time.monotonic() - last_scan < 3:
                return cached_snap

            json_mode, select_all, selected_list = self._parse_selection(did)
            ignore_rules = self._ignore_rules()
            if json_mode:
                if not self.canonical.is_dir():
                    raise ValueError("Library directory is unavailable")
                walk_root = self.canonical
                if not select_all:
                    for item in selected_list:
                        resolve_under_root(self.canonical, item)
            else:
                if not self.canonical.is_dir() or not self.selection.is_dir():
                    raise ValueError("Library or selection directory is unavailable")
                walk_root = self.selection

            files: list[dict] = []
            entries: dict[str, dict] = {}
            names: set[str] = set()
            cache = dict(self.hashes)

            def walk(directory: Path, prefix: str, parents: frozenset[Path]) -> None:
                real_dir = directory.resolve(strict=True)
                if real_dir in parents:
                    raise ValueError("Circular symlink detected in library")
                for child in sorted(directory.iterdir(), key=lambda p: p.name.casefold()):
                    if child.name.startswith(".") or child.name.endswith(".sdr"):
                        continue
                    rel = prefix + child.name
                    if any(ord(c) < 32 for c in rel) or "\\" in rel:
                        raise ValueError("Unsupported filename in library")
                    if _is_ignored_rel(rel, ignore_rules):
                        continue
                    physical = child.resolve(strict=True)
                    allowed = (
                        physical.is_relative_to(self.canonical)
                        if json_mode
                        else (physical.is_relative_to(self.canonical) or physical.is_relative_to(self.selection))
                    )
                    if not allowed:
                        raise ValueError("Selection contains a symlink pointing outside the library")
                    if child.is_dir():
                        if not json_mode or (select_all and not _is_device_backup_rel(rel)) or self._subtree_needed(rel, selected_list):
                            walk(child, rel + "/", parents | {real_dir})
                    elif child.is_file() and child.suffix.lower() in FORMATS:
                        if json_mode and not (select_all and not _is_device_backup_rel(rel)) and not self._path_matches(rel, selected_list):
                            continue
                        folded = rel.casefold()
                        if folded in names:
                            raise ValueError("Two paths differ only by letter case")
                        names.add(folded)
                        stamp = fingerprint(physical)
                        old = self.hashes.get(str(physical))
                        digest = old["sha256"] if old and old.get("fingerprint") == stamp else compute_sha256(physical)
                        cache[str(physical)] = {"fingerprint": stamp, "sha256": digest}
                        item = {
                            "path": rel,
                            "size": stamp[0],
                            "sha256": digest,
                            "mtime": int(physical.stat().st_mtime),
                        }
                        files.append(item)
                        entries[digest] = {
                            "physical": physical,
                            "fingerprint": stamp,
                            "size": stamp[0],
                            "path": rel,
                        }

            walk(walk_root, "", frozenset())
            total = sum(item["size"] for item in files)
            max_bytes = int(dev["max_bytes"])
            if enforce_limit and total > max_bytes:
                raise ValueError("Selection exceeds configured max_bytes limit")

            snapshot_id = hashlib.sha256(
                json.dumps(files, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
            snap = {
                "version": 1,
                "library_id": self._device_library_id(did),
                "device_id": did,
                "snapshot_id": snapshot_id,
                "library_name": self.config.get("library_name", "LibrarySync"),
                "device_name": str(dev["name"]),
                "generated_at": _utc_now_iso(),
                "max_bytes": max_bytes,
                "reserve_bytes": int(dev["reserve_bytes"]),
                "parallel_downloads": int(dev.get("parallel_downloads") or 4),
                "total_files": len(files),
                "total_bytes": total,
                "files": files,
            }
            self.hashes = cache
            atomic_json(self.index_path, cache)
            if enforce_limit:
                self._snapshots[did] = snap
                self._entries[did] = entries
                self._last_scans[did] = time.monotonic()
                if did == self.default_device_id:
                    self.snapshot = snap
                    self.entries = entries
                    self.last_scan = self._last_scans[did]
            return snap

    def rebuild_index(self, force: bool = False) -> dict:
        """Scan entire library_dir and refresh SHA-256 index in cache/index.json."""
        with self.lock:
            self._maybe_reload_config()
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            ignore_rules = self._ignore_rules()
            scanned = 0
            hashed = 0
            total_bytes = 0
            new_cache: dict[str, dict] = {}
            seen_dirs: set[Path] = set()

            def walk(directory: Path, prefix: str) -> None:
                nonlocal scanned, hashed, total_bytes
                real_dir = directory.resolve(strict=True)
                if real_dir in seen_dirs or not real_dir.is_relative_to(self.canonical):
                    return
                seen_dirs.add(real_dir)
                for child in sorted(directory.iterdir(), key=lambda p: p.name.casefold()):
                    if child.name.startswith(".") or child.name.endswith(".sdr"):
                        continue
                    rel = prefix + child.name
                    if _is_ignored_rel(rel, ignore_rules):
                        continue
                    try:
                        phys = child.resolve(strict=True)
                    except OSError:
                        continue
                    if not phys.is_relative_to(self.canonical):
                        continue
                    if child.is_dir():
                        walk(child, rel + "/")
                    elif child.is_file() and child.suffix.lower() in FORMATS:
                        stamp = fingerprint(phys)
                        old = self.hashes.get(str(phys))
                        if not force and old and old.get("fingerprint") == stamp:
                            digest = old["sha256"]
                        else:
                            digest = compute_sha256(phys)
                            hashed += 1
                        new_cache[str(phys)] = {"fingerprint": stamp, "sha256": digest}
                        scanned += 1
                        total_bytes += stamp[0]

            walk(self.canonical, "")
            self.hashes = new_cache
            atomic_json(self.index_path, new_cache)
            return {
                "ok": True,
                "indexed_files": scanned,
                "rehashed_files": hashed,
                "total_bytes": total_bytes,
                "index_path": str(self.index_path),
            }

    def file(self, digest: str, device_id: str | None = None) -> dict | None:
        with self.lock:
            did = self._resolve_device_id(device_id)
            self.manifest(device_id=did)
            entry = self._entries.get(did, {}).get(digest)
            if entry is not None and fingerprint(entry["physical"]) != entry["fingerprint"]:
                raise ValueError("File changed on server; retry sync")
            return entry

    def _legacy_symlink_selected(self) -> set[str]:
        selected: set[str] = set()
        if not self.selection.is_dir():
            return selected
        ignore_rules = self._ignore_rules()
        for child in self.selection.iterdir():
            if child.name.startswith(".") or child.name.endswith(".sdr"):
                continue
            if _is_ignored_rel(child.name, ignore_rules):
                continue
            try:
                phys = child.resolve(strict=True)
                if phys.is_relative_to(self.canonical) or phys.is_relative_to(self.selection):
                    selected.add(child.name)
            except OSError:
                continue
        return selected

    def _list_dir_children(self, rel_dir: str) -> list[str]:
        ignore_rules = self._ignore_rules()
        norm_dir = rel_dir.strip("/")
        if norm_dir and _is_ignored_rel(norm_dir, ignore_rules):
            return []
        target = self.canonical if not rel_dir else resolve_under_root(self.canonical, rel_dir)
        if not target.is_dir():
            return []
        prefix = f"{rel_dir}/" if rel_dir else ""
        items: list[str] = []
        for child in sorted(target.iterdir(), key=lambda p: natural_sort_key(p.name)):
            if child.name.startswith(".") or child.name.endswith(".sdr"):
                continue
            if any(ord(c) < 32 for c in child.name) or "\\" in child.name:
                continue
            rel = prefix + child.name
            if _is_ignored_rel(rel, ignore_rules):
                continue
            try:
                phys = child.resolve(strict=True)
            except OSError:
                continue
            if not phys.is_relative_to(self.canonical):
                continue
            if child.is_dir() or (child.is_file() and child.suffix.lower() in FORMATS):
                items.append(rel)
        return items

    def _dir_stats(
        self,
        directory: Path,
        prefix: str,
        parents: frozenset[Path],
        json_mode: bool,
        select_all: bool,
        selected_list: list[str],
        legacy_selected: set[str],
        ignore_rules: list[str] | None = None,
    ) -> tuple[int, int, int, int]:
        real_dir = directory.resolve(strict=True)
        if real_dir in parents:
            raise ValueError("Circular symlink detected in library")
        rules = self._ignore_rules() if ignore_rules is None else ignore_rules
        f_count = b_count = sf_count = sb_count = 0
        for child in directory.iterdir():
            if child.name.startswith(".") or child.name.endswith(".sdr"):
                continue
            rel = prefix + child.name
            if any(ord(c) < 32 for c in rel) or "\\" in rel:
                continue
            if _is_ignored_rel(rel, rules):
                continue
            try:
                phys = child.resolve(strict=True)
            except OSError:
                continue
            if not phys.is_relative_to(self.canonical):
                continue
            if child.is_dir():
                cf, cb, csf, csb = self._dir_stats(
                    child, rel + "/", parents | {real_dir},
                    json_mode, select_all, selected_list, legacy_selected, rules,
                )
                f_count += cf
                b_count += cb
                sf_count += csf
                sb_count += csb
            elif child.is_file() and child.suffix.lower() in FORMATS:
                sz = int(phys.stat().st_size)
                f_count += 1
                b_count += sz
                top_name = rel.split("/", 1)[0]
                is_sel = (
                    ((select_all and not _is_device_backup_rel(rel)) or self._path_matches(rel, selected_list))
                    if json_mode
                    else (top_name in legacy_selected)
                )
                if is_sel:
                    sf_count += 1
                    sb_count += sz
        return f_count, b_count, sf_count, sb_count

    def browse(self, rel_path: str = "", device_id: str | None = None) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did, _ = self._resolve_device(device_id)
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            norm_path = "" if not rel_path.strip("/") else normalize_rel_path(rel_path)
            ignore_rules = self._ignore_rules()
            if norm_path and _is_ignored_rel(norm_path, ignore_rules):
                raise FileNotFoundError(f"Directory not found: {norm_path}")
            target = self.canonical if not norm_path else resolve_under_root(self.canonical, norm_path)
            if not target.is_dir():
                raise ValueError(f"Not a directory: {norm_path}")

            json_mode, select_all, selected_list = self._parse_selection(did)
            legacy_selected = set() if json_mode else self._legacy_symlink_selected()

            prefix = f"{norm_path}/" if norm_path else ""
            entries: list[dict] = []
            dirs_first = sorted(
                target.iterdir(),
                key=lambda p: (0 if p.is_dir() else 1, natural_sort_key(p.name)),
            )
            root_real = self.canonical.resolve(strict=True)
            for child in dirs_first:
                if child.name.startswith(".") or child.name.endswith(".sdr"):
                    continue
                if any(ord(c) < 32 for c in child.name) or "\\" in child.name:
                    continue
                rel = prefix + child.name
                if _is_ignored_rel(rel, ignore_rules):
                    continue
                try:
                    phys = child.resolve(strict=True)
                except OSError:
                    continue
                if not phys.is_relative_to(self.canonical):
                    continue
                st = phys.stat()
                if child.is_dir():
                    fc, bc, sfc, sbc = self._dir_stats(
                        child, rel + "/", frozenset({root_real}),
                        json_mode, select_all, selected_list, legacy_selected, ignore_rules,
                    )
                    entries.append(self._build_dir_entry(
                        child.name, rel, phys, st, fc, bc, sfc, sbc,
                        json_mode, select_all, selected_list, legacy_selected,
                    ))
                elif child.is_file() and child.suffix.lower() in FORMATS:
                    entries.append(self._build_file_entry(
                        child.name, rel, child.suffix.lower(), st,
                        json_mode, select_all, selected_list, legacy_selected,
                        phys=phys,
                    ))

            breadcrumbs: list[dict[str, str]] = [{"name": self.config.get("library_name", "LibrarySync"), "path": ""}]
            if norm_path:
                acc: list[str] = []
                for part in norm_path.split("/"):
                    acc.append(part)
                    breadcrumbs.append({"name": part, "path": "/".join(acc)})

            overview = self.overview(device_id=did)
            return {
                "ok": True,
                "device_id": did,
                "path": norm_path,
                "breadcrumbs": breadcrumbs,
                "items": entries,
                "overview": overview,
            }

    def _build_dir_entry(
        self,
        name: str,
        rel: str,
        phys: Path,
        st: os.stat_result,
        fc: int,
        bc: int,
        sfc: int,
        sbc: int,
        json_mode: bool,
        select_all: bool,
        selected_list: list[str],
        legacy_selected: set[str],
        *,
        parent_dir: str | None = None,
    ) -> dict:
        if json_mode:
            direct_sel = (select_all and not _is_device_backup_rel(rel)) or self._path_matches(rel, selected_list)
            has_child_sel = any(s.startswith(rel + "/") for s in selected_list)
        else:
            top = rel.split("/", 1)[0]
            direct_sel = top in legacy_selected
            has_child_sel = False
        if direct_sel or (fc > 0 and sfc == fc):
            sync_state = "selected"
        elif has_child_sel or sfc > 0:
            sync_state = "partial"
        else:
            sync_state = "unselected"
        entry = {
            "name": name,
            "path": rel,
            "is_dir": True,
            "ext": "dir",
            "files": fc,
            "bytes": bc,
            "selected_files": sfc,
            "selected_bytes": sbc,
            "mtime": int(st.st_mtime),
            "sync_state": sync_state,
            "selected": sync_state != "unselected",
            "has_cover": True,
            "has_custom_cover": has_custom_folder_cover(phys, library_root=self.canonical),
            "cover_v": self.covers.cover_signature(phys, True),
            "is_device_backup": _is_device_backup_rel(rel),
            "previewable": False,
        }
        if parent_dir is not None:
            entry["parent_dir"] = parent_dir
        return entry

    def _build_file_entry(
        self,
        name: str,
        rel: str,
        ext: str,
        st: os.stat_result,
        json_mode: bool,
        select_all: bool,
        selected_list: list[str],
        legacy_selected: set[str],
        *,
        parent_dir: str | None = None,
        phys: Path | None = None,
    ) -> dict:
        sz = int(st.st_size)
        top = rel.split("/", 1)[0]
        is_sel = (
            ((select_all and not _is_device_backup_rel(rel)) or self._path_matches(rel, selected_list))
            if json_mode
            else (top in legacy_selected)
        )
        cover_v = self.covers.cover_signature(phys, False) if phys is not None else f"{st.st_mtime_ns:x}"
        entry = {
            "name": name,
            "path": rel,
            "is_dir": False,
            "ext": ext.lstrip("."),
            "files": 1,
            "bytes": sz,
            "selected_files": 1 if is_sel else 0,
            "selected_bytes": sz if is_sel else 0,
            "mtime": int(st.st_mtime),
            "sync_state": "selected" if is_sel else "unselected",
            "selected": is_sel,
            "has_cover": True,
            "has_custom_cover": False,
            "cover_v": cover_v,
            "is_device_backup": _is_device_backup_rel(rel),
            "is_notebook": ext.lower() in NOTEBOOK_EXTS,
            "previewable": ext.lower() in _PREVIEWABLE_EXTS,
        }
        if parent_dir is not None:
            entry["parent_dir"] = parent_dir
        return entry

    def search(
        self,
        query: str,
        rel_path: str = "",
        device_id: str | None = None,
        limit: int = SEARCH_MAX_RESULTS,
    ) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did, _ = self._resolve_device(device_id)
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            norm_scope = "" if not (rel_path or "").strip("/") else normalize_rel_path(rel_path)
            ignore_rules = self._ignore_rules()
            if norm_scope:
                if _is_ignored_rel(norm_scope, ignore_rules):
                    raise FileNotFoundError(f"Directory not found: {norm_scope}")
                start_dir = resolve_under_root(self.canonical, norm_scope)
                if not start_dir.is_dir():
                    raise ValueError(f"Not a directory: {norm_scope}")
            else:
                start_dir = self.canonical

            tokens = [tok for tok in (query or "").strip().casefold().split() if tok]
            if not tokens:
                return {
                    "ok": True,
                    "query": query,
                    "scope": norm_scope,
                    "device_id": did,
                    "items": [],
                    "truncated": False,
                }

            json_mode, select_all, selected_list = self._parse_selection(did)
            legacy_selected = set() if json_mode else self._legacy_symlink_selected()
            matches: list[dict] = []
            root_real = self.canonical.resolve(strict=True)
            start_prefix = f"{norm_scope}/" if norm_scope else ""

            def walk(directory: Path, prefix: str, parents: frozenset[Path]) -> tuple[int, int, int, int]:
                real_dir = directory.resolve(strict=True)
                if real_dir in parents:
                    raise ValueError("Circular symlink detected in library")
                next_parents = parents | {real_dir}
                f_count = b_count = sf_count = sb_count = 0
                try:
                    scandir_it = list(os.scandir(directory))
                except OSError:
                    return 0, 0, 0, 0
                for entry in scandir_it:
                    name = entry.name
                    if name.startswith(".") or name.endswith(".sdr"):
                        continue
                    rel = prefix + name
                    if any(ord(c) < 32 for c in rel) or "\\" in rel:
                        continue
                    if _is_ignored_rel(rel, ignore_rules):
                        continue
                    child = Path(entry.path)
                    try:
                        phys = child.resolve(strict=True)
                    except OSError:
                        continue
                    if not phys.is_relative_to(self.canonical):
                        continue
                    st = phys.stat()
                    parent_dir = rel.rsplit("/", 1)[0] if "/" in rel else ""
                    hay = rel.casefold()
                    is_match = all(tok in hay for tok in tokens)
                    if phys.is_dir():
                        cf, cb, csf, csb = walk(child, rel + "/", next_parents)
                        f_count += cf
                        b_count += cb
                        sf_count += csf
                        sb_count += csb
                        if is_match:
                            matches.append(self._build_dir_entry(
                                name, rel, phys, st, cf, cb, csf, csb,
                                json_mode, select_all, selected_list, legacy_selected,
                                parent_dir=parent_dir,
                            ))
                    elif phys.is_file():
                        ext = phys.suffix.lower()
                        if ext not in FORMATS:
                            continue
                        sz = int(st.st_size)
                        f_count += 1
                        b_count += sz
                        top_name = rel.split("/", 1)[0]
                        is_sel = (
                            (select_all or self._path_matches(rel, selected_list))
                            if json_mode
                            else (top_name in legacy_selected)
                        )
                        if is_sel:
                            sf_count += 1
                            sb_count += sz
                        if is_match:
                            matches.append(self._build_file_entry(
                                name, rel, ext, st,
                                json_mode, select_all, selected_list, legacy_selected,
                                parent_dir=parent_dir,
                                phys=phys,
                            ))
                return f_count, b_count, sf_count, sb_count

            walk(start_dir, start_prefix, frozenset({root_real}) if norm_scope else frozenset())
            matches.sort(key=lambda it: (0 if it["is_dir"] else 1, natural_sort_key(it["path"])))
            truncated = len(matches) > limit
            return {
                "ok": True,
                "query": query,
                "scope": norm_scope,
                "device_id": did,
                "items": matches[:limit],
                "truncated": truncated,
            }

    def _remove_with_expansion(self, current: list[str], target_rel: str) -> list[str]:
        items = list(current)
        changed = True
        while changed:
            changed = False
            next_items: list[str] = []
            for entry in items:
                if target_rel.startswith(entry + "/"):
                    children = self._list_dir_children(entry)
                    for ch in children:
                        if ch not in next_items:
                            next_items.append(ch)
                    changed = True
                else:
                    if entry not in next_items:
                        next_items.append(entry)
            items = next_items
        return [
            entry for entry in items
            if entry != target_rel and not entry.startswith(target_rel + "/")
        ]

    def _add_with_collapse(self, current: list[str], target_rel: str) -> list[str]:
        if any(target_rel == entry or target_rel.startswith(entry + "/") for entry in current):
            return list(current)
        items = [entry for entry in current if not entry.startswith(target_rel + "/")]
        items.append(target_rel)

        cur_target = target_rel
        while "/" in cur_target:
            parent = cur_target.rsplit("/", 1)[0]
            siblings = self._list_dir_children(parent)
            if not siblings:
                break
            item_set = set(items)
            if all(sib in item_set for sib in siblings):
                sib_set = set(siblings)
                items = [entry for entry in items if entry not in sib_set]
                if parent not in items:
                    items.append(parent)
                cur_target = parent
            else:
                break
        return items

    def update_selection(
        self,
        *,
        device_id: str | None = None,
        selected_paths: object = ...,
        action: str | None = None,
        path: str | None = None,
        paths: list[str] | None = None,
        selected: bool | None = None,
        force: bool = False,
    ) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did, dev = self._resolve_device(device_id)
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")

            json_mode, select_all, current_list = self._parse_selection(did)
            if not json_mode:
                current_list = sorted(self._legacy_symlink_selected())
            ignore_rules = self._ignore_rules()

            if selected_paths is not ...:
                if selected_paths is None:
                    normalized: list[str] | None = None
                elif selected_paths == ["*"]:
                    normalized = ["*"]
                elif isinstance(selected_paths, list):
                    normalized = []
                    seen: set[str] = set()
                    for raw in selected_paths:
                        norm = normalize_rel_path(raw)
                        if _is_ignored_rel(norm, ignore_rules):
                            raise ValueError(f"Path is ignored: {norm}")
                        resolve_under_root(self.canonical, norm)
                        if norm not in seen:
                            seen.add(norm)
                            normalized.append(norm)
                else:
                    raise ValueError("selected_paths must be null or a list of relative paths")
            elif action == "all":
                if (self.canonical / "Quaderni Kindle").exists():
                    normalized = [p for p in self._list_dir_children("") if not _is_device_backup_rel(p)]
                else:
                    normalized = None
            elif action == "clear":
                normalized = []
            elif action in ("toggle", "add", "remove"):
                target_list: list[str] = []
                if path is not None:
                    target_list.append(path)
                if paths:
                    target_list.extend(paths)
                if not target_list:
                    raise ValueError("Missing path or paths")

                norm_targets = []
                for t in target_list:
                    nt = normalize_rel_path(t)
                    should_add = (action == "add") or (action == "toggle" and bool(selected))
                    if should_add and _is_ignored_rel(nt, ignore_rules):
                        raise ValueError(f"Path is ignored: {nt}")
                    resolve_under_root(self.canonical, nt)
                    norm_targets.append(nt)

                working = self._list_dir_children("") if select_all else list(current_list)
                for nt in norm_targets:
                    should_add = (action == "add") or (action == "toggle" and bool(selected))
                    if should_add:
                        working = self._add_with_collapse(working, nt)
                    else:
                        working = self._remove_with_expansion(working, nt)
                normalized = working
            else:
                raise ValueError("Specify selected_paths or a valid selection action")

            had_selected_key = "selected_paths" in dev
            prev_selected = dev.get("selected_paths")
            prev_snapshot = self._snapshots.get(did)
            prev_entries = self._entries.get(did)
            prev_last_scan = self._last_scans.get(did)

            dev["selected_paths"] = normalized
            try:
                cand_snap = self.manifest(device_id=did, force=True, enforce_limit=False)
                total_bytes = int(cand_snap["total_bytes"])
                max_bytes = int(dev["max_bytes"])
                reserve_bytes = int(dev["reserve_bytes"])
                usable = _usable_bytes(max_bytes, reserve_bytes)

                if total_bytes > usable and not force:
                    raise QuotaExceededError(
                        f"Selection ({total_bytes} bytes) exceeds usable e-reader capacity ({usable} bytes after {reserve_bytes} reserve)",
                        total_bytes=total_bytes,
                        usable_bytes=usable,
                        max_bytes=max_bytes,
                        reserve_bytes=reserve_bytes,
                    )
                if total_bytes <= max_bytes:
                    self._snapshots[did] = cand_snap
                    self._last_scans[did] = time.monotonic()
                else:
                    self._snapshots.pop(did, None)
                    self._last_scans[did] = 0.0
                self._save_config()
            except Exception:
                if had_selected_key:
                    dev["selected_paths"] = prev_selected
                else:
                    dev.pop("selected_paths", None)
                if prev_snapshot is not None:
                    self._snapshots[did] = prev_snapshot
                else:
                    self._snapshots.pop(did, None)
                if prev_entries is not None:
                    self._entries[did] = prev_entries
                else:
                    self._entries.pop(did, None)
                if prev_last_scan is not None:
                    self._last_scans[did] = prev_last_scan
                else:
                    self._last_scans.pop(did, None)
                self._sync_default_mirrors()
                raise

            warning = None
            if cand_snap["total_bytes"] > _usable_bytes(int(dev["max_bytes"]), int(dev["reserve_bytes"])):
                warning = "Selection exceeds recommended usable capacity (including safety reserve)"

            res = self.overview(device_id=did)
            res["warning"] = warning
            res["selected_files"] = len(cand_snap["files"])
            res["selected_bytes"] = int(cand_snap["total_bytes"])
            return res

    def browse_server_fs(self, raw_path: str = "", *, show_hidden: bool = False) -> dict:
        """Safely list server directories so admins can pick library_dir from the Web UI."""
        with self.lock:
            self._maybe_reload_config()
            cur_lib = self.canonical
            in_container = (
                Path("/.dockerenv").exists()
                or Path("/run/.containerenv").exists()
                or bool(self._disk_path_values.get("library_dir"))
            )

        cleaned = (raw_path or "").strip()
        cand = Path(cleaned).expanduser() if cleaned else cur_lib
        try:
            cand = cand.resolve()
        except OSError:
            cand = cur_lib

        while cand != cand.parent and not (cand.exists() and cand.is_dir()):
            cand = cand.parent
        if not (cand.exists() and cand.is_dir()):
            cand = cur_lib if cur_lib.is_dir() else Path("/")

        dirs: list[dict] = []
        read_error: str | None = None
        try:
            with os.scandir(cand) as it:
                for entry in it:
                    name = entry.name
                    if not show_hidden and name.startswith("."):
                        continue
                    try:
                        if not entry.is_dir(follow_symlinks=True):
                            continue
                        readable = os.access(entry.path, os.R_OK | os.X_OK)
                    except OSError:
                        continue
                    dirs.append({
                        "name": name,
                        "path": str(Path(entry.path)),
                        "readable": readable,
                    })
        except OSError as exc:
            read_error = str(exc)

        dirs.sort(key=lambda d: natural_sort_key(d["name"]))

        shortcuts: list[dict] = []
        seen_paths: set[str] = set()

        def add_shortcut(kind: str, label: str, p: Path) -> None:
            try:
                rp = str(p.resolve())
            except OSError:
                rp = str(p)
            if rp in seen_paths or not Path(rp).is_dir():
                return
            seen_paths.add(rp)
            shortcuts.append({"kind": kind, "label": label, "path": rp})

        add_shortcut("library", "Library", cur_lib)
        add_shortcut("home", "Home", Path.home())
        add_shortcut("root", "/", Path("/"))
        if Path("/books").is_dir():
            add_shortcut("folder", "/books", Path("/books"))

        parent_str = str(cand.parent) if cand.parent != cand else None
        out = {
            "ok": True,
            "path": str(cand),
            "parent": parent_str,
            "current_library_dir": str(cur_lib),
            "in_container": in_container,
            "shortcuts": shortcuts,
            "dirs": dirs,
        }
        if read_error:
            out["error"] = read_error
        return out

    def update_settings(self, payload: dict, device_id: str | None = None) -> dict:
        with self.lock:
            self._maybe_reload_config()
            req_dev = device_id or payload.get("device_id") or payload.get("device")
            did, dev = self._resolve_device(str(req_dev) if req_dev is not None else None)

            new_lib_name = self.config.get("library_name", "LibrarySync")
            if "library_name" in payload and payload["library_name"] is not None:
                name = str(payload["library_name"]).strip()
                if not name or len(name) > 80:
                    raise ValueError("library_name must be 1-80 characters")
                new_lib_name = name

            new_dev = dict(dev)
            if "preset" in payload and payload["preset"] is not None:
                preset_id = str(payload["preset"]).strip()
                if preset_id not in DEVICE_PRESETS:
                    raise ValueError(f"Unknown device preset: {preset_id}")
                new_dev["preset"] = preset_id
                if preset_id != "custom" and "max_bytes" not in payload and "reserve_bytes" not in payload:
                    p = DEVICE_PRESETS[preset_id]
                    new_dev["max_bytes"] = int(p["max_bytes"])
                    new_dev["reserve_bytes"] = int(p["reserve_bytes"])
                    if "device_name" not in payload and "name" not in payload:
                        new_dev["name"] = str(p["device_name"])

            raw_dname = payload.get("device_name") if "device_name" in payload else payload.get("name")
            if raw_dname is not None:
                dname = str(raw_dname).strip()
                if not dname or len(dname) > 80:
                    raise ValueError("device_name must be 1-80 characters")
                new_dev["name"] = dname

            if "max_bytes" in payload and payload["max_bytes"] is not None:
                max_b = int(payload["max_bytes"])
                if max_b < 64 * 1024 * 1024 or max_b > 2048 * GiB:
                    raise ValueError("max_bytes out of valid range")
                new_dev["max_bytes"] = max_b

            if "reserve_bytes" in payload and payload["reserve_bytes"] is not None:
                res_b = int(payload["reserve_bytes"])
                if res_b < 0 or res_b >= int(new_dev["max_bytes"]):
                    raise ValueError("reserve_bytes must be >= 0 and less than max_bytes")
                new_dev["reserve_bytes"] = res_b

            if "parallel_downloads" in payload and payload["parallel_downloads"] is not None:
                par = int(payload["parallel_downloads"])
                if par < 1 or par > 8:
                    raise ValueError("parallel_downloads must be between 1 and 8")
                new_dev["parallel_downloads"] = par

            new_token: str | None = None
            if payload.get("rotate_token"):
                new_token = self._generate_unique_token()
                self.config["token"] = new_token

            new_ignore_paths = list(self.config.get("ignore_paths") or [])
            ignore_changed = False
            if "ignore_paths" in payload and payload["ignore_paths"] is not None:
                parsed_ignore = normalize_ignore_paths(payload["ignore_paths"])
                ignore_changed = parsed_ignore != new_ignore_paths
                new_ignore_paths = parsed_ignore

            library_dir_changed = False
            if "library_dir" in payload and payload["library_dir"] is not None:
                raw_dir = str(payload["library_dir"]).strip()
                if not raw_dir:
                    raise ValueError("library_dir cannot be empty")
                try:
                    cand_dir = Path(raw_dir).expanduser().resolve()
                except OSError as exc:
                    raise ValueError(f"Invalid library directory path: {raw_dir}") from exc
                if not cand_dir.exists() or not cand_dir.is_dir() or not os.access(cand_dir, os.R_OK | os.X_OK):
                    raise ValueError(f"Library directory does not exist or is not accessible: {cand_dir}")
                if cand_dir != self.canonical:
                    self.config["library_dir"] = str(cand_dir)
                    self._disk_path_values.pop("library_dir", None)
                    self.canonical = cand_dir
                    if not self.config.get("selection_dir"):
                        self.selection = cand_dir
                    # Prune per-device selected_paths that no longer exist under the new root
                    for d_id, d_cfg in (self.config.get("devices") or {}).items():
                        sel = d_cfg.get("selected_paths")
                        if isinstance(sel, list) and sel != ["*"]:
                            kept: list[str] = []
                            for rel_item in sel:
                                try:
                                    resolve_under_root(cand_dir, rel_item)
                                    kept.append(rel_item)
                                except (ValueError, OSError):
                                    pass
                            d_cfg["selected_paths"] = kept
                            if d_id == self.default_device_id:
                                self.config["selected_paths"] = list(kept)
                    if isinstance(self.config["devices"][did].get("selected_paths"), list):
                        new_dev["selected_paths"] = list(self.config["devices"][did]["selected_paths"])
                    self.covers = CoverCache(self.canonical, self.cache_dir, is_ignored=self.is_ignored_rel)
                    self._ignore_file_sig = self._read_ignore_sig()
                    self.entries = {}
                    self.snapshot = None
                    self.last_scan = 0.0
                    library_dir_changed = True

            new_nb_fmt = normalize_notebook_export_format(self.config.get("notebook_export_format"), allow_ask=True)
            if "notebook_export_format" in payload and payload["notebook_export_format"] is not None:
                cand_fmt = str(payload["notebook_export_format"]).strip().casefold()
                if cand_fmt not in NOTEBOOK_EXPORT_FORMATS:
                    raise ValueError(f"notebook_export_format must be one of: {', '.join(NOTEBOOK_EXPORT_FORMATS)}")
                new_nb_fmt = cand_fmt

            self.config["library_name"] = new_lib_name
            self.config["ignore_paths"] = new_ignore_paths
            self.config["notebook_export_format"] = new_nb_fmt
            self.config["devices"][did] = new_dev
            if ignore_changed or library_dir_changed:
                self._snapshots.clear()
                self._entries.clear()
                self._last_scans.clear()
                if ignore_changed:
                    self._prune_ignored_hashes()
            else:
                self._snapshots.pop(did, None)
                self._entries.pop(did, None)
                self._last_scans[did] = 0.0
            self._save_config()
            out = self.overview(device_id=did)
            if new_token is not None:
                out["new_token"] = new_token
            if library_dir_changed:
                out["library_dir_changed"] = True
            return out

    def _generate_unique_token(self) -> str:
        used = {str(self.config.get("token") or "")}
        for dev in self.config.get("devices", {}).values():
            if isinstance(dev.get("token"), str) and dev["token"]:
                used.add(dev["token"])
        while True:
            cand = secrets.token_hex(32)
            if cand not in used:
                return cand

    def _device_summary(self, did: str, dev: dict) -> dict:
        json_mode, select_all, selected_list = self._parse_selection(did)
        legacy_selected = set() if json_mode else self._legacy_symlink_selected()
        sel_files = sel_bytes = 0
        if self.canonical.is_dir():
            _, _, sel_files, sel_bytes = self._dir_stats(
                self.canonical, "", frozenset(),
                json_mode, select_all, selected_list, legacy_selected,
            )
        max_b = int(dev["max_bytes"])
        res_b = int(dev["reserve_bytes"])
        usable_b = _usable_bytes(max_b, res_b)
        tx = self.transfer_summary(device_id=did, sanitize=False)
        return {
            "id": did,
            "name": str(dev["name"]),
            "preset": str(dev["preset"]),
            "max_bytes": max_b,
            "reserve_bytes": res_b,
            "usable_bytes": usable_b,
            "parallel_downloads": int(dev.get("parallel_downloads") or 4),
            "selected_files": sel_files,
            "selected_bytes": sel_bytes,
            "is_default": did == self.default_device_id,
            "has_device_token": bool(dev.get("token")),
            "active_transfer": bool(tx.get("active")),
            "transfer": tx,
            "sidecars_count": len(self.list_sidecars(device_id=did)),
            "created_at": str(dev.get("created_at") or ""),
        }

    def list_devices(self) -> dict:
        with self.lock:
            self._maybe_reload_config()
            items = [
                self._device_summary(did, dev)
                for did, dev in self.config["devices"].items()
            ]
            return {
                "ok": True,
                "default_device_id": self.default_device_id,
                "devices": items,
            }

    def create_device(self, payload: dict) -> dict:
        with self.lock:
            self._maybe_reload_config()
            raw_name = payload.get("name") or payload.get("device_name") or ""
            name = str(raw_name).strip()
            if not name or len(name) > 80:
                raise ValueError("Device name must be 1-80 characters")

            preset_id = str(payload.get("preset") or "custom").strip()
            if preset_id not in DEVICE_PRESETS:
                raise ValueError(f"Unknown device preset: {preset_id}")
            preset_cfg = DEVICE_PRESETS[preset_id]

            max_b = int(payload["max_bytes"]) if payload.get("max_bytes") is not None else int(preset_cfg["max_bytes"])
            if max_b < 64 * 1024 * 1024 or max_b > 2048 * GiB:
                raise ValueError("max_bytes out of valid range")

            res_b = int(payload["reserve_bytes"]) if payload.get("reserve_bytes") is not None else int(preset_cfg["reserve_bytes"])
            if res_b < 0 or res_b >= max_b:
                raise ValueError("reserve_bytes must be >= 0 and less than max_bytes")

            par = int(payload["parallel_downloads"]) if payload.get("parallel_downloads") is not None else 4
            if par < 1 or par > 8:
                raise ValueError("parallel_downloads must be between 1 and 8")

            copy_from = payload.get("copy_selection_from")
            if copy_from:
                src_id, src_dev = self._resolve_device(str(copy_from))
                if self._uses_json_selection(src_id):
                    src_sel = src_dev.get("selected_paths")
                    selected_paths: list[str] | None = list(src_sel) if isinstance(src_sel, list) else src_sel
                else:
                    selected_paths = sorted(self._legacy_symlink_selected())
            else:
                selected_paths = []

            existing_ids = set(self.config["devices"].keys())
            new_id = _slugify_device_id(name, existing_ids)
            new_tok = self._generate_unique_token()
            new_dev = {
                "id": new_id,
                "name": name,
                "preset": preset_id,
                "max_bytes": max_b,
                "reserve_bytes": res_b,
                "parallel_downloads": par,
                "selected_paths": selected_paths,
                "token": new_tok,
                "created_at": _utc_now_iso(),
            }
            self.config["devices"][new_id] = new_dev
            self.transfer_state.setdefault("devices", {})[new_id] = {"active_streams": {}, "active_file": None}
            self._save_config()
            self._save_state()

            summary = self._device_summary(new_id, new_dev)
            return {
                "ok": True,
                "device": summary,
                "token": new_tok,
                "devices": self.list_devices()["devices"],
            }

    def delete_device(self, device_id: str) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did = (device_id or "").strip()
            if not did:
                raise ValueError("Missing device_id")
            if did not in self.config["devices"]:
                raise UnknownDeviceError(f"Unknown device: {did}")
            if did == self.default_device_id:
                raise ValueError("Cannot delete the default device")
            if len(self.config["devices"]) <= 1:
                raise DeviceConflictError("Cannot delete the last remaining device")

            del self.config["devices"][did]
            self._snapshots.pop(did, None)
            self._entries.pop(did, None)
            self._last_scans.pop(did, None)
            if isinstance(self.transfer_state.get("devices"), dict):
                self.transfer_state["devices"].pop(did, None)
            self._save_config()
            self._save_state()
            return {
                "ok": True,
                "deleted": did,
                "default_device_id": self.default_device_id,
                "devices": self.list_devices()["devices"],
            }

    def rotate_device_token(self, device_id: str) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did, dev = self._resolve_device(device_id)
            new_tok = self._generate_unique_token()
            dev["token"] = new_tok
            self._save_config()
            return {
                "ok": True,
                "device_id": did,
                "token": new_tok,
            }

    def record_manifest(self, client_ip: str, snap: dict, device_id: str | None = None) -> None:
        now = time.time()
        with self.lock:
            st = self._device_tx(device_id)
            total_files = len(snap["files"])
            prev_served = len(st.get("served_digests") or [])
            same_snap = st.get("snapshot_id") == snap["snapshot_id"]
            if not same_snap or (total_files > 0 and prev_served >= total_files):
                st["session_started_at"] = now
                st["served_digests"] = []
                st["served_bytes"] = 0
                st["bytes_sent"] = 0
                st["last_file"] = None
                st["active_file"] = None
                st["active_streams"] = {}
            st["client_ip"] = client_ip
            st["snapshot_id"] = snap["snapshot_id"]
            st["total_files"] = total_files
            st["total_bytes"] = snap["total_bytes"]
            st["last_manifest_at"] = now
            st["last_activity_at"] = now
            self._save_state()

    def record_file_start(
        self,
        client_ip: str,
        stream_id: str,
        digest: str,
        path: str,
        size: int,
        device_id: str | None = None,
    ) -> None:
        now = time.time()
        with self.lock:
            st = self._device_tx(device_id)
            if not st.get("session_started_at"):
                st["session_started_at"] = now
            streams = st.setdefault("active_streams", {})
            streams[stream_id] = {
                "path": path,
                "digest": digest,
                "size": size,
                "started_at": now,
            }
            st["client_ip"] = client_ip
            st["active_file"] = path
            st["last_activity_at"] = now
            self._save_state()

    def record_file_done(
        self,
        client_ip: str,
        stream_id: str,
        digest: str,
        path: str,
        size: int,
        sent_bytes: int,
        completed_full: bool,
        device_id: str | None = None,
    ) -> None:
        now = time.time()
        with self.lock:
            did = self._resolve_device_id(device_id)
            st = self._device_tx(did)
            streams = st.setdefault("active_streams", {})
            streams.pop(stream_id, None)
            st["bytes_sent"] = int(st.get("bytes_sent") or 0) + max(0, sent_bytes)
            if completed_full:
                served = list(st.get("served_digests") or [])
                if digest not in served:
                    served.append(digest)
                st["served_digests"] = served
                dev_entries = self._entries.get(did) or {}
                if dev_entries:
                    st["served_bytes"] = sum(dev_entries[d]["size"] for d in served if d in dev_entries)
                else:
                    st["served_bytes"] = int(st.get("served_bytes") or 0) + size
                st["last_file"] = path
                if total_files_hint := int(st.get("total_files") or 0):
                    if len(served) >= total_files_hint:
                        st["last_completed_snapshot_id"] = st.get("snapshot_id")
                        st["last_completed_at"] = now
            if streams:
                first = next(iter(streams.values()))
                st["active_file"] = first.get("path")
            else:
                st["active_file"] = None
            st["client_ip"] = client_ip
            st["last_activity_at"] = now
            self._save_state()

    def record_client_status(self, client_ip: str, payload: dict, device_id: str | None = None) -> None:
        now = time.time()
        with self.lock:
            st = self._device_tx(device_id)
            st["client_ip"] = client_ip
            st["last_activity_at"] = now
            state_name = str(payload.get("state") or "unknown")[:40]
            st["client_report"] = {
                "state": state_name,
                "completed_files": int(payload.get("completed_files") or 0),
                "total_files": int(payload.get("total_files") or 0),
                "completed_bytes": int(payload.get("completed_bytes") or 0),
                "total_bytes": int(payload.get("total_bytes") or 0),
                "current_path": str(payload.get("current_path") or "")[:240] or None,
                "speed_bps": int(payload.get("speed_bps") or 0),
                "message": str(payload.get("message") or "")[:240] or None,
                "updated_at": now,
            }
            if state_name == "complete":
                st["last_completed_snapshot_id"] = st.get("snapshot_id")
                st["last_completed_at"] = now
                st["active_streams"] = {}
                st["active_file"] = None
            elif state_name in ("cancelled", "error"):
                st["active_streams"] = {}
                st["active_file"] = None
            self._save_state()

    def transfer_summary(
        self,
        snap: dict | None = None,
        *,
        device_id: str | None = None,
        sanitize: bool = False,
    ) -> dict:
        with self.lock:
            did = self._resolve_device_id(device_id)
            st = self._device_tx(did)
            now = time.time()
            if snap is not None:
                total_files = len(snap["files"])
                total_bytes = int(snap["total_bytes"])
                snapshot_id = snap["snapshot_id"]
            else:
                total_files = int(st.get("total_files") or 0)
                total_bytes = int(st.get("total_bytes") or 0)
                snapshot_id = ""

            same_snap = bool(snapshot_id and st.get("snapshot_id") == snapshot_id)
            served_digests = st.get("served_digests") or []
            if snap is not None and same_snap:
                valid = {item["sha256"]: item["size"] for item in snap["files"]}
                done_digests = [d for d in served_digests if d in valid]
                done_files = len(done_digests)
                done_bytes = sum(valid[d] for d in done_digests)
            elif same_snap or snap is None:
                done_files = len(served_digests)
                done_bytes = int(st.get("served_bytes") or 0)
            else:
                done_files = 0
                done_bytes = 0

            last_act = float(st.get("last_activity_at") or 0)
            streams = st.get("active_streams") or {}
            active_files = [
                v["path"] for v in streams.values()
                if isinstance(v, dict) and v.get("path") and (now - float(v.get("started_at") or now)) < 300
            ]
            active_file = active_files[0] if active_files else (st.get("active_file") if (same_snap and (now - last_act) < 120) else None)
            pct = (done_bytes / total_bytes * 100.0) if total_bytes > 0 else (100.0 if done_files >= total_files and total_files > 0 else 0.0)

            if active_files:
                status = "downloading"
                label = f"Downloading ({len(active_files)} active stream{'s' if len(active_files) != 1 else ''})"
            elif total_files > 0 and done_files >= total_files:
                status = "completed"
                label = "Sync completed"
            elif done_files > 0 and (now - last_act) < 300:
                status = "in_progress"
                label = "Sync in progress"
            elif done_files > 0:
                status = "paused"
                label = "Partial / paused"
            else:
                status = "idle"
                label = "Idle"

            speed_bps = 0.0
            speed_str = None
            eta_str = None
            sess_start = float(st.get("session_started_at") or 0)
            bytes_moved = max(done_bytes, int(st.get("bytes_sent") or 0) if same_snap else done_bytes)
            rem_bytes = max(0, total_bytes - done_bytes)
            if bytes_moved > 0 and sess_start > 0 and last_act > sess_start + 1:
                elapsed = max(1.0, last_act - sess_start)
                speed_bps = bytes_moved / elapsed
                if speed_bps > 512:
                    speed_str = _fmt_speed(speed_bps)
                    if rem_bytes > 0:
                        eta_str = _fmt_duration(rem_bytes / speed_bps)

            client_report = st.get("client_report")
            fresh_report = isinstance(client_report, dict) and (now - float(client_report.get("updated_at") or 0)) < 120
            client_completed_snap = bool(
                snapshot_id
                and st.get("last_completed_snapshot_id") == snapshot_id
                and float(st.get("last_completed_at") or 0) >= float(st.get("last_manifest_at") or 0)
            )
            if client_completed_snap and not active_files:
                done_files = total_files
                done_bytes = total_bytes
                pct = 100.0 if total_files > 0 or total_bytes > 0 else 0.0
                status = "completed"
                label = "Sync completed"
            elif fresh_report:
                rep_state = str(client_report.get("state") or "")
                if int(client_report.get("total_files") or 0) > 0 and rep_state in ("preflight", "backup-notes", "downloading"):
                    rep_done = int(client_report.get("completed_files") or 0)
                    rep_bytes = int(client_report.get("completed_bytes") or 0)
                    if rep_done > done_files:
                        done_files = min(total_files or rep_done, rep_done)
                    if rep_bytes > done_bytes:
                        done_bytes = min(total_bytes or rep_bytes, rep_bytes)
                    if total_bytes > 0:
                        pct = done_bytes / total_bytes * 100.0
                if client_report.get("speed_bps"):
                    speed_bps = float(client_report["speed_bps"])
                    speed_str = _fmt_speed(speed_bps)
                    if rem_bytes > 0 and speed_bps > 512:
                        eta_str = _fmt_duration(max(0, total_bytes - done_bytes) / speed_bps)
                if not active_file and client_report.get("current_path"):
                    active_file = client_report.get("current_path")
                if rep_state in ("downloading", "preflight", "backup-notes") and status in ("idle", "paused", "in_progress"):
                    status = rep_state
                    label = f"Client: {rep_state}"
                elif rep_state == "error" and not active_files:
                    status = "error"
                    label = client_report.get("message") or "Sync error"
            if not fresh_report:
                client_report = None

            out = {
                "active": bool(active_files or (client_report and client_report.get("state") in ("preflight", "backup-notes", "downloading"))),
                "status": status,
                "label": label,
                "done_files": done_files,
                "total_files": total_files,
                "done_bytes": done_bytes,
                "total_bytes": total_bytes,
                "pct": round(pct, 1),
                "speed_bps": int(speed_bps),
                "speed_str": speed_str,
                "eta_str": eta_str,
                "last_activity_at": last_act or None,
                "last_completed_at": st.get("last_completed_at") or None,
            }
            if not sanitize:
                out["active_file"] = active_file
                out["active_files"] = active_files
                out["last_file"] = st.get("last_file") if same_snap else None
                out["client_report"] = client_report
            return out

    def overview(self, device_id: str | None = None) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did, dev = self._resolve_device(device_id)
            json_mode, select_all, selected_list = self._parse_selection(did)
            legacy_selected = set() if json_mode else self._legacy_symlink_selected()

            total_files = total_bytes = sel_files = sel_bytes = 0
            if self.canonical.is_dir():
                total_files, total_bytes, sel_files, sel_bytes = self._dir_stats(
                    self.canonical, "", frozenset(),
                    json_mode, select_all, selected_list, legacy_selected,
                )

            try:
                snap = self.manifest(device_id=did, force=False, enforce_limit=False)
            except ValueError:
                snap = None

            max_bytes = int(dev["max_bytes"])
            reserve_bytes = int(dev["reserve_bytes"])
            usable_bytes = _usable_bytes(max_bytes, reserve_bytes)
            sidecars = self.list_sidecars(device_id=did)
            gokapi_info = resolve_gokapi_settings(self.config, self.config_path)

            return {
                "ok": True,
                "version": __version__,
                "device_id": did,
                "is_default": did == self.default_device_id,
                "has_device_token": bool(dev.get("token")),
                "gokapi_enabled": bool(gokapi_info.get("enabled")),
                "gokapi_url": str(gokapi_info.get("public_url") or ""),
                "library_name": self.config.get("library_name", "LibrarySync"),
                "device_name": str(dev["name"]),
                "preset": str(dev["preset"]),
                "presets": DEVICE_PRESETS,
                "library_dir": str(self.canonical),
                "max_bytes": max_bytes,
                "reserve_bytes": reserve_bytes,
                "usable_bytes": usable_bytes,
                "parallel_downloads": int(dev.get("parallel_downloads") or 4),
                "selection_mode": "json" if json_mode else "symlink",
                "selected_all": select_all if json_mode else False,
                "selected_paths": dev.get("selected_paths") if json_mode else sorted(legacy_selected),
                "ignore_paths": list(self.config.get("ignore_paths") or []),
                "notebook_export_format": normalize_notebook_export_format(self.config.get("notebook_export_format"), allow_ask=True),
                "total_library_files": total_files,
                "total_library_bytes": total_bytes,
                "selected_files": sel_files,
                "selected_bytes": sel_bytes,
                "over_usable": sel_bytes > usable_bytes,
                "over_max": sel_bytes > max_bytes,
                "sidecars_count": len(sidecars),
                "transfer": self.transfer_summary(snap, device_id=did, sanitize=False),
            }

    def health_payload(self) -> dict:
        with self.lock:
            self._maybe_reload_config()
            snap = None
            try:
                snap = self.manifest(device_id=self.default_device_id, force=False, enforce_limit=False)
            except ValueError:
                snap = None
            selected_files = len(snap["files"]) if snap else 0
            selected_bytes = int(snap["total_bytes"]) if snap else 0
            return {
                "ok": True,
                "status": "ok",
                "library_name": self.config.get("library_name", "LibrarySync"),
                "version": __version__,
                "devices_count": len(self.config.get("devices", {})),
                "selected_files": selected_files,
                "selected_bytes": selected_bytes,
                "transfer": self.transfer_summary(snap, device_id=self.default_device_id, sanitize=True),
            }

    def pairing_info(
        self,
        request_host: str | None = None,
        device_id: str | None = None,
        request_scheme: str | None = None,
    ) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did, dev = self._resolve_device(device_id)
            urls = resolve_urls(self.config, request_host=request_host, request_scheme=request_scheme)
            parallel = int(dev.get("parallel_downloads") or 4)
            dev_tok = dev.get("token")
            if isinstance(dev_tok, str) and dev_tok:
                token = dev_tok
                scope = "device_sync_only"
            else:
                token = str(self.config["token"])
                scope = "master"
            lib_id = self._device_library_id(did)
            return {
                "ok": True,
                "device_id": did,
                "device_name": str(dev["name"]),
                "scope": scope,
                "urls": urls,
                "pairing_code": build_pairing_code(urls, token, parallel=parallel),
                "client_config": {
                    "version": 1,
                    "library_id": lib_id,
                    "base_urls": urls,
                    "token": token,
                    "max_bytes": int(dev["max_bytes"]),
                    "reserve_bytes": int(dev["reserve_bytes"]),
                    "parallel_downloads": max(1, min(4, parallel)),
                },
            }

    def backup_sidecars(self, body, length: int, device_id: str | None = None) -> dict:
        with self.lock:
            did = self._resolve_device_id(device_id)
            target_dir = self._sidecars_dir_for(did)
        target_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(prefix=".incoming-", dir=target_dir)
        temp = Path(name)
        try:
            with os.fdopen(fd, "wb") as out:
                remaining = length
                digest = hashlib.sha256()
                while remaining:
                    block = body.read(min(1024 * 1024, remaining))
                    if not block:
                        raise ValueError("Incomplete sidecar backup upload")
                    out.write(block)
                    digest.update(block)
                    remaining -= len(block)
                out.flush()
                os.fsync(out.fileno())
            count = 0
            total = 0
            with tarfile.open(temp, "r:*") as archive:
                for member in archive:
                    path = PurePosixPath(member.name)
                    if path.is_absolute() or ".." in path.parts or not (member.isdir() or member.isfile()):
                        raise ValueError("Unsafe path or entry type in sidecar backup")
                    if member.isfile():
                        if not any(part.endswith(".sdr") for part in path.parts[:-1]):
                            raise ValueError("Sidecar backup only accepts files inside .sdr folders")
                        count += 1
                        total += member.size
                        if count > 10000 or total > SIDECAR_LIMIT:
                            raise ValueError("Sidecar backup exceeds size or file count limit")
            if not count:
                return {"ok": True, "device_id": did, "stored": False, "files": 0, "sha256": digest.hexdigest()}
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            target = target_dir / f"sidecars-{stamp}-{time.time_ns()}.tar"
            os.chmod(temp, 0o600)
            os.replace(temp, target)

            all_archives = self._sidecar_files(did)
            for old in all_archives[20:]:
                old.unlink(missing_ok=True)

            with self.lock:
                st = self._device_tx(did)
                st["last_sidecar_at"] = time.time()
                st["last_sidecar_files"] = count
                self._save_state()

            return {
                "ok": True,
                "device_id": did,
                "stored": True,
                "files": count,
                "name": target.name,
                "sha256": digest.hexdigest(),
            }
        finally:
            temp.unlink(missing_ok=True)

    def _sidecar_files(self, device_id: str | None = None) -> list[Path]:
        target_dir = self._sidecars_dir_for(device_id)
        if not target_dir.is_dir():
            return []
        files = [
            p for p in target_dir.iterdir()
            if p.is_file() and (p.name.startswith("sidecars-") or p.name.startswith("kindle-sidecars-")) and p.suffix == ".tar"
        ]
        files.sort(key=lambda p: p.name, reverse=True)
        return files

    def list_sidecars(self, device_id: str | None = None) -> list[dict]:
        with self.lock:
            did = self._resolve_device_id(device_id)
            files = self._sidecar_files(did)
        out: list[dict] = []
        for p in files:
            try:
                st = p.stat()
                out.append({
                    "name": p.name,
                    "size": int(st.st_size),
                    "mtime": int(st.st_mtime),
                })
            except OSError:
                continue
        return out

    def resolve_sidecar(self, name: str, device_id: str | None = None) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.tar", name):
            raise ValueError("Invalid sidecar archive name")
        with self.lock:
            target_dir = self._sidecars_dir_for(device_id)
        target = (target_dir / name).resolve(strict=True)
        if not target.is_relative_to(target_dir) or not target.is_file():
            raise ValueError("Sidecar archive not found")
        return target

    def _resolve_dir(self, rel_dir: str) -> tuple[str, Path]:
        if not self.canonical.is_dir():
            raise ValueError("Library directory is unavailable")
        cleaned = (rel_dir or "").strip().strip("/")
        if not cleaned:
            return "", self.canonical.resolve(strict=True)
        norm = normalize_rel_path(cleaned)
        if _is_ignored_rel(norm, self._ignore_rules()):
            raise ValueError(f"Path is ignored: {norm}")
        target = resolve_under_root(self.canonical, norm)
        phys = target.resolve(strict=True)
        if not phys.is_dir():
            raise ValueError(f"Not a directory: {norm}")
        return norm, phys

    def create_folder(self, rel_dir: str, name: str, *, device_id: str | None = None) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did = self._resolve_device_id(device_id)
            norm_parent, parent_phys = self._resolve_dir(rel_dir)
            clean_name = _validate_single_name(name)
            rel_new = f"{norm_parent}/{clean_name}" if norm_parent else clean_name
            if _is_ignored_rel(rel_new, self._ignore_rules()):
                raise ValueError(f"Target path is ignored: {rel_new}")
            dest = parent_phys / clean_name
            if dest.exists() or dest.is_symlink():
                raise ValueError(f"Already exists: {clean_name}")
            dest.mkdir(parents=False, exist_ok=False)
            self._snapshots.clear()
            self._last_scans.clear()
            self.snapshot = None
            self.last_scan = 0.0
            return {"ok": True, "path": rel_new, "overview": self.overview(device_id=did)}

    def move_item(self, src_rel: str, dst_dir_rel: str, *, device_id: str | None = None) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did = self._resolve_device_id(device_id)
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            ignore_rules = self._ignore_rules()
            norm_src = normalize_rel_path(src_rel)
            if _is_ignored_rel(norm_src, ignore_rules):
                raise ValueError(f"Source path is ignored: {norm_src}")
            src_path = resolve_under_root(self.canonical, norm_src)
            src_phys = src_path.resolve(strict=True)
            norm_dst_dir, dst_dir_phys = self._resolve_dir(dst_dir_rel)

            if src_phys.is_dir() and (norm_dst_dir == norm_src or norm_dst_dir.startswith(norm_src + "/")):
                raise ValueError("Cannot move a folder into itself")

            dst_path = dst_dir_phys / src_path.name
            dst_rel = f"{norm_dst_dir}/{src_path.name}" if norm_dst_dir else src_path.name
            if _is_ignored_rel(dst_rel, ignore_rules):
                raise ValueError(f"Destination path is ignored: {dst_rel}")
            if dst_rel == norm_src:
                raise ValueError("Source and destination are the same")
            if dst_path.exists() or dst_path.is_symlink():
                raise ValueError(f"Target already exists: {dst_rel}")

            # Snapshot pre-move ancestor coverage per device before mutating filesystem
            per_dev_state: dict[str, tuple[bool, bool, list[str], bool]] = {}
            for dev_id in self.config["devices"]:
                jmode, sel_all, cur_list = self._parse_selection(dev_id)
                covered = (
                    jmode
                    and not sel_all
                    and any(norm_src.startswith(sel + "/") for sel in cur_list)
                )
                per_dev_state[dev_id] = (jmode, sel_all, cur_list, covered)

            try:
                src_path.rename(dst_path)
            except OSError:
                shutil.move(str(src_path), str(dst_path))

            dst_phys = dst_path.resolve(strict=True)
            old_prefix = str(src_phys) + "/"
            new_prefix = str(dst_phys) + "/"
            new_hashes: dict[str, dict] = {}
            for k, v in self.hashes.items():
                if k == str(src_phys):
                    new_hashes[str(dst_phys)] = v
                elif k.startswith(old_prefix):
                    new_hashes[new_prefix + k[len(old_prefix):]] = v
                else:
                    new_hashes[k] = v
            self.hashes = new_hashes
            atomic_json(self.index_path, self.hashes)

            any_updated = False
            for dev_id, (jmode, sel_all, cur_list, covered) in per_dev_state.items():
                if jmode and not sel_all:
                    rewritten: list[str] = []
                    for entry in cur_list:
                        if entry == norm_src:
                            rewritten.append(dst_rel)
                        elif entry.startswith(norm_src + "/"):
                            rewritten.append(dst_rel + entry[len(norm_src):])
                        else:
                            rewritten.append(entry)
                    updated: list[str] = []
                    for entry in rewritten:
                        updated = self._add_with_collapse(updated, entry)
                    if covered:
                        updated = self._add_with_collapse(updated, dst_rel)
                    self.config["devices"][dev_id]["selected_paths"] = updated
                    any_updated = True

            if any_updated:
                self._save_config()

            self._invalidate_cover_and_ancestors(norm_src)
            self._invalidate_cover_and_ancestors(dst_rel)
            self._snapshots.clear()
            self._last_scans.clear()
            self.snapshot = None
            self.last_scan = 0.0
            return {"ok": True, "src": norm_src, "dst": dst_rel, "overview": self.overview(device_id=did)}

    def rename_item(self, src_rel: str, new_name: str, *, device_id: str | None = None) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did = self._resolve_device_id(device_id)
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            ignore_rules = self._ignore_rules()
            norm_src = normalize_rel_path(src_rel)
            if _is_ignored_rel(norm_src, ignore_rules):
                raise ValueError(f"Source path is ignored: {norm_src}")
            src_path = resolve_under_root(self.canonical, norm_src)
            src_phys = src_path.resolve(strict=True)
            clean_new = _validate_single_name(new_name)
            parent_rel = norm_src.rsplit("/", 1)[0] if "/" in norm_src else ""
            dst_rel = f"{parent_rel}/{clean_new}" if parent_rel else clean_new
            if _is_ignored_rel(dst_rel, ignore_rules):
                raise ValueError(f"Destination path is ignored: {dst_rel}")
            if dst_rel == norm_src:
                raise ValueError("New name is identical to the current name")
            dst_path = src_path.parent / clean_new
            if dst_path.exists() or dst_path.is_symlink():
                raise ValueError(f"Target already exists: {dst_rel}")

            per_dev_state: dict[str, tuple[bool, bool, list[str], bool]] = {}
            for dev_id in self.config["devices"]:
                jmode, sel_all, cur_list = self._parse_selection(dev_id)
                covered = (
                    jmode
                    and not sel_all
                    and any(norm_src.startswith(sel + "/") for sel in cur_list)
                )
                per_dev_state[dev_id] = (jmode, sel_all, cur_list, covered)

            try:
                src_path.rename(dst_path)
            except OSError:
                shutil.move(str(src_path), str(dst_path))

            dst_phys = dst_path.resolve(strict=True)
            old_prefix = str(src_phys) + "/"
            new_prefix = str(dst_phys) + "/"
            new_hashes: dict[str, dict] = {}
            for k, v in self.hashes.items():
                if k == str(src_phys):
                    new_hashes[str(dst_phys)] = v
                elif k.startswith(old_prefix):
                    new_hashes[new_prefix + k[len(old_prefix):]] = v
                else:
                    new_hashes[k] = v
            self.hashes = new_hashes
            atomic_json(self.index_path, self.hashes)

            any_updated = False
            for dev_id, (jmode, sel_all, cur_list, covered) in per_dev_state.items():
                if jmode and not sel_all:
                    rewritten: list[str] = []
                    for entry in cur_list:
                        if entry == norm_src:
                            rewritten.append(dst_rel)
                        elif entry.startswith(norm_src + "/"):
                            rewritten.append(dst_rel + entry[len(norm_src):])
                        else:
                            rewritten.append(entry)
                    updated: list[str] = []
                    for entry in rewritten:
                        updated = self._add_with_collapse(updated, entry)
                    if covered:
                        updated = self._add_with_collapse(updated, dst_rel)
                    self.config["devices"][dev_id]["selected_paths"] = updated
                    any_updated = True

            if any_updated:
                self._save_config()

            self._invalidate_cover_and_ancestors(norm_src)
            self._invalidate_cover_and_ancestors(dst_rel)
            self._snapshots.clear()
            self._last_scans.clear()
            self.snapshot = None
            self.last_scan = 0.0
            return {"ok": True, "src": norm_src, "dst": dst_rel, "overview": self.overview(device_id=did)}

    def delete_item(self, rel_path: str, *, device_id: str | None = None) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did = self._resolve_device_id(device_id)
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            norm_target = normalize_rel_path(rel_path)
            if _is_ignored_rel(norm_target, self._ignore_rules()):
                raise ValueError(f"Path is ignored: {norm_target}")
            target = resolve_under_root(self.canonical, norm_target)
            phys = target.resolve(strict=True)
            if phys == self.canonical:
                raise ValueError("Cannot delete library root")

            # Expand selections while children still exist on disk before unlinking
            any_updated = False
            for dev_id, dev in self.config["devices"].items():
                jmode, sel_all, cur_list = self._parse_selection(dev_id)
                if not jmode:
                    continue
                if sel_all:
                    working = self._list_dir_children("")
                    dev["selected_paths"] = self._remove_with_expansion(working, norm_target)
                    any_updated = True
                else:
                    updated = self._remove_with_expansion(list(cur_list), norm_target)
                    if updated != cur_list:
                        dev["selected_paths"] = updated
                        any_updated = True

            if phys.is_dir():
                shutil.rmtree(phys)
            else:
                phys.unlink()

            old_prefix = str(phys) + "/"
            new_hashes = {
                k: v for k, v in self.hashes.items()
                if k != str(phys) and not k.startswith(old_prefix)
            }
            if len(new_hashes) != len(self.hashes):
                self.hashes = new_hashes
                atomic_json(self.index_path, self.hashes)

            if any_updated:
                self._save_config()

            self._invalidate_cover_and_ancestors(norm_target)
            self._snapshots.clear()
            self._last_scans.clear()
            self.snapshot = None
            self.last_scan = 0.0
            return {"ok": True, "deleted": norm_target, "overview": self.overview(device_id=did)}

    def move_items(self, srcs: list[str], dst_dir_rel: str, *, device_id: str | None = None) -> dict:
        if not isinstance(srcs, list) or not srcs:
            raise ValueError("Missing source paths")
        with self.lock:
            self._maybe_reload_config()
            did = self._resolve_device_id(device_id)
            norm_dst_dir, _ = self._resolve_dir(dst_dir_rel)
            unique_srcs = list(dict.fromkeys(normalize_rel_path(s) for s in srcs))
            # Filter out children whose parent is also in unique_srcs
            filtered: list[str] = []
            for s in sorted(unique_srcs, key=lambda p: (p.count("/"), p)):
                if not any(s.startswith(p + "/") for p in filtered):
                    filtered.append(s)
            moved: list[dict[str, str]] = []
            for src in filtered:
                res = self.move_item(src, norm_dst_dir, device_id=did)
                moved.append({"src": res["src"], "dst": res["dst"]})
            return {"ok": True, "moved": moved, "dst_dir": norm_dst_dir, "overview": self.overview(device_id=did)}

    def delete_items(self, paths: list[str], *, device_id: str | None = None) -> dict:
        if not isinstance(paths, list) or not paths:
            raise ValueError("Missing paths to delete")
        with self.lock:
            self._maybe_reload_config()
            did = self._resolve_device_id(device_id)
            unique = list(dict.fromkeys(normalize_rel_path(p) for p in paths))
            filtered: list[str] = []
            for s in sorted(unique, key=lambda p: (p.count("/"), p)):
                if not any(s.startswith(p + "/") for p in filtered):
                    filtered.append(s)
            deleted: list[str] = []
            for rel in filtered:
                self.delete_item(rel, device_id=did)
                deleted.append(rel)
            return {"ok": True, "deleted": deleted, "overview": self.overview(device_id=did)}

    def share_items(
        self,
        paths: list[str],
        *,
        days: int = 14,
        downloads: int = 0,
        password: str = "",
        name: str = "",
    ) -> dict:
        if not isinstance(paths, list) or not paths:
            raise ValueError("Select at least one item to share")
        with self.lock:
            self._maybe_reload_config()
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            unique = list(dict.fromkeys(normalize_rel_path(p) for p in paths))
            filtered: list[str] = []
            for s in sorted(unique, key=lambda p: (p.count("/"), p)):
                if not any(s.startswith(p + "/") for p in filtered):
                    filtered.append(s)
            resolved: list[tuple[str, Path]] = []
            for rel in filtered:
                norm, _, phys = self._resolve_library_target(rel, require_file=False)
                resolved.append((norm, phys))
            cfg_snapshot = dict(self.config)
            cfg_path = self.config_path
            canon = self.canonical
        return share_paths_via_gokapi(
            resolved,
            canon,
            cfg_snapshot,
            cfg_path,
            days=days,
            downloads=downloads,
            password=password,
            archive_name=name,
            is_ignored=self.is_ignored_rel,
        )

    def _ensure_upload_target_dir(self, rel_dir: str, clean_name: str) -> tuple[str, Path, str]:
        norm_dir = "" if not (rel_dir or "").strip("/") else normalize_rel_path(rel_dir)
        rel_dest = f"{norm_dir}/{clean_name}" if norm_dir else clean_name
        if _is_ignored_rel(rel_dest, self._ignore_rules()):
            raise ValueError(f"Upload target path is ignored: {rel_dest}")
        if not self.canonical.is_dir():
            raise ValueError("Library directory is unavailable")
        cur_dir = self.canonical
        if norm_dir:
            for seg in norm_dir.split("/"):
                _validate_single_name(seg)
                cur_dir = cur_dir / seg
                if cur_dir.is_symlink():
                    raise ValueError("Upload target contains a symlink")
                if cur_dir.exists() and not cur_dir.is_dir():
                    raise ValueError("Upload target path conflicts with a file")
            cur_dir.mkdir(parents=True, exist_ok=True)
        _, target_dir = self._resolve_dir(norm_dir)
        return norm_dir, target_dir, rel_dest

    def finalize_uploaded_temp(
        self,
        rel_dir: str,
        filename: str,
        temp_path: Path,
        written: int,
        digest: str,
        *,
        auto_sync: bool = False,
        device_id: str | None = None,
    ) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did = self._resolve_device_id(device_id)
            clean_name = _validate_single_name(filename)
            norm_dir, target_dir, rel_dest = self._ensure_upload_target_dir(rel_dir, clean_name)
            dest = target_dir / clean_name
            if dest.is_symlink() or dest.is_dir():
                raise ValueError("Invalid upload target")
            os.chmod(temp_path, 0o644)
            try:
                os.replace(temp_path, dest)
            except OSError:
                shutil.move(str(temp_path), str(dest))

            phys = dest.resolve(strict=True)
            self.hashes[str(phys)] = {"fingerprint": fingerprint(phys), "sha256": digest}
            atomic_json(self.index_path, self.hashes)
            self._snapshots.clear()
            self._last_scans.clear()
            self.snapshot = None
            self.last_scan = 0.0

            auto_synced = False
            warning = None
            if auto_sync:
                json_mode, select_all, _ = self._parse_selection(did)
                if json_mode and select_all:
                    auto_synced = True
                elif json_mode:
                    try:
                        sel_res = self.update_selection(device_id=did, action="add", path=rel_dest)
                        auto_synced = True
                        warning = sel_res.get("warning")
                    except QuotaExceededError as exc:
                        warning = str(exc)

            return {
                "ok": True,
                "device_id": did,
                "path": rel_dest,
                "bytes": written,
                "sha256": digest,
                "auto_synced": auto_synced,
                "warning": warning,
                "overview": self.overview(device_id=did),
            }

    def save_upload_stream(
        self,
        rel_dir: str,
        filename: str,
        body,
        length: int,
        *,
        auto_sync: bool = False,
        device_id: str | None = None,
    ) -> dict:
        with self.lock:
            self._maybe_reload_config()
            did = self._resolve_device_id(device_id)
            clean_name = _validate_single_name(filename)
            norm_dir, target_dir, rel_dest = self._ensure_upload_target_dir(rel_dir, clean_name)
            dest_check = target_dir / clean_name
            if dest_check.is_symlink() or dest_check.is_dir():
                raise ValueError("Invalid upload target")

        fd, tmp_name = tempfile.mkstemp(prefix=".upload-", suffix=".tmp", dir=target_dir)
        temp = Path(tmp_name)
        try:
            written = 0
            digest = hashlib.sha256()
            with os.fdopen(fd, "wb") as out:
                remaining = length
                while remaining > 0:
                    block = body.read(min(1024 * 1024, remaining))
                    if not block:
                        raise ValueError("Incomplete upload payload")
                    out.write(block)
                    digest.update(block)
                    written += len(block)
                    remaining -= len(block)
                out.flush()
                os.fsync(out.fileno())
            return self.finalize_uploaded_temp(
                rel_dir, filename, temp, written, digest.hexdigest(), auto_sync=auto_sync, device_id=did,
            )
        finally:
            temp.unlink(missing_ok=True)

    def preview_info(self, rel_path: str) -> dict:
        with self.lock:
            self._maybe_reload_config()
            norm_path, target, phys = self._resolve_library_target(rel_path, require_file=True)
        ext = phys.suffix.lower()
        name = target.name
        if ext in NOTEBOOK_EXTS:
            pages = get_notebook_page_count(phys)
            return {
                "ok": True,
                "kind": "pdf",
                "is_notebook": True,
                "pages": pages,
                "name": name,
                "path": norm_path,
                "stream_url": f"/api/ui/notebook/export?path={quote(norm_path)}&format=pdf&download=0",
            }
        if ext in (".cbz", ".cbr"):
            pages = list_comic_pages(phys)
            return {"ok": True, "kind": "comic", "name": name, "path": norm_path, "pages": len(pages)}
        if ext == ".pdf":
            return {"ok": True, "kind": "pdf", "name": name, "path": norm_path}
        if ext in IMAGE_EXTS:
            return {"ok": True, "kind": "image", "name": name, "path": norm_path}
        if ext == ".txt":
            with phys.open("rb") as fp:
                raw = fp.read(128 * 1024)
            text = raw.decode("utf-8", errors="replace")
            return {
                "ok": True,
                "kind": "text",
                "name": name,
                "path": norm_path,
                "text": text,
                "truncated": phys.stat().st_size > 128 * 1024,
            }
        if ext == ".epub":
            meta = _extract_epub_preview(phys)
            return {"ok": True, "kind": "epub", "name": name, "path": norm_path, **meta}
        return {"ok": True, "kind": "download", "name": name, "path": norm_path}

    def export_notebook(self, rel_path: str, fmt: str = "pdf") -> tuple[bytes, str, str, str]:
        """Export a .scribe or .xopp notebook to pdf, xopp, or png_zip with disk caching."""
        with self.lock:
            self._maybe_reload_config()
            norm_path, target, phys = self._resolve_library_target(rel_path, require_file=True)
        ext = phys.suffix.lower()
        if ext not in NOTEBOOK_EXTS:
            raise ValueError(f"Not a supported notebook file: {norm_path}")
        norm_fmt = normalize_notebook_export_format(fmt, allow_ask=False)
        st = phys.stat()
        key_src = f"nb_v1|{norm_path}|{st.st_mtime_ns}|{st.st_size}|{norm_fmt}".encode("utf-8")
        digest = hashlib.sha256(key_src).hexdigest()
        etag = f'"{digest[:20]}"'

        cache_subdir = self.cache_dir / "notebooks"
        cache_subdir.mkdir(parents=True, exist_ok=True)
        cache_file = cache_subdir / f"{digest}.{norm_fmt}"

        meta_map = {
            "pdf": ("application/pdf", f"{target.stem}.pdf"),
            "xopp": ("application/x-xopp", f"{target.stem}.xopp"),
            "png_zip": ("application/zip", f"{target.stem}_pages.zip"),
        }
        ctype, filename = meta_map[norm_fmt]

        if cache_file.is_file():
            try:
                return cache_file.read_bytes(), ctype, filename, etag
            except OSError:
                pass

        if norm_fmt == "pdf":
            data = export_notebook_pdf(phys)
        elif norm_fmt == "xopp":
            data = export_notebook_xopp(phys)
        else:
            data = export_notebook_png_zip(phys)

        try:
            tmp = cache_subdir / f".{digest}.{norm_fmt}.tmp"
            tmp.write_bytes(data)
            tmp.replace(cache_file)
        except OSError:
            pass
        return data, ctype, filename, etag

    def preview_epub_chapter(self, rel_path: str, chapter_idx: int) -> dict:
        import zipfile
        with self.lock:
            self._maybe_reload_config()
            _, _, phys = self._resolve_library_target(rel_path, require_file=True)
        if phys.suffix.lower() != ".epub":
            raise ValueError("Not an EPUB file")
        parsed = _parse_epub_book(phys)
        spine: list[dict[str, str]] = parsed["spine"]
        if chapter_idx < 0 or chapter_idx >= len(spine):
            raise FileNotFoundError("Chapter not found")
        entry = spine[chapter_idx]
        with zipfile.ZipFile(phys, "r") as zf:
            info = zf.getinfo(entry["href"])
            if info.file_size > MAX_EPUB_CHAPTER_BYTES:
                raise ValueError("Chapter exceeds maximum readable size")
            with zf.open(info, "r") as fp:
                raw = fp.read(MAX_EPUB_CHAPTER_BYTES + 1)
            if len(raw) > MAX_EPUB_CHAPTER_BYTES:
                raise ValueError("Chapter exceeds maximum readable size")
        sanitized = _sanitize_epub_html(raw.decode("utf-8", errors="replace"))
        return {
            "ok": True,
            "kind": "epub",
            "chapter": chapter_idx,
            "chapter_count": len(spine),
            "title": entry["title"],
            "html": sanitized,
        }

    def folder_tree(self, device_id: str | None = None, max_depth: int = 2) -> dict:
        """Return a 2-level folder hierarchy with sync state & size metrics for quick sync toggles."""
        with self.lock:
            self._maybe_reload_config()
            did, _ = self._resolve_device(device_id)
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            ignore_rules = self._ignore_rules()
            json_mode, select_all, selected_list = self._parse_selection(did)
            legacy_selected = set() if json_mode else self._legacy_symlink_selected()
            root_real = self.canonical.resolve(strict=True)

            def walk_folders(directory: Path, prefix: str, depth: int) -> list[dict]:
                out: list[dict] = []
                try:
                    children = sorted(directory.iterdir(), key=lambda p: natural_sort_key(p.name))
                except OSError:
                    return out
                for child in children:
                    if child.name.startswith(".") or child.name.endswith(".sdr"):
                        continue
                    if any(ord(c) < 32 for c in child.name) or "\\" in child.name:
                        continue
                    if not child.is_dir():
                        continue
                    rel = prefix + child.name
                    if _is_ignored_rel(rel, ignore_rules):
                        continue
                    try:
                        phys = child.resolve(strict=True)
                    except OSError:
                        continue
                    if not phys.is_relative_to(self.canonical):
                        continue
                    fc, bc, sfc, sbc = self._dir_stats(
                        child, rel + "/", frozenset({root_real}),
                        json_mode, select_all, selected_list, legacy_selected, ignore_rules,
                    )
                    if json_mode:
                        direct_sel = (select_all and not _is_device_backup_rel(rel)) or self._path_matches(rel, selected_list)
                        has_child_sel = any(s.startswith(rel + "/") for s in selected_list)
                    else:
                        top = rel.split("/", 1)[0]
                        direct_sel = top in legacy_selected
                        has_child_sel = False
                    if direct_sel or (fc > 0 and sfc == fc):
                        sync_state = "selected"
                    elif has_child_sel or sfc > 0:
                        sync_state = "partial"
                    else:
                        sync_state = "unselected"
                    node = {
                        "name": child.name,
                        "path": rel,
                        "files": fc,
                        "bytes": bc,
                        "selected_files": sfc,
                        "selected_bytes": sbc,
                        "sync_state": sync_state,
                        "is_device_backup": _is_device_backup_rel(rel),
                        "children": walk_folders(child, rel + "/", depth + 1) if (depth < max_depth and not _is_device_backup_rel(rel)) else [],
                    }
                    out.append(node)
                return out

            nodes = walk_folders(self.canonical, "", 1)
            return {
                "ok": True,
                "device_id": did,
                "folders": nodes,
                "overview": self.overview(device_id=did),
            }


def _detect_cover_ext(data: bytes) -> str | None:
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _extract_multipart_cover(raw_body: bytes, boundary: bytes) -> bytes:
    marker = b"--" + boundary
    pos = raw_body.find(marker)
    if pos == -1:
        raise ValueError("Malformed multipart upload")
    fallback_data: bytes | None = None
    while pos != -1:
        pos += len(marker)
        if raw_body[pos:pos + 2] == b"--":
            break
        if raw_body[pos:pos + 2] == b"\r\n":
            pos += 2
        elif raw_body[pos:pos + 1] == b"\n":
            pos += 1
        else:
            raise ValueError("Malformed multipart part delimiter")
        next_pos = raw_body.find(b"\n" + marker, pos)
        if next_pos == -1:
            raise ValueError("Unterminated multipart part")
        part_end = next_pos - 1 if next_pos > pos and raw_body[next_pos - 1:next_pos] == b"\r" else next_pos
        part = raw_body[pos:part_end]
        hdr_end = part.find(b"\r\n\r\n")
        sep_len = 4
        if hdr_end == -1:
            hdr_end = part.find(b"\n\n")
            sep_len = 2
        if hdr_end == -1:
            raise ValueError("Malformed multipart part headers")
        raw_headers = part[:hdr_end].decode("utf-8", errors="replace")
        body = part[hdr_end + sep_len:]
        part_name = ""
        part_filename: str | None = None
        for line in raw_headers.splitlines():
            if line.lower().startswith("content-disposition:"):
                nm = re.search(r'name="([^"]*)"', line)
                if nm:
                    part_name = nm.group(1)
                fn = re.search(r'filename="([^"]*)"', line)
                if fn:
                    part_filename = fn.group(1)
        if part_name == "file" and (part_filename is not None or body):
            return body
        if part_filename is not None and fallback_data is None:
            fallback_data = body
        pos = next_pos + 1
    if fallback_data is not None:
        return fallback_data
    raise ValueError("Missing cover image file part")


def _read_cover_upload_bytes(rfile, length: int, content_type: str) -> bytes:
    raw = bytearray()
    remaining = length
    while remaining > 0:
        chunk = rfile.read(min(65536, remaining))
        if not chunk:
            raise ValueError("Incomplete cover upload payload")
        raw.extend(chunk)
        remaining -= len(chunk)
    data = bytes(raw)
    base_ctype = (content_type or "").split(";", 1)[0].strip().lower()
    if base_ctype == "multipart/form-data":
        boundary = _parse_multipart_boundary(content_type)
        return _extract_multipart_cover(data, boundary)
    if base_ctype in ("image/jpeg", "image/jpg", "image/png", "image/webp"):
        return data
    raise ValueError("Unsupported Content-Type for cover upload")


def _validate_single_name(raw: object) -> str:
    if not isinstance(raw, str):
        raise ValueError("Name must be a string")
    cleaned = raw.strip()
    if (
        not cleaned
        or cleaned in (".", "..")
        or "/" in cleaned
        or "\\" in cleaned
        or any(ord(c) < 32 for c in cleaned)
        or cleaned.startswith(".")
        or cleaned.endswith(".sdr")
    ):
        raise ValueError(f"Invalid name: {raw!r}")
    return cleaned


def _parse_multipart_boundary(content_type: str) -> bytes:
    match = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type, flags=re.IGNORECASE)
    if not match:
        raise ValueError("Missing multipart boundary")
    raw = (match.group(1) or match.group(2)).strip()
    if not raw:
        raise ValueError("Empty multipart boundary")
    return raw.encode("latin-1")


def _extract_multipart_upload(rfile, total_length: int, boundary: bytes, scratch_dir: Path) -> tuple[dict[str, str], str, Path, int, str]:
    """Stream multipart/form-data upload into a temp file in scratch_dir."""
    first_marker = b"--" + boundary
    delim = b"\r\n--" + boundary
    remaining = total_length
    buf = bytearray()

    def fill_buf(min_bytes: int) -> None:
        nonlocal remaining
        while len(buf) < min_bytes and remaining > 0:
            chunk = rfile.read(min(65536, remaining))
            if not chunk:
                raise ValueError("Incomplete multipart upload")
            remaining -= len(chunk)
            buf.extend(chunk)

    fill_buf(len(first_marker) + 2)
    start_idx = buf.find(first_marker)
    while start_idx == -1:
        if len(buf) > 65536 or remaining == 0:
            raise ValueError("Malformed multipart upload")
        fill_buf(len(buf) + 4096)
        start_idx = buf.find(first_marker)
    del buf[:start_idx]

    fields: dict[str, str] = {}
    upload_filename: str | None = None
    written = 0
    digest = hashlib.sha256()
    fd, tmp_name = tempfile.mkstemp(prefix=".upload-", suffix=".tmp", dir=scratch_dir)
    temp_path = Path(tmp_name)
    file_written = False

    try:
        os.close(fd)
        while True:
            fill_buf(len(first_marker) + 2)
            if not buf.startswith(first_marker):
                raise ValueError("Malformed multipart boundary")
            del buf[:len(first_marker)]
            fill_buf(2)
            if buf[:2] == b"--":
                break
            if buf[:2] == b"\r\n":
                del buf[:2]
            elif buf[:1] == b"\n":
                del buf[:1]
            else:
                raise ValueError("Malformed multipart part delimiter")

            while True:
                hdr_end = buf.find(b"\r\n\r\n")
                if hdr_end != -1:
                    break
                if len(buf) > 65536 or remaining == 0:
                    raise ValueError("Malformed multipart part headers")
                fill_buf(len(buf) + 4096)

            raw_headers = bytes(buf[:hdr_end]).decode("utf-8", errors="replace")
            del buf[:hdr_end + 4]

            part_name = ""
            part_filename: str | None = None
            for line in raw_headers.split("\r\n"):
                if line.lower().startswith("content-disposition:"):
                    nm = re.search(r'name="([^"]*)"', line)
                    if nm:
                        part_name = nm.group(1)
                    fn = re.search(r'filename="([^"]*)"', line)
                    if fn:
                        part_filename = fn.group(1)

            if part_filename is not None:
                if file_written:
                    raise ValueError("Multiple file parts are not supported in a single upload")
                upload_filename = _validate_single_name(part_filename)
                file_written = True
                with temp_path.open("wb") as out:
                    while True:
                        fill_buf(len(delim) + 1)
                        idx = buf.find(delim)
                        if idx != -1:
                            if idx > 0:
                                chunk = bytes(buf[:idx])
                                out.write(chunk)
                                digest.update(chunk)
                                written += len(chunk)
                            del buf[:idx + 2]
                            break
                        safe = len(buf) - len(delim)
                        if safe > 0:
                            chunk = bytes(buf[:safe])
                            out.write(chunk)
                            digest.update(chunk)
                            written += len(chunk)
                            del buf[:safe]
                        elif remaining == 0:
                            raise ValueError("Unterminated multipart file part")
                    out.flush()
                    os.fsync(out.fileno())
            else:
                field_buf = bytearray()
                while True:
                    fill_buf(len(delim) + 1)
                    idx = buf.find(delim)
                    if idx != -1:
                        if len(field_buf) + idx > 65536:
                            raise ValueError("Multipart form field too large")
                        field_buf.extend(buf[:idx])
                        del buf[:idx + 2]
                        break
                    safe = len(buf) - len(delim)
                    if safe > 0:
                        if len(field_buf) + safe > 65536:
                            raise ValueError("Multipart form field too large")
                        field_buf.extend(buf[:safe])
                        del buf[:safe]
                    elif remaining == 0:
                        raise ValueError("Unterminated multipart form field")
                if part_name:
                    fields[part_name] = bytes(field_buf).decode("utf-8", errors="replace")

        while remaining > 0:
            drain = rfile.read(min(65536, remaining))
            if not drain:
                break
            remaining -= len(drain)

        if not file_written or upload_filename is None:
            raise ValueError("Missing file part in multipart upload")
        return fields, upload_filename, temp_path, written, digest.hexdigest()
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def _etag_matches(header_val: str | None, etag: str) -> bool:
    if not header_val:
        return False
    target = etag.strip()
    if target.startswith("W/"):
        target = target[2:].strip()
    for part in header_val.split(","):
        cand = part.strip()
        if cand == "*":
            return True
        if cand.startswith("W/"):
            cand = cand[2:].strip()
        if cand == target:
            return True
    return False


def _split_device_v1_path(path: str) -> tuple[str | None, str]:
    match = re.fullmatch(r"/d/([a-z0-9][a-z0-9_-]{0,47})(/v1/.*|/manifest\.json)", path)
    if match:
        return match.group(1), match.group(2)
    return None, path


class FastHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


_ThreadingHTTPServer = FastHTTPServer


def make_handler(library: Library):
    static_cache: dict[str, tuple[bytes, str, str, str]] = {}
    asset_versions: dict[str, str] = {}
    for fname, ctype in _STATIC_WHITELIST.items():
        raw_bytes = load_frontend_bytes(fname)
        ver = hashlib.sha256(raw_bytes).hexdigest()[:10]
        etag = f'"{ver}"'
        static_cache[fname] = (raw_bytes, ctype, etag, ver)
        asset_versions[fname] = ver

    raw_html = load_frontend_bytes("index.html").decode("utf-8")
    for fname, ver in asset_versions.items():
        raw_html = raw_html.replace(f"/static/{fname}", f"/static/{fname}?v={ver}")
    web_ui_bytes = raw_html.encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = f"LibrarySyncServer/{__version__}"

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            if os.environ.get("LIBRARYSYNC_QUIET") == "1":
                return
            super().log_message(format, *args)

        def _wants_gzip(self) -> bool:
            raw = self.headers.get("Accept-Encoding", "")
            for part in raw.lower().split(","):
                tok = part.strip()
                if tok == "gzip" or tok.startswith("gzip;"):
                    if "q=0" in tok and not re.search(r"q=0\.[1-9]", tok):
                        return False
                    return True
            return False

        def send_not_modified(self, etag: str, *, extra_headers: dict[str, str] | None = None) -> None:
            try:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("X-Content-Type-Options", "nosniff")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def send_bytes(
            self,
            code: int,
            content_type: str,
            body: bytes,
            *,
            extra_headers: dict[str, str] | None = None,
            compress: bool = False,
        ) -> None:
            out_body = body
            is_gzip = False
            if compress and len(out_body) >= _GZIP_MIN_BYTES and self._wants_gzip():
                out_body = gzip.compress(out_body, compresslevel=6)
                is_gzip = True
            try:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(out_body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                if is_gzip:
                    self.send_header("Content-Encoding", "gzip")
                    self.send_header("Vary", "Accept-Encoding")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(out_body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def json_response(
            self,
            code: int,
            data: dict,
            *,
            extra_headers: dict[str, str] | None = None,
            compress: bool = False,
        ) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            hdrs = {"Cache-Control": "no-store"}
            if extra_headers:
                hdrs.update(extra_headers)
            self.send_bytes(
                code,
                "application/json; charset=utf-8",
                body,
                extra_headers=hdrs,
                compress=compress,
            )

        def html_response(self, code: int, html_bytes: bytes) -> None:
            self.send_bytes(
                code,
                "text/html; charset=utf-8",
                html_bytes,
                extra_headers={
                    "Cache-Control": "no-store",
                    "Referrer-Policy": "no-referrer",
                },
                compress=True,
            )

        def read_json_body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ValueError("Invalid Content-Length") from exc
            if length <= 0 or length > MAX_JSON_BODY:
                raise ValueError("Invalid JSON request body size")
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object")
            return data

        def _require_auth(self) -> tuple[str, str | None] | None:
            auth = library.authenticate_bearer(self.headers.get("Authorization"))
            if auth is None:
                self.json_response(401, {"error": "Authentication required"})
                return None
            return auth

        def _require_admin(self) -> bool:
            auth = self._require_auth()
            if auth is None:
                return False
            if auth[0] != "master":
                self.json_response(403, {"ok": False, "error": "Device sync token cannot access Web UI admin routes"})
                return False
            return True

        def _resolve_v1_device(
            self,
            auth: tuple[str, str | None],
            path_dev: str | None,
            qs: dict[str, list[str]],
        ) -> str | None:
            q_dev = (qs.get("device") or [None])[0]
            if path_dev and q_dev and path_dev != q_dev:
                self.json_response(400, {"error": "Conflicting device parameters"})
                return None
            requested = path_dev or q_dev
            auth_kind, auth_dev = auth
            if auth_kind == "device":
                if requested and requested != auth_dev:
                    self.json_response(403, {"ok": False, "error": "Device token cannot access another device"})
                    return None
                return auth_dev
            return requested or library.default_device_id

        def stream_file(
            self,
            phys: Path,
            size: int,
            *,
            content_type: str,
            etag: str | None = None,
            disposition: str | None = None,
            track_digest: str | None = None,
            track_path: str | None = None,
            expected_fp: list[int] | None = None,
            device_id: str | None = None,
        ) -> None:
            start = 0
            end = max(0, size - 1)
            requested = self.headers.get("Range")
            if requested:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", requested.strip())
                if not match or size == 0 or int(match[1]) >= size or (match[2] and int(match[2]) < int(match[1])):
                    try:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return
                start = int(match[1])
                end = min(int(match[2]), size - 1) if match[2] else size - 1

            length = 0 if size == 0 else max(0, end - start + 1)
            with phys.open("rb") as source:
                if expected_fp is not None and fingerprint(phys) != expected_fp:
                    raise ValueError("File changed during transfer")
                try:
                    self.send_response(206 if (requested and size > 0) else 200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(length))
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    if etag:
                        self.send_header("ETag", etag)
                    if disposition:
                        self.send_header("Content-Disposition", disposition)
                    if requested and size > 0:
                        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.end_headers()
                except (BrokenPipeError, ConnectionResetError):
                    return

                if self.command == "HEAD" or length == 0:
                    return

                stream_id = secrets.token_hex(8)
                sent = 0
                if track_digest and track_path:
                    library.record_file_start(
                        self.client_address[0], stream_id, track_digest, track_path, size, device_id=device_id,
                    )
                try:
                    source.seek(start)
                    remaining = length
                    while remaining > 0:
                        block = source.read(min(1024 * 1024, remaining))
                        if not block:
                            break
                        self.wfile.write(block)
                        sent += len(block)
                        remaining -= len(block)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    if track_digest and track_path:
                        completed_full = (sent == length) and (end == max(0, size - 1))
                        library.record_file_done(
                            self.client_address[0],
                            stream_id,
                            track_digest,
                            track_path,
                            size,
                            sent,
                            completed_full,
                            device_id=device_id,
                        )

        def do_HEAD(self) -> None:
            self.do_GET()

        def do_GET(self) -> None:
            route = urlsplit(self.path)
            path = route.path

            # Public endpoints (no auth, zero secrets)
            if path in ("/", "/ui") and not route.query:
                self.html_response(200, web_ui_bytes)
                return
            if path.startswith("/static/"):
                fname = path[len("/static/"):]
                asset = static_cache.get(fname)
                if asset is None:
                    self.json_response(404, {"error": "Not found"})
                    return
                raw_bytes, ctype, etag, ver = asset
                qs_static = parse_qs(route.query, keep_blank_values=True)
                has_matching_v = (qs_static.get("v") or [""])[0] == ver
                cc_hdr = "public, max-age=31536000, immutable" if has_matching_v else "public, max-age=0, must-revalidate"
                if _etag_matches(self.headers.get("If-None-Match"), etag):
                    self.send_not_modified(etag, extra_headers={"Cache-Control": cc_hdr})
                    return
                self.send_bytes(
                    200,
                    ctype,
                    raw_bytes,
                    extra_headers={
                        "ETag": etag,
                        "Cache-Control": cc_hdr,
                    },
                    compress=True,
                )
                return
            if path == "/health" and not route.query:
                self.json_response(200, library.health_payload())
                return

            auth = self._require_auth()
            if auth is None:
                return

            qs = parse_qs(route.query, keep_blank_values=True)
            path_dev, v1_path = _split_device_v1_path(path)

            try:
                if path.startswith("/api/ui/"):
                    if auth[0] != "master":
                        self.json_response(403, {"ok": False, "error": "Device sync token cannot access Web UI admin routes"})
                        return
                    dev_param = (qs.get("device") or [None])[0]

                    if path == "/api/ui/devices":
                        self.json_response(200, library.list_devices(), compress=True)
                    elif path == "/api/ui/overview":
                        self.json_response(200, library.overview(device_id=dev_param), compress=True)
                    elif path == "/api/ui/browse":
                        rel = (qs.get("path") or [""])[0]
                        self.json_response(200, library.browse(rel, device_id=dev_param), compress=True)
                    elif path == "/api/ui/fs/browse":
                        raw = (qs.get("path") or [""])[0]
                        show_hidden = (qs.get("hidden") or ["0"])[0] in ("1", "true", "yes")
                        self.json_response(200, library.browse_server_fs(raw, show_hidden=show_hidden), compress=True)
                    elif path == "/api/ui/tree":
                        self.json_response(200, library.folder_tree(device_id=dev_param), compress=True)
                    elif path == "/api/ui/search":
                        q = (qs.get("q") or [""])[0]
                        rel = (qs.get("path") or [""])[0]
                        self.json_response(200, library.search(q, rel, device_id=dev_param), compress=True)
                    elif path == "/api/ui/cover":
                        rel = (qs.get("path") or [""])[0]
                        body, mime, etag = library.get_cover(rel)
                        has_v = bool((qs.get("v") or [""])[0])
                        cov_cc = "private, max-age=31536000, immutable" if has_v else "private, no-cache, must-revalidate"
                        if _etag_matches(self.headers.get("If-None-Match"), etag):
                            self.send_not_modified(etag, extra_headers={"Cache-Control": cov_cc})
                            return
                        self.send_bytes(
                            200,
                            mime,
                            body,
                            extra_headers={
                                "ETag": etag,
                                "Cache-Control": cov_cc,
                            },
                        )
                    elif path == "/api/ui/file":
                        rel = (qs.get("path") or [""])[0]
                        download = (qs.get("download") or ["0"])[0] == "1"
                        _, target, phys = library.resolve_file_target(rel)
                        ext = phys.suffix.lower()
                        ctype = _CONTENT_TYPES.get(ext) or mimetypes.guess_type(phys.name)[0] or "application/octet-stream"
                        disp_type = "attachment" if download else "inline"
                        safe_name = quote(target.name)
                        self.stream_file(
                            phys,
                            int(phys.stat().st_size),
                            content_type=ctype,
                            disposition=f"{disp_type}; filename*=UTF-8''{safe_name}",
                        )
                    elif path == "/api/ui/notebook/export":
                        rel = (qs.get("path") or [""])[0]
                        fmt = (qs.get("format") or ["pdf"])[0]
                        download = (qs.get("download") or ["1"])[0] == "1"
                        data, ctype, fname, etag = library.export_notebook(rel, fmt=fmt)
                        if not download and _etag_matches(self.headers.get("If-None-Match"), etag):
                            self.send_not_modified(etag, extra_headers={"Cache-Control": "private, max-age=300"})
                            return
                        disp_type = "attachment" if download else "inline"
                        safe_name = quote(fname)
                        self.send_bytes(
                            200,
                            ctype,
                            data,
                            extra_headers={
                                "ETag": etag,
                                "Cache-Control": "private, max-age=300",
                                "Content-Disposition": f"{disp_type}; filename*=UTF-8''{safe_name}",
                            },
                        )
                    elif path == "/api/ui/preview":
                        rel = (qs.get("path") or [""])[0]
                        if (qs.get("info") or ["0"])[0] == "1":
                            self.json_response(200, library.preview_info(rel), compress=True)
                            return
                        if "chapter" in qs:
                            chapter_idx = int((qs.get("chapter") or ["0"])[0])
                            self.json_response(200, library.preview_epub_chapter(rel, chapter_idx), compress=True)
                            return
                        page_raw = (qs.get("page") or ["0"])[0]
                        page_idx = int(page_raw)
                        res = library.preview_comic_page(rel, page_idx)
                        if res is None:
                            self.json_response(404, {"error": "Preview page not found"})
                            return
                        img_bytes, mime, total_pages = res
                        self.send_bytes(
                            200,
                            mime,
                            img_bytes,
                            extra_headers={
                                "Cache-Control": "private, max-age=300",
                                "X-Total-Pages": str(total_pages),
                            },
                        )
                    elif path == "/api/ui/sidecars":
                        self.json_response(200, {"ok": True, "sidecars": library.list_sidecars(device_id=dev_param)})
                    elif path == "/api/ui/sidecar":
                        raw_name = (qs.get("name") or qs.get("path") or [""])[0]
                        target = library.resolve_sidecar(raw_name, device_id=dev_param)
                        self.stream_file(
                            target,
                            int(target.stat().st_size),
                            content_type="application/x-tar",
                            disposition=f'attachment; filename="{target.name}"',
                        )
                    elif path == "/api/ui/pairing":
                        req_host = self.headers.get("Host")
                        req_scheme = self.headers.get("X-Scheme") or self.headers.get("X-Forwarded-Proto")
                        self.json_response(200, library.pairing_info(request_host=req_host, request_scheme=req_scheme, device_id=dev_param))
                    else:
                        self.json_response(404, {"error": "Not found"})
                    return

                # KOReader /v1/* routes (and optional /d/<id>/v1/*)
                if v1_path in ("/v1/manifest", "/manifest.json"):
                    if set(qs.keys()) - {"device"}:
                        self.json_response(400, {"error": "Query parameters are not allowed"})
                        return
                    target_dev = self._resolve_v1_device(auth, path_dev, qs)
                    if target_dev is None:
                        return
                    snap = library.manifest(device_id=target_dev)
                    etag = f'"{snap["snapshot_id"]}"'
                    if _etag_matches(self.headers.get("If-None-Match"), etag):
                        self.send_not_modified(etag, extra_headers={"Cache-Control": "no-store"})
                        return
                    if self.command != "HEAD":
                        library.record_manifest(self.client_address[0], snap, device_id=target_dev)
                    self.json_response(200, snap, extra_headers={"ETag": etag}, compress=True)

                elif re.fullmatch(r"/v1/files/[0-9a-f]{64}", v1_path):
                    if set(qs.keys()) - {"device"}:
                        self.json_response(400, {"error": "Query parameters are not allowed"})
                        return
                    target_dev = self._resolve_v1_device(auth, path_dev, qs)
                    if target_dev is None:
                        return
                    digest = v1_path.rsplit("/", 1)[1]
                    entry = library.file(digest, device_id=target_dev)
                    if entry is None:
                        self.json_response(404, {"error": "File not in selection"})
                        return
                    self.stream_file(
                        entry["physical"],
                        int(entry["size"]),
                        content_type="application/octet-stream",
                        etag=f'"{digest}"',
                        track_digest=digest,
                        track_path=entry.get("path") or digest[:12],
                        expected_fp=entry["fingerprint"],
                        device_id=target_dev,
                    )

                elif v1_path == "/v1/sidecars":
                    target_dev = self._resolve_v1_device(auth, path_dev, qs)
                    if target_dev is None:
                        return
                    self.json_response(200, {"ok": True, "sidecars": library.list_sidecars(device_id=target_dev)})

                elif v1_path == "/v1/sidecars/download":
                    target_dev = self._resolve_v1_device(auth, path_dev, qs)
                    if target_dev is None:
                        return
                    raw_name = (qs.get("name") or qs.get("path") or [""])[0]
                    target = library.resolve_sidecar(raw_name, device_id=target_dev)
                    self.stream_file(
                        target,
                        int(target.stat().st_size),
                        content_type="application/x-tar",
                        disposition=f'attachment; filename="{target.name}"',
                    )

                else:
                    self.json_response(404, {"error": "Not found"})

            except UnknownDeviceError as exc:
                self.json_response(404, {"ok": False, "error": str(exc)})
            except (ValueError, FileNotFoundError) as exc:
                msg = str(exc)
                code = 404 if "not found" in msg.lower() else 409 if "changed" in msg.lower() or "exceeds" in msg.lower() else 400
                self.json_response(code, {"error": msg})
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_DELETE(self) -> None:
            auth = self._require_auth()
            if auth is None:
                return
            route = urlsplit(self.path)
            path = route.path
            if path.startswith("/api/ui/") and auth[0] != "master":
                self.json_response(403, {"ok": False, "error": "Device sync token cannot access Web UI admin routes"})
                return
            qs = parse_qs(route.query, keep_blank_values=True)
            try:
                if path == "/api/ui/devices":
                    dev_id = (qs.get("device") or qs.get("device_id") or [""])[0]
                    self.json_response(200, library.delete_device(dev_id))
                elif path == "/api/ui/cover":
                    rel = (qs.get("path") or [""])[0]
                    self.json_response(200, library.delete_folder_cover(rel))
                else:
                    self.json_response(404, {"error": "Not found"})
            except UnknownDeviceError as exc:
                self.json_response(404, {"ok": False, "error": str(exc)})
            except DeviceConflictError as exc:
                self.json_response(409, {"ok": False, "error": str(exc)})
            except (ValueError, FileNotFoundError) as exc:
                msg = str(exc)
                code = 404 if "not found" in msg.lower() else 400
                self.json_response(code, {"ok": False, "error": msg})
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self) -> None:
            auth = self._require_auth()
            if auth is None:
                return

            route = urlsplit(self.path)
            path = route.path
            qs = parse_qs(route.query, keep_blank_values=True)
            path_dev, v1_path = _split_device_v1_path(path)

            try:
                if path.startswith("/api/ui/"):
                    if auth[0] != "master":
                        self.json_response(403, {"ok": False, "error": "Device sync token cannot access Web UI admin routes"})
                        return
                    dev_query = (qs.get("device") or [None])[0]

                    if path == "/api/ui/devices":
                        payload = self.read_json_body()
                        self.json_response(200, library.create_device(payload))

                    elif path == "/api/ui/devices/delete":
                        payload = self.read_json_body()
                        dev_id = str(payload.get("device_id") or payload.get("device") or dev_query or "")
                        self.json_response(200, library.delete_device(dev_id))

                    elif path == "/api/ui/devices/rotate-token":
                        payload = self.read_json_body()
                        dev_id = str(payload.get("device_id") or payload.get("device") or dev_query or "")
                        self.json_response(200, library.rotate_device_token(dev_id))

                    elif path in ("/api/ui/select", "/api/ui/selection"):
                        payload = self.read_json_body()
                        dev_id = payload.get("device_id") or payload.get("device") or dev_query
                        res = library.update_selection(
                            device_id=str(dev_id) if dev_id is not None else None,
                            selected_paths=payload["selected_paths"] if "selected_paths" in payload else ...,
                            action=payload.get("action"),
                            path=payload.get("path"),
                            paths=payload.get("paths"),
                            selected=payload.get("selected"),
                            force=bool(payload.get("force")),
                        )
                        self.json_response(200, res)

                    elif path == "/api/ui/settings":
                        payload = self.read_json_body()
                        self.json_response(200, library.update_settings(payload, device_id=dev_query))

                    elif path == "/api/ui/mkdir":
                        payload = self.read_json_body()
                        dev_id = payload.get("device_id") or payload.get("device") or dev_query
                        res = library.create_folder(
                            str(payload.get("path") or ""),
                            str(payload.get("name") or ""),
                            device_id=str(dev_id) if dev_id is not None else None,
                        )
                        self.json_response(200, res)

                    elif path == "/api/ui/move":
                        payload = self.read_json_body()
                        dev_id = payload.get("device_id") or payload.get("device") or dev_query
                        res = library.move_item(
                            str(payload.get("src") or ""),
                            str(payload.get("dst_dir") or ""),
                            device_id=str(dev_id) if dev_id is not None else None,
                        )
                        self.json_response(200, res)

                    elif path == "/api/ui/rename":
                        payload = self.read_json_body()
                        dev_id = payload.get("device_id") or payload.get("device") or dev_query
                        res = library.rename_item(
                            str(payload.get("src") or ""),
                            str(payload.get("new_name") or ""),
                            device_id=str(dev_id) if dev_id is not None else None,
                        )
                        self.json_response(200, res)

                    elif path == "/api/ui/delete":
                        payload = self.read_json_body()
                        dev_id = payload.get("device_id") or payload.get("device") or dev_query
                        res = library.delete_item(
                            str(payload.get("path") or ""),
                            device_id=str(dev_id) if dev_id is not None else None,
                        )
                        self.json_response(200, res)

                    elif path == "/api/ui/move-batch":
                        payload = self.read_json_body()
                        dev_id = payload.get("device_id") or payload.get("device") or dev_query
                        srcs = payload.get("srcs") or payload.get("paths") or []
                        res = library.move_items(
                            srcs,
                            str(payload.get("dst_dir") or ""),
                            device_id=str(dev_id) if dev_id is not None else None,
                        )
                        self.json_response(200, res)

                    elif path == "/api/ui/delete-batch":
                        payload = self.read_json_body()
                        dev_id = payload.get("device_id") or payload.get("device") or dev_query
                        res = library.delete_items(
                            payload.get("paths") or [],
                            device_id=str(dev_id) if dev_id is not None else None,
                        )
                        self.json_response(200, res)

                    elif path == "/api/ui/share":
                        payload = self.read_json_body()
                        paths = payload.get("paths")
                        if paths is None and payload.get("path"):
                            paths = [payload.get("path")]
                        res = library.share_items(
                            paths or [],
                            days=int(payload.get("days") if payload.get("days") is not None else 14),
                            downloads=int(payload.get("downloads") if payload.get("downloads") is not None else 0),
                            password=str(payload.get("password") or ""),
                            name=str(payload.get("name") or ""),
                        )
                        self.json_response(200, res)

                    elif path == "/api/ui/cover":
                        rel = (qs.get("path") or [""])[0]
                        try:
                            length = int(self.headers.get("Content-Length", "0"))
                        except ValueError:
                            self.json_response(400, {"error": "Invalid Content-Length"})
                            return
                        if length <= 0:
                            self.close_connection = True
                            self.json_response(400, {"error": "Empty or invalid cover upload body"})
                            return
                        if length > MAX_COVER_UPLOAD_BYTES:
                            self.close_connection = True
                            self.json_response(413, {"error": "Cover image exceeds 10 MiB maximum size"})
                            return
                        ctype = self.headers.get("Content-Type", "")
                        cover_bytes = _read_cover_upload_bytes(self.rfile, length, ctype)
                        self.json_response(200, library.set_folder_cover(rel, cover_bytes))

                    elif path == "/api/ui/upload":
                        try:
                            length = int(self.headers.get("Content-Length", "0"))
                        except ValueError:
                            self.json_response(400, {"error": "Invalid Content-Length"})
                            return
                        if length <= 0:
                            self.close_connection = True
                            self.json_response(400, {"error": "Empty or invalid upload body"})
                            return
                        if length > MAX_UPLOAD_BYTES:
                            self.close_connection = True
                            self.json_response(413, {"error": "Upload exceeds 2 GiB maximum size"})
                            return
                        hdr_dev = (self.headers.get("X-Device-Id") or "").strip() or dev_query
                        ctype = self.headers.get("Content-Type", "")
                        if ctype.lower().startswith("multipart/form-data"):
                            boundary = _parse_multipart_boundary(ctype)
                            fields, filename, temp_path, written, digest = _extract_multipart_upload(
                                self.rfile, length, boundary, library.canonical,
                            )
                            try:
                                rel_dir = fields.get("path", "")
                                auto_sync = fields.get("auto_sync", "").strip().lower() in ("1", "true", "yes")
                                dev_id = fields.get("device_id", "").strip() or hdr_dev
                                res = library.finalize_uploaded_temp(
                                    rel_dir, filename, temp_path, written, digest,
                                    auto_sync=auto_sync, device_id=dev_id,
                                )
                            finally:
                                temp_path.unlink(missing_ok=True)
                            self.json_response(200, res)
                        else:
                            raw_dir = unquote(self.headers.get("X-Upload-Path", ""))
                            raw_filename = unquote(self.headers.get("X-Upload-Filename", ""))
                            auto_sync = self.headers.get("X-Auto-Sync", "").strip().lower() in ("1", "true", "yes")
                            if not raw_filename:
                                self.close_connection = True
                                self.json_response(400, {"error": "Missing X-Upload-Filename header"})
                                return
                            res = library.save_upload_stream(
                                raw_dir, raw_filename, self.rfile, length,
                                auto_sync=auto_sync, device_id=hdr_dev,
                            )
                            self.json_response(200, res)
                    else:
                        self.json_response(404, {"error": "Not found"})
                    return

                # KOReader /v1/* routes (and optional /d/<id>/v1/*)
                if v1_path == "/v1/transfer/status":
                    target_dev = self._resolve_v1_device(auth, path_dev, qs)
                    if target_dev is None:
                        return
                    payload = self.read_json_body()
                    library.record_client_status(self.client_address[0], payload, device_id=target_dev)
                    self.json_response(200, {"ok": True})

                elif v1_path in ("/v1/sidecars", "/v1/sidecars/upload"):
                    target_dev = self._resolve_v1_device(auth, path_dev, qs)
                    if target_dev is None:
                        return
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                    except ValueError:
                        self.json_response(400, {"error": "Invalid Content-Length"})
                        return
                    if length <= 0 or length > SIDECAR_LIMIT:
                        self.json_response(413, {"error": "Sidecar backup payload exceeds allowed size"})
                        return
                    res = library.backup_sidecars(self.rfile, length, device_id=target_dev)
                    self.json_response(200, res)

                else:
                    self.json_response(404, {"error": "Not found"})

            except QuotaExceededError as exc:
                self.json_response(409, {
                    "error": str(exc),
                    "code": "QUOTA_EXCEEDED",
                    "total_bytes": exc.total_bytes,
                    "usable_bytes": exc.usable_bytes,
                    "max_bytes": exc.max_bytes,
                    "reserve_bytes": exc.reserve_bytes,
                    "exceeds_max": exc.total_bytes > exc.max_bytes,
                })
            except UnknownDeviceError as exc:
                self.json_response(404, {"ok": False, "error": str(exc)})
            except DeviceConflictError as exc:
                self.json_response(409, {"ok": False, "error": str(exc)})
            except PermissionError as exc:
                self.close_connection = True
                self.json_response(403, {"error": f"Permission denied: {exc}"})
            except (ValueError, FileNotFoundError, UnicodeDecodeError, json.JSONDecodeError, tarfile.TarError) as exc:
                self.close_connection = True
                self.json_response(400, {"error": str(exc)})
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def serve_forever(library: Library) -> None:
    """Start HTTP/1.1 servers on all configured bind addresses until interrupted."""
    bind_addrs = normalize_bind(library.config.get("bind"))
    port = int(library.config.get("port") or DEFAULT_PORT)
    handler_cls = make_handler(library)
    servers = [FastHTTPServer((addr, port), handler_cls) for addr in bind_addrs]
    for srv in servers[:-1]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        servers[-1].serve_forever()
    finally:
        for srv in servers:
            srv.server_close()
