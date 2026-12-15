# LibrarySync Server — Advanced Reference

Technical documentation for CLI administration, environment configuration, multi-device family profiles, and the HTTP/1.1 sync protocol.

## CLI Subcommands

Run via `librarysync-server <command>` or `python3 -m librarysync_server <command>`.

| Command | Key Options | Description |
| :--- | :--- | :--- |
| `serve` | `--quiet-token` | Start the HTTP/1.1 server and Web UI |
| `init` | `--force`, `--write-client-json <path>` | Initialize `server.json` and data directories |
| `token` | `--device <id>`, `--uri`, `--json` | Print Web UI URL, access token, and `lsync://` pairing URI |
| `devices` | `--json` | List configured family device profiles |
| `status` | `--device <id>`, `--json` | Show library index, storage quota, and sync status |
| `list` | `--device <id>`, `--path <rel>`, `--json` | List library folder contents and selection state |
| `select` | `--device <id>`, `--all`, `--clear`, `--path`, `--add`, `--remove`, `--json-paths`, `--force` | Update synced paths (`--remove` expands parent folders into remaining siblings) |
| `manifest` | `--device <id>`, `--output <file>`, `--full`, `--no-limit` | Build and inspect the device sync manifest JSON |
| `hash` | `--force` | Scan the library and rebuild the SHA-256 index |

All commands accept the common configuration flags below. Commands that operate per device (`status`, `list`, `select`, `manifest`, and `token`) accept `--device <id>` (defaulting to `default_device_id`).

## Environment Variables & CLI Flags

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

## Multi-Device Family Architecture

A single `librarysync-server` instance can serve multiple e-readers from one shared book folder:

- **Isolated selection & quotas:** Each device profile stores its own `selected_paths` (`null` / `["*"]` for full library or a list of relative paths), `max_bytes`, and `reserve_bytes`. Toggling books or folders for one device never affects another.
- **Namespace isolation (`library_id`):** The default device uses the root `library_id` UUID from `server.json`; additional devices receive `<library_id>:<device_id>` so KOReader tracks each e-reader's synced state independently.
- **Per-device `.sdr` sidecar backups:** Reading-note archives for the default device are stored under `sidecars/`, while secondary devices are isolated in `sidecars/<device_id>/` (with path-traversal checks).
- **Sync-only device tokens:** Each secondary device gets a dedicated sync bearer token (or scoped `/d/<device_id>/v1/*` endpoint). Sync-only tokens can access `/v1/*` and `/d/<id>/v1/*`, and are explicitly blocked with `403 Forbidden` on all `/api/ui/*` Web UI admin routes. Only the master `LIBRARYSYNC_TOKEN` can unlock the Web UI.

## Ignoring Folders & Files (`ignore_paths` & `.librarysyncignore`)

If you point `librarysync-server` directly at an existing `~/Books` directory, you can exclude specific folders, filenames, or glob patterns without reorganizing files on disk:

- **Web UI / `server.json` (`ignore_paths`):** Configure patterns in **Settings → Ignored folders / paths (one per line)** (stored as a normalized top-level `"ignore_paths"` array in `server.json` and editable via `POST /api/ui/settings`).
- **`.librarysyncignore` file:** Optionally place a `.librarysyncignore` file in the root of `library_dir` with one pattern per line (blank lines and `#` comments are ignored).
- **Pattern matching:**
  - Exact relative path (e.g., `Archive`, `Comics/Drafts`) excludes that entry and everything underneath it.
  - Single-segment name without `/` (e.g., `private_notes`) matches any file or folder with that basename anywhere in the library.
  - Glob patterns (e.g., `*.tmp`, `Drafts/*`) match via `fnmatch` rules.
- Ignored entries are excluded from `/v1/manifest`, `hash` index builds, `/api/ui/browse` listings and subdirectory counts, `/api/ui/search`, `/api/ui/cover`, `/api/ui/file`, `/api/ui/preview`, and cannot be targeted by upload, mkdir, or move operations. Traversal (`..`), absolute paths (`/`), and backslashes (`\`) are rejected.

## Custom Folder Covers & Recursive Search

- **Custom Folder Covers (`.cover.jpg` / `.cover.jpeg` / `.cover.png` / `.cover.webp`):**
  - Place a `.cover.*` image inside any folder or use the Web UI **Cover** button (`POST /api/ui/cover?path=<rel_dir>` with raw `image/jpeg|png|webp` or `multipart/form-data` `file` up to 10 MiB; `DELETE /api/ui/cover?path=<rel_dir>` resets to automatic inheritance).
  - `.cover.*` takes highest priority over `cover.jpg` and child-book cover inheritance, immediately invalidates cached thumbnails/`ETag`, and is automatically excluded from `/v1/manifest` and `/api/ui/browse` because it starts with `.`.
- **Recursive Library Search (`GET /api/ui/search?q=<query>&path=<scope>&device=<id>`):**
  - Performs an in-memory multi-token search across folder and file relative paths under `scope` (or the entire library when omitted), strictly respecting `ignore_paths` / `.librarysyncignore` and capping results at 200 items (`truncated: true` if exceeded).
- **Quick Sync Tree (`GET /api/ui/tree`):** Returns the top-level & second-level folder hierarchy with quota state so users can toggle synced folders at a glance from **Manage Sync**.
- **Kindle Notebook Viewer & Exporter (`GET /api/ui/notebook/export?path=<rel>&format=pdf|xopp|png_zip`):**
  - Decodes KOReader `notebook.koplugin` `.scribe` (Bitser v1) and `.xopp` notebooks natively in pure Python without external PDF libraries.
  - Serves inline multi-page vector PDF previews in the built-in reader and downloads in **PDF**, **Xournal++ (`.xopp`)**, or **PNG pages (`.zip`)**, controlled by the `notebook_export_format` setting (`ask`, `pdf`, `xopp`, `png_zip`).

## HTTP/1.1 Sync Protocol

The server speaks standard HTTP/1.1 (`Keep-Alive`) over LAN or Tailscale, compatible with `librarysync.koplugin`:

- `GET /v1/manifest` (or `/d/<id>/v1/manifest`, `/manifest.json`): Returns the device's active file list, SHA-256 digests, and snapshot metadata. Supports `gzip` compression and `ETag` / `304 Not Modified` conditional requests.
- `GET /v1/files/<sha256>` (or `/d/<id>/v1/files/<sha256>`): Streams a selected book by its SHA-256 digest with `ETag`, `Accept-Ranges: bytes`, and `206 Partial Content` byte-range support for parallel multi-stream downloads and resume.
- `GET` / `POST /v1/sidecars` (plus `/v1/sidecars/download`, `/v1/sidecars/upload`, and `/v1/transfer/status`): Lists, downloads, and uploads `.sdr` sidecar `.tar` backups before updates or removals, and reports live transfer progress to the Web UI banner.

## Systemd Service

An example unit file is provided at [`systemd/librarysync-server.service.example`](../systemd/librarysync-server.service.example) with hardened sandboxing (`ReadOnlyPaths` on the books folder, `ReadWritePaths` on config, sidecars, and cache).

## Running Tests

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
```
