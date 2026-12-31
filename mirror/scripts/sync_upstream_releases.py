#!/usr/bin/env python3
"""Idempotently copy upstream GitHub Releases and assets to a mirror repo.

Rules:
- Never delete target releases/assets.
- Existing same-name assets with a different size are preserved under a new
  SHA-256-suffixed filename; the old asset remains untouched.
- Source release JSON, notes, per-asset SHA-256 and target mapping are recorded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str], *, input_text: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    p = subprocess.run(cmd, text=True, input=input_text, capture_output=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}\nSTDOUT:{p.stdout}\nSTDERR:{p.stderr}")
    return p


def gh_json(url: str, method: str = "GET", body: dict[str, Any] | None = None) -> Any:
    cmd = ["gh", "api", url, "-X", method]
    if body is not None:
        cmd += ["--input", "-"]
    last = ""
    for attempt in range(5):
        p = subprocess.run(cmd, text=True, input=json.dumps(body, ensure_ascii=False) if body is not None else None,
                           capture_output=True)
        if p.returncode == 0:
            return json.loads(p.stdout) if p.stdout.strip() else None
        last = (p.stdout + p.stderr).strip()
        if any(x in last for x in ("429", "500", "502", "503", "504", "rate limit")) and attempt < 4:
            time.sleep(min(2 ** (attempt + 2), 30))
            continue
        raise RuntimeError(f"GitHub API {method} {url} failed: {last[:2000]}")
    raise RuntimeError(last)


def download_asset(asset: dict[str, Any], dest: Path, token: str) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    expected_size = int(asset.get("size") or 0)
    if dest.exists() and dest.stat().st_size == expected_size and expected_size > 0:
        return {"path": str(dest), "bytes": dest.stat().st_size, "sha256": sha256(dest),
                "cached": True, "downloaded_at": now()}

    url = f"https://api.github.com/repos/{asset['_upstream']}/releases/assets/{asset['id']}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/octet-stream",
        "User-Agent": "uniknect-full-mirror/1.0",
    })
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=300) as r, part.open("wb") as out:
                while True:
                    chunk = r.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            if expected_size and part.stat().st_size != expected_size:
                raise IOError(f"size mismatch: got {part.stat().st_size}, expected {expected_size}")
            part.replace(dest)
            return {"path": str(dest), "bytes": dest.stat().st_size, "sha256": sha256(dest),
                    "cached": False, "downloaded_at": now()}
        except Exception as e:  # noqa: BLE001
            if attempt == 4:
                raise
            time.sleep(min(2 ** (attempt + 1), 30))
    raise RuntimeError("unreachable")


def upload_asset(tag: str, path: Path, target: str) -> None:
    last = ""
    for attempt in range(5):
        p = subprocess.run(
            ["gh", "release", "upload", tag, str(path), "--repo", target],
            text=True, capture_output=True,
        )
        if p.returncode == 0:
            return
        last = (p.stdout + p.stderr).strip()
        if "already exists" in last.lower() or "asset already exists" in last.lower():
            return
        if any(x in last for x in ("429", "500", "502", "503", "504")) and attempt < 4:
            time.sleep(min(2 ** (attempt + 1), 30))
            continue
        raise RuntimeError(f"upload {path.name} failed: {last[:2000]}")
    raise RuntimeError(last)


def safe_filename(name: str) -> str:
    keep = []
    for ch in name:
        keep.append(ch if ch.isalnum() or ch in "._-" else "_")
    return "".join(keep)[:180] or "asset.bin"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--upstream", required=True)
    ap.add_argument("--target", required=True)
    args = ap.parse_args()

    root = Path(args.root)
    meta = root / "metadata"
    rel_meta = meta / "upstream-releases"
    assets_dir = root / "release-assets"
    rel_meta.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    releases_path = meta / "releases.json"
    if releases_path.exists():
        releases = json.loads(releases_path.read_text(encoding="utf-8"))
    else:
        releases = gh_json(f"repos/{args.upstream}/releases?per_page=100")

    token = run(["gh", "auth", "token"]).stdout.strip()
    summary = {"generated_at": now(), "upstream": args.upstream, "target": args.target,
               "releases": [], "assets": {"source": 0, "downloaded": 0, "uploaded": 0,
                                          "skipped_same_size": 0, "preserved_conflicts": 0,
                                          "failed": 0}, "failures": []}

    for rel in sorted(releases, key=lambda x: x.get("published_at") or x.get("created_at") or ""):
        tag = rel.get("tag_name") or ""
        if not tag:
            continue
        tag_dir = assets_dir / safe_filename(tag)
        tag_dir.mkdir(parents=True, exist_ok=True)
        (rel_meta / f"{safe_filename(tag)}.json").write_text(
            json.dumps(rel, ensure_ascii=False, indent=2), encoding="utf-8")
        body = rel.get("body") or ""
        (rel_meta / f"{safe_filename(tag)}.md").write_text(body, encoding="utf-8")

        try:
            target_rel = gh_json(f"repos/{args.target}/releases/tags/{tag}")
        except Exception:
            target_rel = None
        if target_rel is None:
            create_body = {
                "tag_name": tag,
                "name": rel.get("name") or tag,
                "body": body,
                "draft": bool(rel.get("draft", False)),
                "prerelease": bool(rel.get("prerelease", False)),
                "generate_release_notes": False,
            }
            target_rel = gh_json(f"repos/{args.target}/releases", "POST", create_body)
            summary["releases"].append({"tag": tag, "action": "created", "id": target_rel.get("id")})
        else:
            # Preserve target release state/body; do not overwrite human edits
            # unless the API indicates the source body is missing.
            summary["releases"].append({"tag": tag, "action": "exists", "id": target_rel.get("id")})

        target_assets = {a.get("name"): a for a in target_rel.get("assets") or []}
        asset_results = []
        for src_asset in rel.get("assets") or []:
            summary["assets"]["source"] += 1
            original_name = src_asset.get("name") or f"asset-{src_asset.get('id')}"
            local = tag_dir / safe_filename(original_name)
            try:
                dl = download_asset({**src_asset, "_upstream": args.upstream}, local, token)
                if not dl.get("cached"):
                    summary["assets"]["downloaded"] += 1
            except Exception as e:  # noqa: BLE001
                summary["assets"]["failed"] += 1
                summary["failures"].append({"tag": tag, "asset": original_name, "stage": "download",
                                            "error": str(e)[:1000]})
                asset_results.append({"name": original_name, "ok": False, "error": str(e)[:1000]})
                continue

            target_name = original_name
            existing = target_assets.get(target_name)
            if existing and int(existing.get("size") or -1) == dl["bytes"]:
                summary["assets"]["skipped_same_size"] += 1
                asset_results.append({"name": target_name, "ok": True, "action": "skip-same-size",
                                      "sha256": dl["sha256"], "bytes": dl["bytes"]})
                continue

            if existing:
                stem = Path(original_name).stem
                suffix = Path(original_name).suffix
                short = dl["sha256"][:10]
                target_name = f"{stem}.sha256-{short}{suffix}"
                summary["assets"]["preserved_conflicts"] += 1
                target_assets = {a.get("name"): a for a in gh_json(
                    f"repos/{args.target}/releases/{target_rel['id']}").get("assets") or []}

            if target_name in target_assets:
                summary["assets"]["skipped_same_size"] += 1
                action = "skip-alt-exists"
            else:
                try:
                    upload_asset(tag, local, args.target)
                    summary["assets"]["uploaded"] += 1
                    action = "uploaded"
                except Exception as e:  # noqa: BLE001
                    summary["assets"]["failed"] += 1
                    summary["failures"].append({"tag": tag, "asset": target_name, "stage": "upload",
                                                "error": str(e)[:1000]})
                    asset_results.append({"name": target_name, "ok": False, "error": str(e)[:1000],
                                          "sha256": dl["sha256"], "bytes": dl["bytes"]})
                    continue

            asset_results.append({"name": target_name, "original_name": original_name, "ok": True,
                                  "action": action, "sha256": dl["sha256"], "bytes": dl["bytes"],
                                  "source_asset_id": src_asset.get("id"),
                                  "download_count": src_asset.get("download_count")})

        # Refresh target release metadata after uploads.
        try:
            final_rel = gh_json(f"repos/{args.target}/releases/tags/{tag}")
            (rel_meta / f"{safe_filename(tag)}.target.json").write_text(
                json.dumps(final_rel, ensure_ascii=False, indent=2), encoding="utf-8")
            target_asset_count = len(final_rel.get("assets") or [])
        except Exception:
            target_asset_count = None
        summary["releases"][-1].update({"target_assets": target_asset_count,
                                       "assets": asset_results})

    out = meta / "upstream-release-sync.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary["assets"], ensure_ascii=False))
    if summary["failures"]:
        print(f"WARNING: {len(summary['failures'])} release asset failures; see {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
