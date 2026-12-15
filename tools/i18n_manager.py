#!/usr/bin/env python3
"""Translation manager & CI audit helper for LibrarySync Web UI (frontend/i18n.js)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
FE_DIR = BASE_DIR / "librarysync_server" / "frontend"
I18N_PATH = FE_DIR / "i18n.js"

# Brand / format / proper tokens intentionally identical across languages.
INTENTIONAL_SAME_VALUES = {
    "EPUB", "PDF", "CBZ / CBR", "Gokapi", "LibrarySync", "Kindle", "Kobo", "Boox", "PocketBook",
}
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def load_i18n_dict(i18n_path: Path = I18N_PATH) -> dict[str, dict[str, str]]:
    """Evaluate frontend/i18n.js safely using Node or fallback regex parser."""
    try:
        out = subprocess.check_output(
            [
                "node",
                "-e",
                (
                    "const fs=require('fs'), vm=require('vm');"
                    "const ctx={window:{}, localStorage:{getItem:()=>null,setItem:()=>{}}, document:{}};"
                    "vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'), ctx);"
                    "let res;"
                    "const m=fs.readFileSync(process.argv[1],'utf8').match(/const DICT\\s*=\\s*(\\{[\\s\\S]*?\\n\\s*\\});/);"
                    "vm.runInNewContext('res=' + m[1], ctx);"
                    "process.stdout.write(JSON.stringify(ctx.res));"
                ),
                str(i18n_path),
            ],
            stderr=subprocess.PIPE,
        )
        return json.loads(out.decode("utf-8"))
    except (FileNotFoundError, subprocess.CalledProcessError):
        txt = i18n_path.read_text(encoding="utf-8")
        dicts: dict[str, dict[str, str]] = {}
        for m in re.finditer(r"\b(en|it|es|fr|de|pt|ja):\s*\{(.*?)\n\s*\}(?:,|\n\s*\};)", txt, re.S):
            lang = m.group(1)
            entries: dict[str, str] = {}
            for km in re.finditer(r'"([^"]+)":\s*"((?:[^"\\]|\\.)*)"', m.group(2)):
                entries[km.group(1)] = bytes(km.group(2), "utf-8").decode("unicode_escape")
            dicts[lang] = entries
        return dicts


def collect_used_keys(fe_dir: Path = FE_DIR) -> set[str]:
    used: set[str] = set()
    for p in (fe_dir / "index.html", fe_dir / "app.js", fe_dir / "reader.js"):
        txt = p.read_text(encoding="utf-8")
        used.update(re.findall(r'data-i18n="([^"]+)"', txt))
        used.update(re.findall(r'data-i18n-[a-z-]+="([^"]+)"', txt))
        used.update(re.findall(r'\bt\(\s*"([^"]+)"', txt))
    return used


def cmd_check(args: argparse.Namespace) -> int:
    dicts = load_i18n_dict()
    en = dicts.get("en", {})
    if not en:
        print("ERROR: missing 'en' dictionary", file=sys.stderr)
        return 1
    used = collect_used_keys()
    missing_en = sorted(k for k in used if k not in en)
    unused_en = sorted(k for k in en if k not in used)

    exit_code = 0
    if missing_en:
        print(f"MISSING in en ({len(missing_en)}): {missing_en}")
        exit_code = 1
    if unused_en:
        print(f"INFO unused in UI ({len(unused_en)}): {unused_en}")

    for lang, loc in sorted(dicts.items()):
        if lang == "en":
            continue
        missing = sorted(k for k in en if k not in loc)
        extra = sorted(k for k in loc if k not in en)
        bad_ph = []
        same_as_en = []
        for k, en_val in en.items():
            if k not in loc:
                continue
            val = loc[k]
            if not str(val).strip():
                missing.append(k)
                continue
            ph_en = set(PLACEHOLDER_RE.findall(en_val))
            ph_loc = set(PLACEHOLDER_RE.findall(val))
            if ph_en != ph_loc:
                bad_ph.append((k, sorted(ph_en), sorted(ph_loc)))
            if val == en_val and en_val not in INTENTIONAL_SAME_VALUES and len(en_val) > 3:
                same_as_en.append(k)
        status = "OK" if not (missing or extra or bad_ph) else "FAIL"
        print(f"[{lang}] {status} | total={len(loc)} missing={len(missing)} extra={len(extra)} bad_placeholders={len(bad_ph)} same_as_en={len(same_as_en)}")
        if missing:
            print(f"  missing: {missing}")
            exit_code = 1
        if extra:
            print(f"  extra: {extra}")
            exit_code = 1
        if bad_ph:
            print(f"  placeholder mismatch: {bad_ph}")
            exit_code = 1
        if same_as_en and args.strict_same:
            print(f"  untranslated (== en): {same_as_en}")
            exit_code = 1
        elif same_as_en and args.verbose:
            print(f"  identical to en: {same_as_en}")
    return exit_code


def cmd_export(args: argparse.Namespace) -> int:
    dicts = load_i18n_dict()
    en = dicts.get("en", {})
    loc = dicts.get(args.lang, {})
    out = {}
    for k, en_val in en.items():
        if args.untranslated:
            if k not in loc or not str(loc[k]).strip() or (loc[k] == en_val and en_val not in INTENTIONAL_SAME_VALUES):
                out[k] = en_val
        else:
            out[k] = loc.get(k, en_val)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    updates = json.loads(Path(args.file).read_text(encoding="utf-8"))
    txt = I18N_PATH.read_text(encoding="utf-8")
    pattern = re.compile(rf"(\b{re.escape(args.lang)}:\s*\{{)(.*?)(\n\s*\}}(?:,|\n\s*\}};))", re.S)
    m = pattern.search(txt)
    if not m:
        print(f"ERROR: locale {args.lang} not found in i18n.js", file=sys.stderr)
        return 1
    body = m.group(2)
    applied = 0
    for k, val in updates.items():
        esc_val = json.dumps(str(val), ensure_ascii=False)
        line_re = re.compile(rf'("{re.escape(k)}":\s*)"(?:[^"\\]|\\.)*"')
        if line_re.search(body):
            body = line_re.sub(lambda mm: f'{mm.group(1)}{esc_val}', body, count=1)
        else:
            body = body.rstrip() + f'\n      "{k}": {esc_val},'
        applied += 1
    new_txt = txt[: m.start(2)] + body + txt[m.end(2) :]
    I18N_PATH.write_text(new_txt, encoding="utf-8")
    print(f"Applied {applied} keys to '{args.lang}' in {I18N_PATH}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="LibrarySync Web UI i18n manager")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_chk = sub.add_parser("check", help="Check all UI keys, placeholders, and locales")
    p_chk.add_argument("--strict-same", action="store_true", help="Fail if translations equal English")
    p_chk.add_argument("-v", "--verbose", action="store_true", help="Show strings matching English")

    p_exp = sub.add_parser("export", help="Export locale strings to stdout JSON")
    p_exp.add_argument("--lang", required=True)
    p_exp.add_argument("--untranslated", action="store_true")

    p_app = sub.add_parser("apply", help="Apply JSON translations into i18n.js")
    p_app.add_argument("--lang", required=True)
    p_app.add_argument("--file", required=True)

    args = parser.parse_args()
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "export":
        return cmd_export(args)
    return cmd_apply(args)


if __name__ == "__main__":
    raise SystemExit(main())
