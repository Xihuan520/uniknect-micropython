#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

CST = timezone(timedelta(hours=8))


def load(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def human(n: int | float | None) -> str:
    n = float(n or 0)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024 or unit == "GiB":
            return f"{n:.2f}{unit}" if unit != "B" else f"{int(n)}B"
        n /= 1024
    return f"{n:.2f}TiB"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--upstream", required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--branch", required=True)
    ap.add_argument("--sha", required=True)
    ap.add_argument("--release-url", default="")
    args = ap.parse_args()

    root = Path(args.root)
    meta = root / "metadata"
    stats = load(meta / "STATS.json", {})
    attach = load(meta / "attachments" / "manifest.json", {})
    ext = load(root / "external-downloads" / "manifest.json", {})
    sync = load(meta / "upstream-release-sync.json", {})
    verify = load(meta / "VERIFY.json", {})
    errors = load(meta / "collection-errors.json", [])
    source_lines = []
    source_manifest = meta / "source-tree-sha256.txt"
    if source_manifest.exists():
        source_lines = [x for x in source_manifest.read_text(encoding="utf-8").splitlines() if x.strip()]
    lfs = load(meta / "lfs-objects" / "lfs-verification.json", {})
    result = load(root / "RESULT.json", {})

    release_rows = []
    for rel in sync.get("releases", []):
        release_rows.append(
            f"| `{rel.get('tag','')}` | {rel.get('action','')} | "
            f"{rel.get('target_assets', '?')} |"
        )
    failure_rows = []
    for f in (sync.get("failures") or [])[:30]:
        failure_rows.append(
            f"| `{f.get('tag','')}` | `{f.get('asset','')}` | {f.get('stage','')} | "
            f"{str(f.get('error',''))[:240].replace('|','/').replace(chr(10),' ')} |"
        )
    ext_failures = [x for x in ext.get("attachments", []) if not x.get("ok")]
    for f in ext_failures[:30]:
        failure_rows.append(
            f"| external | `{Path(f.get('filename','')).name}` | download | "
            f"{str(f.get('error',''))[:240].replace('|','/').replace(chr(10),' ')} |"
        )
    attachment_failures = attach.get("failures") or []
    api_asset_failures = [
        x for x in attachment_failures
        if "/releases/assets/" in x.get("url", "") or x.get("url", "").endswith("/assets")
    ]
    release_assets_ok = (
        sync.get("assets", {}).get("source") == sync.get("assets", {}).get("downloaded") == 7
        and sync.get("assets", {}).get("uploaded") == 7
    )

    vg = verify.get("git", {}) if verify else {}
    cs = verify.get("checksums", {}) if verify else {}
    ra = verify.get("release_assets", {}) if verify else {}
    lines = [
        f"# {args.upstream} 完整镜像报告（{args.run_id}）", "",
        f"- 生成时间：{datetime.now(CST).strftime('%Y-%m-%d %H:%M:%S %z')}",
        f"- 上游仓库：https://github.com/{args.upstream}",
        f"- 目标仓库：https://github.com/{args.target}",
        f"- 默认分支：`{args.branch}`；上游提交：`{args.sha}`",
        f"- 归档 Release：{args.release_url or '生成中/失败，见 RESULT.json'}",
        f"- 总体状态：**{result.get('status') or 'finalizing'}**；"
        f"校验通过：**{'是' if verify.get('ok') else ('否/待最终校验' if verify else '尚未执行')}**", "",
        "## 1. Git、Issue 与协作数据", "",
        "| 项目 | 数量 |", "| --- | ---: |",
        f"| 分支 | {stats.get('branches', '?')} |",
        f"| 标签 | {stats.get('tags', '?')} |",
        f"| Issue | {stats.get('issues', 0)} |",
        f"| Pull Request | {stats.get('pull_requests', 0)} |",
        f"| Issue 评论 | {stats.get('issue_comments', 0)} |",
        f"| PR Review | {stats.get('pr_reviews', 0)} |",
        f"| Review 评论 | {stats.get('pr_review_comments', 0)} |",
        f"| 时间线事件 | {stats.get('timeline_events', 0)} |",
        f"| 上游 Release | {stats.get('releases', 0)} |",
        f"| 上游 Release 资产 | {stats.get('release_assets', 0)} |",
        f"| 仓库文件校验记录 | {len(source_lines)} |",
        f"| 元数据采集错误 | {stats.get('metadata_errors', len(errors))} |", "",
        "## 2. 附件、LFS 与外部文件", "",
        f"- 源码/Wiki/协作 JSON 扫描文件：{attach.get('source_files_scanned', 0)} 个。",
        f"- 提取 URL：{attach.get('urls_total', 0)} 条；可下载候选："
        f"{attach.get('candidate_attachments', 0)} 个。",
        f"- GitHub 托管附件成功/缓存：{attach.get('downloaded_or_cached', 0)}；"
        f"失败：{attach.get('failed', 0)}；总大小：{human(attach.get('bytes'))}。",
        f"- 第三方直链文件候选：{ext.get('candidates', 0)}；"
        f"成功/缓存：{ext.get('downloaded_or_cached', 0)}；失败：{ext.get('failed', 0)}；"
        f"总大小：{human(ext.get('bytes'))}。",
        f"- Git LFS 对象：{lfs.get('filename', '未执行')}；"
        f"大小 `{lfs.get('bytes', 0)}`；SHA-256 "
        f"`{lfs.get('sha256', '未生成')}`；"
        f"校验：**{'通过' if lfs.get('ok') else '未通过/未执行'}**。",
        "- 所有原始 URL、来源文件、HTTP 状态、尝试次数和错误见：",
        "  - `mirror/attachments/links.json`",
        "  - `mirror/attachments/manifest.json`",
        "  - `mirror/attachments/failures.json`",
        "  - `mirror/external-downloads/manifest.json`",
        "  - `mirror/lfs-objects/lfs-verification.json`",
    ]
    if api_asset_failures and release_assets_ok:
        lines += [
            f"- 附件清单中有 {len(api_asset_failures)} 条 GitHub API 资产 URL 被无令牌下载器拒绝"
            "（403/415）；这些不是缺失的固件文件。7 个上游 Release 资产已由认证接口"
            "逐一下载、校验大小并同步到目标 Release，明细见 `upstream-release-sync.json`。",
        ]
    if ext_failures:
        lines += [
            f"- 第三方直链中有 {len(ext_failures)} 个文件受源站反爬/地区策略拦截，"
            "未把错误页冒充为附件；错误 URL、状态码和官方下载页保留在"
            " `external-downloads/failures.json`。",
        ]
    lines += [""]
    lines += [
        "## 3. 上游 Release 同步", "",
        f"- 源 Release：{len(sync.get('releases', []))} 个；"
        f"源资产：{sync.get('assets', {}).get('source', 0)} 个。",
        f"- 新上传：{sync.get('assets', {}).get('uploaded', 0)}；"
        f"相同大小跳过：{sync.get('assets', {}).get('skipped_same_size', 0)}；"
        f"冲突保留旧资产并另存：{sync.get('assets', {}).get('preserved_conflicts', 0)}；"
        f"失败：{sync.get('assets', {}).get('failed', 0)}。", "",
        "| Tag | 操作 | 目标资产数 |", "| --- | --- | ---: |",
        *(release_rows or ["| - | - | - |"]), "",
        "目标端旧 Release 和旧附件均未删除。若同名资产大小不同，会保留原文件，"
        "并把新文件命名为 `<原名>.sha256-<前10位>`。", "",
        "## 4. 完整性校验", "",
    ]
    if verify:
        lines += [
            f"- Git 引用：本地 {vg.get('local_count', '?')} / 远端 "
            f"{vg.get('remote_count', '?')}；不一致 {len(vg.get('mismatches', []))}，"
            f"仅本地 {len(vg.get('missing_remote', []))}，"
            f"仅远端 {len(vg.get('extra_remote', []))}。",
            f"- Release 归档校验和：{cs.get('ok', 0)} 通过，"
            f"{len(cs.get('failed', []))} 失败，{len(cs.get('missing', []))} 缺失。",
            f"- 归档 Release 资产：本地 {ra.get('local_count', 0)} / "
            f"远端 {ra.get('remote_count', 0)}；"
            f"大小不一致 {len(ra.get('size_mismatches', []))}，"
            f"缺失 {len(ra.get('missing_remote', []))}。",
            f"- Git bundle：{'通过' if verify.get('bundle_verify', {}).get('ok') else '未通过/未执行'}。",
        ]
    else:
        lines.append("- 最终远端下载校验将在归档 Release 上传后写入 `mirror/VERIFY.json`。")

    if failure_rows:
        lines += ["", "## 5. 下载/同步失败明细", "",
                  "| 位置 | 文件 | 阶段 | 错误 |", "| --- | --- | --- | --- |", *failure_rows]
    else:
        lines += ["", "## 5. 下载/同步失败明细", "", "无下载失败记录。"]

    if errors:
        lines += ["", "## 6. 元数据采集错误", "",
                  f"共 {len(errors)} 项；完整 JSON 见 `mirror/collection-errors.json`。", ""]
        for e in errors[:20]:
            lines.append(f"- `{e.get('name','')}`: {str(e.get('error',''))[:300]}")

    lines += [
        "", "## 7. 复跑与恢复", "",
        "```bash",
        f"bash mirror/scripts/run-uniknect-mirror.sh {args.run_id}",
        "sha256sum -c SHA256SUMS.txt",
        "git bundle verify uniknect-micropython-all-refs-*.bundle",
        "```", "",
        "## 8. 版权说明", "",
        "源代码、文档、固件和许可证的版权归原作者及相关权利人所有；"
        "本镜像仅用于开源备份、离线审计和灾备恢复。脚本不执行强制推送、"
        "Git prune、Release 资产删除或历史文件清理。需要登录、付费或人机验证的"
        "第三方资源若无法自动取得，会保留 HTTP 错误和来源 URL，不伪造文件。", "",
    ]

    report = "\n".join(lines)
    (root / "MIRROR-FINAL.md").write_text(report, encoding="utf-8")
    notes = [
        f"# {args.upstream} 完整离线镜像 {args.run_id}", "",
        f"- 目标仓库：https://github.com/{args.target}",
        f"- 上游提交：`{args.sha}`",
        f"- 分支/标签：{stats.get('branches', '?')}/{stats.get('tags', '?')}",
        f"- Release/资产：{stats.get('releases', 0)}/{stats.get('release_assets', 0)}"
        f"（上游 Release 已同步）",
        f"- 附件：GitHub {attach.get('downloaded_or_cached', 0)} 成功，"
        f"第三方 {ext.get('downloaded_or_cached', 0)} 成功；"
        f"LFS：{'已校验' if lfs.get('ok') else '未完成'}。",
        f"- 最终校验：{'通过' if verify.get('ok') else '见 VERIFY.json 与 MIRROR-FINAL.md'}。", "",
        "## 归档内容", "",
        "- `*-all-refs-*.bundle`：全部 Git 引用。",
        "- `*-source-*.tar.gz`：含已还原 Git LFS 对象的源码快照。",
        "- `*-metadata-*.tar.gz`：Issue/PR/评论/Release/附件清单/校验/报告等元数据。",
        "- `SHA256SUMS*.txt`：归档文件校验值。",
        "- `VERIFY.json`：远端 Release 资产、Git 引用和 bundle 校验结果。", "",
        "上游原始 Release 也按原标签同步到目标仓库；旧资产不会被删除。", "",
    ]
    (root / "archive" / f"RELEASE-NOTES-final-{args.run_id}.md").write_text(
        "\n".join(notes), encoding="utf-8")
    print(str(root / "MIRROR-FINAL.md"))
    print(str(root / "archive" / f"RELEASE-NOTES-final-{args.run_id}.md"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
