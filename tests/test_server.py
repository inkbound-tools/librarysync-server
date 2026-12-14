"""Comprehensive unit and integration tests for librarysync_server."""
from __future__ import annotations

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
    atomic_json,
    make_handler,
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

        # Verify natural sort explicitly chose page2 (1x1) over page10 (2x2)
        cache = CoverCache(self.lib_dir, self.cache_dir)
        from librarysync_server.covers import _extract_comic_cover
        raw_first = _extract_comic_cover(self.lib_dir / "Manga" / "Vol01.cbz")
        self.assertEqual(raw_first, PNG_1X1)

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


if __name__ == "__main__":
    unittest.main()
