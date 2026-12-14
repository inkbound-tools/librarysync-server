"""Safe cover extraction, thumbnail generation, and caching for LibrarySync Server."""
from __future__ import annotations

from collections.abc import Callable
import hashlib
import html
import io
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
import threading
from urllib.parse import unquote
import xml.etree.ElementTree as ET
import zipfile

try:
    from PIL import Image, ImageOps  # type: ignore[import-not-found]
    HAS_PIL = True
except ImportError:
    Image = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]
    HAS_PIL = False

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
BOOK_EXTS = {
    ".pdf", ".epub", ".cbz", ".cbr", ".mobi", ".azw", ".azw3", ".djvu",
    ".fb2", ".txt", ".rtf", ".doc", ".docx", ".png", ".jpg", ".jpeg", ".webp",
}
CUSTOM_FOLDER_COVER_NAMES = (".cover.jpg", ".cover.jpeg", ".cover.png", ".cover.webp")
COVER_IMAGE_NAMES = ("cover.jpg", "cover.jpeg", "cover.png", "cover.webp", "folder.jpg", "folder.png")
MAX_IMAGE_BYTES = 24 * 1024 * 1024
MAX_XML_BYTES = 2 * 1024 * 1024
THUMB_SIZE = (420, 600)
CACHE_VERSION = "v1"
_EXTRACT_SEM = threading.BoundedSemaphore(4)

_EXT_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}
_MIME_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
}


def natural_sort_key(text: str) -> list[tuple[int, str | int]]:
    parts = re.split(r"(\d+)", text.casefold())
    key: list[tuple[int, str | int]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part))
    return key


def normalize_rel_path(raw: str) -> str:
    if not isinstance(raw, str):
        raise ValueError("Relative path must be a string")
    cleaned = raw.strip().rstrip("/")
    if not cleaned or "\\" in cleaned or any(ord(c) < 32 for c in cleaned):
        raise ValueError(f"Invalid relative path: {raw!r}")
    posix = PurePosixPath(cleaned)
    if posix.is_absolute() or cleaned.startswith("/"):
        raise ValueError(f"Absolute paths are not allowed: {raw!r}")
    for part in posix.parts:
        if not part or part in (".", "..") or part.startswith(".") or part.endswith(".sdr"):
            raise ValueError(f"Unsafe path component in {raw!r}")
    return posix.as_posix()


def resolve_under_root(library_root: Path, rel: str) -> Path:
    root = library_root.resolve(strict=True)
    norm = normalize_rel_path(rel)
    cur = root
    for part in PurePosixPath(norm).parts:
        cur = cur / part
        resolved = cur.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise ValueError(f"Path escapes library root: {norm}")
    return cur


def sniff_image_mime(data: bytes) -> str | None:
    if len(data) < 8:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:2] == b"BM":
        return "image/bmp"
    return None


def _is_safe_archive_member(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or any(ord(c) < 32 for c in name):
        return False
    parts = PurePosixPath(name).parts
    if not parts or any(p in ("", ".", "..") for p in parts):
        return False
    base = parts[-1]
    if base.startswith(".") or "__MACOSX" in parts:
        return False
    return True


def _is_image_member(name: str) -> bool:
    return _is_safe_archive_member(name) and PurePosixPath(name).suffix.lower() in IMAGE_EXTS


def _read_zip_member_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int = MAX_IMAGE_BYTES) -> bytes | None:
    if info.is_dir() or info.file_size <= 0 or info.file_size > limit:
        return None
    with zf.open(info, "r") as fp:
        data = fp.read(limit + 1)
    if len(data) > limit:
        return None
    return data


def _list_cli_archive(archive_path: Path) -> tuple[str | None, list[str]]:
    """Return (tool_name, sorted_image_members) using unrar, 7z, or bsdtar."""
    if shutil.which("unrar"):
        try:
            proc = subprocess.run(
                ["unrar", "lb", "--", str(archive_path)],
                capture_output=True, text=True, timeout=10,
            )
            if proc.returncode == 0:
                imgs = [line.strip() for line in proc.stdout.splitlines() if _is_image_member(line.strip())]
                if imgs:
                    imgs.sort(key=natural_sort_key)
                    return "unrar", imgs
        except (OSError, subprocess.SubprocessError):
            pass

    if shutil.which("7z"):
        try:
            proc = subprocess.run(
                ["7z", "l", "-slt", "--", str(archive_path)],
                capture_output=True, text=True, timeout=10,
            )
            if proc.returncode == 0:
                imgs: list[str] = []
                for line in proc.stdout.splitlines():
                    if line.startswith("Path = "):
                        cand = line[7:].strip().replace("\\", "/")
                        if cand != str(archive_path) and _is_image_member(cand):
                            imgs.append(cand)
                if imgs:
                    imgs.sort(key=natural_sort_key)
                    return "7z", imgs
        except (OSError, subprocess.SubprocessError):
            pass

    if shutil.which("bsdtar"):
        try:
            proc = subprocess.run(
                ["bsdtar", "-tf", str(archive_path)],
                capture_output=True, text=True, timeout=10,
            )
            if proc.returncode == 0:
                imgs = [line.strip() for line in proc.stdout.splitlines() if _is_image_member(line.strip())]
                if imgs:
                    imgs.sort(key=natural_sort_key)
                    return "bsdtar", imgs
        except (OSError, subprocess.SubprocessError):
            pass

    return None, []


def _extract_cli_archive_member(archive_path: Path, tool: str, member: str) -> bytes | None:
    try:
        if tool == "unrar":
            proc = subprocess.run(
                ["unrar", "p", "-inul", "--", str(archive_path), member],
                capture_output=True, timeout=12,
            )
            if proc.returncode == 0 and 0 < len(proc.stdout) <= MAX_IMAGE_BYTES:
                return proc.stdout
        elif tool == "7z":
            proc = subprocess.run(
                ["7z", "x", "-so", "--", str(archive_path), member],
                capture_output=True, timeout=12,
            )
            if proc.returncode == 0 and 0 < len(proc.stdout) <= MAX_IMAGE_BYTES:
                return proc.stdout
        elif tool == "bsdtar":
            proc = subprocess.run(
                ["bsdtar", "-xOf", str(archive_path), member],
                capture_output=True, timeout=12,
            )
            if proc.returncode == 0 and 0 < len(proc.stdout) <= MAX_IMAGE_BYTES:
                return proc.stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def list_comic_pages(archive_path: Path) -> list[str]:
    """Return natural-sorted image entry names inside a .cbz/.cbr archive."""
    if zipfile.is_zipfile(archive_path):
        try:
            with zipfile.ZipFile(archive_path, "r") as zf:
                imgs = [
                    info.filename for info in zf.infolist()
                    if not info.is_dir() and _is_image_member(info.filename)
                ]
                imgs.sort(key=natural_sort_key)
                return imgs
        except (OSError, zipfile.BadZipFile):
            return []
    _, imgs = _list_cli_archive(archive_path)
    return imgs


def read_comic_page(archive_path: Path, page_index: int) -> tuple[bytes, str, int] | None:
    """Return (image_bytes, mime_type, total_pages) for a 0-based page index."""
    if zipfile.is_zipfile(archive_path):
        try:
            with zipfile.ZipFile(archive_path, "r") as zf:
                imgs = [
                    info for info in zf.infolist()
                    if not info.is_dir() and _is_image_member(info.filename)
                ]
                imgs.sort(key=lambda info: natural_sort_key(info.filename))
                if not imgs or page_index < 0 or page_index >= len(imgs):
                    return None
                data = _read_zip_member_bounded(zf, imgs[page_index])
                if not data:
                    return None
                mime = sniff_image_mime(data) or _EXT_TO_MIME.get(PurePosixPath(imgs[page_index].filename).suffix.lower())
                if not mime:
                    return None
                return data, mime, len(imgs)
        except (OSError, zipfile.BadZipFile):
            return None

    tool, imgs = _list_cli_archive(archive_path)
    if not tool or not imgs or page_index < 0 or page_index >= len(imgs):
        return None
    data = _extract_cli_archive_member(archive_path, tool, imgs[page_index])
    if not data:
        return None
    mime = sniff_image_mime(data)
    if not mime:
        return None
    return data, mime, len(imgs)


def _extract_comic_cover(path: Path) -> bytes | None:
    page = read_comic_page(path, 0)
    return page[0] if page else None


def _normalize_zip_rel(base_dir: PurePosixPath, href: str) -> str | None:
    decoded = unquote(href.split("#", 1)[0].split("?", 1)[0]).replace("\\", "/").strip()
    if not decoded or decoded.startswith("/"):
        return None
    parts: list[str] = list(base_dir.parts) if str(base_dir) != "." else []
    for seg in decoded.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(seg)
    if not parts:
        return None
    return "/".join(parts)


def _extract_epub_cover(path: Path) -> bytes | None:
    if not zipfile.is_zipfile(path):
        return None
    try:
        with zipfile.ZipFile(path, "r") as zf:
            by_name = {
                info.filename: info
                for info in zf.infolist()
                if not info.is_dir() and _is_safe_archive_member(info.filename)
            }
            by_lower = {k.lower(): k for k in by_name}

            def get_bytes(rel_name: str | None, limit: int = MAX_IMAGE_BYTES) -> bytes | None:
                if not rel_name:
                    return None
                actual = rel_name if rel_name in by_name else by_lower.get(rel_name.lower())
                if not actual:
                    return None
                return _read_zip_member_bounded(zf, by_name[actual], limit=limit)

            opf_path: str | None = None
            container_raw = get_bytes("META-INF/container.xml", limit=MAX_XML_BYTES)
            if container_raw:
                try:
                    c_root = ET.fromstring(container_raw)
                    for elem in c_root.iter():
                        if elem.tag.endswith("rootfile") and elem.attrib.get("full-path"):
                            opf_path = elem.attrib["full-path"]
                            break
                except ET.ParseError:
                    opf_path = None

            if not opf_path:
                for name in sorted(by_name, key=natural_sort_key):
                    if name.lower().endswith(".opf"):
                        opf_path = name
                        break

            if opf_path and (opf_raw := get_bytes(opf_path, limit=MAX_XML_BYTES)):
                try:
                    opf_root = ET.fromstring(opf_raw)
                    opf_dir = PurePosixPath(opf_path).parent
                    items_by_id: dict[str, tuple[str, str]] = {}
                    cover_id: str | None = None
                    cover_href: str | None = None

                    for elem in opf_root.iter():
                        tag = elem.tag.rsplit("}", 1)[-1]
                        if tag == "meta" and elem.attrib.get("name", "").lower() == "cover":
                            cover_id = elem.attrib.get("content")
                        elif tag == "item":
                            iid = elem.attrib.get("id", "")
                            href = elem.attrib.get("href", "")
                            mtype = elem.attrib.get("media-type", "")
                            props = elem.attrib.get("properties", "").split()
                            if iid and href:
                                items_by_id[iid] = (href, mtype)
                            if "cover-image" in props and href:
                                cover_href = href

                    if not cover_href and cover_id and cover_id in items_by_id:
                        cover_href = items_by_id[cover_id][0]
                    if not cover_href:
                        for fallback_id in ("cover-image", "cover", "cover_img"):
                            cand = items_by_id.get(fallback_id)
                            if cand and cand[1].startswith("image/"):
                                cover_href = cand[0]
                                break
                    if cover_href:
                        resolved_href = _normalize_zip_rel(opf_dir, cover_href)
                        data = get_bytes(resolved_href)
                        if data and sniff_image_mime(data):
                            return data
                except ET.ParseError:
                    pass

            # Fallback: look for image named cover*, else natural-sorted first image
            img_names = [n for n in by_name if PurePosixPath(n).suffix.lower() in IMAGE_EXTS]
            cover_named = [
                n for n in img_names
                if "cover" in PurePosixPath(n).stem.lower()
            ]
            candidates = sorted(cover_named, key=lambda n: (n.count("/"), natural_sort_key(n)))
            candidates += sorted([n for n in img_names if n not in cover_named], key=natural_sort_key)
            for cand in candidates[:5]:
                data = get_bytes(cand)
                if data and sniff_image_mime(data):
                    return data
    except (OSError, zipfile.BadZipFile):
        return None
    return None


def _extract_pdf_cover(path: Path) -> bytes | None:
    if shutil.which("pdftoppm"):
        try:
            with tempfile.TemporaryDirectory(prefix="ls-pdf-") as tmpdir:
                prefix = Path(tmpdir) / "cover"
                proc = subprocess.run(
                    [
                        "pdftoppm", "-png", "-f", "1", "-l", "1",
                        "-scale-to", "600", "-singlefile", str(path), str(prefix),
                    ],
                    capture_output=True, timeout=12,
                )
                out = prefix.with_suffix(".png")
                if proc.returncode == 0 and out.is_file() and 0 < out.stat().st_size <= MAX_IMAGE_BYTES:
                    return out.read_bytes()
        except (OSError, subprocess.SubprocessError):
            pass

    if shutil.which("gs"):
        try:
            with tempfile.TemporaryDirectory(prefix="ls-gs-") as tmpdir:
                out = Path(tmpdir) / "cover.png"
                proc = subprocess.run(
                    [
                        "gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=png16m",
                        "-dFirstPage=1", "-dLastPage=1", "-r96",
                        f"-sOutputFile={out}", str(path),
                    ],
                    capture_output=True, timeout=12,
                )
                if proc.returncode == 0 and out.is_file() and 0 < out.stat().st_size <= MAX_IMAGE_BYTES:
                    return out.read_bytes()
        except (OSError, subprocess.SubprocessError):
            pass

    return None


def _extract_standalone_image(path: Path) -> bytes | None:
    try:
        st = path.stat()
        if st.st_size <= 0 or st.st_size > MAX_IMAGE_BYTES:
            return None
        data = path.read_bytes()
        return data if sniff_image_mime(data) else None
    except OSError:
        return None


def _to_thumbnail(raw: bytes) -> tuple[bytes, str] | None:
    mime = sniff_image_mime(raw)
    if not mime:
        return None
    if HAS_PIL and Image is not None:
        try:
            with Image.open(io.BytesIO(raw)) as im:
                if ImageOps is not None:
                    im = ImageOps.exif_transpose(im)
                if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                    bg = Image.new("RGB", im.size, (245, 245, 245))
                    rgba = im.convert("RGBA")
                    bg.paste(rgba, mask=rgba.split()[3])
                    im = bg
                elif im.mode != "RGB":
                    im = im.convert("RGB")
                resampling = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
                im.thumbnail(THUMB_SIZE, resampling)
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=84, optimize=True)
                return buf.getvalue(), "image/jpeg"
        except Exception:
            pass
    if mime == "image/bmp":
        return None
    return raw, mime


def generate_svg_cover(title: str, badge: str, is_dir: bool = False) -> bytes:
    """Return a clean self-contained SVG cover thumbnail (escaped against XSS)."""
    digest = hashlib.sha256(title.encode("utf-8", "replace")).digest()
    hue = (digest[0] * 256 + digest[1]) % 360
    bg1 = f"hsl({hue}, 38%, 22%)"
    bg2 = f"hsl({(hue + 28) % 360}, 44%, 13%)"
    accent = f"hsl({(hue + 14) % 360}, 78%, 66%)"

    clean_title = re.sub(r"\s+", " ", Path(title).stem if not is_dir else title).strip() or "Untitled"
    words = clean_title.split(" ")
    lines: list[str] = []
    cur = ""
    for word in words:
        while len(word) > 16:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:15] + "-")
            word = word[15:]
        cand = f"{cur} {word}".strip()
        if len(cand) <= 17:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = word
        if len(lines) >= 5:
            break
    if cur and len(lines) < 5:
        lines.append(cur)
    lines = lines[:5]

    text_nodes = []
    y0 = 190
    for idx, line in enumerate(lines):
        text_nodes.append(
            f'<text x="44" y="{y0 + idx * 34}" fill="#f1f5f9" '
            f'font-family="system-ui,-apple-system,Segoe UI,sans-serif" '
            f'font-size="25" font-weight="700">{html.escape(line)}</text>'
        )

    safe_badge = html.escape((badge or ("DIR" if is_dir else "BOOK")).upper()[:8])
    folder_icon = (
        '<path d="M44 82 h44 l12 14 h64 a8 8 0 0 1 8 8 v44 a8 8 0 0 1 -8 8 h-120 a8 8 0 0 1 -8 -8 v-58 a8 8 0 0 1 8 -8 z" '
        f'fill="none" stroke="{accent}" stroke-width="3" opacity="0.9"/>'
        if is_dir
        else f'<rect x="44" y="88" width="46" height="4" rx="2" fill="{accent}"/>'
    )

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 600" width="420" height="600">'
        "<defs>"
        '<linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{bg1}"/>'
        f'<stop offset="100%" stop-color="{bg2}"/>'
        "</linearGradient>"
        "</defs>"
        '<rect width="420" height="600" rx="18" fill="url(#g)"/>'
        '<rect x="0" y="0" width="16" height="600" fill="rgba(0,0,0,0.28)"/>'
        f'<rect x="44" y="42" width="96" height="28" rx="14" fill="rgba(255,255,255,0.12)" stroke="{accent}" stroke-width="1.2"/>'
        f'<text x="92" y="61" text-anchor="middle" fill="{accent}" font-family="ui-monospace,monospace" font-size="14" font-weight="700">{safe_badge}</text>'
        f"{folder_icon}"
        + "".join(text_nodes)
        + '<text x="44" y="548" fill="rgba(241,245,249,0.5)" font-family="ui-monospace,monospace" font-size="13">LibrarySync</text>'
        "</svg>"
    )
    return svg.encode("utf-8")


def find_custom_folder_cover(dir_path: Path, library_root: Path | None = None) -> Path | None:
    """Return resolved path to .cover.{jpg,jpeg,png,webp} inside dir_path, if present."""
    for custom_name in CUSTOM_FOLDER_COVER_NAMES:
        cand = dir_path / custom_name
        if not cand.is_file():
            continue
        try:
            phys = cand.resolve(strict=True)
        except OSError:
            continue
        if library_root is not None and not phys.is_relative_to(library_root):
            continue
        return phys
    return None


def has_custom_folder_cover(dir_path: Path, library_root: Path | None = None) -> bool:
    """Return True if dir_path has a custom .cover.{jpg,jpeg,png,webp} image."""
    return find_custom_folder_cover(dir_path, library_root=library_root) is not None


class CoverCache:
    """Thread-safe cover extractor & disk cache under cache_dir/covers/."""

    def __init__(
        self,
        library_dir: Path,
        cache_dir: Path,
        is_ignored: Callable[[str], bool] | None = None,
    ):
        self.library_dir = library_dir.resolve()
        self.covers_dir = (cache_dir / "covers").resolve()
        self._is_ignored = is_ignored
        self._lock = threading.Lock()

    @staticmethod
    def _path_prefix(norm_rel: str) -> str:
        return hashlib.sha256(norm_rel.encode("utf-8")).hexdigest()[:16]

    def invalidate_path(self, rel_path: str) -> int:
        """Remove any cached cover files for rel_path under cache_dir/covers/."""
        norm = normalize_rel_path(rel_path)
        prefix = self._path_prefix(norm) + "-"
        removed = 0
        with self._lock:
            if not self.covers_dir.is_dir():
                return 0
            for p in self.covers_dir.iterdir():
                if p.is_file() and p.name.startswith(prefix):
                    try:
                        p.unlink()
                        removed += 1
                    except OSError:
                        pass
        return removed

    def _find_folder_source(
        self,
        folder: Path,
        depth: int = 0,
        seen: set[Path] | None = None,
        rel_prefix: str = "",
    ) -> Path | None:
        if seen is None:
            seen = set()
        try:
            real_dir = folder.resolve(strict=True)
        except OSError:
            return None
        if real_dir in seen or not real_dir.is_relative_to(self.library_dir):
            return None
        seen.add(real_dir)

        custom = find_custom_folder_cover(folder, library_root=self.library_dir)
        if custom is not None:
            return custom

        try:
            entries = sorted(folder.iterdir(), key=lambda p: natural_sort_key(p.name))
        except OSError:
            return None

        by_lower = {p.name.lower(): p for p in entries if p.is_file()}
        for cand_name in COVER_IMAGE_NAMES:
            if cand_name in by_lower:
                cand = by_lower[cand_name]
                if self._is_ignored and self._is_ignored(rel_prefix + cand.name):
                    continue
                try:
                    phys = cand.resolve(strict=True)
                    if phys.is_relative_to(self.library_dir):
                        return phys
                except OSError:
                    continue

        for child in entries:
            if child.name.startswith(".") or child.name.endswith(".sdr"):
                continue
            child_rel = rel_prefix + child.name
            if self._is_ignored and self._is_ignored(child_rel):
                continue
            try:
                phys = child.resolve(strict=True)
            except OSError:
                continue
            if not phys.is_relative_to(self.library_dir):
                continue
            if child.is_file() and child.suffix.lower() in BOOK_EXTS:
                return phys

        if depth < 2:
            for child in entries:
                if child.name.startswith(".") or child.name.endswith(".sdr"):
                    continue
                child_rel = rel_prefix + child.name
                if self._is_ignored and self._is_ignored(child_rel):
                    continue
                if child.is_dir():
                    found = self._find_folder_source(child, depth + 1, seen, rel_prefix=child_rel + "/")
                    if found is not None:
                        return found
        return None

    def _extract_for_file(self, phys: Path) -> tuple[bytes, str] | None:
        ext = phys.suffix.lower()
        with _EXTRACT_SEM:
            raw: bytes | None = None
            if ext in (".cbz", ".cbr"):
                raw = _extract_comic_cover(phys)
            elif ext == ".epub":
                raw = _extract_epub_cover(phys)
            elif ext == ".pdf":
                raw = _extract_pdf_cover(phys)
            elif ext in IMAGE_EXTS:
                raw = _extract_standalone_image(phys)
            if raw:
                return _to_thumbnail(raw)
        return None

    @staticmethod
    def _file_etag(path: Path, cache_id: str) -> str:
        st_c = path.stat()
        return f'"{cache_id}-{st_c.st_mtime_ns:x}-{st_c.st_size:x}"'

    def get_cover(self, rel_path: str) -> tuple[bytes, str, str]:
        """Return (body_bytes, content_type, etag) for a library file or folder."""
        norm = normalize_rel_path(rel_path)
        if self._is_ignored and self._is_ignored(norm):
            raise FileNotFoundError(f"Path not found: {norm}")
        target = resolve_under_root(self.library_dir, norm)
        phys = target.resolve(strict=True)
        is_dir = phys.is_dir()

        source_file: Path | None = self._find_folder_source(phys, rel_prefix=f"{norm}/") if is_dir else phys
        if source_file is not None:
            st = source_file.stat()
            source_key = f"{norm}|{source_file}|{st.st_size}|{st.st_mtime_ns}|{CACHE_VERSION}|{int(HAS_PIL)}"
        else:
            st = phys.stat()
            source_key = f"{norm}|empty|{st.st_mtime_ns}|{CACHE_VERSION}"

        path_prefix = self._path_prefix(norm)
        variant = hashlib.sha256(source_key.encode("utf-8")).hexdigest()[:16]
        cache_id = f"{path_prefix}-{variant}"

        for ext, mime in _EXT_TO_MIME.items():
            cached = self.covers_dir / f"{cache_id}{ext}"
            if cached.is_file():
                try:
                    return cached.read_bytes(), mime, self._file_etag(cached, cache_id)
                except OSError:
                    break

        extracted: tuple[bytes, str] | None = None
        if source_file is not None:
            extracted = self._extract_for_file(source_file)

        if extracted is not None:
            body, mime = extracted
        else:
            badge = "DIR" if is_dir else (phys.suffix.lstrip(".") or "BOOK")
            body = generate_svg_cover(target.name, badge, is_dir=is_dir)
            mime = "image/svg+xml"

        out_ext = _MIME_TO_EXT.get(mime, ".bin")
        etag = f'W/"{hashlib.sha256(body).hexdigest()[:16]}"' if mime == "image/svg+xml" else f'"{cache_id}"'
        with self._lock:
            self.covers_dir.mkdir(parents=True, exist_ok=True, mode=0o750)
            dest = (self.covers_dir / f"{cache_id}{out_ext}").resolve()
            if dest.is_relative_to(self.covers_dir):
                try:
                    with tempfile.NamedTemporaryFile(dir=self.covers_dir, delete=False) as tmp:
                        tmp.write(body)
                        tmp_path = Path(tmp.name)
                    os.chmod(tmp_path, 0o640)
                    os.replace(tmp_path, dest)
                    etag = self._file_etag(dest, cache_id)
                except OSError:
                    pass

        return body, mime, etag
