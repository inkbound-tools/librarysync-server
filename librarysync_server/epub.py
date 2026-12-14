"""EPUB metadata, spine/TOC extraction, and HTML whitelist sanitizer for LibrarySync Server."""
from __future__ import annotations

import html
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
import posixpath
import re
from urllib.parse import unquote
import xml.etree.ElementTree as ET
import zipfile

from .covers import natural_sort_key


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


parse_epub_book = _parse_epub_book
extract_epub_preview = _extract_epub_preview
sanitize_epub_html = _sanitize_epub_html
