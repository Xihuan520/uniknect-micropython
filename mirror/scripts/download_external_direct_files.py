#!/usr/bin/env python3
"""Download direct file URLs discovered in docs/source metadata.

HTML pages and generic website URLs are not crawled. Each success/failure is
recorded. GitHub-hosted files are handled by mirror_archive.py; this script is
for third-party direct binaries/documents and explicit LFS objects.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BINARY_EXTS = {
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".pdf",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".csv", ".json",
    ".bin", ".elf", ".hex", ".img", ".fw", ".apk", ".exe", ".dmg", ".pkg",
    ".mp4", ".mov", ".webm", ".mp3", ".wav", ".png", ".jpg", ".jpeg",
    ".gif", ".webp", ".svg", ".iso", ".deb", ".rpm",
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_name(name: str) -> str:
    name = Path(urllib.parse.unquote(name.split("?")[0].split("#")[0])).name
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in name)[:140] or "download.bin"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    root = Path(args.root)
    meta = root / "metadata"
    out_dir = root / "external-downloads" / "files"
    out_dir.mkdir(parents=True, exist_ok=True)

    links_path = meta / "attachments" / "links.json"
    links: list[dict[str, Any]] = []
    if links_path.exists():
        data = json.loads(links_path.read_text(encoding="utf-8"))
        links = data.get("links", [])

    # Explicit LFS objects can be supplied as {"url": ..., "filename": ..., "expected_sha256": ...}.
    explicit_path = meta / "external-files.json"
    explicit = json.loads(explicit_path.read_text(encoding="utf-8")) if explicit_path.exists() else []

    candidates: list[dict[str, str]] = []
    for item in links:
        url = item.get("url", "")
        if item.get("classification") != "external-url":
            continue
        path = urllib.parse.urlparse(url).path.lower()
        if Path(path).suffix in BINARY_EXTS:
            candidates.append({"url": url, "filename": safe_name(path), "source": "markdown-link"})
    for item in explicit:
        candidates.append({
            "url": item["url"],
            "filename": item.get("filename") or safe_name(urllib.parse.urlparse(item["url"]).path),
            "expected_sha256": item.get("expected_sha256", ""),
            "source": item.get("source", "explicit"),
        })

    token = ""
    try:
        token = subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    except Exception:
        token = ""

    records = []
    failures = []
    for idx, item in enumerate(candidates, 1):
        url = item["url"]
        h = hashlib.sha1(url.encode()).hexdigest()[:16]
        local = out_dir / f"{h}-{item['filename']}"
        rec = {"url": url, "local_path": str(local.relative_to(root)), "filename": item["filename"],
               "source": item["source"], "bytes": 0, "sha256": None, "status": None,
               "ok": False, "attempts": 0, "error": None, "fetched_at": now()}
        expected = item.get("expected_sha256")
        if local.exists() and local.stat().st_size > 0:
            digest = sha256(local)
            if not expected or digest == expected:
                rec.update(ok=True, bytes=local.stat().st_size, sha256=digest, status="cached")
                records.append(rec)
                continue

        last = ""
        for attempt in range(1, 5):
            rec["attempts"] = attempt
            try:
                headers = {"User-Agent": "uniknect-full-mirror/1.0"}
                if token and "github.com" in url:
                    headers["Authorization"] = f"Bearer {token}"
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310
                    rec["status"] = resp.status
                    tmp = local.with_suffix(local.suffix + ".part")
                    with tmp.open("wb") as f:
                        while True:
                            chunk = resp.read(1024 * 1024)
                            if not chunk:
                                break
                            f.write(chunk)
                    tmp.replace(local)
                digest = sha256(local)
                if expected and digest != expected:
                    raise IOError(f"SHA-256 mismatch: {digest} != {expected}")
                rec.update(ok=True, bytes=local.stat().st_size, sha256=digest)
                break
            except urllib.error.HTTPError as e:
                last = f"HTTP {e.code}: {e.reason}"
                rec["status"] = e.code
                if e.code not in (429, 500, 502, 503, 504) or attempt == 4:
                    break
            except Exception as e:  # noqa: BLE001
                last = f"{type(e).__name__}: {e}"
                if attempt == 4:
                    break
            time.sleep(min(2 ** attempt, 20))
        if not rec["ok"]:
            rec["error"] = last or "unknown error"
            failures.append(rec)
        records.append(rec)
        print(f"[{idx}/{len(candidates)}] {'OK' if rec['ok'] else 'FAIL'} {item['filename']}", flush=True)

    manifest = {
        "generated_at": now(), "candidates": len(candidates),
        "downloaded_or_cached": sum(x["ok"] for x in records), "failed": len(failures),
        "bytes": sum(x["bytes"] for x in records if x["ok"]),
        "attachments": records,
    }
    (root / "external-downloads" / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "external-downloads" / "failures.json").write_text(
        json.dumps(failures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"candidates": len(candidates), "ok": manifest["downloaded_or_cached"],
                      "failed": len(failures), "bytes": manifest["bytes"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
