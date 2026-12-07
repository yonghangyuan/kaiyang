# W1–W4 验收清单 — 2026-12-07

> 原则：每项给出「可复现证据」，并如实标注 done / partial / blocked。
> 验收对象：`F:\kaiyang`（main @ 4ade9a8 + 本轮 gap_resume 提交）、生产 8721、云端 v2。

## W1 统一仓库 —— done

| 要求 | 证据 |
|---|---|
| 回滚点 | `git tag pre-w1-merge`（70917d9）；复制代码的 `refactor/s2-repos` 分支亦在仓库内 |
| S1+直播+S2 合并 main | `git log`：`3835c0a`（S1/直播/S2 全部在 main）；`main.py` 797→50 行 |
| worktree 替代副本 | `git worktree list`：`F:\kaiyang-dev`（`dev/main`） |
| CI 门禁 | `tools/ci_check.ps1` + `.githooks/pre-push`；push 时自动跑，最近 **295 passed**（约 55s） |
| 清空 pending | pending 17→0；本轮再清 3→0；美伊链 55→**74** 节点 |
| 生产可用 | 8721 重启后 `/`、`/health`、`/live`（CCTV-13 HLS）、`/api/events`、`/brief/latest` 全 200 |

## W2 运行可靠 —— done（含已知限制）

| 要求 | 证据 | 状态 |
|---|---|---|
| 选定常开/上云方案 | `analysis/w2-runtime-options-2026-12-07.md`；选定「云端采集+简报，本地快照回传」 | done |
| 云端试点 | `/home/ubuntu/kaiyang-v2`（8722 本机）：49 源、items 22→664、简报 7.5KB、cron 07:07 + 每小时告警；报告 `analysis/w2-cloud-pilot-2026-12-07.md` | done |
| 简报双保险 | `tools/cloud_brief_pull.ps1` + 任务 `KaiyangCloudBriefPull`（07:20，实测拉取 7,534 bytes） | done |
| 数据缺口回填 | `gap_monitor`（检测）+ `gap_resume`（恢复后触发 `/api/sources/fetch` 追平并记录）；RSS 无历史接口，**只能"追平"不能"补过去"** | partial（能力边界如实标注） |
| 源健康 SLA | `tools/source_health.py`：active 24 / 6h 停滞 2 / 24h 零产出 3 | done |
| 失败告警 | `alerting.py` + `alert_scan.py`：服务/停滞/断档/简报缺失/专题阈值；已接 watchdog 与简报 | done（本地） |
| 远程告警 | dsh-email 全空、NapCat 未装 → 关机时无法推送 | **blocked（需你配置）** |

## W3 判断支持 —— done

| 要求 | 证据 |
|---|---|
| 专题指标看板 | `reports/topics/mei-yi-2026-12-07.md`：24h 786 / 霍尔木兹 3·23 / 链 71 / 24h +16 |
| 阈值预警 | `evaluate_thresholds` 四条规则；`alert_scan` 实测产出 2 条；复盘窗口实测油轮 7、基地类 12 |
| 事件链因果图 | `reports/topics/mei-yi-chain.md`（Mermaid，10 节点 7 边；按 relation 分组） |
| 自动周报 | `reports/weekly/2026-W50.md`：6,698 条 / 565 事件 / 5 段缺口；周一自动生成 |
| 每日调度 | `kaiyang_brief.ps1`：分类→简报→看板→因果图→（周一）周报+审计→（1日）复盘，实测 34s |

## W4 智能化 —— done

| 要求 | 证据 |
|---|---|
| 本地分类接入生产 | `classify_local` 选择改为跳过已标注；每日 300→1,500；实测 local 标签 6,864→**8,298**（0 token） |
| 城市级地理编码 | `city_gazetteer.py`（~150 城市/海峡）；`auto_geocode` 城市层；历史回填 **2,298 条**，`raw_data.geo.precision` 留痕 |
| 审计流水 | `reports/audit/2026-12.md`：58 决定（49/9）、46 入链事件、pending 0，可逐条回溯 |
| 复盘报告 | `reports/retro/2026-12.md`：39,580 条 / 3,835 事件 / 链 +49 / 2 条阈值 + 4 个必答人工问题（不代填） |
| 分类质量修正 | 生产安全事故（烟花爆竹/化工厂/瓦斯/矿井）优先判 disaster；新增 4 个回归测试 |

## 已知限制（不掩盖）

1. **远程告警**：唯一需要你动手的项——邮箱或 NapCat 配好即可接入；
2. **数据缺口**：只能检测 + 恢复后追平，RSS/HTML 源没有历史接口，关机期间的内容不会自动补回；
3. **云端未转正**：v2 是独立库/备胎，未与本地合并，未暴露公网（安全考虑）；
4. **Gitee**：token 过期，GitHub 已同步 main（本地 leading 仅 Gitee）；
5. **分类器**：仍有 `other` 高重要度候选（复盘报告已列，需人工复核规则）。

## 复现命令

```powershell
cd F:\kaiyang
$env:PYTHONPATH='src'
python -m pytest tests -q                      # 295 passed
python tools/gap_log.py                        # 缺口
python tools/source_health.py                  # 源健康
python tools/alert_scan.py                     # 告警
python tools/topic_dashboard.py                # 看板
python tools/chain_graph.py                    # 因果图
python tools/weekly_report.py                  # 周报
python tools/audit_report.py                   # 审计
python tools/retrospective.py                  # 复盘
```
