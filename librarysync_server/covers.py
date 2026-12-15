"""Safe cover extraction, smart thumbnail generation, folder collages, and caching for LibrarySync Server."""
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
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps, ImageStat  # type: ignore[import-not-found]
    HAS_PIL = True
except ImportError:
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageEnhance = None  # type: ignore[assignment]
    ImageFilter = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]
    ImageStat = None  # type: ignore[assignment]
    HAS_PIL = False

from .notebooks import NOTEBOOK_EXTS, render_notebook_cover_jpeg

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
BOOK_EXTS = {
    ".pdf", ".epub", ".cbz", ".cbr", ".mobi", ".azw", ".azw3", ".djvu",
    ".fb2", ".txt", ".rtf", ".doc", ".docx", ".png", ".jpg", ".jpeg", ".webp",
} | NOTEBOOK_EXTS
NON_IMAGE_BOOK_EXTS = BOOK_EXTS - IMAGE_EXTS
CUSTOM_FOLDER_COVER_NAMES = (".cover.jpg", ".cover.jpeg", ".cover.png", ".cover.webp")
COVER_IMAGE_NAMES = ("cover.jpg", "cover.jpeg", "cover.png", "cover.webp", "folder.jpg", "folder.png")
MAX_IMAGE_BYTES = 24 * 1024 * 1024
MAX_XML_BYTES = 2 * 1024 * 1024
THUMB_SIZE = (320, 456)
CACHE_VERSION = "v4"
_EXTRACT_SEM = threading.BoundedSemaphore(4)

_LOW_PRIORITY_BOOK_RE = re.compile(
    r"(?:ordine\s+di\s+lettura|reading\s+order|character\s+guide|fanbook|artbook|handbook|"
    r"guidebook|appendix|readme|fcbd|\bfree\b|extra|checklist)",
    re.IGNORECASE,
)
_VOL_ONE_RE = re.compile(r"(?:\bvol(?:ume)?\.?\s*0*1\b|#\s*0*1\b|\btomo\s*0*1\b|\b0*1\s*[-–])", re.IGNORECASE)
_COMIC_SKIP_PAGE_RE = re.compile(r"(?:^|[/_\-\s])(?:credits?|readme|info|recruit|banner|logo|blank|thumb)(?:[/_\-\s.]|$)", re.IGNORECASE)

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


def _is_mostly_blank(raw: bytes) -> bool:
    """Return True when an image is almost entirely solid/blank (e.g. blank flyleaf)."""
    if not (HAS_PIL and Image is not None and ImageStat is not None):
        return False
    try:
        with Image.open(io.BytesIO(raw)) as im:
            small = im.convert("L").resize((48, 48))
            stat = ImageStat.Stat(small)
            return stat.stddev[0] < 4.5
    except Exception:
        return False


def _extract_comic_cover(path: Path) -> bytes | None:
    pages = list_comic_pages(path)
    if not pages:
        return None
    cand_indices: list[int] = []
    for idx, name in enumerate(pages[:4]):
        if not _COMIC_SKIP_PAGE_RE.search(name):
            cand_indices.append(idx)
    if not cand_indices:
        cand_indices = [0]
    for idx in cand_indices[:2]:
        page = read_comic_page(path, idx)
        if page and (idx == cand_indices[-1] or not _is_mostly_blank(page[0])):
            return page[0]
    page0 = read_comic_page(path, 0)
    return page0[0] if page0 else None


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

            img_names = [n for n in by_name if PurePosixPath(n).suffix.lower() in IMAGE_EXTS]
            cover_named = [n for n in img_names if "cover" in PurePosixPath(n).stem.lower()]
            candidates = sorted(cover_named, key=lambda n: (n.count("/"), natural_sort_key(n)))
            candidates += sorted([n for n in img_names if n not in cover_named], key=natural_sort_key)
            for cand in candidates[:5]:
                data = get_bytes(cand)
                if data and sniff_image_mime(data):
                    return data
    except (OSError, zipfile.BadZipFile):
        return None
    return None


def _render_pdf_page_pdftoppm(path: Path, page_num: int) -> bytes | None:
    try:
        with tempfile.TemporaryDirectory(prefix="ls-pdf-") as tmpdir:
            prefix = Path(tmpdir) / "cover"
            proc = subprocess.run(
                [
                    "pdftoppm", "-png", "-f", str(page_num), "-l", str(page_num),
                    "-scale-to", "900", "-singlefile", str(path), str(prefix),
                ],
                capture_output=True, timeout=14,
            )
            out = prefix.with_suffix(".png")
            if proc.returncode == 0 and out.is_file() and 0 < out.stat().st_size <= MAX_IMAGE_BYTES:
                return out.read_bytes()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _extract_pdf_cover(path: Path) -> bytes | None:
    if shutil.which("pdftoppm"):
        p1 = _render_pdf_page_pdftoppm(path, 1)
        if p1:
            if _is_mostly_blank(p1):
                p2 = _render_pdf_page_pdftoppm(path, 2)
                if p2 and not _is_mostly_blank(p2):
                    return p2
            return p1

    if shutil.which("gs"):
        try:
            with tempfile.TemporaryDirectory(prefix="ls-gs-") as tmpdir:
                out = Path(tmpdir) / "cover.png"
                proc = subprocess.run(
                    [
                        "gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=png16m",
                        "-dFirstPage=1", "-dLastPage=1", "-r110",
                        f"-sOutputFile={out}", str(path),
                    ],
                    capture_output=True, timeout=14,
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


def _trim_scanner_margins(im: "Image.Image") -> "Image.Image":
    """Conservatively trim pure uniform white scanner margins up to 10% per side."""
    w, h = im.size
    if w < 80 or h < 80:
        return im
    gray = im.convert("L")
    px = gray.load()
    if px is None:
        return im
    max_x = int(w * 0.10)
    max_y = int(h * 0.10)
    step_x = max(1, w // 40)
    step_y = max(1, h // 40)

    def row_is_white(y: int) -> bool:
        return all(px[x, y] >= 246 for x in range(0, w, step_x))

    def col_is_white(x: int) -> bool:
        return all(px[x, y] >= 246 for y in range(0, h, step_y))

    top = 0
    while top < max_y and row_is_white(top):
        top += 1
    bottom = h - 1
    while (h - 1 - bottom) < max_y and bottom > top + 40 and row_is_white(bottom):
        bottom -= 1
    left = 0
    while left < max_x and col_is_white(left):
        left += 1
    right = w - 1
    while (w - 1 - right) < max_x and right > left + 40 and col_is_white(right):
        right -= 1

    # Only crop if we detected a meaningful outer margin (>= 8px)
    new_w = right - left + 1
    new_h = bottom - top + 1
    if (left >= 8 or (w - 1 - right) >= 8 or top >= 8 or (h - 1 - bottom) >= 8) and new_w > w * 0.72 and new_h > h * 0.72:
        return im.crop((left, top, right + 1, bottom + 1))
    return im


def _frame_to_cover_canvas(im: "Image.Image") -> "Image.Image":
    """Normalize any cover image onto a crisp 420x600 (7:10) thumbnail without clipping titles."""
    tw, th = THUMB_SIZE
    resampling = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
    w, h = im.size
    if w <= 0 or h <= 0:
        return im
    src_ratio = w / h
    target_ratio = tw / th  # 0.70

    # If close to standard portrait book/comic ratio, fit cleanly with minimal crop
    if abs(src_ratio - target_ratio) <= 0.08:
        return ImageOps.fit(im, THUMB_SIZE, method=resampling, centering=(0.5, 0.5))

    # For wide/landscape/square/tall images, preserve the full cover on a blurred ambient backdrop
    bg = ImageOps.fit(im, THUMB_SIZE, method=resampling, centering=(0.5, 0.5))
    if ImageFilter is not None:
        bg = bg.filter(ImageFilter.GaussianBlur(radius=22))
    if ImageEnhance is not None:
        bg = ImageEnhance.Brightness(bg).enhance(0.42)
        bg = ImageEnhance.Color(bg).enhance(0.85)

    pad_w = tw - 24
    pad_h = th - 24
    fg = ImageOps.contain(im, (pad_w, pad_h), method=resampling)
    fx, fy = (tw - fg.width) // 2, (th - fg.height) // 2

    if ImageDraw is not None:
        draw = ImageDraw.Draw(bg)
        draw.rectangle([fx - 1, fy - 1, fx + fg.width, fy + fg.height], outline=(255, 255, 255, 55), width=1)
    bg.paste(fg, (fx, fy))
    return bg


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
                    bg = Image.new("RGB", im.size, (24, 32, 48))
                    rgba = im.convert("RGBA")
                    bg.paste(rgba, mask=rgba.split()[3])
                    im = bg
                elif im.mode != "RGB":
                    im = im.convert("RGB")
                im = _trim_scanner_margins(im)
                if ImageOps is not None:
                    im = _frame_to_cover_canvas(im)
                else:
                    resampling = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
                    im.thumbnail(THUMB_SIZE, resampling)
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=76, optimize=True, progressive=True)
                return buf.getvalue(), "image/jpeg"
        except Exception:
            pass
    if mime == "image/bmp":
        return None
    return raw, mime


def _build_folder_collage(raw_thumbs: list[bytes]) -> tuple[bytes, str] | None:
    """Compose 2-4 book thumbnails into a crisp 420x600 folder preview collage."""
    if not (HAS_PIL and Image is not None and ImageDraw is not None) or len(raw_thumbs) < 2:
        return None
    resampling = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
    tw, th = THUMB_SIZE
    canvas = Image.new("RGB", (tw, th), (17, 24, 39))
    draw = ImageDraw.Draw(canvas)
    for y in range(th):
        blend = y / max(1, th - 1)
        r = int(26 - 10 * blend)
        g = int(36 - 14 * blend)
        b = int(56 - 20 * blend)
        draw.line([(0, y), (tw, y)], fill=(r, g, b))

    imgs: list[Image.Image] = []
    for raw in raw_thumbs[:4]:
        try:
            with Image.open(io.BytesIO(raw)) as im:
                imgs.append(im.convert("RGB"))
        except Exception:
            continue
    if len(imgs) < 2:
        return None

    pad = 14
    gap = 12
    if len(imgs) == 2:
        # Two stacked side-by-side offset cards on dark slate backdrop
        tile_w, tile_h = int(tw * 0.56), int(th * 0.56)
        positions = [(18, 26), (tw - tile_w - 18, th - tile_h - 26)]
        boxes = [(x, y, tile_w, tile_h) for x, y in positions]
    elif len(imgs) == 3:
        # Top wide featured + 2 bottom tiles
        top_w = tw - pad * 2
        top_h = int(th * 0.46)
        bot_w = (tw - pad * 2 - gap) // 2
        bot_h = th - pad * 2 - gap - top_h
        boxes = [
            (pad, pad, top_w, top_h),
            (pad, pad + top_h + gap, bot_w, bot_h),
            (pad + bot_w + gap, pad + top_h + gap, bot_w, bot_h),
        ]
    else:
        # Classic 2x2 collection grid
        tile_w = (tw - pad * 2 - gap) // 2
        tile_h = (th - pad * 2 - gap) // 2
        boxes = [
            (pad, pad, tile_w, tile_h),
            (pad + tile_w + gap, pad, tile_w, tile_h),
            (pad, pad + tile_h + gap, tile_w, tile_h),
            (pad + tile_w + gap, pad + tile_h + gap, tile_w, tile_h),
        ]

    for im_src, (x, y, bw, bh) in zip(imgs, boxes):
        tile = ImageOps.fit(im_src, (bw, bh), method=resampling, centering=(0.5, 0.5)) if ImageOps is not None else im_src.resize((bw, bh))
        mask = Image.new("L", (bw, bh), 0)
        mdraw = ImageDraw.Draw(mask)
        mdraw.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=10, fill=255)
        draw.rounded_rectangle([x - 1, y - 1, x + bw, y + bh], radius=11, outline=(71, 85, 105), width=1)
        canvas.paste(tile, (x, y), mask)

    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=76, optimize=True, progressive=True)
    return buf.getvalue(), "image/jpeg"


def generate_svg_cover(title: str, badge: str, is_dir: bool = False) -> bytes:
    """Return a clean self-contained SVG cover thumbnail (escaped against XSS)."""
    digest = hashlib.sha256(title.encode("utf-8", "replace")).digest()
    hue = (digest[0] * 256 + digest[1]) % 360
    bg1 = f"hsl({hue}, 34%, 21%)"
    bg2 = f"hsl({(hue + 26) % 360}, 42%, 12%)"
    accent = f"hsl({(hue + 14) % 360}, 80%, 66%)"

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
    y0 = 210
    for idx, line in enumerate(lines):
        text_nodes.append(
            f'<text x="44" y="{y0 + idx * 36}" fill="#f8fafc" '
            f'font-family="system-ui,-apple-system,Segoe UI,sans-serif" '
            f'font-size="26" font-weight="700">{html.escape(line)}</text>'
        )

    safe_badge = html.escape((badge or ("DIR" if is_dir else "BOOK")).upper()[:8])
    folder_icon = (
        '<path d="M44 92 h46 l13 15 h66 a8 8 0 0 1 8 8 v44 a8 8 0 0 1 -8 8 h-125 a8 8 0 0 1 -8 -8 v-59 a8 8 0 0 1 8 -8 z" '
        f'fill="rgba(255,255,255,0.05)" stroke="{accent}" stroke-width="3" opacity="0.92"/>'
        if is_dir
        else f'<rect x="44" y="102" width="54" height="5" rx="2.5" fill="{accent}"/>'
    )

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 600" width="420" height="600">'
        "<defs>"
        '<linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{bg1}"/>'
        f'<stop offset="100%" stop-color="{bg2}"/>'
        "</linearGradient>"
        "</defs>"
        '<rect width="420" height="600" rx="16" fill="url(#g)"/>'
        '<rect x="0" y="0" width="14" height="600" fill="rgba(0,0,0,0.32)"/>'
        '<rect x="26" y="22" width="372" height="556" rx="12" fill="none" stroke="rgba(255,255,255,0.07)" stroke-width="1.5"/>'
        f'<rect x="44" y="46" width="96" height="28" rx="14" fill="rgba(255,255,255,0.10)" stroke="{accent}" stroke-width="1.2"/>'
        f'<text x="92" y="65" text-anchor="middle" fill="{accent}" font-family="ui-monospace,monospace" font-size="14" font-weight="700">{safe_badge}</text>'
        f"{folder_icon}"
        + "".join(text_nodes)
        + '<text x="44" y="544" fill="rgba(241,245,249,0.45)" font-family="ui-monospace,monospace" font-size="13">LibrarySync</text>'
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


def _book_priority_key(path: Path) -> tuple[int, int, int, list[tuple[int, str | int]]]:
    name = path.name
    is_extra = 1 if _LOW_PRIORITY_BOOK_RE.search(name) else 0
    is_img = 1 if path.suffix.lower() in IMAGE_EXTS else 0
    is_not_v1 = 0 if _VOL_ONE_RE.search(name) else 1
    return (is_extra, is_img, is_not_v1, natural_sort_key(name))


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

    def cover_signature(self, phys: Path, is_dir: bool) -> str:
        """Fast lightweight signature for browser cache-busting without extracting files."""
        try:
            if is_dir:
                custom = find_custom_folder_cover(phys, library_root=self.library_dir)
                if custom is not None:
                    st = custom.stat()
                    return hashlib.sha256(f"{CACHE_VERSION}|c|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:10]
                st = phys.stat()
                return hashlib.sha256(f"{CACHE_VERSION}|d|{st.st_mtime_ns}".encode()).hexdigest()[:10]
            st = phys.stat()
            return hashlib.sha256(f"{CACHE_VERSION}|f|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:10]
        except OSError:
            return CACHE_VERSION

    def _find_folder_sources(
        self,
        folder: Path,
        *,
        max_items: int = 4,
        depth: int = 0,
        seen: set[Path] | None = None,
        rel_prefix: str = "",
    ) -> tuple[list[Path], bool]:
        if seen is None:
            seen = set()
        try:
            real_dir = folder.resolve(strict=True)
        except OSError:
            return [], False
        if real_dir in seen or not real_dir.is_relative_to(self.library_dir):
            return [], False
        seen.add(real_dir)

        custom = find_custom_folder_cover(folder, library_root=self.library_dir)
        if custom is not None:
            return [custom], True

        try:
            entries = sorted(folder.iterdir(), key=lambda p: natural_sort_key(p.name))
        except OSError:
            return [], False

        by_lower = {p.name.lower(): p for p in entries if p.is_file()}
        for cand_name in COVER_IMAGE_NAMES:
            if cand_name in by_lower:
                cand = by_lower[cand_name]
                if self._is_ignored and self._is_ignored(rel_prefix + cand.name):
                    continue
                try:
                    phys = cand.resolve(strict=True)
                    if phys.is_relative_to(self.library_dir):
                        return [phys], True
                except OSError:
                    continue

        book_files: list[Path] = []
        image_files: list[Path] = []
        subdirs: list[tuple[Path, str]] = []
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
            if child.is_file():
                suf = child.suffix.lower()
                if suf in NON_IMAGE_BOOK_EXTS:
                    book_files.append(phys)
                elif suf in IMAGE_EXTS:
                    image_files.append(phys)
            elif child.is_dir():
                subdirs.append((child, child_rel))

        book_files.sort(key=_book_priority_key)
        collected: list[Path] = []
        seen_files: set[Path] = set()

        def add_source(src: Path) -> None:
            if src not in seen_files and len(collected) < max_items:
                seen_files.add(src)
                collected.append(src)

        for bf in book_files:
            add_source(bf)
            if len(collected) >= max_items:
                return collected, False

        if depth < 3:
            for sub, sub_rel in subdirs:
                sub_sources, _ = self._find_folder_sources(
                    sub,
                    max_items=max(1, max_items - len(collected)),
                    depth=depth + 1,
                    seen=seen,
                    rel_prefix=sub_rel + "/",
                )
                for s in sub_sources:
                    add_source(s)
                    if len(collected) >= max_items:
                        return collected, False

        # Standalone images are used only when no books or only images are present
        if not collected or (not book_files and not subdirs):
            for imf in image_files:
                add_source(imf)
                if len(collected) >= max_items:
                    break

        return collected, False

    def _find_folder_source(
        self,
        folder: Path,
        depth: int = 0,
        seen: set[Path] | None = None,
        rel_prefix: str = "",
    ) -> Path | None:
        sources, _ = self._find_folder_sources(folder, max_items=1, depth=depth, seen=seen, rel_prefix=rel_prefix)
        return sources[0] if sources else None

    def _extract_for_file(self, phys: Path) -> tuple[bytes, str] | None:
        ext = phys.suffix.lower()
        with _EXTRACT_SEM:
            if ext in NOTEBOOK_EXTS:
                try:
                    return render_notebook_cover_jpeg(phys, THUMB_SIZE), "image/jpeg"
                except Exception:
                    return None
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

        if is_dir:
            sources, is_explicit = self._find_folder_sources(phys, max_items=4, rel_prefix=f"{norm}/")
        else:
            sources, is_explicit = [phys], False

        if sources:
            sig_parts = []
            for src in sources:
                st = src.stat()
                sig_parts.append(f"{src}:{st.st_size}:{st.st_mtime_ns}")
            source_key = f"{norm}|{'+'.join(sig_parts)}|{int(is_explicit)}|{CACHE_VERSION}|{int(HAS_PIL)}"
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
        if len(sources) == 1:
            extracted = self._extract_for_file(sources[0])
        elif len(sources) > 1:
            thumbs: list[bytes] = []
            for src in sources:
                res = self._extract_for_file(src)
                if res and res[1] in ("image/jpeg", "image/png", "image/webp"):
                    thumbs.append(res[0])
            if len(thumbs) >= 2:
                extracted = _build_folder_collage(thumbs)
            if extracted is None and thumbs:
                extracted = (thumbs[0], "image/jpeg")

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
