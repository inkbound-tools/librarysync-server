# <img src="icon.png" alt="" height="42" align="absmiddle"> LibrarySync Server

[![Release](https://img.shields.io/github/v/release/inkbound-tools/librarysync-server)](https://github.com/inkbound-tools/librarysync-server/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/inkbound-tools/librarysync-server/ci.yaml?label=CI)](https://github.com/inkbound-tools/librarysync-server/actions/workflows/ci.yaml)
[![KOReader](https://img.shields.io/badge/KOReader-Compatible-2ea44f)](https://github.com/inkbound-tools/librarysync.koplugin)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor-%E2%9D%A4-ea4aaa?logo=github&style=flat)](https://github.com/sponsors/pierspad) [![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-Donate-yellow?logo=buymeacoffee)](https://buymeacoffee.com/pierspad) [![Ko-fi](https://img.shields.io/badge/Ko--fi-Support-ff5e5b?logo=ko-fi)](https://ko-fi.com/pierspad)

Self-hosted e-book, manga, and Kindle notebook Web Library with an inline EPUB/CBZ/PDF/`.scribe` reader and fast multi-device sync server for [librarysync.koplugin](https://github.com/inkbound-tools/librarysync.koplugin) on KOReader.
Browse your library from any browser with crisp compressed covers, manage sync queues per device via drag-and-drop or the quick folder Sync Tree, read & export `.scribe` / `.xopp` notebooks (PDF, Xournal++, or PNG), and sync over LAN or Tailscale with parallel downloads and `.sdr` reading-note backups.

![LibrarySync Web UI](docs/screenshot.png)

## Quick Start

1. **Start the server** (Docker with `ghcr.io/inkbound-tools/librarysync-server:latest` or Python 3.10+):
   ```sh
   docker compose up -d
   # OR without Docker:
   python3 -m librarysync_server serve --library-dir /path/to/books --config ./server.json
   ```
2. **Get your Access Token & pairing code** — **the server automatically generates both** your Access Token and `lsync://` code on first run (never created on the e-reader). Read them from `docker compose logs librarysync`, `librarysync-server token`, or `server.json`, then open `http://<SERVER-IP>:8093` and unlock the Web UI.
3. **Select books & pair KOReader** — drag folders or books **above or below the Sync Line** for each device, then click **KOReader Pairing** in the top bar to download `client.json` or copy the `lsync://...` code into KOReader (**Tools → Library Sync → Quick setup**).

## How Sync Handles Your Files

| Where the file is | What happens on next sync |
| :--- | :--- |
| Item **above the Sync Line** | Downloaded or updated on your e-reader automatically |
| Item dragged **below the Sync Line** | Kept safely on the server; removed from the e-reader (`.sdr` notes backed up first, empty managed folders pruned) |
| Sent directly (**LocalSend**, USB, notebooks) | **Never touched or deleted** by sync — stays local-only on the e-reader |
| Synced book deleted manually on e-reader | Re-downloaded on next sync unless moved below the Sync Line first |
| Excluded via **`ignore_paths`** or `.librarysyncignore` | Hidden from Web UI browsing, covers, search, and sync manifests without moving files on disk |
| Custom folder covers (`.cover.jpg\|png\|webp`) | Displayed in the Web UI (via the **Cover** button) without ever syncing to KOReader |
| Native Kindle notebooks (`.scribe` / `.xopp` in `Quaderni Kindle`) | Rendered in-browser as multi-page PDF and exportable as **PDF**, **Xournal++ (`.xopp`)**, or **PNG `.zip`** |

## Remote Sync via Tailscale

Local Wi-Fi (`http://<SERVER-LAN-IP>:8093`) works directly out of the box. To sync from anywhere outside your home network without opening router ports:

1. Install **Tailscale** on the server host running `librarysync-server` (or put it behind Tailscale Serve / Caddy HTTPS).
2. Install **[koreader-tailscale](https://github.com/victoria-riley-barnett/koreader-tailscale)** on your KOReader device and connect it to the same tailnet.
3. Include both your LAN URL and Tailscale URL (e.g. `http://192.168.1.10:8093` and `http://100.x.y.z:8093`) in `client.json` (`server_urls`). KOReader automatically prefers LAN at home and routes through Tailscale when away.

## Setup with an AI Agent

Paste this prompt into any AI coding assistant to deploy and pair `librarysync-server` on your machine:

```text
Deploy librarysync-server (https://github.com/inkbound-tools/librarysync-server) using Docker Compose (ghcr.io/inkbound-tools/librarysync-server:latest) or Python (`python3 -m librarysync_server serve`), mount my books folder at `/path/to/books`, start the server on port 8093, and print the Web UI URL, Access Token, and KOReader `lsync://` pairing code / `client.json`.
```

## Advanced Documentation

CLI flags, environment variables, multi-device architecture, HTTP/1.1 sync protocol, and `systemd` setup live in [`docs/ADVANCED.md`](docs/ADVANCED.md).

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## AI Disclosure

Developed with assistance from language models for code, tests, and documentation.

## License

See [LICENSE](LICENSE).
