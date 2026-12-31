# quectel-develop/uniknect-micropython 完整镜像报告（20270101-034947）

- 生成时间：2027-01-01 04:05:47 +0800
- 上游仓库：https://github.com/quectel-develop/uniknect-micropython
- 目标仓库：https://github.com/Xihuan520/uniknect-micropython
- 默认分支：`master`；上游提交：`8f8a66f20c29fc6b376bcefd91486bd30d8a9a3d`
- 归档 Release：https://github.com/Xihuan520/uniknect-micropython/releases/tag/archive-20270101-034947
- 总体状态：**complete-with-warnings**；校验通过：**是**

## 1. Git、Issue 与协作数据

| 项目 | 数量 |
| --- | ---: |
| 分支 | 1 |
| 标签 | 7 |
| Issue | 0 |
| Pull Request | 0 |
| Issue 评论 | 0 |
| PR Review | 0 |
| Review 评论 | 0 |
| 时间线事件 | 0 |
| 上游 Release | 7 |
| 上游 Release 资产 | 7 |
| 仓库文件校验记录 | 112 |
| 元数据采集错误 | 0 |

## 2. 附件、LFS 与外部文件

- 源码/Wiki/协作 JSON 扫描文件：160 个。
- 提取 URL：552 条；可下载候选：21 个。
- GitHub 托管附件成功/缓存：8；失败：13；总大小：51.48MiB。
- 第三方直链文件候选：2；成功/缓存：1；失败：1；总大小：143.47KiB。
- Git LFS 对象：未执行；大小 `0`；SHA-256 `未生成`；校验：**通过**。
- 所有原始 URL、来源文件、HTTP 状态、尝试次数和错误见：
  - `mirror/attachments/links.json`
  - `mirror/attachments/manifest.json`
  - `mirror/attachments/failures.json`
  - `mirror/external-downloads/manifest.json`
  - `mirror/lfs-objects/lfs-verification.json`
- 第三方直链中有 1 个文件受源站反爬/地区策略拦截，未把错误页冒充为附件；错误 URL、状态码和官方下载页保留在 `external-downloads/failures.json`。

## 3. 上游 Release 同步

- 源 Release：7 个；源资产：7 个。
- 新上传：7；相同大小跳过：0；冲突保留旧资产并另存：0；失败：0。

| Tag | 操作 | 目标资产数 |
| --- | --- | ---: |
| `UniKnect_MicroPython_F413ZH_v1.0.0_Beta20260130` | exists | 1 |
| `UniKnect_MicroPython_F413ZH_v1.1.0_Beta20260323` | exists | 1 |
| `UniKnect_MicroPython_F413ZH_v1.2.0_Beta20260402` | exists | 1 |
| `UniKnect_MicroPython_F413ZH_v1.3.0_Beta20260528` | exists | 1 |
| `UniKnect_MicroPython_F413ZH_v1.4.0_Beta20260603` | exists | 1 |
| `UniKnect_MicroPython_F413ZH_v1.5.0_Beta20260622` | exists | 1 |
| `UniKnect_MicroPython_F413ZH_v1.6.0_Beta20260721` | exists | 1 |

目标端旧 Release 和旧附件均未删除。若同名资产大小不同，会保留原文件，并把新文件命名为 `<原名>.sha256-<前10位>`。

## 4. 完整性校验

- Git 引用：本地 8 / 远端 10；不一致 0，仅本地 0，仅远端 0。
- Release 归档校验和：4 通过，0 失败，0 缺失。
- 归档 Release 资产：本地 18 / 远端 18；大小不一致 0，缺失 0。
- Git bundle：通过。

## 5. 下载/同步失败明细

| 位置 | 文件 | 阶段 | 错误 |
| --- | --- | --- | --- |
| external | `cp210x_universal_windows_driver.zip` | download | HTTP 403: Forbidden |

## 7. 复跑与恢复

```bash
bash mirror/scripts/run-uniknect-mirror.sh 20270101-034947
sha256sum -c SHA256SUMS.txt
git bundle verify uniknect-micropython-all-refs-*.bundle
```

## 8. 版权说明

源代码、文档、固件和许可证的版权归原作者及相关权利人所有；本镜像仅用于开源备份、离线审计和灾备恢复。脚本不执行强制推送、Git prune、Release 资产删除或历史文件清理。需要登录、付费或人机验证的第三方资源若无法自动取得，会保留 HTTP 错误和来源 URL，不伪造文件。
