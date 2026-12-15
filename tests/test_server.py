"""Comprehensive unit and integration tests for librarysync_server."""
from __future__ import annotations

from contextlib import redirect_stdout
import gzip
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import threading
import unittest
import zipfile

from librarysync_server.__main__ import main as cli_main
from librarysync_server.covers import CoverCache, _extract_epub_cover
from librarysync_server.server import (
    FastHTTPServer,
    GiB,
    Library,
    _is_ignored_rel,
    _load_ignore_rules,
    atomic_json,
    make_handler,
    normalize_ignore_paths,
)

# Minimal 1x1 PNG bytes
PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
)
# Minimal 2x2 PNG bytes (visually distinct size/header)
PNG_2X2 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x02\x00\x00\x00\x02"
    b"\x08\x02\x00\x00\x00\xfd\xd4\x9as\x00\x00\x00\x16IDATx\x9cc\xf8\x0f"
    b"\x04\x0c\x0c\x0c\x0c\x8c\x0f\x04\x0c\x00\x00\x1e\x02\x03\xfd\x7f\x03"
    b"\x8f\x8a\x00\x00\x00\x00IEND\xaeB`\x82"
)


def make_cbz(path: Path, pages: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in pages.items():
            zf.writestr(name, data)


def make_epub(path: Path, cover_bytes: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    container_xml = (
        '<?xml version="1.0"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        "<rootfiles>"
        '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
        "</rootfiles>"
        "</container>"
    )
    content_opf = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Test EPUB Title</dc:title>"
        "<dc:creator>Test Author</dc:creator>"
        '<meta name="cover" content="cov-item"/>'
        "</metadata>"
        "<manifest>"
        '<item id="cov-item" href="images/cover.png" media-type="image/png"/>'
        '<item id="ch1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>'
        "</manifest>"
        "</package>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", container_xml)
        zf.writestr("OEBPS/content.opf", content_opf)
        zf.writestr("OEBPS/images/cover.png", cover_bytes)
        zf.writestr("OEBPS/text/ch1.xhtml", "<html><body><p>Hello</p></body></html>")


def make_sdr_tar(valid: bool = True) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        data = b"return { page = 42 }\n"
        info = tarfile.TarInfo(
            name="Novel.sdr/metadata.epub.lua" if valid else "../escape.txt"
        )
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class LibrarySyncServerTest(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["LIBRARYSYNC_QUIET"] = "1"
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.lib_dir = self.root / "library"
        self.sidecars_dir = self.root / "sidecars"
        self.cache_dir = self.root / "cache"
        self.config_path = self.root / "server.json"
        self.lib_dir.mkdir()

        # Populate test library
        make_cbz(self.lib_dir / "Manga" / "Vol01.cbz", {
            "page10.png": PNG_2X2,
            "page2.png": PNG_1X1,
        })
        make_cbz(self.lib_dir / "Manga" / "Vol02.cbz", {"001.png": PNG_1X1})
        make_epub(self.lib_dir / "Manga" / "Extras" / "Guide.epub", PNG_1X1)
        (self.lib_dir / "Manga" / "Extras" / "Artbook.txt").write_bytes(b"0123456789ABCDEF" * 4)
        make_epub(self.lib_dir / "Dune.epub", PNG_1X1)
        (self.lib_dir / "Notes <script>.txt").write_text("Plain text book\nLine 2", encoding="utf-8")

        self.token = "a" * 64
        self.config = {
            "version": 1,
            "library_id": "11111111-2222-3333-4444-555555555555",
            "token": self.token,
            "library_dir": str(self.lib_dir),
            "sidecars_dir": str(self.sidecars_dir),
            "cache_dir": str(self.cache_dir),
            "selected_paths": None,
            "bind": ["127.0.0.1"],
            "port": 0,
            "max_bytes": 100 * 1024 * 1024,
            "reserve_bytes": 10 * 1024 * 1024,
            "library_name": "Test Library",
            "device_name": "Test Reader",
            "parallel_downloads": 4,
            "preset": "custom",
        }
        atomic_json(self.config_path, self.config)
        self.library = Library(self.config, self.config_path)
        self.server = FastHTTPServer(("127.0.0.1", 0), make_handler(self.library))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _req(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        req_headers = dict(headers or {})
        if token is not None:
            req_headers["Authorization"] = f"Bearer {token}"
        conn.request(method, path, body=body, headers=req_headers)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
        return resp.status, resp_headers, data

    def test_auth_and_public_endpoints(self) -> None:
        code, _, html_body = self._req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"LibrarySync", html_body)
        self.assertNotIn(self.token.encode(), html_body)

        code, _, health_raw = self._req("GET", "/health")
        self.assertEqual(code, 200)
        health = json.loads(health_raw)
        self.assertTrue(health["ok"])
        self.assertEqual(health["library_name"], "Test Library")
        self.assertNotIn(self.token, health_raw.decode())
        self.assertNotIn("library_id", health)

        protected = [
            ("GET", "/v1/manifest"),
            ("GET", "/manifest.json"),
            ("GET", "/v1/files/" + "0" * 64),
            ("GET", "/v1/sidecars"),
            ("GET", "/api/ui/overview"),
            ("GET", "/api/ui/browse"),
            ("GET", "/api/ui/cover?path=Dune.epub"),
            ("GET", "/api/ui/file?path=Dune.epub"),
            ("GET", "/api/ui/pairing"),
            ("GET", "/api/ui/sidecars"),
            ("POST", "/api/ui/select"),
            ("POST", "/api/ui/settings"),
            ("POST", "/api/ui/upload"),
            ("POST", "/api/ui/mkdir"),
            ("POST", "/api/ui/move"),
            ("POST", "/v1/sidecars"),
            ("POST", "/v1/sidecars/upload"),
            ("POST", "/v1/transfer/status"),
        ]
        for method, path in protected:
            st, _, _ = self._req(method, path)
            self.assertEqual(st, 401, f"Expected 401 for {method} {path}")

        # Token in query string must not authenticate
        st, _, _ = self._req("GET", f"/api/ui/overview?token={self.token}")
        self.assertEqual(st, 401)

    def test_manifest_and_range_downloads(self) -> None:
        st, _, raw = self._req("GET", "/v1/manifest", token=self.token)
        self.assertEqual(st, 200)
        manifest = json.loads(raw)
        self.assertEqual(manifest["version"], 1)
        self.assertEqual(manifest["library_id"], self.config["library_id"])
        self.assertEqual(manifest["library_name"], "Test Library")
        self.assertEqual(manifest["device_name"], "Test Reader")
        self.assertEqual(manifest["total_files"], 6)
        self.assertTrue((self.cache_dir / "index.json").is_file())
        self.assertTrue((self.cache_dir / "transfer_state.json").is_file())

        # Alias /manifest.json matches
        st2, _, raw2 = self._req("GET", "/manifest.json", token=self.token)
        self.assertEqual(st2, 200)
        self.assertEqual(json.loads(raw2)["snapshot_id"], manifest["snapshot_id"])

        art = next(f for f in manifest["files"] if f["path"] == "Manga/Extras/Artbook.txt")
        expected_bytes = (self.lib_dir / "Manga" / "Extras" / "Artbook.txt").read_bytes()
        self.assertEqual(art["sha256"], hashlib.sha256(expected_bytes).hexdigest())

        # Range 206 partial request
        st, hdrs, part = self._req(
            "GET",
            f"/v1/files/{art['sha256']}",
            token=self.token,
            headers={"Range": "bytes=4-15"},
        )
        self.assertEqual(st, 206)
        self.assertEqual(part, expected_bytes[4:16])
        self.assertEqual(hdrs["content-range"], f"bytes 4-15/{len(expected_bytes)}")
        self.assertEqual(hdrs["accept-ranges"], "bytes")

        # Invalid range -> 416
        st_bad, _, _ = self._req(
            "GET",
            f"/v1/files/{art['sha256']}",
            token=self.token,
            headers={"Range": "bytes=99999-"},
        )
        self.assertEqual(st_bad, 416)

        # Full download records served digest in transfer state
        st_full, _, full_data = self._req("GET", f"/v1/files/{art['sha256']}", token=self.token)
        self.assertEqual(st_full, 200)
        self.assertEqual(full_data, expected_bytes)

        _, _, ov_raw = self._req("GET", "/api/ui/overview", token=self.token)
        ov = json.loads(ov_raw)
        self.assertEqual(ov["transfer"]["done_files"], 1)

    def test_smart_folder_expansion_and_collapse(self) -> None:
        # Initially entire library selected (selected_paths is None).
        # Deselect one nested file -> expands Manga and Manga/Extras cleanly.
        st, _, body = self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "action": "toggle",
                "path": "Manga/Extras/Artbook.txt",
                "selected": False,
            }).encode(),
        )
        self.assertEqual(st, 200, body)
        saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertIsInstance(saved["selected_paths"], list)
        sel = set(saved["selected_paths"])
        self.assertIn("Dune.epub", sel)
        self.assertIn("Notes <script>.txt", sel)
        self.assertIn("Manga/Vol01.cbz", sel)
        self.assertIn("Manga/Vol02.cbz", sel)
        self.assertIn("Manga/Extras/Guide.epub", sel)
        self.assertNotIn("Manga/Extras/Artbook.txt", sel)
        self.assertNotIn("Manga", sel)

        # Verify browse reflects partial sync_state on Manga and Manga/Extras
        st_b, _, browse_raw = self._req("GET", "/api/ui/browse", token=self.token)
        self.assertEqual(st_b, 200)
        browse_root = json.loads(browse_raw)
        manga_item = next(i for i in browse_root["items"] if i["name"] == "Manga")
        self.assertEqual(manga_item["sync_state"], "partial")

        # Re-selecting Artbook.txt collapses Manga/Extras and Manga back up!
        st2, _, _ = self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "action": "toggle",
                "path": "Manga/Extras/Artbook.txt",
                "selected": True,
            }).encode(),
        )
        self.assertEqual(st2, 200)
        saved2 = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertIn("Manga", saved2["selected_paths"])
        self.assertNotIn("Manga/Extras/Artbook.txt", saved2["selected_paths"])

    def test_quota_enforcement_and_force(self) -> None:
        # Shrink max_bytes=1000, reserve_bytes=950 => usable=50 bytes (less than Artbook.txt 64 bytes)
        st_s, _, _ = self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "max_bytes": 100 * 1024 * 1024,
                "reserve_bytes": 100 * 1024 * 1024 - 50,
            }).encode(),
        )
        self.assertEqual(st_s, 200)

        # Clear first
        self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"action": "clear"}).encode(),
        )

        # Selecting 64-byte Artbook.txt without force -> 409 QUOTA_EXCEEDED
        st_q, _, q_raw = self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"action": "add", "paths": ["Manga/Extras/Artbook.txt"]}).encode(),
        )
        self.assertEqual(st_q, 409)
        self.assertEqual(json.loads(q_raw)["code"], "QUOTA_EXCEEDED")

        # Force=true succeeds with warning
        st_f, _, f_raw = self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"action": "add", "paths": ["Manga/Extras/Artbook.txt"], "force": True}).encode(),
        )
        self.assertEqual(st_f, 200)
        self.assertIsNotNone(json.loads(f_raw).get("warning"))

    def test_cover_extraction_and_svg_fallback(self) -> None:
        # CBZ natural sort: page2.png should beat page10.png
        st, hdrs, cbz_cov = self._req("GET", "/api/ui/cover?path=Manga/Vol01.cbz", token=self.token)
        self.assertEqual(st, 200)
        self.assertIn(hdrs["content-type"], ("image/jpeg", "image/png"))
        self.assertTrue((self.cache_dir / "covers").is_dir())
        self.assertTrue(any((self.cache_dir / "covers").iterdir()))

        # Verify natural sort explicitly chose non-blank page2 over page10
        from librarysync_server.covers import _extract_comic_cover
        from PIL import Image as _PILImage
        sort_cbz = self.root / "nat_sort.cbz"
        buf_a = io.BytesIO()
        im_a = _PILImage.new("RGB", (16, 16), (15, 25, 90))
        im_a.paste((240, 180, 30), (0, 0, 8, 16))
        im_a.save(buf_a, format="PNG")
        buf_b = io.BytesIO()
        im_b = _PILImage.new("RGB", (16, 16), (140, 30, 30))
        im_b.paste((230, 230, 240), (0, 0, 8, 16))
        im_b.save(buf_b, format="PNG")
        make_cbz(sort_cbz, {"page10.png": buf_b.getvalue(), "page2.png": buf_a.getvalue()})
        raw_first = _extract_comic_cover(sort_cbz)
        self.assertEqual(raw_first, buf_a.getvalue())

        # EPUB cover extraction
        raw_epub = _extract_epub_cover(self.lib_dir / "Dune.epub")
        self.assertEqual(raw_epub, PNG_1X1)
        st_e, _, _ = self._req("GET", "/api/ui/cover?path=Dune.epub", token=self.token)
        self.assertEqual(st_e, 200)

        # TXT SVG fallback escapes HTML/XSS characters
        st_t, hdrs_t, svg_raw = self._req("GET", "/api/ui/cover?path=Notes%20%3Cscript%3E.txt", token=self.token)
        self.assertEqual(st_t, 200)
        self.assertEqual(hdrs_t["content-type"], "image/svg+xml")
        svg_text = svg_raw.decode("utf-8")
        self.assertNotIn("<script>", svg_text)
        self.assertIn("&lt;script&gt;", svg_text)

        # Folder cover inheritance
        st_d, hdrs_d, _ = self._req("GET", "/api/ui/cover?path=Manga", token=self.token)
        self.assertEqual(st_d, 200)
        self.assertIn(hdrs_d["content-type"], ("image/jpeg", "image/png"))

    def test_path_traversal_and_symlink_escape_rejected(self) -> None:
        outside = self.root / "secret.epub"
        outside.write_bytes(b"secret")
        escape_link = self.lib_dir / "escape.epub"
        escape_link.symlink_to(outside)

        for bad_path in ("../secret.epub", "/etc/passwd", ".hidden", "Book.sdr/meta.lua", "escape.epub"):
            st, _, _ = self._req("GET", f"/api/ui/cover?path={bad_path}", token=self.token)
            self.assertIn(st, (400, 404), f"Expected rejection for {bad_path}, got {st}")

            st2, _, _ = self._req(
                "POST",
                "/api/ui/select",
                token=self.token,
                headers={"Content-Type": "application/json"},
                body=json.dumps({"action": "add", "paths": [bad_path]}).encode(),
            )
            self.assertEqual(st2, 400, f"Expected 400 for select {bad_path}")

    def test_sidecar_upload_list_download_and_validation(self) -> None:
        bad_tar = make_sdr_tar(valid=False)
        st_bad, _, _ = self._req(
            "POST",
            "/v1/sidecars",
            token=self.token,
            headers={"Content-Type": "application/x-tar"},
            body=bad_tar,
        )
        self.assertEqual(st_bad, 400)

        good_tar = make_sdr_tar(valid=True)
        st_ok, _, res_raw = self._req(
            "POST",
            "/v1/sidecars/upload",
            token=self.token,
            headers={"Content-Type": "application/x-tar"},
            body=good_tar,
        )
        self.assertEqual(st_ok, 200)
        res = json.loads(res_raw)
        self.assertTrue(res["stored"])
        self.assertEqual(res["files"], 1)

        st_l, _, list_raw = self._req("GET", "/v1/sidecars", token=self.token)
        self.assertEqual(st_l, 200)
        sidecars = json.loads(list_raw)["sidecars"]
        self.assertEqual(len(sidecars), 1)
        name = sidecars[0]["name"]

        st_dl, _, dl_raw = self._req("GET", f"/v1/sidecars/download?name={name}", token=self.token)
        self.assertEqual(st_dl, 200)
        self.assertEqual(dl_raw, good_tar)

    def test_backward_compatible_config_reload_and_preservation(self) -> None:
        legacy_cfg_path = self.root / "legacy_server.json"
        legacy_sidecars = self.root / "legacy_sidecars"
        legacy_cfg = {
            "version": 1,
            "library_id": "99999999-8888-7777-6666-555555555555",
            "token": "b" * 64,
            "library_dir": str(self.lib_dir),
            "sidecar_backup_dir": str(legacy_sidecars),
            "selected_paths": ["Dune.epub"],
            "bind": ["127.0.0.1"],
            "port": 8099,
            "max_bytes": 40 * GiB,
            "reserve_bytes": 4 * GiB,
            "custom_owner_note": "keep-me",
        }
        atomic_json(legacy_cfg_path, legacy_cfg)

        lib = Library(json.loads(legacy_cfg_path.read_text(encoding="utf-8")), legacy_cfg_path)
        snap = lib.manifest()
        self.assertEqual(len(snap["files"]), 1)
        self.assertEqual(snap["files"][0]["path"], "Dune.epub")

        lib.update_settings({"library_name": "Reloaded Lib"})
        reloaded = json.loads(legacy_cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(reloaded["library_name"], "Reloaded Lib")
        self.assertEqual(reloaded["sidecar_backup_dir"], str(legacy_sidecars))
        self.assertEqual(reloaded["custom_owner_note"], "keep-me")
        self.assertEqual(reloaded["selected_paths"], ["Dune.epub"])

    def test_cli_commands(self) -> None:
        cli_cfg = self.root / "cli_server.json"
        rc = cli_main([
            "init",
            "--config", str(cli_cfg),
            "--library-dir", str(self.lib_dir),
            "--bind", "127.0.0.1",
            "--port", "8094",
        ])
        self.assertEqual(rc, 0)
        self.assertTrue(cli_cfg.is_file())
        self.assertEqual(cli_main(["hash", "--config", str(cli_cfg)]), 0)
        self.assertEqual(cli_main(["list", "--config", str(cli_cfg), "--json"]), 0)
        self.assertEqual(cli_main(["select", "--config", str(cli_cfg), "--path", "Dune.epub"]), 0)
        self.assertEqual(cli_main(["manifest", "--config", str(cli_cfg)]), 0)
        self.assertEqual(cli_main(["status", "--config", str(cli_cfg), "--json"]), 0)

        # Default branding is LibrarySync
        cfg_obj = json.loads(cli_cfg.read_text(encoding="utf-8"))
        self.assertEqual(cfg_obj["library_name"], "LibrarySync")

        # token subcommand (default, --uri, --json, missing config)
        buf_def = io.StringIO()
        with redirect_stdout(buf_def):
            self.assertEqual(cli_main(["token", "--config", str(cli_cfg)]), 0)
        out_def = buf_def.getvalue()
        self.assertIn(cfg_obj["token"], out_def)
        self.assertIn("lsync://", out_def)
        self.assertIn("http://127.0.0.1:8094/", out_def)

        buf_uri = io.StringIO()
        with redirect_stdout(buf_uri):
            self.assertEqual(cli_main(["token", "--config", str(cli_cfg), "--uri"]), 0)
        self.assertTrue(buf_uri.getvalue().strip().startswith("lsync://"))

        buf_json = io.StringIO()
        with redirect_stdout(buf_json):
            self.assertEqual(cli_main(["token", "--config", str(cli_cfg), "--json"]), 0)
        tok_json = json.loads(buf_json.getvalue())
        self.assertEqual(tok_json["token"], cfg_obj["token"])
        self.assertTrue(tok_json["pairing_code"].startswith("lsync://"))
        self.assertEqual(tok_json["web_ui"], "http://127.0.0.1:8094/")

        with self.assertRaises(SystemExit):
            cli_main(["token", "--config", str(self.root / "missing_server.json")])

    def test_epub_spine_chapter_extraction_and_xss_sanitization(self) -> None:
        epub_path = self.lib_dir / "ReaderTest.epub"
        container_xml = (
            '<?xml version="1.0"?>'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="EPUB/package.opf" media-type="application/oebps-package+xml"/></rootfiles>'
            "</container>"
        )
        package_opf = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "<dc:title>Sanitizer Book</dc:title><dc:creator>Author</dc:creator>"
            "</metadata>"
            "<manifest>"
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            '<item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="c2" href="ch2.xhtml" media-type="application/xhtml+xml"/>'
            "</manifest>"
            "<spine>"
            '<itemref idref="c2"/>'
            '<itemref idref="c1"/>'
            "</spine>"
            "</package>"
        )
        nav_xhtml = (
            '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            '<nav><ol>'
            '<li><a href="ch2.xhtml">Prologue First</a></li>'
            '<li><a href="ch1.xhtml">Chapter One</a></li>'
            "</ol></nav></body></html>"
        )
        ch2_xhtml = (
            '<html><head><style>body{color:red}</style><script>alert(1)</script></head>'
            '<body onload="evil()">'
            '<h1 id="top" onclick="alert(2)">Prologue</h1>'
            '<p class="lead">Safe <em>italic</em> and <strong>bold</strong>.</p>'
            '<script>window.pwn=1;</script>'
            '<iframe src="https://evil.example"></iframe>'
            '<object data="x"></object><embed src="x">'
            '<link rel="stylesheet" href="x.css">'
            '<a href="javascript:alert(3)" onclick="x()">Bad Link</a>'
            '<a href="&#106;avascript:alert(4)">Entity Bad</a>'
            '<a href="data:text/html,&lt;script&gt;alert(5)&lt;/script&gt;">Data Bad</a>'
            '<a href="ch1.xhtml#sec2">Good Anchor</a>'
            '<a href="https://example.org/notes">External</a>'
            "</body></html>"
        )
        ch1_xhtml = "<html><body><h1>Chapter One</h1><p>Content</p></body></html>"
        with zipfile.ZipFile(epub_path, "w") as zf:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr("META-INF/container.xml", container_xml)
            zf.writestr("EPUB/package.opf", package_opf)
            zf.writestr("EPUB/nav.xhtml", nav_xhtml)
            zf.writestr("EPUB/ch1.xhtml", ch1_xhtml)
            zf.writestr("EPUB/ch2.xhtml", ch2_xhtml)

        st_i, _, raw_i = self._req("GET", "/api/ui/preview?info=1&path=ReaderTest.epub", token=self.token)
        self.assertEqual(st_i, 200)
        info = json.loads(raw_i)
        self.assertEqual(info["chapter_count"], 2)
        # Spine order puts ch2 ("Prologue First") before ch1 ("Chapter One")
        self.assertEqual(info["chapters"], ["Prologue First", "Chapter One"])

        st_c, _, raw_c = self._req("GET", "/api/ui/preview?path=ReaderTest.epub&chapter=0", token=self.token)
        self.assertEqual(st_c, 200)
        ch_data = json.loads(raw_c)
        self.assertEqual(ch_data["chapter"], 0)
        self.assertEqual(ch_data["chapter_count"], 2)
        self.assertEqual(ch_data["title"], "Prologue First")
        sanitized = ch_data["html"]
        self.assertIn('<h1 id="top">Prologue</h1>', sanitized)
        self.assertIn("<p>Safe <em>italic</em> and <strong>bold</strong>.</p>", sanitized)
        self.assertIn('<a href="#sec2">Good Anchor</a>', sanitized)
        self.assertIn('href="https://example.org/notes"', sanitized)
        for bad in ("<script", "<style", "<iframe", "<object", "<embed", "<link", "onclick", "onload", "javascript:", "data:text/html", "alert("):
            self.assertNotIn(bad, sanitized.lower())

        st_404, _, _ = self._req("GET", "/api/ui/preview?path=ReaderTest.epub&chapter=99", token=self.token)
        self.assertEqual(st_404, 404)

    def test_upload_mkdir_and_move_with_selection_updates(self) -> None:
        # Start with explicit selected_paths list
        st_sel, _, _ = self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"selected_paths": ["Dune.epub"]}).encode(),
        )
        self.assertEqual(st_sel, 200)

        # Create folder
        st_mk, _, mk_raw = self._req(
            "POST",
            "/api/ui/mkdir",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"path": "", "name": "SciFi"}).encode(),
        )
        self.assertEqual(st_mk, 200, mk_raw)
        self.assertTrue((self.lib_dir / "SciFi").is_dir())

        # Reject bad folder names
        for bad_name in ("../escape", ".hidden", "bad.sdr", "a/b", ""):
            st_bad, _, _ = self._req(
                "POST",
                "/api/ui/mkdir",
                token=self.token,
                headers={"Content-Type": "application/json"},
                body=json.dumps({"path": "", "name": bad_name}).encode(),
            )
            self.assertEqual(st_bad, 400)

        # Multipart upload without auto_sync first so SciFi contains an unselected file
        boundary = "----LibSyncBoundary123"
        mp_body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="path"\r\n\r\n'
            "SciFi\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="Hyperion.txt"\r\n'
            "Content-Type: text/plain\r\n\r\n"
            "Hyperion text\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")
        st_mp, _, mp_raw = self._req(
            "POST",
            "/api/ui/upload",
            token=self.token,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            body=mp_body,
        )
        self.assertEqual(st_mp, 200, mp_raw)
        self.assertEqual((self.lib_dir / "SciFi" / "Hyperion.txt").read_bytes(), b"Hyperion text")

        # Raw upload with X-Auto-Sync: 1 into SciFi
        raw_payload = b"New sci-fi story"
        st_up, _, up_raw = self._req(
            "POST",
            "/api/ui/upload",
            token=self.token,
            headers={
                "X-Upload-Path": "SciFi",
                "X-Upload-Filename": "Foundation.txt",
                "X-Auto-Sync": "1",
            },
            body=raw_payload,
        )
        self.assertEqual(st_up, 200, up_raw)
        up_res = json.loads(up_raw)
        self.assertEqual(up_res["path"], "SciFi/Foundation.txt")
        self.assertTrue(up_res["auto_synced"])
        self.assertEqual((self.lib_dir / "SciFi" / "Foundation.txt").read_bytes(), raw_payload)

        cfg1 = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertIn("SciFi/Foundation.txt", cfg1["selected_paths"])
        self.assertNotIn("SciFi/Hyperion.txt", cfg1["selected_paths"])

        # Reject traversal / dotfile upload
        for bad_up_name in ("../evil.txt", ".secret.txt", "book.sdr"):
            st_bad_u, _, _ = self._req(
                "POST",
                "/api/ui/upload",
                token=self.token,
                headers={"X-Upload-Path": "", "X-Upload-Filename": bad_up_name},
                body=b"nope",
            )
            self.assertEqual(st_bad_u, 400)

        # Move selected item Dune.epub -> SciFi/Dune.epub and verify selected_paths updates
        st_mv1, _, mv1_raw = self._req(
            "POST",
            "/api/ui/move",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"src": "Dune.epub", "dst_dir": "SciFi"}).encode(),
        )
        self.assertEqual(st_mv1, 200, mv1_raw)
        self.assertFalse((self.lib_dir / "Dune.epub").exists())
        self.assertTrue((self.lib_dir / "SciFi" / "Dune.epub").is_file())
        cfg2 = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertNotIn("Dune.epub", cfg2["selected_paths"])
        self.assertIn("SciFi/Dune.epub", cfg2["selected_paths"])

        # Move entire selected folder SciFi -> Manga/SciFi and verify nested selected_paths rewrite
        st_mv2, _, mv2_raw = self._req(
            "POST",
            "/api/ui/move",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"src": "SciFi", "dst_dir": "Manga"}).encode(),
        )
        self.assertEqual(st_mv2, 200, mv2_raw)
        self.assertTrue((self.lib_dir / "Manga" / "SciFi" / "Dune.epub").is_file())
        cfg3 = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertIn("Manga/SciFi/Dune.epub", cfg3["selected_paths"])

        # Reject moving a folder into itself
        st_self, _, _ = self._req(
            "POST",
            "/api/ui/move",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"src": "Manga", "dst_dir": "Manga/SciFi"}).encode(),
        )
        self.assertEqual(st_self, 400)

    def test_keepalive_pairing_preview_telemetry_and_token_rotation(self) -> None:
        # Verify HTTP/1.1 Keep-Alive over a single persistent connection
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/health")
        r1 = conn.getresponse()
        r1.read()
        self.assertEqual(r1.status, 200)

        conn.request("GET", "/api/ui/pairing", headers={"Authorization": f"Bearer {self.token}", "Host": "192.168.1.50:8093"})
        r2 = conn.getresponse()
        pair_data = json.loads(r2.read())
        self.assertEqual(r2.status, 200)
        self.assertTrue(pair_data["pairing_code"].startswith("lsync://"))
        self.assertEqual(pair_data["client_config"]["library_id"], self.config["library_id"])
        self.assertIn("http://192.168.1.50:8093", pair_data["urls"])
        conn.close()

        # Preview info & comic page
        st_p, _, p_raw = self._req("GET", "/api/ui/preview?info=1&path=Manga/Vol01.cbz", token=self.token)
        self.assertEqual(st_p, 200)
        p_info = json.loads(p_raw)
        self.assertEqual(p_info["kind"], "comic")
        self.assertEqual(p_info["pages"], 2)

        st_pg, pg_hdrs, pg_bytes = self._req("GET", "/api/ui/preview?path=Manga/Vol01.cbz&page=0", token=self.token)
        self.assertEqual(st_pg, 200)
        self.assertEqual(pg_bytes, PNG_1X1)
        self.assertEqual(pg_hdrs["x-total-pages"], "2")

        st_ep, _, ep_raw = self._req("GET", "/api/ui/preview?info=1&path=Dune.epub", token=self.token)
        self.assertEqual(st_ep, 200)
        self.assertEqual(json.loads(ep_raw)["title"], "Test EPUB Title")

        # File download disposition
        st_dl, dl_hdrs, dl_bytes = self._req("GET", "/api/ui/file?download=1&path=Manga/Extras/Artbook.txt", token=self.token)
        self.assertEqual(st_dl, 200)
        self.assertIn("attachment;", dl_hdrs["content-disposition"])
        self.assertEqual(len(dl_bytes), 64)

        # Client transfer telemetry
        st_tx, _, _ = self._req(
            "POST",
            "/v1/transfer/status",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "state": "downloading",
                "completed_files": 2,
                "total_files": 6,
                "speed_bps": 2_500_000,
                "current_path": "Dune.epub",
            }).encode(),
        )
        self.assertEqual(st_tx, 200)
        _, _, ov_raw = self._req("GET", "/api/ui/overview", token=self.token)
        ov = json.loads(ov_raw)
        self.assertTrue(ov["transfer"]["active"])
        self.assertEqual(ov["transfer"]["client_report"]["current_path"], "Dune.epub")

        # Token rotation
        st_rot, _, rot_raw = self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"rotate_token": True}).encode(),
        )
        self.assertEqual(st_rot, 200)
        new_tok = json.loads(rot_raw)["new_token"]
        self.assertNotEqual(new_tok, self.token)
        st_old, _, _ = self._req("GET", "/api/ui/overview", token=self.token)
        self.assertEqual(st_old, 401)
        st_new, _, _ = self._req("GET", "/api/ui/overview", token=new_tok)
        self.assertEqual(st_new, 200)

    def test_multi_device_crud_scoping_sidecars_move_and_cli(self) -> None:
        # 1. List initial devices -> only default
        st_list, _, list_raw = self._req("GET", "/api/ui/devices", token=self.token)
        self.assertEqual(st_list, 200)
        devs_data = json.loads(list_raw)
        self.assertEqual(devs_data["default_device_id"], "default")
        self.assertEqual(len(devs_data["devices"]), 1)
        self.assertTrue(devs_data["devices"][0]["is_default"])

        # Cannot delete default device
        st_del_def, _, _ = self._req("DELETE", "/api/ui/devices?device=default", token=self.token)
        self.assertEqual(st_del_def, 400)

        # 2. Create family device ("Marco's Kobo") with custom quota
        st_cr, _, cr_raw = self._req(
            "POST",
            "/api/ui/devices",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "name": "Marco's Kobo",
                "preset": "kobo-libra-32",
                "max_bytes": 64 * 1024 * 1024,
                "reserve_bytes": 1024 * 1024,
                "parallel_downloads": 2,
            }).encode(),
        )
        self.assertEqual(st_cr, 200, cr_raw)
        cr = json.loads(cr_raw)
        dev_id = cr["device"]["id"]
        dev_tok = cr["token"]
        self.assertEqual(dev_id, "marco-s-kobo")
        self.assertEqual(len(dev_tok), 64)
        self.assertFalse(cr["device"]["is_default"])
        self.assertTrue(cr["device"]["has_device_token"])

        # Pairing for new device returns device_sync_only token & distinct library_id
        st_pr, _, pr_raw = self._req("GET", f"/api/ui/pairing?device={dev_id}", token=self.token)
        self.assertEqual(st_pr, 200)
        pr = json.loads(pr_raw)
        self.assertEqual(pr["scope"], "device_sync_only")
        self.assertEqual(pr["client_config"]["token"], dev_tok)
        self.assertEqual(pr["client_config"]["library_id"], f"{self.config['library_id']}:{dev_id}")
        self.assertEqual(pr["client_config"]["parallel_downloads"], 2)

        # Unknown device -> 404
        st_unk, _, _ = self._req("GET", "/api/ui/overview?device=nonexistent", token=self.token)
        self.assertEqual(st_unk, 404)

        # 3. Independent selections & quotas per device
        # Default has all 6 files; Marco starts empty, select Dune.epub (1374 bytes)
        st_sel_d, _, _ = self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"device_id": dev_id, "selected_paths": ["Dune.epub"]}).encode(),
        )
        self.assertEqual(st_sel_d, 200)

        # Quota guard on Marco's Kobo (usable 4500 bytes, adding all > 4500? Wait: total library is 3373 bytes; shrink Marco max_bytes to 1500)
        self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"device_id": dev_id, "max_bytes": 64 * 1024 * 1024, "reserve_bytes": 64 * 1024 * 1024 - 1400}).encode(),
        )
        st_q, _, _ = self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"device_id": dev_id, "action": "add", "paths": ["Manga/Vol01.cbz"]}).encode(),
        )
        self.assertEqual(st_q, 409)

        # Default device remains unaffected (still has all 6 files)
        _, _, ov_def_raw = self._req("GET", "/api/ui/overview?device=default", token=self.token)
        self.assertEqual(json.loads(ov_def_raw)["selected_files"], 6)

        # 4. Device token auth: works on /v1/* scoped to Marco, forbidden (403) on /api/ui/*
        for method, ui_path in (
            ("GET", "/api/ui/overview"),
            ("GET", "/api/ui/devices"),
            ("GET", "/api/ui/browse"),
            ("POST", "/api/ui/select"),
            ("DELETE", f"/api/ui/devices?device={dev_id}"),
        ):
            st_403, _, raw_403 = self._req(method, ui_path, token=dev_tok)
            self.assertEqual(st_403, 403, f"Expected 403 on {method} {ui_path}")
            err_obj = json.loads(raw_403)
            self.assertFalse(err_obj["ok"])
            self.assertEqual(err_obj["error"], "Device sync token cannot access Web UI admin routes")

        # Device token cannot access another device via /d/default/v1/manifest
        st_cross, _, _ = self._req("GET", "/d/default/v1/manifest", token=dev_tok)
        self.assertEqual(st_cross, 403)

        # Device token gets Marco's manifest on /v1/manifest
        st_m, _, m_raw = self._req("GET", "/v1/manifest", token=dev_tok)
        self.assertEqual(st_m, 200)
        m_dev = json.loads(m_raw)
        self.assertEqual(m_dev["device_id"], dev_id)
        self.assertEqual(m_dev["library_id"], f"{self.config['library_id']}:{dev_id}")
        self.assertEqual(m_dev["total_files"], 1)
        self.assertEqual(m_dev["files"][0]["path"], "Dune.epub")

        # Device token can download Dune.epub, but NOT Manga/Vol01.cbz (not in Marco's selection)
        dune_sha = m_dev["files"][0]["sha256"]
        st_ok_f, _, _ = self._req("GET", f"/v1/files/{dune_sha}", token=dev_tok)
        self.assertEqual(st_ok_f, 200)

        _, _, m_def_raw = self._req("GET", "/v1/manifest", token=self.token)
        vol1_sha = next(f["sha256"] for f in json.loads(m_def_raw)["files"] if f["path"] == "Manga/Vol01.cbz")
        st_404_f, _, _ = self._req("GET", f"/v1/files/{vol1_sha}", token=dev_tok)
        self.assertEqual(st_404_f, 404)

        # 5. Sidecar isolation per device
        dev_tar = make_sdr_tar(valid=True)
        st_sc_up, _, _ = self._req(
            "POST",
            "/v1/sidecars",
            token=dev_tok,
            headers={"Content-Type": "application/x-tar"},
            body=dev_tar,
        )
        self.assertEqual(st_sc_up, 200)
        self.assertTrue((self.sidecars_dir / dev_id).is_dir())
        _, _, sc_dev_list = self._req("GET", "/v1/sidecars", token=dev_tok)
        self.assertEqual(len(json.loads(sc_dev_list)["sidecars"]), 1)
        _, _, sc_def_list = self._req("GET", "/v1/sidecars", token=self.token)
        self.assertEqual(len(json.loads(sc_def_list)["sidecars"]), 0)

        # 6. Move item updates selected_paths across ALL devices + mirrors default to top-level
        self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"device_id": "default", "selected_paths": ["Dune.epub"]}).encode(),
        )
        st_mv, _, mv_raw = self._req(
            "POST",
            "/api/ui/move",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"src": "Dune.epub", "dst_dir": "Manga"}).encode(),
        )
        self.assertEqual(st_mv, 200, mv_raw)
        saved_cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved_cfg["selected_paths"], ["Manga/Dune.epub"])
        self.assertEqual(saved_cfg["devices"]["default"]["selected_paths"], ["Manga/Dune.epub"])
        self.assertEqual(saved_cfg["devices"][dev_id]["selected_paths"], ["Manga/Dune.epub"])

        # 7. Rotate device sync token invalidates old device token while master still works
        st_rot, _, rot_raw = self._req(
            "POST",
            "/api/ui/devices/rotate-token",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"device_id": dev_id}).encode(),
        )
        self.assertEqual(st_rot, 200)
        new_dev_tok = json.loads(rot_raw)["token"]
        self.assertNotEqual(new_dev_tok, dev_tok)
        self.assertEqual(self._req("GET", "/v1/manifest", token=dev_tok)[0], 401)
        self.assertEqual(self._req("GET", "/v1/manifest", token=new_dev_tok)[0], 200)

        # 8. CLI --device and devices subcommand
        buf_devs = io.StringIO()
        with redirect_stdout(buf_devs):
            self.assertEqual(cli_main(["devices", "--config", str(self.config_path), "--json"]), 0)
        cli_devs = json.loads(buf_devs.getvalue())
        self.assertEqual(len(cli_devs["devices"]), 2)

        buf_tok = io.StringIO()
        with redirect_stdout(buf_tok):
            self.assertEqual(cli_main(["token", "--config", str(self.config_path), "--device", dev_id, "--json"]), 0)
        cli_tok = json.loads(buf_tok.getvalue())
        self.assertEqual(cli_tok["token"], new_dev_tok)
        self.assertEqual(cli_tok["scope"], "device_sync_only")

        self.assertEqual(cli_main(["status", "--config", str(self.config_path), "--device", dev_id, "--json"]), 0)
        self.assertEqual(cli_main(["list", "--config", str(self.config_path), "--device", dev_id, "--json"]), 0)
        self.assertEqual(cli_main(["manifest", "--config", str(self.config_path), "--device", dev_id, "--no-limit"]), 0)
        self.assertEqual(cli_main(["select", "--config", str(self.config_path), "--device", dev_id, "--clear"]), 0)

        # 9. Delete non-default device via DELETE /api/ui/devices?device=<id>
        st_del, _, del_raw = self._req("DELETE", f"/api/ui/devices?device={dev_id}", token=self.token)
        self.assertEqual(st_del, 200, del_raw)
        self.assertEqual(len(json.loads(del_raw)["devices"]), 1)
        self.assertEqual(self._req("GET", "/v1/manifest", token=new_dev_tok)[0], 401)

    def test_static_whitelist_gzip_and_etag_304(self) -> None:
        # Static whitelist: 200 + ETag + gzip + 304
        for fname, expected_ct in (
            ("styles.css", "text/css"),
            ("i18n.js", "application/javascript"),
            ("reader.js", "application/javascript"),
            ("app.js", "application/javascript"),
        ):
            st, hdrs, raw_gz = self._req(
                "GET",
                f"/static/{fname}",
                headers={"Accept-Encoding": "gzip"},
            )
            self.assertEqual(st, 200)
            self.assertIn(expected_ct, hdrs["content-type"])
            self.assertEqual(hdrs.get("content-encoding"), "gzip")
            self.assertIn("etag", hdrs)
            decompressed = gzip.decompress(raw_gz)
            self.assertGreater(len(decompressed), 512)

            st_304, _, body_304 = self._req(
                "GET",
                f"/static/{fname}",
                headers={"If-None-Match": hdrs["etag"]},
            )
            self.assertEqual(st_304, 304)
            self.assertEqual(body_304, b"")

        # Traversal or non-whitelisted static files -> 404
        for bad in ("index.html", "../server.py", "missing.js", "sub/app.js"):
            st_404, _, _ = self._req("GET", f"/static/{bad}")
            self.assertEqual(st_404, 404, f"Expected 404 for /static/{bad}")

        # Gzip + ETag + 304 on /v1/manifest
        st_m, hdrs_m, gz_m = self._req(
            "GET",
            "/v1/manifest",
            token=self.token,
            headers={"Accept-Encoding": "gzip"},
        )
        self.assertEqual(st_m, 200)
        self.assertEqual(hdrs_m.get("content-encoding"), "gzip")
        self.assertIn("etag", hdrs_m)
        manifest_obj = json.loads(gzip.decompress(gz_m))
        self.assertEqual(hdrs_m["etag"], f'"{manifest_obj["snapshot_id"]}"')

        st_m304, _, b_m304 = self._req(
            "GET",
            "/v1/manifest",
            token=self.token,
            headers={"If-None-Match": hdrs_m["etag"]},
        )
        self.assertEqual(st_m304, 304)
        self.assertEqual(b_m304, b"")

        # Gzip on /api/ui/browse
        st_b, hdrs_b, gz_b = self._req(
            "GET",
            "/api/ui/browse",
            token=self.token,
            headers={"Accept-Encoding": "gzip"},
        )
        self.assertEqual(st_b, 200)
        self.assertEqual(hdrs_b.get("content-encoding"), "gzip")
        self.assertTrue(json.loads(gzip.decompress(gz_b))["ok"])

        # ETag + 304 on /api/ui/cover (unversioned revalidates; ?v= is immutable)
        st_c, hdrs_c, _ = self._req("GET", "/api/ui/cover?path=Dune.epub", token=self.token)
        self.assertEqual(st_c, 200)
        self.assertIn("etag", hdrs_c)
        self.assertEqual(hdrs_c.get("cache-control"), "private, no-cache, must-revalidate")
        st_cv, hdrs_cv, _ = self._req("GET", "/api/ui/cover?path=Dune.epub&v=1", token=self.token)
        self.assertEqual(st_cv, 200)
        self.assertEqual(hdrs_cv.get("cache-control"), "private, max-age=31536000, immutable")
        st_c304, _, _ = self._req(
            "GET",
            "/api/ui/cover?path=Dune.epub",
            token=self.token,
            headers={"If-None-Match": hdrs_c["etag"]},
        )
        self.assertEqual(st_c304, 304)

    def test_ignore_paths_settings_and_guards(self) -> None:
        # Prepare extra folders/files to test exact path, basename, and glob rules
        (self.lib_dir / "Archive").mkdir()
        make_cbz(self.lib_dir / "Archive" / "Old.cbz", {"unique_archive.png": PNG_2X2})
        (self.lib_dir / "Manga" / "private_notes").mkdir()
        (self.lib_dir / "Manga" / "private_notes" / "secret.txt").write_text("secret", encoding="utf-8")
        (self.lib_dir / "Drafts").mkdir()
        (self.lib_dir / "Drafts" / "wip.txt").write_text("wip", encoding="utf-8")
        (self.lib_dir / "Manga" / "scratch.tmp").write_text("tmp", encoding="utf-8")

        # Warm up manifest cache first to verify settings update invalidates cache immediately
        st_pre, _, raw_pre = self._req("GET", "/v1/manifest", token=self.token)
        self.assertEqual(st_pre, 200)
        pre_manifest = json.loads(raw_pre)
        pre_paths = {f["path"] for f in pre_manifest["files"]}
        self.assertIn("Archive/Old.cbz", pre_paths)
        self.assertIn("Manga/Extras/Guide.epub", pre_paths)
        self.assertIn("Manga/private_notes/secret.txt", pre_paths)
        self.assertIn("Drafts/wip.txt", pre_paths)
        old_sha = next(f["sha256"] for f in pre_manifest["files"] if f["path"] == "Archive/Old.cbz")

        # Reject invalid/traversal ignore_paths
        for bad in (["../escape"], ["/etc/passwd"], ["Manga\\Extras"], ["a/../b"], ["."]):
            st_bad, _, _ = self._req(
                "POST",
                "/api/ui/settings",
                token=self.token,
                headers={"Content-Type": "application/json"},
                body=json.dumps({"ignore_paths": bad}).encode(),
            )
            self.assertEqual(st_bad, 400, f"Expected 400 for bad ignore_paths {bad}")

        # Update ignore_paths via POST /api/ui/settings (list with duplicates/trailing slash)
        st_set, _, set_raw = self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({
                "ignore_paths": [
                    "Archive/",
                    "Manga/Extras",
                    "private_notes",
                    "Drafts/*",
                    "*.tmp",
                    "Archive",
                ],
            }).encode(),
        )
        self.assertEqual(st_set, 200, set_raw)
        ov = json.loads(set_raw)
        self.assertEqual(
            ov["ignore_paths"],
            ["Archive", "Manga/Extras", "private_notes", "Drafts/*", "*.tmp"],
        )

        # Verify persisted at top-level of server.json and returned by GET /api/ui/overview
        saved_cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved_cfg["ignore_paths"], ov["ignore_paths"])
        st_ov, _, ov_raw = self._req("GET", "/api/ui/overview", token=self.token)
        self.assertEqual(st_ov, 200)
        self.assertEqual(json.loads(ov_raw)["ignore_paths"], ov["ignore_paths"])

        # /api/ui/browse at root hides Archive and shows Drafts with 0 files and Manga with only 2 cbz files
        st_b, _, b_raw = self._req("GET", "/api/ui/browse", token=self.token)
        self.assertEqual(st_b, 200)
        browse_root = json.loads(b_raw)
        by_name = {item["name"]: item for item in browse_root["items"]}
        self.assertNotIn("Archive", by_name)
        self.assertIn("Manga", by_name)
        self.assertEqual(by_name["Manga"]["files"], 2)  # Vol01.cbz + Vol02.cbz only
        self.assertIn("Drafts", by_name)
        self.assertEqual(by_name["Drafts"]["files"], 0)

        # /api/ui/browse inside Manga hides Extras and private_notes
        st_bm, _, bm_raw = self._req("GET", "/api/ui/browse?path=Manga", token=self.token)
        self.assertEqual(st_bm, 200)
        manga_names = {item["name"] for item in json.loads(bm_raw)["items"]}
        self.assertEqual(manga_names, {"Vol01.cbz", "Vol02.cbz"})

        # /api/ui/browse on an ignored folder returns 404
        st_b_ign, _, _ = self._req("GET", "/api/ui/browse?path=Archive", token=self.token)
        self.assertEqual(st_b_ign, 404)

        # /v1/manifest immediately excludes all ignored files and /v1/files/<old_sha> returns 404
        st_m, _, m_raw = self._req("GET", "/v1/manifest", token=self.token)
        self.assertEqual(st_m, 200)
        m_paths = {f["path"] for f in json.loads(m_raw)["files"]}
        self.assertEqual(
            m_paths,
            {"Dune.epub", "Manga/Vol01.cbz", "Manga/Vol02.cbz", "Notes <script>.txt"},
        )
        st_v1f, _, _ = self._req("GET", f"/v1/files/{old_sha}", token=self.token)
        self.assertEqual(st_v1f, 404)

        # Direct /api/ui/file, /api/ui/cover, /api/ui/preview return 404 for ignored paths
        for blocked_path in (
            "Archive",
            "Archive/Old.cbz",
            "Manga/Extras/Guide.epub",
            "Manga/private_notes/secret.txt",
            "Drafts/wip.txt",
        ):
            st_cov, _, _ = self._req("GET", f"/api/ui/cover?path={blocked_path}", token=self.token)
            self.assertEqual(st_cov, 404, f"Expected 404 cover for {blocked_path}")
            if blocked_path != "Archive":
                st_f, _, _ = self._req("GET", f"/api/ui/file?path={blocked_path}", token=self.token)
                self.assertEqual(st_f, 404, f"Expected 404 file for {blocked_path}")
                st_p, _, _ = self._req("GET", f"/api/ui/preview?path={blocked_path}&info=1", token=self.token)
                self.assertEqual(st_p, 404, f"Expected 404 preview for {blocked_path}")

        with self.assertRaises(FileNotFoundError):
            self.library.covers.get_cover("Archive/Old.cbz")

        # Non-ignored files still work
        st_ok, _, _ = self._req("GET", "/api/ui/file?path=Dune.epub", token=self.token)
        self.assertEqual(st_ok, 200)
        st_ok_cov, _, _ = self._req("GET", "/api/ui/cover?path=Dune.epub", token=self.token)
        self.assertEqual(st_ok_cov, 200)

        # Upload / mkdir / move / select guards reject targeting ignored paths
        st_mk, _, _ = self._req(
            "POST",
            "/api/ui/mkdir",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"path": "Archive", "name": "Sub"}).encode(),
        )
        self.assertEqual(st_mk, 400)

        st_mk2, _, _ = self._req(
            "POST",
            "/api/ui/mkdir",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"path": "Manga", "name": "private_notes"}).encode(),
        )
        self.assertEqual(st_mk2, 400)

        st_up, _, _ = self._req(
            "POST",
            "/api/ui/upload",
            token=self.token,
            headers={
                "X-Upload-Path": "Archive",
                "X-Upload-Filename": "Blocked.txt",
                "Content-Type": "application/octet-stream",
            },
            body=b"blocked",
        )
        self.assertEqual(st_up, 400)

        st_mv1, _, _ = self._req(
            "POST",
            "/api/ui/move",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"src": "Archive/Old.cbz", "dst_dir": ""}).encode(),
        )
        self.assertEqual(st_mv1, 400)

        st_mv2, _, _ = self._req(
            "POST",
            "/api/ui/move",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"src": "Dune.epub", "dst_dir": "Archive"}).encode(),
        )
        self.assertEqual(st_mv2, 400)

        st_sel, _, _ = self._req(
            "POST",
            "/api/ui/select",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"action": "add", "path": "Archive"}).encode(),
        )
        self.assertEqual(st_sel, 400)

        # Updating ignore_paths via newline-separated string clears or replaces rules
        st_str, _, str_raw = self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"ignore_paths": "# comment\n\nManga/Extras\n"}).encode(),
        )
        self.assertEqual(st_str, 200)
        self.assertEqual(json.loads(str_raw)["ignore_paths"], ["Manga/Extras"])

    def test_librarysyncignore_file_and_matching(self) -> None:
        self.assertEqual(normalize_ignore_paths(" # c\nArchive/\n\nArchive\n*.tmp\n"), ["Archive", "*.tmp"])
        self.assertTrue(_is_ignored_rel("a/private_notes", ["private_notes"]))
        self.assertTrue(_is_ignored_rel("a/private_notes/book.epub", ["private_notes"]))
        self.assertFalse(_is_ignored_rel("a/private_notes_2/book.epub", ["private_notes"]))

        # Prime manifest cache before creating .librarysyncignore
        st_pre, _, pre_raw = self._req("GET", "/v1/manifest", token=self.token)
        self.assertEqual(st_pre, 200)
        self.assertEqual(json.loads(pre_raw)["total_files"], 6)

        # Add .librarysyncignore with comments, blank lines, relative path, and glob
        (self.lib_dir / "Private").mkdir()
        make_epub(self.lib_dir / "Private" / "Secret.epub", PNG_1X1)
        ignore_file = self.lib_dir / ".librarysyncignore"
        ignore_file.write_text(
            "# Exclude private and extras\n"
            "\n"
            "Private\n"
            "Manga/Extras\n"
            "*.txt\n",
            encoding="utf-8",
        )

        rules = _load_ignore_rules(self.library.config, self.lib_dir)
        self.assertEqual(rules, ["Private", "Manga/Extras", "*.txt"])

        # Immediately excluded from /v1/manifest, /api/ui/browse, /api/ui/file, /api/ui/cover
        st_m, _, m_raw = self._req("GET", "/v1/manifest", token=self.token)
        self.assertEqual(st_m, 200)
        m_paths = {f["path"] for f in json.loads(m_raw)["files"]}
        self.assertEqual(m_paths, {"Dune.epub", "Manga/Vol01.cbz", "Manga/Vol02.cbz"})

        st_b, _, b_raw = self._req("GET", "/api/ui/browse", token=self.token)
        self.assertEqual(st_b, 200)
        b_items = {it["name"]: it for it in json.loads(b_raw)["items"]}
        self.assertNotIn("Private", b_items)
        self.assertNotIn("Notes <script>.txt", b_items)
        self.assertEqual(b_items["Manga"]["files"], 2)

        self.assertEqual(self._req("GET", "/api/ui/file?path=Private/Secret.epub", token=self.token)[0], 404)
        self.assertEqual(self._req("GET", "/api/ui/cover?path=Private/Secret.epub", token=self.token)[0], 404)
        self.assertEqual(self._req("GET", "/api/ui/file?path=Manga/Extras/Guide.epub", token=self.token)[0], 404)

        # Deleting .librarysyncignore restores visibility immediately
        ignore_file.unlink()
        st_m2, _, m2_raw = self._req("GET", "/v1/manifest", token=self.token)
        self.assertEqual(st_m2, 200)
        self.assertEqual(json.loads(m2_raw)["total_files"], 7)

    def test_custom_folder_cover_upload_etag_and_delete(self) -> None:
        # Create a secondary device token to verify 403 on cover mutations
        st_dev, _, dev_raw = self._req(
            "POST",
            "/api/ui/devices",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"name": "Child Reader"}).encode(),
        )
        self.assertEqual(st_dev, 200)
        dev_tok = json.loads(dev_raw)["token"]

        # Warm auto cover for Manga and record its initial ETag and bytes
        st_auto, hdrs_auto, auto_body = self._req("GET", "/api/ui/cover?path=Manga", token=self.token)
        self.assertEqual(st_auto, 200)
        auto_etag = hdrs_auto["etag"]

        # Device token must get 403 on POST and DELETE /api/ui/cover
        st_403_post, _, _ = self._req(
            "POST",
            "/api/ui/cover?path=Manga",
            token=dev_tok,
            headers={"Content-Type": "image/png"},
            body=PNG_1X1,
        )
        self.assertEqual(st_403_post, 403)
        st_403_del, _, _ = self._req("DELETE", "/api/ui/cover?path=Manga", token=dev_tok)
        self.assertEqual(st_403_del, 403)

        # Invalid image payloads and invalid targets return 400
        st_bad_magic, _, _ = self._req(
            "POST",
            "/api/ui/cover?path=Manga",
            token=self.token,
            headers={"Content-Type": "image/png"},
            body=b"not a real png",
        )
        self.assertEqual(st_bad_magic, 400)

        st_bad_ct, _, _ = self._req(
            "POST",
            "/api/ui/cover?path=Manga",
            token=self.token,
            headers={"Content-Type": "text/plain"},
            body=PNG_1X1,
        )
        self.assertEqual(st_bad_ct, 400)

        st_not_dir, _, _ = self._req(
            "POST",
            "/api/ui/cover?path=Dune.epub",
            token=self.token,
            headers={"Content-Type": "image/png"},
            body=PNG_1X1,
        )
        self.assertEqual(st_not_dir, 400)

        # Upload custom PNG cover (PNG_2X2 is distinct from Manga's auto-inherited PNG_1X1 cover)
        st_up1, _, up1_raw = self._req(
            "POST",
            "/api/ui/cover?path=Manga",
            token=self.token,
            headers={"Content-Type": "image/png"},
            body=PNG_2X2,
        )
        self.assertEqual(st_up1, 200, up1_raw)
        self.assertTrue(json.loads(up1_raw)["has_custom_cover"])
        self.assertTrue((self.lib_dir / "Manga" / ".cover.png").is_file())

        # GET /api/ui/cover immediately returns custom cover with updated ETag
        st_c1, hdrs_c1, c1_body = self._req("GET", "/api/ui/cover?path=Manga", token=self.token)
        self.assertEqual(st_c1, 200)
        self.assertNotEqual(hdrs_c1["etag"], auto_etag)
        self.assertNotEqual(c1_body, auto_body)

        # browse() reports has_custom_cover=True and neither browse() nor /v1/manifest leak .cover.png
        st_b, _, b_raw = self._req("GET", "/api/ui/browse", token=self.token)
        self.assertEqual(st_b, 200)
        manga_entry = next(it for it in json.loads(b_raw)["items"] if it["path"] == "Manga")
        self.assertTrue(manga_entry["has_custom_cover"])

        st_bm, _, bm_raw = self._req("GET", "/api/ui/browse?path=Manga", token=self.token)
        self.assertEqual(st_bm, 200)
        self.assertFalse(any(it["name"].startswith(".cover") for it in json.loads(bm_raw)["items"]))

        st_m, _, m_raw = self._req("GET", "/v1/manifest", token=self.token)
        self.assertEqual(st_m, 200)
        self.assertFalse(any(".cover" in f["path"] for f in json.loads(m_raw)["files"]))

        # Replace with a multipart/form-data JPEG cover; older .cover.png is removed
        fake_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
        boundary = b"----TestCoverBoundary123"
        mp_body = (
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="file"; filename="custom.jpg"\r\n'
            b"Content-Type: image/jpeg\r\n\r\n"
            + fake_jpg
            + b"\r\n--" + boundary + b"--\r\n"
        )
        st_up2, _, up2_raw = self._req(
            "POST",
            "/api/ui/cover?path=Manga",
            token=self.token,
            headers={"Content-Type": "multipart/form-data; boundary=" + boundary.decode()},
            body=mp_body,
        )
        self.assertEqual(st_up2, 200, up2_raw)
        self.assertTrue((self.lib_dir / "Manga" / ".cover.jpg").is_file())
        self.assertFalse((self.lib_dir / "Manga" / ".cover.png").exists())
        st_c2, hdrs_c2, _ = self._req("GET", "/api/ui/cover?path=Manga", token=self.token)
        self.assertEqual(st_c2, 200)
        self.assertNotEqual(hdrs_c2["etag"], hdrs_c1["etag"])

        # DELETE /api/ui/cover removes custom cover and reverts to auto cover
        st_del, _, del_raw = self._req("DELETE", "/api/ui/cover?path=Manga", token=self.token)
        self.assertEqual(st_del, 200, del_raw)
        self.assertFalse(json.loads(del_raw)["has_custom_cover"])
        self.assertFalse((self.lib_dir / "Manga" / ".cover.jpg").exists())

        st_rev, hdrs_rev, rev_body = self._req("GET", "/api/ui/cover?path=Manga", token=self.token)
        self.assertEqual(st_rev, 200)
        self.assertNotEqual(hdrs_rev["etag"], hdrs_c2["etag"])
        self.assertEqual(rev_body, auto_body)
        self.assertEqual(hdrs_rev["etag"].rsplit("-", 2)[0], auto_etag.rsplit("-", 2)[0])

        st_b2, _, b2_raw = self._req("GET", "/api/ui/browse", token=self.token)
        self.assertEqual(st_b2, 200)
        manga_entry2 = next(it for it in json.loads(b2_raw)["items"] if it["path"] == "Manga")
        self.assertFalse(manga_entry2["has_custom_cover"])

    def test_recursive_search_multi_token_scope_and_ignore(self) -> None:
        (self.lib_dir / "Archive").mkdir()
        make_epub(self.lib_dir / "Archive" / "Guide Hidden.epub", PNG_1X1)
        self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"ignore_paths": ["Archive"]}).encode(),
        )

        # Multi-token recursive search from root matches Manga/Extras/Guide.epub (not ignored Archive/Guide Hidden.epub)
        st, _, raw = self._req("GET", "/api/ui/search?q=manga%20guide", token=self.token)
        self.assertEqual(st, 200)
        res = json.loads(raw)
        self.assertEqual(res["scope"], "")
        self.assertFalse(res["truncated"])
        paths = [it["path"] for it in res["items"]]
        self.assertEqual(paths, ["Manga/Extras/Guide.epub"])
        item = res["items"][0]
        self.assertEqual(item["parent_dir"], "Manga/Extras")
        self.assertTrue(item["previewable"])
        self.assertTrue(item["has_cover"])
        self.assertIn(item["sync_state"], ("selected", "partial", "unselected"))

        # Search matching folders and files recursively
        st_ext, _, ext_raw = self._req("GET", "/api/ui/search?q=extras", token=self.token)
        self.assertEqual(st_ext, 200)
        ext_paths = [it["path"] for it in json.loads(ext_raw)["items"]]
        self.assertIn("Manga/Extras", ext_paths)
        self.assertIn("Manga/Extras/Guide.epub", ext_paths)
        self.assertIn("Manga/Extras/Artbook.txt", ext_paths)

        # Scoped search inside Manga excludes root Dune.epub
        st_sc, _, sc_raw = self._req("GET", "/api/ui/search?q=dune&path=Manga", token=self.token)
        self.assertEqual(st_sc, 200)
        self.assertEqual(json.loads(sc_raw)["items"], [])

        # Scoped search inside Manga finds Manga/Vol01.cbz
        st_sc2, _, sc2_raw = self._req("GET", "/api/ui/search?q=vol01&path=Manga", token=self.token)
        self.assertEqual(st_sc2, 200)
        self.assertEqual([it["path"] for it in json.loads(sc2_raw)["items"]], ["Manga/Vol01.cbz"])

        # Ignored folder never appears in search
        st_ign, _, ign_raw = self._req("GET", "/api/ui/search?q=hidden", token=self.token)
        self.assertEqual(st_ign, 200)
        self.assertEqual(json.loads(ign_raw)["items"], [])

        # Empty query returns empty list
        st_empty, _, empty_raw = self._req("GET", "/api/ui/search?q=%20%20", token=self.token)
        self.assertEqual(st_empty, 200)
        self.assertEqual(json.loads(empty_raw)["items"], [])

    def test_tree_nested_upload_immutable_cover_and_i18n(self) -> None:
        import re as _re

        # Folder Sync Tree endpoint
        st_tr, _, tr_raw = self._req("GET", "/api/ui/tree", token=self.token)
        self.assertEqual(st_tr, 200)
        tree = json.loads(tr_raw)
        self.assertTrue(tree["ok"])
        self.assertTrue(any(f["name"] == "Manga" for f in tree["folders"]))

        # Nested non-existent upload target auto-creates subdirectories cleanly
        st_up, _, up_raw = self._req(
            "POST",
            "/api/ui/upload",
            token=self.token,
            headers={
                "X-Upload-Path": "NewSeries/Arc1",
                "X-Upload-Filename": "Ch01.epub",
                "X-Auto-Sync": "0",
            },
            body=b"epub-nested-bytes",
        )
        self.assertEqual(st_up, 200, up_raw)
        self.assertEqual(json.loads(up_raw)["path"], "NewSeries/Arc1/Ch01.epub")
        self.assertTrue((self.lib_dir / "NewSeries" / "Arc1" / "Ch01.epub").is_file())

        # Versioned cover URL serves immutable Cache-Control
        st_cov, hdrs_cov, _ = self._req("GET", "/api/ui/cover?path=Manga&v=testv4", token=self.token)
        self.assertEqual(st_cov, 200)
        self.assertIn("immutable", hdrs_cov.get("cache-control", ""))

        # Frontend i18n parity across all 7 languages
        fe = Path(__file__).resolve().parents[1] / "librarysync_server" / "frontend"
        i18n_txt = (fe / "i18n.js").read_text(encoding="utf-8")
        m_en = _re.search(r"en:\s*\{(.*?)\n\s*\},\n\s*it:", i18n_txt, _re.S)
        self.assertIsNotNone(m_en)
        en_keys = set(_re.findall(r'"([^"]+)":', m_en.group(1)))
        used: set[str] = set()
        for p in (fe / "index.html", fe / "app.js", fe / "reader.js"):
            txt = p.read_text(encoding="utf-8")
            used.update(_re.findall(r'data-i18n="([^"]+)"', txt))
            used.update(_re.findall(r'data-i18n-[a-z-]+="([^"]+)"', txt))
            used.update(_re.findall(r'\bt\(\s*"([^"]+)"', txt))
        self.assertEqual(sorted(k for k in used if k not in en_keys), [])
        for lang in ("it", "es", "fr", "de", "pt", "ja"):
            lm = _re.search(rf"\b{lang}:\s*\{{(.*?)\n\s*\}}(?:,|\n\s*\}};)", i18n_txt, _re.S)
            self.assertIsNotNone(lm, f"Missing locale block: {lang}")
            lk = set(_re.findall(r'"([^"]+)":', lm.group(1)))
            self.assertEqual(sorted(en_keys - lk), [], f"Missing i18n keys in {lang}")

    def test_notebook_bitser_exports_and_http(self) -> None:
        import gzip
        import xml.etree.ElementTree as ET
        import zipfile
        from librarysync_server import notebooks

        sample_table = {
            "version": 1,
            "template": "grid",
            "page_size": {"w": 1860, "h": 2480},
            "current_page": 1,
            "pages": {
                1: {
                    "strokes": {
                        1: {
                            "tool": "pen",
                            "width": 5,
                            "color": 0x11E40AF,
                            "n": 3,
                            "pts": {1: 120, 2: 200, 3: 1, 4: 480, 5: 200, 6: 1, 7: 480, 8: 440, 9: 1},
                        },
                        2: {
                            "tool": "text",
                            "text": "Hello Notebook",
                            "font_size": 36,
                            "font_family": "mono",
                            "text_bold": True,
                            "text_underline": True,
                            "color": 0,
                            "n": 2,
                            "pts": {1: 150, 2: 520, 3: 1, 4: 700, 5: 580, 6: 1},
                        },
                    }
                },
                2: {
                    "template": "dots",
                    "strokes": {
                        1: {
                            "tool": "highlighter",
                            "width": 24,
                            "color": 180,
                            "n": 2,
                            "pts": {1: 100, 2: 300, 3: 1, 4: 600, 5: 300, 6: 1},
                        }
                    },
                },
            },
        }
        raw_scribe = notebooks.encode_bitser(sample_table)
        decoded = notebooks.decode_bitser(raw_scribe)
        self.assertEqual(decoded["template"], "grid")
        self.assertEqual(len(decoded["pages"]), 2)

        q_dir = self.lib_dir / "Quaderni Kindle"
        q_dir.mkdir(exist_ok=True)
        scribe_path = q_dir / "NoteTest.scribe"
        scribe_path.write_bytes(raw_scribe)

        pdf_bytes = notebooks.export_notebook_pdf(scribe_path)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4"))
        xopp_bytes = notebooks.export_notebook_xopp(scribe_path)
        xml_root = ET.fromstring(gzip.decompress(xopp_bytes))
        self.assertEqual(len(xml_root.findall("page")), 2)
        png_zip = notebooks.export_notebook_png_zip(scribe_path)
        with zipfile.ZipFile(io.BytesIO(png_zip)) as zf:
            self.assertEqual(zf.namelist(), ["page_001.png", "page_002.png"])
        cov_jpeg = notebooks.render_notebook_cover_jpeg(scribe_path)
        self.assertTrue(cov_jpeg.startswith(b"\xff\xd8\xff"))

        st_br, _, br_raw = self._req("GET", "/api/ui/browse?path=Quaderni%20Kindle", token=self.token)
        self.assertEqual(st_br, 200)
        br = json.loads(br_raw)
        self.assertTrue(br["items"][0]["is_notebook"])
        self.assertTrue(br["items"][0]["previewable"])

        st_pv, _, pv_raw = self._req(
            "GET", "/api/ui/preview?info=1&path=Quaderni%20Kindle/NoteTest.scribe", token=self.token
        )
        self.assertEqual(st_pv, 200)
        pv = json.loads(pv_raw)
        self.assertEqual(pv["kind"], "pdf")
        self.assertTrue(pv["is_notebook"])
        self.assertEqual(pv["pages"], 2)
        self.assertIn("/api/ui/notebook/export", pv["stream_url"])

        for fmt, prefix in (("pdf", b"%PDF-1.4"), ("xopp", b"\x1f\x8b"), ("png_zip", b"PK\x03\x04")):
            st_ex, _, ex_body = self._req(
                "GET",
                f"/api/ui/notebook/export?path=Quaderni%20Kindle/NoteTest.scribe&format={fmt}",
                token=self.token,
            )
            self.assertEqual(st_ex, 200)
            self.assertTrue(ex_body.startswith(prefix), f"Unexpected payload header for {fmt}")

        st_nc, hdrs_nc, nc_body = self._req(
            "GET", "/api/ui/cover?path=Quaderni%20Kindle/NoteTest.scribe", token=self.token
        )
        self.assertEqual(st_nc, 200)
        self.assertEqual(hdrs_nc.get("content-type"), "image/jpeg")
        self.assertTrue(nc_body.startswith(b"\xff\xd8\xff"))

        st_set, _, set_raw = self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"notebook_export_format": "xopp"}).encode("utf-8"),
        )
        self.assertEqual(st_set, 200)
        self.assertEqual(json.loads(set_raw)["notebook_export_format"], "xopp")

    def test_fs_browse_and_change_library_dir(self):
        import urllib.parse

        alt_books = Path(self.tmp.name) / "alt_books"
        alt_books.mkdir()
        (alt_books / "FreshBook.epub").write_bytes(b"fresh-epub-data")
        (Path(self.tmp.name) / ".hidden_dir").mkdir()

        st_unauth, _, _ = self._req("GET", "/api/ui/fs/browse")
        self.assertEqual(st_unauth, 401)

        q = urllib.parse.quote(self.tmp.name)
        st_fs, _, fs_raw = self._req("GET", f"/api/ui/fs/browse?path={q}", token=self.token)
        self.assertEqual(st_fs, 200)
        fs_data = json.loads(fs_raw)
        self.assertTrue(fs_data["ok"])
        names = {d["name"] for d in fs_data["dirs"]}
        self.assertIn("alt_books", names)
        self.assertNotIn(".hidden_dir", names)

        st_hid, _, hid_raw = self._req("GET", f"/api/ui/fs/browse?path={q}&hidden=1", token=self.token)
        self.assertEqual(st_hid, 200)
        self.assertIn(".hidden_dir", {d["name"] for d in json.loads(hid_raw)["dirs"]})

        st_bad, _, _ = self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"library_dir": str(Path(self.tmp.name) / "nonexistent")}).encode("utf-8"),
        )
        self.assertEqual(st_bad, 400)

        st_ok, _, ok_raw = self._req(
            "POST",
            "/api/ui/settings",
            token=self.token,
            headers={"Content-Type": "application/json"},
            body=json.dumps({"library_dir": str(alt_books)}).encode("utf-8"),
        )
        self.assertEqual(st_ok, 200)
        ov = json.loads(ok_raw)
        self.assertTrue(ov.get("library_dir_changed"))
        self.assertEqual(ov["library_dir"], str(alt_books.resolve()))

        st_br, _, br_raw = self._req("GET", "/api/ui/browse?path=", token=self.token)
        self.assertEqual(st_br, 200)
        self.assertEqual([i["name"] for i in json.loads(br_raw)["items"]], ["FreshBook.epub"])


if __name__ == "__main__":
    unittest.main()
