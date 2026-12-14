# LibrarySync Server

[![Release](https://img.shields.io/github/v/release/pierspad/librarysync-server)](https://github.com/pierspad/librarysync-server/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/pierspad/librarysync-server/ci.yaml?label=CI)](https://github.com/pierspad/librarysync-server/actions/workflows/ci.yaml)
[![KOReader](https://img.shields.io/badge/KOReader-Compatible-2ea44f)](https://github.com/pierspad/librarysync.koplugin)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor-%E2%9D%A4-ea4aaa?logo=github&style=flat)](https://github.com/sponsors/pierspad) [![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-Donate-yellow?logo=buymeacoffee)](https://buymeacoffee.com/pierspad) [![Ko-fi](https://img.shields.io/badge/Ko--fi-Support-ff5e5b?logo=ko-fi)](https://ko-fi.com/pierspad)

Self-hosted, lightweight e-book and comic sync server with a built-in Web UI — designed as the companion server for [librarysync.koplugin](https://github.com/pierspad/librarysync.koplugin) on [KOReader](https://github.com/koreader/koreader).

Browse your book & manga library in any browser, toggle which folders or titles sync to your e-reader without duplicating files or symlinks, preview PDFs/CBZs/EPUBs inline, and sync over LAN or Tailscale with parallel HTTP/1.1 Range streams and `.sdr` reading-notes backups.

## Features

- **Multi-Device Family Profiles:** Manage multiple e-readers from a single server with independent folder/book sync selections, storage quotas, per-device `.sdr` backup isolation, distinct `library_id` namespaces, and sync-only device tokens (blocked from Web UI admin routes).
- **Modular Visual Web UI (zero CDN deps, 7 languages):** Clean `frontend/` (`index.html`, `styles.css`, `i18n.js`, `reader.js`, `app.js`) with auto-detected 7-language i18n (`EN`, `IT`, `ES`, `FR`, `DE`, `PT`, `JA`), device switcher bar, split drag-and-drop sync divider, dark/light responsive interface, inline PDF/CBZ/CBR/EPUB/image reader, and live transfer banner.
- **Smart Folder Selection & Quota Guard:** Toggle or drag whole folders or individual books per device. Deselecting one volume inside a synced folder automatically expands that folder into its remaining siblings, and warns before exceeding each e-reader's usable capacity (`max_bytes - reserve_bytes`).
- **Fast HTTP/1.1 Sync Protocol (`/v1/` & `/d/<id>/v1/`):** `Keep-Alive`, `gzip` response compression, `ETag` / `304 Not Modified` caching, and `206 Partial Content` byte-range streaming for multi-stream parallel downloads and resume support, 100% compatible with `librarysync.koplugin`.
- **Automatic Cover Extraction:** Extracts covers from `.epub` (OPF metadata), `.cbz`/`.cbr` (natural-sorted first page), `.pdf` (`pdftoppm` / `gs`), folder inheritance, or clean SVG fallbacks, cached under `cache/covers/` with bounded worker concurrency and `ETag` caching.
- **Safe `.sdr` Note Backups:** Stores and lists `.sdr` sidecar tar backups per device uploaded by KOReader before book updates or removals.
- **Backward Compatible:** Auto-hydrates existing `server.json` configurations and mirrors the default device back to top-level fields seamlessly.

## Quick Start

### Option A: Docker / Podman Compose (recommended)

```sh
mkdir -p library config sidecars cache
# Edit docker-compose.yml (or .env) to point LIBRARYSYNC_LIBRARY_PATH at your books
docker compose up -d
docker compose logs librarysync   # prints your Web UI URL, token, and lsync:// pairing code
```

### Option B: Python (3.10+, zero required dependencies)

```sh
pip install ".[covers]"   # optional Pillow for JPEG cover thumbnails
librarysync-server serve --library-dir /path/to/books --config ./server.json
```

Or run directly from source without installing:

```sh
python3 -m librarysync_server serve --library-dir /path/to/books --config ./server.json
```

### Option C: Pair KOReader (`librarysync.koplugin`)

1. Open the **Web UI** (`http://<server-ip>:8093/`) and unlock with your Access Token (click **"Where do I find my token?"** on the login screen if needed, or run `librarysync-server token [--uri|--json]` on the host).
2. Click **KOReader Pairing** and copy the `lsync://...` code (or download `client.json`).
3. In KOReader, open **Tools → Library Sync → Quick setup** and paste the `lsync://` code (or copy `client.json` to `koreader/settings/librarysync/client.json`), then tap **Sync library now**.

## CLI & Environment Variables

Commands: `serve`, `init`, `token`, `devices`, `status`, `list`, `select`, `manifest`, `hash` (`status`, `list`, `select`, `manifest`, and `token` accept `--device <id>`).

| Flag | Environment Variable | Default | Description |
| :--- | :--- | :--- | :--- |
| `--config` | `LIBRARYSYNC_CONFIG` | `./server.json` | Path to configuration file |
| `--library-dir` | `LIBRARYSYNC_LIBRARY_DIR` | `./library` | Root folder containing books/comics |
| `--sidecars-dir` | `LIBRARYSYNC_SIDECARS_DIR` | `./sidecars` | Storage directory for `.sdr` backups |
| `--cache-dir` | `LIBRARYSYNC_CACHE_DIR` | `./cache` | SHA-256 index, transfer state, and covers cache |
| `--bind` / `--host` | `LIBRARYSYNC_BIND` | `0.0.0.0` | Comma-separated bind IP(s) |
| `--port` | `LIBRARYSYNC_PORT` | `8093` | HTTP listen port |
| `--token` | `LIBRARYSYNC_TOKEN` | *(auto-generated)* | Bearer access token (min 32 chars) |
| `--max-gb` | `LIBRARYSYNC_MAX_GB` | `40` | E-reader total capacity (GiB) |
| `--reserve-gb` | `LIBRARYSYNC_RESERVE_GB` | `4` | Safety reserve (GiB) |
| `--device-name` | `LIBRARYSYNC_DEVICE_NAME` | `E-Reader` | Device label shown in UI |
| `--library-name` | `LIBRARYSYNC_LIBRARY_NAME` | `LibrarySync` | Library title shown in UI |

See [`systemd/librarysync-server.service.example`](systemd/librarysync-server.service.example) for running as a systemd service.

## Development

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
```

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## AI Disclosure

Developed with assistance from language models for code, tests, and documentation.

## License

See [LICENSE](LICENSE).
