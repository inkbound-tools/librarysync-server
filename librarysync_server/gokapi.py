"""Gokapi v2 upload & link sharing helper for LibrarySync Server."""
from __future__ import annotations

import base64
import http.client
import json
import mimetypes
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid
import zipfile

CHUNK_SIZE = 32 * 1024 * 1024  # 32 MiB


def _find_repo_root(config_path: Path) -> Path | None:
    cur = config_path.resolve().parent
    for _ in range(6):
        if (cur / "podman" / ".env").is_file() or (cur / "scripts" / "gokapi_cli.py").is_file():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def _read_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    try:
        for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def resolve_gokapi_settings(config: dict, config_path: Path) -> dict[str, object]:
    repo = _find_repo_root(config_path)
    podman_env = _read_env_file(repo / "podman" / ".env") if repo else {}
    api_key = str(
        config.get("gokapi_api_key")
        or os.environ.get("GOKAPI_API_KEY")
        or podman_env.get("GOKAPI_API_KEY")
        or ""
    ).strip()

    host = str(config.get("gokapi_host") or os.environ.get("GOKAPI_API_HOST") or "127.0.0.1").strip()
    port = int(config.get("gokapi_port") or os.environ.get("GOKAPI_API_PORT") or 53842)

    pub_url = ""
    if repo:
        gokapi_cfg = repo / "podman" / "gokapi" / "config" / "config.json"
        if gokapi_cfg.is_file():
            try:
                loaded = json.loads(gokapi_cfg.read_text(encoding="utf-8"))
                pub_url = str(loaded.get("ServerUrl") or "").strip().rstrip("/")
            except (OSError, ValueError):
                pass
    if not pub_url:
        pub_url = str(config.get("gokapi_public_url") or os.environ.get("GOKAPI_PUBLIC_URL") or "").strip().rstrip("/")
    if not pub_url:
        domain = str(os.environ.get("CF_PUBLIC_DOMAIN") or podman_env.get("CF_PUBLIC_DOMAIN") or "").strip()
        pub_url = f"https://share.{domain}" if domain else ""

    return {
        "enabled": bool(api_key),
        "api_key": api_key,
        "host": host,
        "port": port,
        "public_url": pub_url,
        "repo": repo,
    }


def _enc_header(val: str) -> str:
    if any(ord(ch) > 127 for ch in val):
        return "base64:" + base64.b64encode(val.encode("utf-8")).decode("ascii")
    return val


def _api_json(
    host: str,
    port: int,
    method: str,
    path: str,
    api_key: str,
    headers: dict[str, str] | None = None,
    timeout: int = 120,
) -> tuple[int, dict]:
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    hdrs = {"apikey": api_key}
    if headers:
        hdrs.update(headers)
    try:
        conn.request(method, f"/api{path}", headers=hdrs)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw) if raw.strip() else {}
        except ValueError:
            data = {"raw": raw}
        return resp.status, data if isinstance(data, dict) else {"data": data}
    finally:
        conn.close()


def _post_multipart(
    host: str,
    port: int,
    path: str,
    api_key: str,
    fields: dict[str, str],
    filename: str,
    file_data: bytes,
    timeout: int = 180,
) -> tuple[int, dict]:
    boundary = f"----lsShare{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for k, v in fields.items():
        if v == "":
            continue
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{v}\r\n".encode("utf-8")
        )
    safe_name = filename.replace('"', "_").replace("\r", "").replace("\n", "")
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
    )
    parts.append(file_data)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))

    body = b"".join(parts)
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request(
            "POST",
            f"/api{path}",
            body=body,
            headers={
                "apikey": api_key,
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Content-Length": str(len(body)),
            },
        )
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw) if raw.strip() else {}
        except ValueError:
            data = {"raw": raw}
        return resp.status, data if isinstance(data, dict) else {"data": data}
    finally:
        conn.close()


def _build_zip_archive(
    items: list[tuple[str, Path]],
    library_root: Path,
    zip_path: Path,
    is_ignored=None,
) -> int:
    count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
        for rel, phys in items:
            if phys.is_file():
                zf.write(phys, arcname=rel)
                count += 1
            elif phys.is_dir():
                base_arc = Path(rel).name if len(items) == 1 else rel
                for root_str, dirnames, filenames in os.walk(phys):
                    root_p = Path(root_str)
                    dirnames[:] = sorted(
                        d for d in dirnames
                        if not d.startswith(".") and not d.endswith(".sdr")
                    )
                    for fname in sorted(filenames):
                        if fname.startswith("."):
                            continue
                        fp = root_p / fname
                        try:
                            fp_real = fp.resolve(strict=True)
                        except OSError:
                            continue
                        if not fp_real.is_relative_to(library_root) or not fp_real.is_file():
                            continue
                        rel_lib = fp_real.relative_to(library_root).as_posix()
                        if is_ignored and is_ignored(rel_lib):
                            continue
                        rel_sub = fp.relative_to(phys).as_posix()
                        arc = f"{base_arc}/{rel_sub}"
                        zf.write(fp_real, arcname=arc)
                        count += 1
    return count


def share_paths_via_gokapi(
    items: list[tuple[str, Path]],
    library_root: Path,
    config: dict,
    config_path: Path,
    *,
    days: int = 14,
    downloads: int = 0,
    password: str = "",
    archive_name: str = "",
    is_ignored=None,
) -> dict:
    if not items:
        raise ValueError("Select at least one file or folder to share")

    gcfg = resolve_gokapi_settings(config, config_path)
    if not gcfg["enabled"]:
        raise ValueError("GOKAPI_API_KEY is not configured (run 'hs share setup-key' on the server)")

    api_key = str(gcfg["api_key"])
    host = str(gcfg["host"])
    port = int(gcfg["port"])
    pub_url = str(gcfg["public_url"])
    repo: Path | None = gcfg["repo"]  # type: ignore[assignment]

    days_i = max(0, min(365, int(days)))
    dl_i = max(0, min(10000, int(downloads)))
    pw_s = str(password or "")

    tmp_dir: Path | None = None
    try:
        if len(items) == 1 and items[0][1].is_file():
            upload_path = items[0][1]
            filename = items[0][1].name
        else:
            tmp_dir = Path(tempfile.mkdtemp(prefix="ls-gokapi-"))
            if archive_name.strip():
                base_nm = archive_name.strip().replace("/", "_").replace("\\", "_")
            elif len(items) == 1:
                base_nm = Path(items[0][0]).name
            else:
                first_nm = Path(items[0][0]).stem
                base_nm = f"{first_nm}_+{len(items) - 1}"
            if not base_nm.lower().endswith(".zip"):
                base_nm += ".zip"
            upload_path = tmp_dir / base_nm
            filename = base_nm
            cnt = _build_zip_archive(items, library_root, upload_path, is_ignored=is_ignored)
            if cnt == 0:
                raise ValueError("Selected folder(s) contain no files to share")

        filesize = upload_path.stat().st_size
        if filesize <= 0:
            raise ValueError("Cannot share an empty file (0 bytes)")

        if filesize <= CHUNK_SIZE:
            payload = upload_path.read_bytes()
            st, res = _post_multipart(
                host, port, "/files/add", api_key,
                {"allowedDownloads": str(dl_i), "expiryDays": str(days_i), "password": pw_s},
                filename, payload, timeout=180,
            )
        else:
            uid = uuid.uuid4().hex
            offset = 0
            with upload_path.open("rb") as fp:
                while offset < filesize:
                    chunk = fp.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    st_c, res_c = _post_multipart(
                        host, port, "/chunk/add", api_key,
                        {"uuid": uid, "filesize": str(filesize), "offset": str(offset)},
                        filename, chunk, timeout=300,
                    )
                    if st_c != 200:
                        raise RuntimeError(f"Gokapi chunk upload failed (HTTP {st_c}): {res_c}")
                    offset += len(chunk)

            ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            hdrs = {
                "uuid": uid,
                "filename": _enc_header(filename),
                "filesize": str(filesize),
                "contenttype": ctype,
                "allowedDownloads": str(dl_i),
                "expiryDays": str(days_i),
            }
            if pw_s:
                hdrs["password"] = pw_s
            st, res = _api_json(host, port, "POST", "/chunk/complete", api_key, headers=hdrs, timeout=300)

        if st != 200:
            raise RuntimeError(f"Gokapi upload failed (HTTP {st}): {res}")

        finfo = res.get("FileInfo") or {}
        fid = str(finfo.get("Id") or "")
        url = str(finfo.get("UrlDownload") or f"{pub_url}/d?id={fid}")

        if repo:
            for script_name in ("gokapi_export_files.py", "gokapi_cf_sync.py"):
                sc = repo / "scripts" / script_name
                if sc.is_file():
                    try:
                        subprocess.run(["python3", str(sc)], check=False, capture_output=True, timeout=15)
                    except (OSError, subprocess.SubprocessError):
                        pass

        return {
            "ok": True,
            "url": url,
            "id": fid,
            "name": filename,
            "size": str(finfo.get("Size") or ""),
            "size_bytes": filesize,
            "expiry_days": days_i,
            "allowed_downloads": dl_i,
            "password_protected": bool(pw_s),
            "expire_at": str(finfo.get("ExpireAtString") or ""),
        }
    finally:
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)
