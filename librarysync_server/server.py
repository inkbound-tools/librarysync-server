"""Core LibrarySync HTTP/1.1 server, manifest builder, selection manager, and sidecar store."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import html
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
import io
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import posixpath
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
import xml.etree.ElementTree as ET
import zipfile

from . import __version__
from .covers import (
    BOOK_EXTS,
    CoverCache,
    IMAGE_EXTS,
    list_comic_pages,
    natural_sort_key,
    normalize_rel_path,
    read_comic_page,
    resolve_under_root,
)

GiB = 1024 ** 3
FORMATS = BOOK_EXTS
SIDECAR_LIMIT = 64 * 1024 * 1024
MAX_JSON_BODY = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 2 * GiB
MAX_EPUB_CHAPTER_BYTES = 8 * 1024 * 1024
DEFAULT_PORT = 8093

DEVICE_PRESETS: dict[str, dict[str, object]] = {
    "kindle-scribe-64": {
        "label": "Kindle Scribe (64 GB)",
        "device_name": "Kindle Scribe",
        "max_bytes": 58 * GiB,
        "reserve_bytes": 4 * GiB,
    },
    "kindle-pw-32": {
        "label": "Kindle Paperwhite (32 GB)",
        "device_name": "Kindle Paperwhite",
        "max_bytes": 28 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "kindle-pw-16": {
        "label": "Kindle Paperwhite (16 GB)",
        "device_name": "Kindle Paperwhite",
        "max_bytes": 13 * GiB,
        "reserve_bytes": 2 * GiB,
    },
    "kobo-libra-32": {
        "label": "Kobo Libra Colour (32 GB)",
        "device_name": "Kobo Libra Colour",
        "max_bytes": 29 * GiB,
        "reserve_bytes": 3 * GiB,
    },
    "boox-64": {
        "label": "Boox (64 GB)",
        "device_name": "Boox E-Reader",
        "max_bytes": 56 * GiB,
        "reserve_bytes": 4 * GiB,
    },
    "custom": {
        "label": "Custom",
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
}


class QuotaExceededError(ValueError):
    """Raised when a selection exceeds usable e-reader capacity."""

    def __init__(self, message: str, *, total_bytes: int, usable_bytes: int, max_bytes: int, reserve_bytes: int):
        super().__init__(message)
        self.total_bytes = total_bytes
        self.usable_bytes = usable_bytes
        self.max_bytes = max_bytes
        self.reserve_bytes = reserve_bytes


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


def resolve_urls(config: dict, request_host: str | None = None) -> list[str]:
    port = int(config.get("port", DEFAULT_PORT))
    bind = normalize_bind(config.get("bind"))
    urls: list[str] = []

    if request_host:
        clean_host = request_host.strip()
        if clean_host and not re.search(r"[\s/\\@]", clean_host):
            if clean_host.startswith("127.") or clean_host.startswith("localhost"):
                pass
            else:
                scheme = "https" if clean_host.endswith(".ts.net") and ":" not in clean_host else "http"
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


def load_web_ui_html() -> str:
    pkg_file = Path(__file__).with_name("web_ui.html")
    if pkg_file.is_file():
        return pkg_file.read_text(encoding="utf-8")
    return resources.files("librarysync_server").joinpath("web_ui.html").read_text(encoding="utf-8")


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


def normalize_server_config(raw: dict, config_path: Path) -> dict:
    """Normalize config dict while preserving backward-compatible keys."""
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
    if "selected_paths" not in cfg and not cfg.get("selection_dir"):
        cfg["selected_paths"] = None
    return cfg


class Library:
    """Thread-safe library scanner, manifest builder, selection manager, and state store."""

    def __init__(self, config: dict, config_path: Path):
        self.config_path = config_path.resolve()
        self.config = normalize_server_config(config, self.config_path)
        self.canonical = Path(self.config["library_dir"]).resolve()
        self.selection = Path(self.config["selection_dir"]).resolve() if self.config.get("selection_dir") else self.canonical
        self.cache_dir = Path(self.config["cache_dir"]).resolve()
        self.sidecars_dir = Path(self.config["sidecars_dir"]).resolve()
        self.index_path = self.cache_dir / "index.json"
        self.legacy_hashes_path = self.config_path.parent / "cache" / "hashes.json"
        self.state_path = self.cache_dir / "transfer_state.json"
        self.lock = threading.RLock()
        self.entries: dict[str, dict] = {}
        self.last_scan = 0.0
        self.snapshot: dict | None = None
        self.covers = CoverCache(self.canonical, self.cache_dir)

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
        # Reset transient active streams on fresh server boot
        self.transfer_state["active_streams"] = {}
        self.transfer_state["active_file"] = None

    def _uses_json_selection(self) -> bool:
        return "selected_paths" in self.config

    def _parse_selection(self) -> tuple[bool, bool, list[str]]:
        if not self._uses_json_selection():
            return False, False, []
        raw = self.config.get("selected_paths")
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
        if "sidecar_backup_dir" in self.config:
            self.config["sidecar_backup_dir"] = self.config["sidecars_dir"]
        atomic_json(self.config_path, self.config)

    def _save_state(self) -> None:
        atomic_json(self.state_path, self.transfer_state)

    def manifest(self, force: bool = False, enforce_limit: bool = True) -> dict:
        with self.lock:
            if not force and enforce_limit and self.snapshot is not None and time.monotonic() - self.last_scan < 3:
                return self.snapshot

            json_mode, select_all, selected_list = self._parse_selection()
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
                    physical = child.resolve(strict=True)
                    allowed = (
                        physical.is_relative_to(self.canonical)
                        if json_mode
                        else (physical.is_relative_to(self.canonical) or physical.is_relative_to(self.selection))
                    )
                    if not allowed:
                        raise ValueError("Selection contains a symlink pointing outside the library")
                    if child.is_dir():
                        if not json_mode or select_all or self._subtree_needed(rel, selected_list):
                            walk(child, rel + "/", parents | {real_dir})
                    elif child.is_file() and child.suffix.lower() in FORMATS:
                        if json_mode and not select_all and not self._path_matches(rel, selected_list):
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
            max_bytes = int(self.config["max_bytes"])
            if enforce_limit and total > max_bytes:
                raise ValueError("Selection exceeds configured max_bytes limit")

            snapshot_id = hashlib.sha256(
                json.dumps(files, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
            snap = {
                "version": 1,
                "library_id": self.config["library_id"],
                "snapshot_id": snapshot_id,
                "library_name": self.config.get("library_name", "LibrarySync"),
                "device_name": self.config.get("device_name", "E-Reader"),
                "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "max_bytes": max_bytes,
                "reserve_bytes": int(self.config["reserve_bytes"]),
                "parallel_downloads": int(self.config.get("parallel_downloads") or 4),
                "total_files": len(files),
                "total_bytes": total,
                "files": files,
            }
            self.hashes = cache
            atomic_json(self.index_path, cache)
            if enforce_limit:
                self.snapshot = snap
                self.entries = entries
                self.last_scan = time.monotonic()
            return snap

    def rebuild_index(self, force: bool = False) -> dict:
        """Scan entire library_dir and refresh SHA-256 index in cache/index.json."""
        with self.lock:
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            scanned = 0
            hashed = 0
            total_bytes = 0
            new_cache: dict[str, dict] = {}
            seen_dirs: set[Path] = set()

            def walk(directory: Path) -> None:
                nonlocal scanned, hashed, total_bytes
                real_dir = directory.resolve(strict=True)
                if real_dir in seen_dirs or not real_dir.is_relative_to(self.canonical):
                    return
                seen_dirs.add(real_dir)
                for child in sorted(directory.iterdir(), key=lambda p: p.name.casefold()):
                    if child.name.startswith(".") or child.name.endswith(".sdr"):
                        continue
                    try:
                        phys = child.resolve(strict=True)
                    except OSError:
                        continue
                    if not phys.is_relative_to(self.canonical):
                        continue
                    if child.is_dir():
                        walk(child)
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

            walk(self.canonical)
            self.hashes = new_cache
            atomic_json(self.index_path, new_cache)
            return {
                "ok": True,
                "indexed_files": scanned,
                "rehashed_files": hashed,
                "total_bytes": total_bytes,
                "index_path": str(self.index_path),
            }

    def file(self, digest: str) -> dict | None:
        with self.lock:
            self.manifest()
            entry = self.entries.get(digest)
            if entry is not None and fingerprint(entry["physical"]) != entry["fingerprint"]:
                raise ValueError("File changed on server; retry sync")
            return entry

    def _legacy_symlink_selected(self) -> set[str]:
        selected: set[str] = set()
        if not self.selection.is_dir():
            return selected
        for child in self.selection.iterdir():
            if child.name.startswith(".") or child.name.endswith(".sdr"):
                continue
            try:
                phys = child.resolve(strict=True)
                if phys.is_relative_to(self.canonical) or phys.is_relative_to(self.selection):
                    selected.add(child.name)
            except OSError:
                continue
        return selected

    def _list_dir_children(self, rel_dir: str) -> list[str]:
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
            try:
                phys = child.resolve(strict=True)
            except OSError:
                continue
            if not phys.is_relative_to(self.canonical):
                continue
            if child.is_dir() or (child.is_file() and child.suffix.lower() in FORMATS):
                items.append(prefix + child.name)
        return items

    def _dir_stats(self, directory: Path, prefix: str, parents: frozenset[Path], json_mode: bool, select_all: bool, selected_list: list[str], legacy_selected: set[str]) -> tuple[int, int, int, int]:
        real_dir = directory.resolve(strict=True)
        if real_dir in parents:
            raise ValueError("Circular symlink detected in library")
        f_count = b_count = sf_count = sb_count = 0
        for child in directory.iterdir():
            if child.name.startswith(".") or child.name.endswith(".sdr"):
                continue
            rel = prefix + child.name
            if any(ord(c) < 32 for c in rel) or "\\" in rel:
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
                    json_mode, select_all, selected_list, legacy_selected,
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
                    (select_all or self._path_matches(rel, selected_list))
                    if json_mode
                    else (top_name in legacy_selected)
                )
                if is_sel:
                    sf_count += 1
                    sb_count += sz
        return f_count, b_count, sf_count, sb_count

    def browse(self, rel_path: str = "") -> dict:
        with self.lock:
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            norm_path = "" if not rel_path.strip("/") else normalize_rel_path(rel_path)
            target = self.canonical if not norm_path else resolve_under_root(self.canonical, norm_path)
            if not target.is_dir():
                raise ValueError(f"Not a directory: {norm_path}")

            json_mode, select_all, selected_list = self._parse_selection()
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
                try:
                    phys = child.resolve(strict=True)
                except OSError:
                    continue
                if not phys.is_relative_to(self.canonical):
                    continue
                rel = prefix + child.name
                st = phys.stat()
                if child.is_dir():
                    fc, bc, sfc, sbc = self._dir_stats(
                        child, rel + "/", frozenset({root_real}),
                        json_mode, select_all, selected_list, legacy_selected,
                    )
                    if json_mode:
                        direct_sel = select_all or self._path_matches(rel, selected_list)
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
                    entries.append({
                        "name": child.name,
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
                        "previewable": False,
                    })
                elif child.is_file() and child.suffix.lower() in FORMATS:
                    ext = child.suffix.lower()
                    sz = int(st.st_size)
                    top = rel.split("/", 1)[0]
                    is_sel = (
                        (select_all or self._path_matches(rel, selected_list))
                        if json_mode
                        else (top in legacy_selected)
                    )
                    entries.append({
                        "name": child.name,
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
                        "previewable": ext in {".pdf", ".cbz", ".cbr", ".epub", ".txt", ".png", ".jpg", ".jpeg", ".webp"},
                    })

            breadcrumbs: list[dict[str, str]] = [{"name": self.config.get("library_name", "LibrarySync"), "path": ""}]
            if norm_path:
                acc: list[str] = []
                for part in norm_path.split("/"):
                    acc.append(part)
                    breadcrumbs.append({"name": part, "path": "/".join(acc)})

            overview = self.overview()
            return {
                "ok": True,
                "path": norm_path,
                "breadcrumbs": breadcrumbs,
                "items": entries,
                "overview": overview,
            }

    def _remove_with_expansion(self, current: list[str], target_rel: str) -> list[str]:
        items = list(current)
        # Iteratively expand any selected ancestor of target_rel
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
        # Remove target_rel and any descendants under target_rel
        return [
            entry for entry in items
            if entry != target_rel and not entry.startswith(target_rel + "/")
        ]

    def _add_with_collapse(self, current: list[str], target_rel: str) -> list[str]:
        # Already covered by self or an ancestor
        if any(target_rel == entry or target_rel.startswith(entry + "/") for entry in current):
            return list(current)
        items = [entry for entry in current if not entry.startswith(target_rel + "/")]
        items.append(target_rel)

        # Collapse upward when all valid children of a parent folder are selected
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
        selected_paths: object = ...,
        action: str | None = None,
        path: str | None = None,
        paths: list[str] | None = None,
        selected: bool | None = None,
        force: bool = False,
    ) -> dict:
        with self.lock:
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")

            json_mode, select_all, current_list = self._parse_selection()
            if not json_mode:
                current_list = sorted(self._legacy_symlink_selected())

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
                        resolve_under_root(self.canonical, norm)
                        if norm not in seen:
                            seen.add(norm)
                            normalized.append(norm)
                else:
                    raise ValueError("selected_paths must be null or a list of relative paths")
            elif action == "all":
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

            prev_config = dict(self.config)
            prev_snapshot = self.snapshot
            prev_entries = self.entries
            prev_hashes = self.hashes
            prev_last_scan = self.last_scan

            cand_config = dict(self.config)
            cand_config["selected_paths"] = normalized
            self.config = cand_config
            try:
                cand_snap = self.manifest(force=True, enforce_limit=False)
                total_bytes = int(cand_snap["total_bytes"])
                max_bytes = int(self.config["max_bytes"])
                reserve_bytes = int(self.config["reserve_bytes"])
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
                    self.snapshot = cand_snap
                    self.last_scan = time.monotonic()
                else:
                    # Forced selection over max_bytes: keep saved config, clear cached manifest snapshot
                    self.snapshot = None
                    self.last_scan = 0.0
                self._save_config()
            except Exception:
                self.config = prev_config
                self.snapshot = prev_snapshot
                self.entries = prev_entries
                self.hashes = prev_hashes
                self.last_scan = prev_last_scan
                raise

            warning = None
            if cand_snap["total_bytes"] > _usable_bytes(int(self.config["max_bytes"]), int(self.config["reserve_bytes"])):
                warning = "Selection exceeds recommended usable capacity (including safety reserve)"

            res = self.overview()
            res["warning"] = warning
            res["selected_files"] = len(cand_snap["files"])
            res["selected_bytes"] = int(cand_snap["total_bytes"])
            return res

    def update_settings(self, payload: dict) -> dict:
        with self.lock:
            new_cfg = dict(self.config)
            if "library_name" in payload and payload["library_name"] is not None:
                name = str(payload["library_name"]).strip()
                if not name or len(name) > 80:
                    raise ValueError("library_name must be 1-80 characters")
                new_cfg["library_name"] = name

            if "preset" in payload and payload["preset"] is not None:
                preset_id = str(payload["preset"]).strip()
                if preset_id not in DEVICE_PRESETS:
                    raise ValueError(f"Unknown device preset: {preset_id}")
                new_cfg["preset"] = preset_id
                if preset_id != "custom" and "max_bytes" not in payload and "reserve_bytes" not in payload:
                    p = DEVICE_PRESETS[preset_id]
                    new_cfg["max_bytes"] = int(p["max_bytes"])
                    new_cfg["reserve_bytes"] = int(p["reserve_bytes"])
                    if "device_name" not in payload:
                        new_cfg["device_name"] = str(p["device_name"])

            if "device_name" in payload and payload["device_name"] is not None:
                dname = str(payload["device_name"]).strip()
                if not dname or len(dname) > 80:
                    raise ValueError("device_name must be 1-80 characters")
                new_cfg["device_name"] = dname

            if "max_bytes" in payload and payload["max_bytes"] is not None:
                max_b = int(payload["max_bytes"])
                if max_b < 64 * 1024 * 1024 or max_b > 2048 * GiB:
                    raise ValueError("max_bytes out of valid range")
                new_cfg["max_bytes"] = max_b

            if "reserve_bytes" in payload and payload["reserve_bytes"] is not None:
                res_b = int(payload["reserve_bytes"])
                if res_b < 0 or res_b >= int(new_cfg["max_bytes"]):
                    raise ValueError("reserve_bytes must be >= 0 and less than max_bytes")
                new_cfg["reserve_bytes"] = res_b

            if "parallel_downloads" in payload and payload["parallel_downloads"] is not None:
                par = int(payload["parallel_downloads"])
                if par < 1 or par > 8:
                    raise ValueError("parallel_downloads must be between 1 and 8")
                new_cfg["parallel_downloads"] = par

            new_token: str | None = None
            if payload.get("rotate_token"):
                new_token = secrets.token_hex(32)
                new_cfg["token"] = new_token

            self.config = new_cfg
            self.snapshot = None
            self.last_scan = 0.0
            self._save_config()
            out = self.overview()
            if new_token is not None:
                out["new_token"] = new_token
            return out

    def record_manifest(self, client_ip: str, snap: dict) -> None:
        now = time.time()
        with self.lock:
            st = self.transfer_state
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

    def record_file_start(self, client_ip: str, stream_id: str, digest: str, path: str, size: int) -> None:
        now = time.time()
        with self.lock:
            st = self.transfer_state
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

    def record_file_done(self, client_ip: str, stream_id: str, digest: str, path: str, size: int, sent_bytes: int, completed_full: bool) -> None:
        now = time.time()
        with self.lock:
            st = self.transfer_state
            streams = st.setdefault("active_streams", {})
            streams.pop(stream_id, None)
            st["bytes_sent"] = int(st.get("bytes_sent") or 0) + max(0, sent_bytes)
            if completed_full:
                served = list(st.get("served_digests") or [])
                if digest not in served:
                    served.append(digest)
                st["served_digests"] = served
                if self.entries:
                    st["served_bytes"] = sum(self.entries[d]["size"] for d in served if d in self.entries)
                else:
                    st["served_bytes"] = int(st.get("served_bytes") or 0) + size
                st["last_file"] = path
            if streams:
                first = next(iter(streams.values()))
                st["active_file"] = first.get("path")
            else:
                st["active_file"] = None
            st["client_ip"] = client_ip
            st["last_activity_at"] = now
            self._save_state()

    def record_client_status(self, client_ip: str, payload: dict) -> None:
        now = time.time()
        with self.lock:
            st = self.transfer_state
            st["client_ip"] = client_ip
            st["last_activity_at"] = now
            st["client_report"] = {
                "state": str(payload.get("state") or "unknown")[:40],
                "completed_files": int(payload.get("completed_files") or 0),
                "total_files": int(payload.get("total_files") or 0),
                "completed_bytes": int(payload.get("completed_bytes") or 0),
                "total_bytes": int(payload.get("total_bytes") or 0),
                "current_path": str(payload.get("current_path") or "")[:240] or None,
                "speed_bps": int(payload.get("speed_bps") or 0),
                "message": str(payload.get("message") or "")[:240] or None,
                "updated_at": now,
            }
            self._save_state()

    def transfer_summary(self, snap: dict | None = None, *, sanitize: bool = False) -> dict:
        with self.lock:
            st = self.transfer_state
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
            if isinstance(client_report, dict) and (now - float(client_report.get("updated_at") or 0)) < 120:
                if client_report.get("speed_bps"):
                    speed_bps = float(client_report["speed_bps"])
                    speed_str = _fmt_speed(speed_bps)
                if client_report.get("state") in ("downloading", "preflight", "backup-notes") and status == "idle":
                    status = str(client_report["state"])
                    label = f"Client: {status}"
            else:
                client_report = None

            out = {
                "active": bool(active_files or (client_report and client_report.get("state") == "downloading")),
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
            }
            if not sanitize:
                out["active_file"] = active_file
                out["active_files"] = active_files
                out["last_file"] = st.get("last_file") if same_snap else None
                out["client_report"] = client_report
            return out

    def overview(self) -> dict:
        with self.lock:
            json_mode, select_all, selected_list = self._parse_selection()
            legacy_selected = set() if json_mode else self._legacy_symlink_selected()

            total_files = total_bytes = sel_files = sel_bytes = 0
            if self.canonical.is_dir():
                total_files, total_bytes, sel_files, sel_bytes = self._dir_stats(
                    self.canonical, "", frozenset(),
                    json_mode, select_all, selected_list, legacy_selected,
                )

            try:
                snap = self.manifest(force=False, enforce_limit=False)
            except ValueError:
                snap = None

            max_bytes = int(self.config["max_bytes"])
            reserve_bytes = int(self.config["reserve_bytes"])
            usable_bytes = _usable_bytes(max_bytes, reserve_bytes)
            sidecars = self.list_sidecars()

            return {
                "ok": True,
                "version": __version__,
                "library_name": self.config.get("library_name", "LibrarySync"),
                "device_name": self.config.get("device_name", "E-Reader"),
                "preset": self.config.get("preset", "custom"),
                "presets": DEVICE_PRESETS,
                "library_dir": str(self.canonical),
                "max_bytes": max_bytes,
                "reserve_bytes": reserve_bytes,
                "usable_bytes": usable_bytes,
                "parallel_downloads": int(self.config.get("parallel_downloads") or 4),
                "selection_mode": "json" if json_mode else "symlink",
                "selected_all": select_all if json_mode else False,
                "selected_paths": self.config.get("selected_paths") if json_mode else sorted(legacy_selected),
                "total_library_files": total_files,
                "total_library_bytes": total_bytes,
                "selected_files": sel_files,
                "selected_bytes": sel_bytes,
                "over_usable": sel_bytes > usable_bytes,
                "over_max": sel_bytes > max_bytes,
                "sidecars_count": len(sidecars),
                "transfer": self.transfer_summary(snap, sanitize=False),
            }

    def health_payload(self) -> dict:
        with self.lock:
            snap = None
            try:
                snap = self.manifest(force=False, enforce_limit=False)
            except ValueError:
                snap = None
            selected_files = len(snap["files"]) if snap else 0
            selected_bytes = int(snap["total_bytes"]) if snap else 0
            return {
                "ok": True,
                "status": "ok",
                "library_name": self.config.get("library_name", "LibrarySync"),
                "version": __version__,
                "selected_files": selected_files,
                "selected_bytes": selected_bytes,
                "transfer": self.transfer_summary(snap, sanitize=True),
            }

    def pairing_info(self, request_host: str | None = None) -> dict:
        urls = resolve_urls(self.config, request_host=request_host)
        parallel = int(self.config.get("parallel_downloads") or 4)
        token = self.config["token"]
        return {
            "ok": True,
            "urls": urls,
            "pairing_code": build_pairing_code(urls, token, parallel=parallel),
            "client_config": {
                "version": 1,
                "library_id": self.config["library_id"],
                "base_urls": urls,
                "token": token,
                "max_bytes": int(self.config["max_bytes"]),
                "reserve_bytes": int(self.config["reserve_bytes"]),
                "parallel_downloads": max(1, min(4, parallel)),
            },
        }

    def backup_sidecars(self, body, length: int) -> dict:
        self.sidecars_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(prefix=".incoming-", dir=self.sidecars_dir)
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
                return {"ok": True, "stored": False, "files": 0, "sha256": digest.hexdigest()}
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            target = self.sidecars_dir / f"sidecars-{stamp}-{time.time_ns()}.tar"
            os.chmod(temp, 0o600)
            os.replace(temp, target)

            all_archives = self._sidecar_files()
            for old in all_archives[20:]:
                old.unlink(missing_ok=True)

            with self.lock:
                self.transfer_state["last_sidecar_at"] = time.time()
                self.transfer_state["last_sidecar_files"] = count
                self._save_state()

            return {
                "ok": True,
                "stored": True,
                "files": count,
                "name": target.name,
                "sha256": digest.hexdigest(),
            }
        finally:
            temp.unlink(missing_ok=True)

    def _sidecar_files(self) -> list[Path]:
        if not self.sidecars_dir.is_dir():
            return []
        files = [
            p for p in self.sidecars_dir.iterdir()
            if p.is_file() and (p.name.startswith("sidecars-") or p.name.startswith("kindle-sidecars-")) and p.suffix == ".tar"
        ]
        files.sort(key=lambda p: p.name, reverse=True)
        return files

    def list_sidecars(self) -> list[dict]:
        out: list[dict] = []
        for p in self._sidecar_files():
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

    def resolve_sidecar(self, name: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.tar", name):
            raise ValueError("Invalid sidecar archive name")
        target = (self.sidecars_dir / name).resolve(strict=True)
        if not target.is_relative_to(self.sidecars_dir) or not target.is_file():
            raise ValueError("Sidecar archive not found")
        return target

    def _resolve_dir(self, rel_dir: str) -> tuple[str, Path]:
        if not self.canonical.is_dir():
            raise ValueError("Library directory is unavailable")
        cleaned = (rel_dir or "").strip().strip("/")
        if not cleaned:
            return "", self.canonical.resolve(strict=True)
        norm = normalize_rel_path(cleaned)
        target = resolve_under_root(self.canonical, norm)
        phys = target.resolve(strict=True)
        if not phys.is_dir():
            raise ValueError(f"Not a directory: {norm}")
        return norm, phys

    def create_folder(self, rel_dir: str, name: str) -> dict:
        with self.lock:
            norm_parent, parent_phys = self._resolve_dir(rel_dir)
            clean_name = _validate_single_name(name)
            dest = parent_phys / clean_name
            if dest.exists() or dest.is_symlink():
                raise ValueError(f"Already exists: {clean_name}")
            dest.mkdir(parents=False, exist_ok=False)
            rel_new = f"{norm_parent}/{clean_name}" if norm_parent else clean_name
            self.snapshot = None
            self.last_scan = 0.0
            return {"ok": True, "path": rel_new, "overview": self.overview()}

    def move_item(self, src_rel: str, dst_dir_rel: str) -> dict:
        with self.lock:
            if not self.canonical.is_dir():
                raise ValueError("Library directory is unavailable")
            norm_src = normalize_rel_path(src_rel)
            src_path = resolve_under_root(self.canonical, norm_src)
            src_phys = src_path.resolve(strict=True)
            norm_dst_dir, dst_dir_phys = self._resolve_dir(dst_dir_rel)

            if src_phys.is_dir() and (norm_dst_dir == norm_src or norm_dst_dir.startswith(norm_src + "/")):
                raise ValueError("Cannot move a folder into itself")

            dst_path = dst_dir_phys / src_path.name
            dst_rel = f"{norm_dst_dir}/{src_path.name}" if norm_dst_dir else src_path.name
            if dst_rel == norm_src:
                raise ValueError("Source and destination are the same")
            if dst_path.exists() or dst_path.is_symlink():
                raise ValueError(f"Target already exists: {dst_rel}")

            json_mode, select_all, current_list = self._parse_selection()
            covered_by_ancestor = (
                json_mode
                and not select_all
                and any(norm_src.startswith(sel + "/") for sel in current_list)
            )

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

            if json_mode and not select_all:
                rewritten: list[str] = []
                for entry in current_list:
                    if entry == norm_src:
                        rewritten.append(dst_rel)
                    elif entry.startswith(norm_src + "/"):
                        rewritten.append(dst_rel + entry[len(norm_src):])
                    else:
                        rewritten.append(entry)
                updated: list[str] = []
                for entry in rewritten:
                    updated = self._add_with_collapse(updated, entry)
                if covered_by_ancestor:
                    updated = self._add_with_collapse(updated, dst_rel)
                self.config["selected_paths"] = updated
                self._save_config()

            self.snapshot = None
            self.last_scan = 0.0
            return {"ok": True, "src": norm_src, "dst": dst_rel, "overview": self.overview()}

    def finalize_uploaded_temp(
        self,
        rel_dir: str,
        filename: str,
        temp_path: Path,
        written: int,
        digest: str,
        *,
        auto_sync: bool = False,
    ) -> dict:
        with self.lock:
            norm_dir, target_dir = self._resolve_dir(rel_dir)
            clean_name = _validate_single_name(filename)
            dest = target_dir / clean_name
            if dest.is_symlink() or dest.is_dir():
                raise ValueError("Invalid upload target")
            os.chmod(temp_path, 0o644)
            try:
                os.replace(temp_path, dest)
            except OSError:
                shutil.move(str(temp_path), str(dest))

            phys = dest.resolve(strict=True)
            rel_dest = f"{norm_dir}/{clean_name}" if norm_dir else clean_name
            self.hashes[str(phys)] = {"fingerprint": fingerprint(phys), "sha256": digest}
            atomic_json(self.index_path, self.hashes)
            self.snapshot = None
            self.last_scan = 0.0

            auto_synced = False
            warning = None
            if auto_sync:
                json_mode, select_all, _ = self._parse_selection()
                if json_mode and select_all:
                    auto_synced = True
                elif json_mode:
                    try:
                        sel_res = self.update_selection(action="add", path=rel_dest)
                        auto_synced = True
                        warning = sel_res.get("warning")
                    except QuotaExceededError as exc:
                        warning = str(exc)

            return {
                "ok": True,
                "path": rel_dest,
                "bytes": written,
                "sha256": digest,
                "auto_synced": auto_synced,
                "warning": warning,
                "overview": self.overview(),
            }

    def save_upload_stream(
        self,
        rel_dir: str,
        filename: str,
        body,
        length: int,
        *,
        auto_sync: bool = False,
    ) -> dict:
        with self.lock:
            _, target_dir = self._resolve_dir(rel_dir)
            _validate_single_name(filename)
            dest_check = target_dir / _validate_single_name(filename)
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
                rel_dir, filename, temp, written, digest.hexdigest(), auto_sync=auto_sync,
            )
        finally:
            temp.unlink(missing_ok=True)

    def preview_info(self, rel_path: str) -> dict:
        target = resolve_under_root(self.canonical, rel_path)
        phys = target.resolve(strict=True)
        if not phys.is_file():
            raise ValueError("Not a file")
        ext = phys.suffix.lower()
        name = target.name
        if ext in (".cbz", ".cbr"):
            pages = list_comic_pages(phys)
            return {"ok": True, "kind": "comic", "name": name, "path": rel_path, "pages": len(pages)}
        if ext == ".pdf":
            return {"ok": True, "kind": "pdf", "name": name, "path": rel_path}
        if ext in IMAGE_EXTS:
            return {"ok": True, "kind": "image", "name": name, "path": rel_path}
        if ext == ".txt":
            with phys.open("rb") as fp:
                raw = fp.read(128 * 1024)
            text = raw.decode("utf-8", errors="replace")
            return {
                "ok": True,
                "kind": "text",
                "name": name,
                "path": rel_path,
                "text": text,
                "truncated": phys.stat().st_size > 128 * 1024,
            }
        if ext == ".epub":
            meta = _extract_epub_preview(phys)
            return {"ok": True, "kind": "epub", "name": name, "path": rel_path, **meta}
        return {"ok": True, "kind": "download", "name": name, "path": rel_path}

    def preview_epub_chapter(self, rel_path: str, chapter_idx: int) -> dict:
        target = resolve_under_root(self.canonical, rel_path)
        phys = target.resolve(strict=True)
        if not phys.is_file() or phys.suffix.lower() != ".epub":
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


def _resolve_zip_href(base_file: str, href: str) -> str:
    clean = unquote(href.split("#", 1)[0]).strip()
    if not clean:
        return ""
    base_dir = posixpath.dirname(base_file)
    joined = posixpath.join(base_dir, clean) if base_dir else clean
    return posixpath.normpath(joined).lstrip("/")


def _extract_html_heading(raw_html: str) -> str:
    for pattern in (r"<h[1-3][^>]*>(.*?)</h[1-3]>", r"<title[^>]*>(.*?)</title>"):
        match = re.search(pattern, raw_html, flags=re.IGNORECASE | re.DOTALL)
        if match:
            text = re.sub(r"<[^>]+>", " ", match.group(1))
            text = html.unescape(re.sub(r"\s+", " ", text)).strip()
            if text:
                return text[:120]
    return ""


def _parse_epub_book(path: Path) -> dict:
    title = path.stem
    author = ""
    description = ""
    spine_entries: list[dict[str, str]] = []
    if not zipfile.is_zipfile(path):
        return {"title": title, "author": author, "description": description, "spine": spine_entries}
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = {info.filename: info for info in zf.infolist() if not info.is_dir()}
            lower_map = {k.lower(): k for k in names}

            def resolve_member(candidate: str) -> str | None:
                if candidate in names:
                    return candidate
                return lower_map.get(candidate.lower())

            opf_name = None
            container_key = resolve_member("META-INF/container.xml")
            if container_key and names[container_key].file_size <= 512 * 1024:
                try:
                    croot = ET.fromstring(zf.read(container_key))
                    for elem in croot.iter():
                        if elem.tag.rsplit("}", 1)[-1].lower() == "rootfile":
                            fp = elem.attrib.get("full-path", "").strip()
                            if fp:
                                opf_name = resolve_member(posixpath.normpath(unquote(fp)).lstrip("/"))
                                if opf_name:
                                    break
                except ET.ParseError:
                    opf_name = None
            if not opf_name:
                opf_name = next((n for n in sorted(names) if n.lower().endswith(".opf")), None)

            manifest: dict[str, tuple[str, str, str]] = {}
            spine_idrefs: list[str] = []
            spine_toc_id = ""
            nav_path: str | None = None
            ncx_path: str | None = None

            if opf_name and names[opf_name].file_size <= 2 * 1024 * 1024:
                root = ET.fromstring(zf.read(opf_name))
                for elem in root.iter():
                    tag = elem.tag.rsplit("}", 1)[-1].lower()
                    if tag == "title" and title == path.stem:
                        val = (elem.text or "").strip()
                        if val:
                            title = val
                    elif tag == "creator" and not author:
                        val = (elem.text or "").strip()
                        if val:
                            author = val
                    elif tag == "description" and not description:
                        val = (elem.text or "").strip()
                        if val:
                            description = re.sub(r"<[^>]+>", " ", val)
                            description = re.sub(r"\s+", " ", description).strip()[:600]
                    elif tag == "item":
                        item_id = elem.attrib.get("id", "").strip()
                        href = elem.attrib.get("href", "").strip()
                        mtype = elem.attrib.get("media-type", "").strip().lower()
                        props = elem.attrib.get("properties", "").strip().lower()
                        if item_id and href:
                            resolved = resolve_member(_resolve_zip_href(opf_name, href))
                            if resolved:
                                manifest[item_id] = (resolved, mtype, props)
                                if "nav" in props.split() and not nav_path:
                                    nav_path = resolved
                                if mtype == "application/x-dtbncx+xml" and not ncx_path:
                                    ncx_path = resolved
                    elif tag == "spine":
                        spine_toc_id = elem.attrib.get("toc", "").strip()
                    elif tag == "itemref":
                        idref = elem.attrib.get("idref", "").strip()
                        if idref:
                            spine_idrefs.append(idref)

            if spine_toc_id and spine_toc_id in manifest:
                ncx_path = manifest[spine_toc_id][0]
            if not ncx_path:
                ncx_path = next((n for n in sorted(names) if n.lower().endswith(".ncx")), None)

            toc_titles: dict[str, str] = {}
            if nav_path and names[nav_path].file_size <= 1024 * 1024:
                try:
                    nav_root = ET.fromstring(zf.read(nav_path))
                    for nav in nav_root.iter():
                        if nav.tag.rsplit("}", 1)[-1].lower() == "nav":
                            for a in nav.iter():
                                if a.tag.rsplit("}", 1)[-1].lower() == "a":
                                    href = a.attrib.get("href", "")
                                    label = re.sub(r"\s+", " ", "".join(a.itertext())).strip()
                                    if href and label:
                                        target_href = resolve_member(_resolve_zip_href(nav_path, href))
                                        if target_href and target_href not in toc_titles:
                                            toc_titles[target_href] = label
                            if toc_titles:
                                break
                except ET.ParseError:
                    pass

            if not toc_titles and ncx_path and names[ncx_path].file_size <= 1024 * 1024:
                try:
                    ncx_root = ET.fromstring(zf.read(ncx_path))
                    for np_el in ncx_root.iter():
                        if np_el.tag.rsplit("}", 1)[-1].lower() == "navpoint":
                            label = ""
                            src = ""
                            for child in np_el:
                                ctag = child.tag.rsplit("}", 1)[-1].lower()
                                if ctag == "navlabel":
                                    label = re.sub(r"\s+", " ", "".join(child.itertext())).strip()
                                elif ctag == "content":
                                    src = child.attrib.get("src", "").strip()
                            if label and src:
                                target_src = resolve_member(_resolve_zip_href(ncx_path, src))
                                if target_src and target_src not in toc_titles:
                                    toc_titles[target_src] = label
                except ET.ParseError:
                    pass

            ordered_files: list[str] = []
            seen_files: set[str] = set()
            for idref in spine_idrefs:
                entry = manifest.get(idref)
                if not entry:
                    continue
                fpath, mtype, _ = entry
                suf = PurePosixPath(fpath).suffix.lower()
                if mtype in ("application/xhtml+xml", "text/html") or suf in (".xhtml", ".html", ".htm"):
                    if fpath not in seen_files:
                        seen_files.add(fpath)
                        ordered_files.append(fpath)

            if not ordered_files:
                ordered_files = [
                    n for n in sorted(names, key=natural_sort_key)
                    if PurePosixPath(n).suffix.lower() in (".xhtml", ".html", ".htm")
                ]

            for idx, fpath in enumerate(ordered_files):
                ch_title = toc_titles.get(fpath, "")
                if not ch_title and names[fpath].file_size <= 512 * 1024:
                    snippet = zf.read(fpath)[:16384].decode("utf-8", errors="replace")
                    ch_title = _extract_html_heading(snippet)
                if not ch_title:
                    ch_title = PurePosixPath(fpath).stem or f"Chapter {idx + 1}"
                spine_entries.append({"href": fpath, "title": ch_title})
    except Exception:
        pass
    return {"title": title, "author": author, "description": description, "spine": spine_entries}


def _extract_epub_preview(path: Path) -> dict:
    parsed = _parse_epub_book(path)
    chapters = [c["title"] for c in parsed["spine"]]
    return {
        "title": parsed["title"],
        "author": parsed["author"],
        "description": parsed["description"],
        "chapter_count": len(chapters),
        "chapters": chapters,
    }


_ALLOWED_EPUB_TAGS = frozenset({
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "span", "br", "hr",
    "em", "i", "strong", "b", "u", "s", "blockquote", "pre", "code",
    "ul", "ol", "li", "dl", "dt", "dd", "a", "figure", "figcaption", "sup", "sub",
})
_VOID_EPUB_TAGS = frozenset({"br", "hr"})
_DROP_SUBTREE_TAGS = frozenset({
    "script", "style", "head", "title", "iframe", "object", "embed", "link",
    "svg", "math", "noscript", "template", "form", "textarea", "select", "button",
})
_HTML_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
    "param", "source", "track", "wbr",
})


class _EpubHtmlSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.drop_stack: list[str] = []
        self.open_tags: list[str] = []

    @staticmethod
    def _sanitize_href(raw_href: str) -> str | None:
        href = raw_href.strip()
        if not href:
            return None
        compact = re.sub(r"[\x00-\x20]+", "", href).lower()
        if compact.startswith(("javascript:", "vbscript:", "data:", "file:")):
            return None
        if compact.startswith(("http://", "https://")):
            return href
        if "#" in href:
            frag = re.sub(r"[^A-Za-z0-9_.:-]", "", href.split("#", 1)[1])
            return f"#{frag}" if frag else "#"
        return "#"

    def _emit_start(self, tag: str, attrs: list[tuple[str, str | None]], self_closing: bool) -> None:
        t = tag.lower()
        if t in _DROP_SUBTREE_TAGS:
            if not self_closing and t not in _HTML_VOID_TAGS:
                self.drop_stack.append(t)
            return
        if self.drop_stack or t not in _ALLOWED_EPUB_TAGS:
            return

        safe_attrs: list[str] = []
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if "id" in attr_map:
            cid = attr_map["id"].strip()
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]{0,63}", cid):
                safe_attrs.append(f'id="{html.escape(cid, quote=True)}"')

        if t == "a" and "href" in attr_map:
            clean_href = self._sanitize_href(attr_map["href"])
            if clean_href is not None:
                safe_attrs.append(f'href="{html.escape(clean_href, quote=True)}"')
                if clean_href.startswith(("http://", "https://")):
                    safe_attrs.append('target="_blank"')
                    safe_attrs.append('rel="noopener noreferrer"')

        attr_str = (" " + " ".join(safe_attrs)) if safe_attrs else ""
        self.out.append(f"<{t}{attr_str}>")
        if t not in _VOID_EPUB_TAGS and not self_closing:
            self.open_tags.append(t)
        elif t not in _VOID_EPUB_TAGS and self_closing:
            self.out.append(f"</{t}>")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._emit_start(tag, attrs, self_closing=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._emit_start(tag, attrs, self_closing=True)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self.drop_stack:
            if t in self.drop_stack:
                while self.drop_stack:
                    popped = self.drop_stack.pop()
                    if popped == t:
                        break
            return
        if t in _ALLOWED_EPUB_TAGS and t not in _VOID_EPUB_TAGS and t in self.open_tags:
            while self.open_tags:
                popped = self.open_tags.pop()
                self.out.append(f"</{popped}>")
                if popped == t:
                    break

    def handle_data(self, data: str) -> None:
        if not self.drop_stack and data:
            self.out.append(html.escape(data, quote=False))

    def finish(self) -> str:
        while self.open_tags:
            self.out.append(f"</{self.open_tags.pop()}>")
        return "".join(self.out).strip()


def _sanitize_epub_html(raw_html: str) -> str:
    parser = _EpubHtmlSanitizer()
    parser.feed(raw_html)
    parser.close()
    return parser.finish()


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


class FastHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


def make_handler(library: Library):
    web_ui_html = load_web_ui_html()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = f"LibrarySyncServer/{__version__}"

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            if os.environ.get("LIBRARYSYNC_QUIET") == "1":
                return
            super().log_message(format, *args)

        def authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            expected = "Bearer " + library.config["token"]
            return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))

        def send_bytes(self, code: int, content_type: str, body: bytes, *, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def json_response(self, code: int, data: dict) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_bytes(
                code,
                "application/json; charset=utf-8",
                body,
                extra_headers={"Cache-Control": "no-store"},
            )

        def html_response(self, code: int, html_text: str) -> None:
            body = html_text.encode("utf-8")
            self.send_bytes(
                code,
                "text/html; charset=utf-8",
                body,
                extra_headers={
                    "Cache-Control": "no-store",
                    "Referrer-Policy": "no-referrer",
                },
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
        ) -> None:
            start = 0
            end = max(0, size - 1)
            requested = self.headers.get("Range")
            if requested:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", requested.strip())
                if not match or size == 0 or int(match[1]) >= size or (match[2] and int(match[2]) < int(match[1])):
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start = int(match[1])
                end = min(int(match[2]), size - 1) if match[2] else size - 1

            length = 0 if size == 0 else max(0, end - start + 1)
            with phys.open("rb") as source:
                if expected_fp is not None and fingerprint(phys) != expected_fp:
                    raise ValueError("File changed during transfer")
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

                if self.command == "HEAD" or length == 0:
                    return

                stream_id = secrets.token_hex(8)
                sent = 0
                if track_digest and track_path:
                    library.record_file_start(self.client_address[0], stream_id, track_digest, track_path, size)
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
                finally:
                    if track_digest and track_path:
                        completed_full = (sent == length) and (end == max(0, size - 1))
                        library.record_file_done(
                            self.client_address[0], stream_id, track_digest, track_path, size, sent, completed_full,
                        )

        def do_HEAD(self) -> None:
            self.do_GET()

        def do_GET(self) -> None:
            route = urlsplit(self.path)
            path = route.path

            # Public endpoints (no auth, zero secrets)
            if path in ("/", "/ui") and not route.query:
                self.html_response(200, web_ui_html)
                return
            if path == "/health" and not route.query:
                self.json_response(200, library.health_payload())
                return

            if not self.authorized():
                self.json_response(401, {"error": "Authentication required"})
                return

            qs = parse_qs(route.query, keep_blank_values=True)
            try:
                if path in ("/v1/manifest", "/manifest.json"):
                    if route.query:
                        self.json_response(400, {"error": "Query parameters are not allowed"})
                        return
                    snap = library.manifest()
                    if self.command != "HEAD":
                        library.record_manifest(self.client_address[0], snap)
                    self.json_response(200, snap)

                elif re.fullmatch(r"/v1/files/[0-9a-f]{64}", path):
                    if route.query:
                        self.json_response(400, {"error": "Query parameters are not allowed"})
                        return
                    digest = path.rsplit("/", 1)[1]
                    entry = library.file(digest)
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
                    )

                elif path == "/v1/sidecars":
                    self.json_response(200, {"ok": True, "sidecars": library.list_sidecars()})

                elif path in ("/v1/sidecars/download", "/api/ui/sidecar"):
                    raw_name = (qs.get("name") or qs.get("path") or [""])[0]
                    target = library.resolve_sidecar(raw_name)
                    self.stream_file(
                        target,
                        int(target.stat().st_size),
                        content_type="application/x-tar",
                        disposition=f'attachment; filename="{target.name}"',
                    )

                elif path == "/api/ui/overview":
                    self.json_response(200, library.overview())

                elif path == "/api/ui/browse":
                    rel = (qs.get("path") or [""])[0]
                    self.json_response(200, library.browse(rel))

                elif path == "/api/ui/cover":
                    rel = (qs.get("path") or [""])[0]
                    body, mime, etag = library.covers.get_cover(rel)
                    self.send_bytes(
                        200,
                        mime,
                        body,
                        extra_headers={
                            "ETag": etag,
                            "Cache-Control": "private, max-age=300",
                        },
                    )

                elif path == "/api/ui/file":
                    rel = (qs.get("path") or [""])[0]
                    download = (qs.get("download") or ["0"])[0] == "1"
                    target = resolve_under_root(library.canonical, rel)
                    phys = target.resolve(strict=True)
                    if not phys.is_file():
                        self.json_response(404, {"error": "Not a file"})
                        return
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

                elif path == "/api/ui/preview":
                    rel = (qs.get("path") or [""])[0]
                    if (qs.get("info") or ["0"])[0] == "1":
                        self.json_response(200, library.preview_info(rel))
                        return
                    if "chapter" in qs:
                        chapter_idx = int((qs.get("chapter") or ["0"])[0])
                        self.json_response(200, library.preview_epub_chapter(rel, chapter_idx))
                        return
                    page_raw = (qs.get("page") or ["0"])[0]
                    page_idx = int(page_raw)
                    target = resolve_under_root(library.canonical, rel)
                    phys = target.resolve(strict=True)
                    res = read_comic_page(phys, page_idx)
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
                    self.json_response(200, {"ok": True, "sidecars": library.list_sidecars()})

                elif path == "/api/ui/pairing":
                    req_host = self.headers.get("Host")
                    self.json_response(200, library.pairing_info(request_host=req_host))

                else:
                    self.json_response(404, {"error": "Not found"})

            except (ValueError, FileNotFoundError) as exc:
                msg = str(exc)
                code = 404 if "not found" in msg.lower() else 409 if "changed" in msg.lower() or "exceeds" in msg.lower() else 400
                self.json_response(code, {"error": msg})
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self) -> None:
            if not self.authorized():
                self.json_response(401, {"error": "Authentication required"})
                return

            route = urlsplit(self.path)
            path = route.path
            try:
                if path in ("/api/ui/select", "/api/ui/selection"):
                    payload = self.read_json_body()
                    res = library.update_selection(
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
                    self.json_response(200, library.update_settings(payload))

                elif path == "/api/ui/mkdir":
                    payload = self.read_json_body()
                    res = library.create_folder(
                        str(payload.get("path") or ""),
                        str(payload.get("name") or ""),
                    )
                    self.json_response(200, res)

                elif path == "/api/ui/move":
                    payload = self.read_json_body()
                    res = library.move_item(
                        str(payload.get("src") or ""),
                        str(payload.get("dst_dir") or ""),
                    )
                    self.json_response(200, res)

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
                    ctype = self.headers.get("Content-Type", "")
                    if ctype.lower().startswith("multipart/form-data"):
                        boundary = _parse_multipart_boundary(ctype)
                        fields, filename, temp_path, written, digest = _extract_multipart_upload(
                            self.rfile, length, boundary, library.canonical,
                        )
                        try:
                            rel_dir = fields.get("path", "")
                            auto_sync = fields.get("auto_sync", "").strip().lower() in ("1", "true", "yes")
                            res = library.finalize_uploaded_temp(
                                rel_dir, filename, temp_path, written, digest, auto_sync=auto_sync,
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
                            raw_dir, raw_filename, self.rfile, length, auto_sync=auto_sync,
                        )
                        self.json_response(200, res)

                elif path == "/v1/transfer/status":
                    payload = self.read_json_body()
                    library.record_client_status(self.client_address[0], payload)
                    self.json_response(200, {"ok": True})

                elif path in ("/v1/sidecars", "/v1/sidecars/upload"):
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                    except ValueError:
                        self.json_response(400, {"error": "Invalid Content-Length"})
                        return
                    if length <= 0 or length > SIDECAR_LIMIT:
                        self.json_response(413, {"error": "Sidecar backup payload exceeds allowed size"})
                        return
                    res = library.backup_sidecars(self.rfile, length)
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
