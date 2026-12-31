#!/usr/bin/env python3
"""Restore Git LFS pointer files from GitHub's media endpoint.

The upstream repository uses Git LFS for *.zip. A normal Git clone only contains
a text pointer, so this script materializes the actual binary and verifies the
SHA-256/size declared by the pointer. It never deletes unrelated files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def git(args: list[str], cwd: Path) -> str:
    return git_bytes(args, cwd).decode("utf-8", errors="replace")


def git_bytes(args: list[str], cwd: Path) -> bytes:
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True)
    return p.stdout


def parse_pointer(text: str) -> dict[str, str]:
    data: dict[str, str] = {}
    for line in text.splitlines():
        if " " in line and not line.startswith("version"):
            k, v = line.split(" ", 1)
            data[k] = v
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--upstream", required=True)
    ap.add_argument("--branch", required=True)
    args = ap.parse_args()

    work = Path(args.work)
    out_dir = Path(args.meta) / "lfs-objects"
    out_dir.mkdir(parents=True, exist_ok=True)
    files = git(["ls-files"], work).splitlines()
    records = []

    for rel in files:
        if ".." in Path(rel).parts or Path(rel).is_absolute():
            continue
        try:
            pointer_bytes = git_bytes(["show", f"HEAD:{rel}"], work)
        except subprocess.CalledProcessError:
            continue
        if not pointer_bytes.startswith(b"version https://git-lfs.github.com/spec/v1"):
            continue
        pointer_text = pointer_bytes.decode("utf-8", errors="replace")

        pointer = parse_pointer(pointer_text)
        expected_oid = pointer.get("oid", "").removeprefix("sha256:")
        expected_size = int(pointer.get("size", "0") or 0)
        target = work / rel
        stored = out_dir / rel
        stored.parent.mkdir(parents=True, exist_ok=True)
        rec = {
            "path": rel, "expected_sha256": expected_oid, "expected_size": expected_size,
            "bytes": 0, "sha256": None, "ok": False, "status": None, "error": None,
            "fetched_at": now(), "cache": False,
        }

        if target.exists() and target.is_file() and target.stat().st_size == expected_size:
            digest = sha256(target)
            if digest == expected_oid:
                stored.write_bytes(target.read_bytes())
                rec.update(ok=True, bytes=target.stat().st_size, sha256=digest,
                           status="already-materialized", cache=True)
                records.append(rec)
                continue

        url = (f"https://media.githubusercontent.com/media/{args.upstream}/"
               f"{urllib.parse.quote(args.branch)}/{urllib.parse.quote(rel)}")
        tmp = stored.with_suffix(stored.suffix + ".part")
        last_error = ""
        for attempt in range(1, 5):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "uniknect-lfs-restore/1.0"})
                with urllib.request.urlopen(req, timeout=300) as resp, tmp.open("wb") as f:
                    rec["status"] = resp.status
                    while True:
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                digest = sha256(tmp)
                if expected_size and tmp.stat().st_size != expected_size:
                    raise IOError(f"size mismatch: {tmp.stat().st_size} != {expected_size}")
                if expected_oid and digest != expected_oid:
                    raise IOError(f"sha256 mismatch: {digest} != {expected_oid}")
                tmp.replace(stored)
                # Keep the Git worktree clean: the materialized object is stored
                # under metadata/lfs-objects and copied into a source staging tree.
                rec.update(ok=True, bytes=stored.stat().st_size, sha256=digest,
                           status="downloaded")
                break
            except Exception as e:  # noqa: BLE001
                last_error = f"{type(e).__name__}: {e}"
                if attempt == 4:
                    break
                time.sleep(min(2 ** attempt, 20))
        if not rec["ok"]:
            rec["error"] = last_error
        records.append(rec)

    result = {
        "generated_at": now(), "upstream": args.upstream, "branch": args.branch,
        "lfs_files": len(records), "ok": sum(x["ok"] for x in records),
        "failed": sum(not x["ok"] for x in records), "objects": records,
    }
    (out_dir / "lfs-verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"lfs_files": len(records), "ok": result["ok"],
                      "failed": result["failed"]}, ensure_ascii=False))
    return 0 if result["failed"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
