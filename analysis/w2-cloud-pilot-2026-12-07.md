# W2 云端试点报告 — 2026-12-07

> 目标：验证「云端采集 + 简报生成」可行性，不碰旧实例 `/home/ubuntu/kaiyang`，不暴露公网。
> 结论：**试点成功，建议保留为独立的"晨间简报备胎"**；本地切换为展示/分析端是下一步，需要先解决数据同步与鉴权。

## 一、部署

| 项 | 值 |
|---|---|
| 目录 | `/home/ubuntu/kaiyang-v2`（新目录，旧实例未动） |
| 代码 | 本地 `git archive HEAD`（当前 main）上传解压 |
| Python | 复用旧 venv 3.11.15（代码 `requires-python >=3.11`，实跑通过） |
| 端口 | **8722**，仅 `127.0.0.1` 监听 |
| 数据库 | 新库 `/home/ubuntu/kaiyang-v2/kaiyang.db`（WAL） |
| 源清单 | 本地 49 源导入（24 active / 25 paused，按名称 upsert，避免重复） |
| LLM | `KAIYANG_LLM_OFF=1`（简报与采集不需要 key） |

## 二、验证证据（实测）

- 健康：`GET /health?quick=1` → 200，`db: ok`
- 抓取：
  - 快速通道 `fetched=338 stored=319`、`fetched=75 stored=0`、`fetched=74 stored=2 events_created=1`
  - 慢通道 `fetched=368 stored=349`、`fetched=370 stored=309`
  - 库内 items 从 22 → **664**，events 110+，最新抓取持续前进
- 简报：`tools/daily_brief.py --hours 24` 成功，`reports/briefs/2026-12-07.md` 7.5KB；
  §六 已含「数据缺口（近72h）」「告警（近24h）」两行
- 告警：`tools/alert_scan.py --port 8722` → `service_ok=True worst=ok`
- 定时：cron 已加
  - `7 7 * * *` 生成当日简报 → `/home/ubuntu/kaiyang-v2-brief.log`
  - `17 * * * *` 告警扫描 → `/home/ubuntu/kaiyang-v2-alert.log`

## 三、已知限制

1. **无公网暴露/鉴权**：只监听本机，符合安全与制度要求；本地读取需要经 `yaoji_files get` 拉取，尚未自动化。
2. **数据与本地不同源**：云端是全新库，只有今天的数据；本地有 53k 历史，二者尚未合并。
3. **部分源在云端不可达**：TASS 403（缺 UA/需要源侧配置），DeepSeek 401（无 key）；不影响主流程。
4. **Python 3.11 vs 本地 3.13**：当前代码兼容，但后续用到 3.12+ 语法时需升级云端 Python 或锁定版本。
5. 旧实例 `/home/ubuntu/kaiyang`（8721）仍在跑但已 3 个月不采集，未改动。

## 四、决策建议

- **保留云端 v2 作为独立采集器 + 07:07 简报生成器**（低资源、常开、无公网风险）；
- 本地继续作为分析/展示/交互端；
- 下一步（W2 剩余）：
  1. 每日 07:20 由本地把云端简报拉回 `reports/briefs/cloud/`（agent 或计划任务）；
  2. 设计 DB 同步：只用云端做"当天增量"，本地合并 items/events（避免双主库）；
  3. 安全加固：如未来要远程访问，必须加 token + 反代，不能裸端口。

## 五、回滚

```bash
pkill -f 'kaiyang.main --port 8722'
rm -rf /home/ubuntu/kaiyang-v2
crontab -l | grep -v kaiyang-v2 | crontab -   # 移除两条 v2 cron
```
旧实例与本地服务不受影响。
