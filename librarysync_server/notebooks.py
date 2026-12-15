"""Pure-Python decoder, thumbnailer, and multi-format exporter for Kindle notebooks (.scribe / .xopp)."""

from __future__ import annotations

import gzip
import io
import math
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore[import-not-found]
    HAS_PIL = True
except ImportError:
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFont = None  # type: ignore[assignment]
    HAS_PIL = False

NOTEBOOK_EXTS: set[str] = {".scribe", ".xopp"}
NOTEBOOK_EXPORT_FORMATS: tuple[str, ...] = ("ask", "pdf", "xopp", "png_zip")

DEFAULT_PAGE_W = 1860.0
DEFAULT_PAGE_H = 2480.0

# Grid / template spacing matches notebook.koplugin canvas pixels (1860px wide -> ~50px grid).
_TEMPLATE_SPACING = {
    "grid": 50.0,
    "lined": 68.0,
    "narrow": 46.0,
    "checklist": 68.0,
    "dots": 50.0,
}

# Fallback monochrome palette index -> RGB for notebook.koplugin gray/palette ink.
_XOPP_STYLE_MAP = {
    "grid": "graph",
    "lined": "lined",
    "narrow": "ruled",
    "checklist": "lined",
    "dots": "dotted",
    "plain": "plain",
}


def is_notebook_path(path_or_name: str | Path) -> bool:
    """Return True if the given filename or path is a supported notebook."""
    return Path(path_or_name).suffix.casefold() in NOTEBOOK_EXTS


def normalize_notebook_export_format(value: object, *, allow_ask: bool = True) -> str:
    """Normalize a configured or requested notebook export format."""
    fmt = str(value or "").strip().casefold()
    allowed = NOTEBOOK_EXPORT_FORMATS if allow_ask else ("pdf", "xopp", "png_zip")
    if fmt in allowed:
        return fmt
    return "ask" if allow_ask else "pdf"


def decode_bitser(data: bytes):
    """Decode a Bitser v1 binary stream (used by KOReader notebook.koplugin .scribe files)."""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    pos = 0
    seen: list[object] = []
    n = len(data)

    def read_bytes(k: int) -> bytes:
        nonlocal pos
        if k < 0 or pos + k > n:
            raise ValueError(f"Unexpected EOF in Bitser stream at {pos} (need {k} bytes)")
        chunk = data[pos : pos + k]
        pos += k
        return chunk

    def read_val():
        nonlocal pos
        if pos >= n:
            raise ValueError(f"Unexpected EOF in Bitser stream at {pos}")
        tag = data[pos]
        pos += 1
        if tag < 128:
            return tag - 27
        if tag < 192:
            idx = tag - 128
            if idx < 0 or idx >= len(seen):
                raise ValueError(f"Invalid Bitser short ref {idx} at {pos - 1}")
            return seen[idx]
        if tag < 224:
            raw = read_bytes(tag - 192)
            try:
                val: str | bytes = raw.decode("utf-8")
            except UnicodeDecodeError:
                val = raw
            seen.append(val)
            return val
        if tag == 240:
            tbl: dict[object, object] = {}
            seen.append(tbl)
            arr_len = int(read_val())
            for i in range(1, arr_len + 1):
                tbl[i] = read_val()
            hash_len = int(read_val())
            for _ in range(hash_len):
                k = read_val()
                v = read_val()
                tbl[k] = v
            return tbl
        if tag == 243:
            idx = int(read_val()) - 1
            if idx < 0 or idx >= len(seen):
                raise ValueError(f"Invalid Bitser long ref {idx} at {pos - 1}")
            return seen[idx]
        if tag == 244:
            slen = int(read_val())
            raw = read_bytes(slen)
            try:
                val = raw.decode("utf-8")
            except UnicodeDecodeError:
                val = raw
            seen.append(val)
            return val
        if tag == 245:
            val_i, = struct.unpack_from("<i", data, pos)
            pos += 4
            return val_i
        if tag == 246:
            val_d, = struct.unpack_from("<d", data, pos)
            pos += 8
            return val_d
        if tag == 247:
            return None
        if tag == 248:
            return False
        if tag == 249:
            return True
        if tag == 250:
            val_h, = struct.unpack_from("<h", data, pos)
            pos += 2
            return val_h
        raise ValueError(f"Unsupported Bitser tag {tag} at byte {pos - 1}")

    return read_val()


def encode_bitser(obj: object) -> bytes:
    """Minimal Bitser v1 serializer (supports ints, floats, bools, None, str, bytes, list, dict)."""
    out = bytearray()

    def write_val(v: object) -> None:
        if v is None:
            out.append(247)
        elif isinstance(v, bool):
            out.append(249 if v else 248)
        elif isinstance(v, int):
            if -27 <= v <= 100:
                out.append(v + 27)
            elif -32768 <= v <= 32767:
                out.append(250)
                out.extend(struct.pack("<h", v))
            elif -2147483648 <= v <= 2147483647:
                out.append(245)
                out.extend(struct.pack("<i", v))
            else:
                out.append(246)
                out.extend(struct.pack("<d", float(v)))
        elif isinstance(v, float):
            out.append(246)
            out.extend(struct.pack("<d", v))
        elif isinstance(v, (str, bytes)):
            raw = v.encode("utf-8") if isinstance(v, str) else v
            if len(raw) < 32:
                out.append(192 + len(raw))
            else:
                out.append(244)
                write_val(len(raw))
            out.extend(raw)
        elif isinstance(v, list):
            out.append(240)
            write_val(len(v))
            for item in v:
                write_val(item)
            write_val(0)
        elif isinstance(v, dict):
            out.append(240)
            arr: list[object] = []
            i = 1
            while i in v:
                arr.append(v[i])
                i += 1
            write_val(len(arr))
            for item in arr:
                write_val(item)
            rest = [(k, val) for k, val in v.items() if not (isinstance(k, int) and 1 <= k <= len(arr))]
            write_val(len(rest))
            for k, val in rest:
                write_val(k)
                write_val(val)
        else:
            raise TypeError(f"Unsupported type for Bitser encoding: {type(v).__name__}")

    write_val(obj)
    return bytes(out)


def _lua_seq(tbl: object) -> list[object]:
    """Convert a Bitser 1-indexed dict or list into a Python list."""
    if isinstance(tbl, list):
        return tbl
    if not isinstance(tbl, dict):
        return []
    out: list[object] = []
    idx = 1
    while idx in tbl:
        out.append(tbl[idx])
        idx += 1
    if out:
        return out
    return [tbl[k] for k in sorted(k for k in tbl if isinstance(k, int))]


def _decode_color(raw_color: object, *, is_highlighter: bool = False, raw_tint: object = None) -> tuple[int, int, int]:
    """Decode notebook.koplugin color (0x1RRGGBB or 0..255 grayscale) into (r, g, b)."""
    c = raw_color if raw_color is not None else raw_tint
    if isinstance(c, str):
        s = c.strip().lstrip("#")
        try:
            val = int(s, 16)
            if len(s) == 8:
                return ((val >> 24) & 0xFF, (val >> 16) & 0xFF, (val >> 8) & 0xFF)
            if len(s) == 6:
                return ((val >> 16) & 0xFF, (val >> 8) & 0xFF, val & 0xFF)
        except ValueError:
            pass
        named = {
            "black": (0, 0, 0),
            "blue": (37, 99, 235),
            "red": (220, 38, 38),
            "green": (22, 163, 74),
            "gray": (110, 110, 110),
            "yellow": (234, 179, 8),
            "white": (255, 255, 255),
        }
        return named.get(c.casefold(), (250, 204, 21) if is_highlighter else (15, 23, 42))
    if isinstance(c, (int, float)):
        ci = int(c)
        if ci >= 0x1000000:
            rgb = ci & 0xFFFFFF
            return ((rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF)
        g = max(0, min(255, ci))
        if is_highlighter and g >= 160:
            # Classic grayscale highlighter (e.g. tint ~180) renders clearly on white paper
            return (min(255, g + 60), min(255, g + 50), max(0, g - 60))
        return (g, g, g)
    return (250, 204, 21) if is_highlighter else (15, 23, 42)


def _extract_points(stroke: dict) -> list[tuple[float, float]]:
    """Extract (x, y) tuples from a .scribe stroke (`pts` flat array of [x, y, p, ...])."""
    pts_raw = _lua_seq(stroke.get("pts"))
    if not pts_raw:
        return []
    n_declared = int(stroke.get("n") or 0)
    limit = n_declared * 3 if n_declared > 0 else len(pts_raw)
    limit = min(limit, len(pts_raw))
    pts: list[tuple[float, float]] = []
    for i in range(0, limit - 1, 3):
        try:
            x = float(pts_raw[i])
            y = float(pts_raw[i + 1])
            pts.append((x, y))
        except (TypeError, ValueError):
            continue
    return pts


def _split_stroke_segments(stroke: dict, pts: list[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    """Split stroke points using optional `marker_parts` end indices (1-based)."""
    if len(pts) < 2:
        return [pts] if pts else []
    parts_raw = _lua_seq(stroke.get("marker_parts"))
    if not parts_raw:
        return [pts]
    segments: list[list[tuple[float, float]]] = []
    start = 0
    for end_val in parts_raw:
        try:
            end_idx = int(end_val)
        except (TypeError, ValueError):
            continue
        if end_idx > start:
            seg = pts[start:min(end_idx, len(pts))]
            if seg:
                segments.append(seg)
            start = end_idx
    if start < len(pts):
        segments.append(pts[start:])
    return segments or [pts]


def _load_scribe_notebook(path: Path) -> dict:
    raw = decode_bitser(path.read_bytes())
    if not isinstance(raw, dict):
        raise ValueError(f"Invalid .scribe root object in {path.name}")
    ps = raw.get("page_size") if isinstance(raw.get("page_size"), dict) else {}
    page_w = float(ps.get("w") or DEFAULT_PAGE_W)
    page_h = float(ps.get("h") or DEFAULT_PAGE_H)
    doc_template = str(raw.get("template") or "plain").strip().casefold() or "plain"

    pages_out: list[dict] = []
    for pg in _lua_seq(raw.get("pages")):
        if not isinstance(pg, dict):
            continue
        pg_ps = pg.get("page_size") if isinstance(pg.get("page_size"), dict) else {}
        pw = float(pg_ps.get("w") or page_w)
        ph = float(pg_ps.get("h") or page_h)
        tmpl = str(pg.get("template") or doc_template).strip().casefold() or doc_template
        strokes_out: list[dict] = []
        for st in _lua_seq(pg.get("strokes")):
            if not isinstance(st, dict):
                continue
            tool = str(st.get("tool") or "pen").strip().casefold()
            pts = _extract_points(st)
            is_hl = tool == "highlighter"
            color = _decode_color(st.get("color"), is_highlighter=is_hl, raw_tint=st.get("tint"))
            width = max(1.0, float(st.get("width") or 3.0))
            if tool == "text":
                text_str = str(st.get("text") or "")
                x0 = pts[0][0] if pts else 80.0
                y0 = pts[0][1] if pts else 80.0
                x1 = pts[-1][0] if len(pts) > 1 else x0 + pw * 0.6
                y1 = pts[-1][1] if len(pts) > 1 else y0 + 100.0
                strokes_out.append({
                    "tool": "text",
                    "text": text_str,
                    "x": min(x0, x1),
                    "y": min(y0, y1),
                    "x2": max(x0, x1),
                    "y2": max(y0, y1),
                    "font_size": max(10.0, float(st.get("font_size") or 32.0)),
                    "font_family": str(st.get("font_family") or "sans"),
                    "bold": bool(st.get("text_bold")),
                    "italic": bool(st.get("text_italic")),
                    "underline": bool(st.get("text_underline")),
                    "color": color,
                })
                continue
            if not pts:
                continue
            segments = _split_stroke_segments(st, pts)
            strokes_out.append({
                "tool": tool,
                "shape_kind": str(st.get("shape_kind") or ""),
                "filled": bool(st.get("filled")),
                "width": width,
                "color": color,
                "segments": segments,
            })
        pages_out.append({"w": pw, "h": ph, "template": tmpl, "strokes": strokes_out})

    if not pages_out:
        pages_out.append({"w": page_w, "h": page_h, "template": doc_template, "strokes": []})

    return {
        "title": path.stem,
        "page_w": page_w,
        "page_h": page_h,
        "template": doc_template,
        "pages": pages_out,
    }


def _load_xopp_notebook(path: Path) -> dict:
    raw_bytes = path.read_bytes()
    if raw_bytes[:2] == b"\x1f\x8b":
        raw_bytes = gzip.decompress(raw_bytes)
    root = ET.fromstring(raw_bytes)
    pages_out: list[dict] = []
    style_reverse = {"graph": "grid", "ruled": "narrow", "lined": "lined", "dotted": "dots", "plain": "plain"}
    for page_el in root.findall("page"):
        pw = float(page_el.attrib.get("width") or 595.28)
        ph = float(page_el.attrib.get("height") or 841.89)
        bg = page_el.find("background")
        bg_style = bg.attrib.get("style", "plain") if bg is not None else "plain"
        tmpl = style_reverse.get(bg_style, "plain")
        strokes_out: list[dict] = []
        for layer in page_el.findall("layer"):
            for st_el in layer.findall("stroke"):
                coords = [float(x) for x in (st_el.text or "").split()]
                pts = [(coords[i], coords[i + 1]) for i in range(0, len(coords) - 1, 2)]
                if not pts:
                    continue
                tool = str(st_el.attrib.get("tool") or "pen").casefold()
                color = _decode_color(st_el.attrib.get("color"), is_highlighter=(tool == "highlighter"))
                width = max(0.8, float(st_el.attrib.get("width") or 1.4))
                strokes_out.append({
                    "tool": tool,
                    "shape_kind": "",
                    "filled": False,
                    "width": width,
                    "color": color,
                    "segments": [pts],
                })
            for tx_el in layer.findall("text"):
                strokes_out.append({
                    "tool": "text",
                    "text": tx_el.text or "",
                    "x": float(tx_el.attrib.get("x") or 24.0),
                    "y": float(tx_el.attrib.get("y") or 36.0),
                    "x2": pw - 24.0,
                    "y2": ph - 24.0,
                    "font_size": max(8.0, float(tx_el.attrib.get("size") or 12.0)),
                    "font_family": "sans",
                    "bold": False,
                    "italic": False,
                    "underline": False,
                    "color": _decode_color(tx_el.attrib.get("color")),
                })
        pages_out.append({"w": pw, "h": ph, "template": tmpl, "strokes": strokes_out})
    if not pages_out:
        pages_out.append({"w": 595.28, "h": 841.89, "template": "plain", "strokes": []})
    return {
        "title": path.stem,
        "page_w": pages_out[0]["w"],
        "page_h": pages_out[0]["h"],
        "template": pages_out[0]["template"],
        "pages": pages_out,
    }


def load_notebook(path: Path) -> dict:
    """Load a .scribe or .xopp notebook into normalized pages and strokes."""
    ext = path.suffix.casefold()
    if ext == ".scribe":
        return _load_scribe_notebook(path)
    if ext == ".xopp":
        return _load_xopp_notebook(path)
    raise ValueError(f"Unsupported notebook format: {ext}")


def get_notebook_page_count(path: Path) -> int:
    """Return page count for a .scribe or .xopp notebook."""
    doc = load_notebook(path)
    return max(1, len(doc.get("pages") or []))


def _pdf_escape(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_notebook_pdf(path: Path) -> bytes:
    """Export a .scribe or .xopp notebook into a crisp multi-page vector PDF (pure Python)."""
    doc = load_notebook(path)
    pages = doc["pages"]

    objects: list[bytes] = []

    def add_obj(body: bytes | str) -> int:
        objects.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objects)

    catalog_id = add_obj("")  # 1
    pages_id = add_obj("")    # 2
    font_id = add_obj(        # 3
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    font_bold_id = add_obj(   # 4
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    )
    font_mono_id = add_obj(   # 5
        "<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"
    )
    gs_hl_id = add_obj(       # 6 - translucent highlighter alpha
        "<< /Type /ExtGState /ca 0.34 /CA 0.34 >>"
    )
    gs_norm_id = add_obj(     # 7 - opaque pen alpha
        "<< /Type /ExtGState /ca 1.0 /CA 1.0 >>"
    )

    page_ids: list[int] = []
    for pg in pages:
        pw = max(100.0, float(pg["w"]))
        ph = max(100.0, float(pg["h"]))
        # Scale proportionally to A4 width (595.28 pt)
        pdf_w = 595.28
        scale = pdf_w / pw
        pdf_h = ph * scale

        cmds: list[str] = ["1 J 1 j"]
        # Pure white background
        cmds.append(f"1 1 1 rg 0 0 {pdf_w:.2f} {pdf_h:.2f} re f")

        # Background template
        tmpl = pg.get("template") or "plain"
        if tmpl in ("grid", "lined", "narrow", "checklist", "dots"):
            step = _TEMPLATE_SPACING.get(tmpl, 50.0)
            # Adjust spacing cleanly if input was already PDF-point sized (like .xopp)
            if pw < 900:
                step = step * (pw / DEFAULT_PAGE_W)
            cmds.append("q /GSnorm gs 0.86 0.88 0.91 RG 0.45 w")
            if tmpl == "grid":
                x = step
                while x < pw:
                    px = x * scale
                    cmds.append(f"{px:.2f} 0 m {px:.2f} {pdf_h:.2f} l S")
                    x += step
                y = step
                while y < ph:
                    py = pdf_h - y * scale
                    cmds.append(f"0 {py:.2f} m {pdf_w:.2f} {py:.2f} l S")
                    y += step
            elif tmpl in ("lined", "narrow", "checklist"):
                y = step * 1.5
                while y < ph:
                    py = pdf_h - y * scale
                    cmds.append(f"0 {py:.2f} m {pdf_w:.2f} {py:.2f} l S")
                    y += step
                if tmpl == "checklist":
                    mx = 90.0 * (pw / DEFAULT_PAGE_W) * scale
                    cmds.append(f"0.93 0.72 0.72 RG {mx:.2f} 0 m {mx:.2f} {pdf_h:.2f} l S")
            elif tmpl == "dots":
                cmds.append("0.72 0.75 0.80 rg")
                y = step
                while y < ph:
                    py = pdf_h - y * scale
                    x = step
                    while x < pw:
                        px = x * scale
                        cmds.append(f"{px - 0.6:.2f} {py - 0.6:.2f} 1.2 1.2 re f")
                        x += step
                    y += step
            cmds.append("Q")

        # Strokes & text
        for st in pg.get("strokes") or []:
            r, g, b = st["color"]
            rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
            if st["tool"] == "text":
                text_str = st.get("text") or ""
                if not text_str.strip():
                    continue
                font_size = max(8.0, float(st.get("font_size") or 32.0) * scale)
                tx = float(st["x"]) * scale
                ty = pdf_h - float(st["y"]) * scale - font_size
                fname = "/F3" if "mono" in str(st.get("font_family") or "").casefold() else ("/F2" if st.get("bold") else "/F1")
                cmds.append("q /GSnorm gs")
                cmds.append(f"{rf:.3f} {gf:.3f} {bf:.3f} rg")
                cmds.append("BT")
                cmds.append(f"{fname} {font_size:.2f} Tf")
                line_y = ty
                for line in text_str.splitlines() or [text_str]:
                    cmds.append(f"1 0 0 1 {tx:.2f} {line_y:.2f} Tm ({_pdf_escape(line)}) Tj")
                    if st.get("underline"):
                        approx_w = max(12.0, len(line) * font_size * 0.52)
                        uy = line_y - font_size * 0.14
                        cmds.append(f"ET {rf:.3f} {gf:.3f} {bf:.3f} RG {max(0.6, font_size * 0.06):.2f} w {tx:.2f} {uy:.2f} m {tx + approx_w:.2f} {uy:.2f} l S BT")
                    line_y -= font_size * 1.28
                cmds.append("ET Q")
                continue

            is_hl = st["tool"] == "highlighter"
            lw = max(0.5, float(st.get("width") or 3.0) * scale)
            cmds.append("q")
            cmds.append("/GShl gs" if is_hl else "/GSnorm gs")
            cmds.append(f"{rf:.3f} {gf:.3f} {bf:.3f} RG {rf:.3f} {gf:.3f} {bf:.3f} rg {lw:.2f} w")
            for seg in st.get("segments") or []:
                if not seg:
                    continue
                if len(seg) == 1:
                    px, py = seg[0][0] * scale, pdf_h - seg[0][1] * scale
                    rad = max(0.5, lw / 2.0)
                    cmds.append(f"{px - rad:.2f} {py - rad:.2f} {rad * 2:.2f} {rad * 2:.2f} re f")
                    continue
                x0, y0 = seg[0][0] * scale, pdf_h - seg[0][1] * scale
                cmds.append(f"{x0:.2f} {y0:.2f} m")
                for pt in seg[1:]:
                    cmds.append(f"{pt[0] * scale:.2f} {pdf_h - pt[1] * scale:.2f} l")
                if st.get("filled") and len(seg) >= 3:
                    cmds.append("h f")
                else:
                    cmds.append("S")
            cmds.append("Q")

        stream_raw = "\n".join(cmds).encode("latin-1")
        stream_zip = zlib.compress(stream_raw, level=6)
        content_id = add_obj(
            f"<< /Length {len(stream_zip)} /Filter /FlateDecode >>\nstream\n".encode("latin-1")
            + stream_zip
            + b"\nendstream"
        )
        res_dict = f"<< /Font << /F1 {font_id} 0 R /F2 {font_bold_id} 0 R /F3 {font_mono_id} 0 R >> /ExtGState << /GShl {gs_hl_id} 0 R /GSnorm {gs_norm_id} 0 R >> >>"
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {pdf_w:.2f} {pdf_h:.2f}] /Resources {res_dict} /Contents {content_id} 0 R >>"
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("latin-1")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{idx} 0 obj\n".encode("latin-1"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


def export_notebook_xopp(path: Path) -> bytes:
    """Export a .scribe notebook to gzipped Xournal++ (.xopp) XML (or return .xopp directly)."""
    if path.suffix.casefold() == ".xopp":
        raw = path.read_bytes()
        if raw[:2] == b"\x1f\x8b":
            return raw
        return gzip.compress(raw)

    doc = load_notebook(path)
    root = ET.Element("xournal", {"creator": "LibrarySync", "fileversion": "4"})
    title_el = ET.SubElement(root, "title")
    title_el.text = f"Xournal++ document - {doc['title']}"

    for pg in doc["pages"]:
        pw = max(100.0, float(pg["w"]))
        ph = max(100.0, float(pg["h"]))
        # Scale nicely to standard A4 points (~595.28 wide) so Xournal++ opens at comfortable zoom
        xopp_w = 595.28
        scale = xopp_w / pw
        xopp_h = ph * scale

        page_el = ET.SubElement(root, "page", {"width": f"{xopp_w:.2f}", "height": f"{xopp_h:.2f}"})
        style = _XOPP_STYLE_MAP.get(pg.get("template") or "plain", "plain")
        ET.SubElement(
            page_el,
            "background",
            {"type": "solid", "color": "#ffffffff", "style": style},
        )
        layer_el = ET.SubElement(page_el, "layer")

        for st in pg.get("strokes") or []:
            r, g, b = st["color"]
            if st["tool"] == "text":
                text_str = st.get("text") or ""
                if not text_str.strip():
                    continue
                tx = ET.SubElement(
                    layer_el,
                    "text",
                    {
                        "font": "Monospace" if "mono" in str(st.get("font_family") or "").casefold() else "Sans",
                        "size": f"{max(8.0, float(st.get('font_size') or 32.0) * scale):.2f}",
                        "x": f"{float(st['x']) * scale:.2f}",
                        "y": f"{float(st['y']) * scale:.2f}",
                        "color": f"#{r:02x}{g:02x}{b:02x}ff",
                    },
                )
                tx.text = text_str
                continue

            is_hl = st["tool"] == "highlighter"
            alpha = 0x55 if is_hl else 0xFF
            width = max(0.5, float(st.get("width") or 3.0) * scale)
            for seg in st.get("segments") or []:
                if not seg:
                    continue
                if len(seg) == 1:
                    seg = [seg[0], (seg[0][0] + 0.5, seg[0][1] + 0.5)]
                st_el = ET.SubElement(
                    layer_el,
                    "stroke",
                    {
                        "tool": "highlighter" if is_hl else "pen",
                        "ts": "0",
                        "fn": "",
                        "color": f"#{r:02x}{g:02x}{b:02x}{alpha:02x}",
                        "width": f"{width:.2f}",
                    },
                )
                st_el.text = " ".join(f"{pt[0] * scale:.2f} {pt[1] * scale:.2f}" for pt in seg)

    xml_bytes = b'<?xml version="1.0" standalone="no"?>\n' + ET.tostring(root, encoding="utf-8")
    return gzip.compress(xml_bytes)


def _render_page_pil(pg: dict, scale: float = 0.75) -> Image.Image:
    """Render a single normalized notebook page to a PIL RGB image."""
    pw = max(100.0, float(pg["w"]))
    ph = max(100.0, float(pg["h"]))
    w = max(240, int(round(pw * scale)))
    h = max(320, int(round(ph * scale)))
    img = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img, "RGBA")

    tmpl = pg.get("template") or "plain"
    if tmpl in ("grid", "lined", "narrow", "checklist", "dots"):
        step = _TEMPLATE_SPACING.get(tmpl, 50.0)
        if pw < 900:
            step = step * (pw / DEFAULT_PAGE_W)
        line_rgba = (218, 224, 232, 255)
        lw_bg = max(1, int(round(scale)))
        if tmpl == "grid":
            x = step
            while x < pw:
                px = int(round(x * scale))
                draw.line([(px, 0), (px, h)], fill=line_rgba, width=lw_bg)
                x += step
            y = step
            while y < ph:
                py = int(round(y * scale))
                draw.line([(0, py), (w, py)], fill=line_rgba, width=lw_bg)
                y += step
        elif tmpl in ("lined", "narrow", "checklist"):
            y = step * 1.5
            while y < ph:
                py = int(round(y * scale))
                draw.line([(0, py), (w, py)], fill=line_rgba, width=lw_bg)
                y += step
            if tmpl == "checklist":
                mx = int(round(90.0 * (pw / DEFAULT_PAGE_W) * scale))
                draw.line([(mx, 0), (mx, h)], fill=(238, 184, 184, 255), width=max(1, lw_bg))
        elif tmpl == "dots":
            r_dot = max(1, int(round(1.6 * scale)))
            y = step
            while y < ph:
                py = int(round(y * scale))
                x = step
                while x < pw:
                    px = int(round(x * scale))
                    draw.ellipse((px - r_dot, py - r_dot, px + r_dot, py + r_dot), fill=(184, 192, 204, 255))
                    x += step
                y += step

    font_cache: dict[int, ImageFont.ImageFont] = {}

    def get_font(sz: int) -> ImageFont.ImageFont:
        if sz not in font_cache:
            try:
                font_cache[sz] = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", sz)
            except Exception:
                font_cache[sz] = ImageFont.load_default()
        return font_cache[sz]

    for st in pg.get("strokes") or []:
        r, g, b = st["color"]
        if st["tool"] == "text":
            text_str = st.get("text") or ""
            if not text_str.strip():
                continue
            fs = max(10, int(round(float(st.get("font_size") or 32.0) * scale)))
            draw.multiline_text(
                (int(round(float(st["x"]) * scale)), int(round(float(st["y"]) * scale))),
                text_str,
                fill=(r, g, b, 255),
                font=get_font(fs),
            )
            continue

        is_hl = st["tool"] == "highlighter"
        alpha = 92 if is_hl else 255
        rgba = (r, g, b, alpha)
        lw = max(1, int(round(float(st.get("width") or 3.0) * scale)))
        for seg in st.get("segments") or []:
            if not seg:
                continue
            scaled = [(pt[0] * scale, pt[1] * scale) for pt in seg]
            if len(scaled) == 1:
                cx, cy = scaled[0]
                rad = max(1.0, lw / 2.0)
                draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=rgba)
            elif st.get("filled") and len(scaled) >= 3:
                draw.polygon(scaled, fill=rgba)
            else:
                draw.line(scaled, fill=rgba, width=lw, joint="curve")

    return img.convert("RGB")


def export_notebook_png_zip(path: Path, scale: float = 0.75) -> bytes:
    """Render every notebook page to PNG and package into an in-memory ZIP archive."""
    if not (HAS_PIL and Image is not None and ImageDraw is not None):
        raise RuntimeError("Pillow is required to render notebook PNG exports")
    doc = load_notebook(path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, pg in enumerate(doc["pages"], start=1):
            img = _render_page_pil(pg, scale=scale)
            png_buf = io.BytesIO()
            img.save(png_buf, format="PNG", optimize=True)
            zf.writestr(f"page_{idx:03d}.png", png_buf.getvalue())
    return buf.getvalue()


def render_notebook_cover_jpeg(path: Path, size: tuple[int, int] = (320, 456)) -> bytes:
    """Render page 1 of a notebook as a crisp progressive JPEG thumbnail."""
    if not (HAS_PIL and Image is not None and ImageDraw is not None):
        raise RuntimeError("Pillow is required to render notebook cover thumbnails")
    doc = load_notebook(path)
    pg = doc["pages"][0]
    pw = max(100.0, float(pg["w"]))
    scale = max(0.35, min(0.6, (size[0] * 1.5) / pw))
    page_img = _render_page_pil(pg, scale=scale)

    target_w, target_h = size
    canvas = Image.new("RGB", (target_w, target_h), (246, 248, 251))
    inner_w = target_w - 8
    inner_h = target_h - 8
    src_w, src_h = page_img.size
    ratio = min(inner_w / max(1, src_w), inner_h / max(1, src_h))
    new_w = max(1, int(round(src_w * ratio)))
    new_h = max(1, int(round(src_h * ratio)))
    resized = page_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    ox = (target_w - new_w) // 2
    oy = (target_h - new_h) // 2
    canvas.paste(resized, (ox, oy))
    # Subtle paper border
    border_draw = ImageDraw.Draw(canvas)
    border_draw.rectangle((ox, oy, ox + new_w - 1, oy + new_h - 1), outline=(203, 213, 225), width=1)

    out = io.BytesIO()
    canvas.save(out, format="JPEG", quality=78, optimize=True, progressive=True)
    return out.getvalue()
