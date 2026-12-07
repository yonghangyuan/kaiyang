# 开阳 (Kaiyang) 开发路线图 v3

> 对照 Redroom 功能，按可行性+影响力排序，分批实现。

---

## 第1批: 情报深度 (2周)

### 1.1 设施情报库
- 军事基地数据 (~500个, 公开OSINT)
- 核设施数据 (IAEA公开)
- 关键基础设施 (港口/机场/炼油厂)
- API: `GET /api/facilities?type=military&country=XX`
- 地图: Facilities 数据图层

### 1.2 国家威胁评分 (THREATCON)
- 综合评分: 冲突+抗议+经济+外交 四维
- 1-5 级威胁等级 (参考 Redroom TC)
- API: `GET /api/countries/{code}/threat`
- FEED 标签展示威胁仪表

### 1.3 引用验证
- 源可信度自动评分增强
- 跨源交叉验证 (同事件多源报道 → 置信度)
- 可疑信息标记

---

## 第2批: AI 分析增强 (2周)

### 2.1 叙事检测引擎
- LLM 驱动的协调叙事识别
- 多篇文章跨源关联分析
- 舆情趋势检测

### 2.2 自动简报生成
- 每日/每周自动情报简报
- 国家专题报告 (LLM生成)
- 事件链自动发现

---

## 第3批: 体验完善 (2周)

### 3.1 3D 地球完善
- 脉冲环 (高重要度事件呼吸动画)
- HUD 叠加层 (坐标系/状态指示)
- 大弧线 (事件间飞线)

### 3.2 通知系统
- SSE 推送分级 (info/warning/critical)
- 浏览器通知 API
- 声音提醒

### 3.3 认证系统
- 简单密码登录
- API Key 管理
- 访问日志

---

## 验证标准

每批完成: 23 测试保持通过 + 新增 ≥3 测试
每次提交: `git push gitee main && git push github main`

---

## 附: 本体论（Ontology）方向 — 2026-11-01 用户输入存档

> 来源: 用户提供的「开缘智能 KYAI」演示照片 2 张（岛礁预警业务流程 / 动态本体适用场景）。
> 状态: **评估后暂不做**，存档备查；重启条件见文末。

### A. KYAI 演示内容（原始输入摘要）

1. **业务流程（岛礁预警）**：数据接入 → 越界研判 → 核验告警 → 授权处置。
   五层建模：对象（舰船/岛礁/地理围栏/越界事件/分级告警/处置方案）、
   规则（进入围栏/越过围栏/驶出 24 海里）、函数（目标融合/围栏距离判定/趋势预测/多源核验）、
   动作（报文接入/事件生成/告警发布/处置任务下达/事件关闭）、外部系统（雷达/光电）。
   底部结论：分级告警记录、证据链、授权处置记录与处置结果**全部写入本体，可整段回放**。
2. **动态本体适用判据（总结与思考）**：
   - 业务是否属于"跨系统连续决策 / 有审批留痕复盘要求 / 多业务线要共用一套语义 / 急需沉淀业务经验"？
     **命中两条以上**才值得认真考虑动态本体。
   - 业务是"稳定复杂"还是"持续演化"？稳定复杂 → 静态本体/语义层优先；持续演化 → 才优先动态本体。
   - 组织是否接受"先小后大"、业务专家是否愿意参与构建与审核？——**这是能不能落地的关键条件**。

### B. 对开阳的评估结论（2026-11-01）

- **现有骨架**：对象（实体 801 / 关系 64）、事件（630+）、证据（source_items + URL + tier）、
  审批留档（approve/reject + reviewed_note）——本体的"对象→事件→证据→审批"四元结构已有约 60%。
- **缺口**：正式 schema（类/属性/基数/约束）、规则与函数层（围栏/距离/趋势）、
  动作层流水（处置指令→回令）、业务过程实例的整段回放。
- **判据打分**：约 1.5–2/4，卡在边界；第③条（组织共建能力）不满足（单人 + AI，无业务专家持续审核）；
  第②条领域仍在快速演化（事件分类 8→11 类、地理编码刚重写、源清单频繁调整）——
  此时把语义冻结进本体 schema 维护成本高、收益低。
- **决定**：**暂不投入"动态本体"工程**。开阳定位保持"开源情报底座"；
  若未来给 KYAI 类领域业务系统供数，**本体由业务侧建，开阳提供实例数据/API**。

### C. 可低成本先做的（不叫本体，但为将来铺路）

- [ ] **P2 语义层文档化**：把已稳定的对象/关系/约束写成 schema 文档
      （关系类型 cause→trigger→core→consequence→response；约束：事件必须挂 source_items、
      报告必须带证据编号）
- [ ] **P2 动作审计流水**：记录审批动作（谁/何时/批了什么/副作用），补"授权处置记录"层，为复盘/回放打底
- [ ] **P3 JSON-LD 导出**：对象-事件-证据子图对外输出
- [ ] **P3 事件链时间轴回放**：前端"整段回放"的最小可用版（按时间推进事件链+证据+审批动作）

### D. 何时重新评估（触发条件，任一满足即重新立项）

1. 出现"多业务线共用同一套情报语义"的真实需求（如兵棋/CMO 项目正式对接开阳）
2. 有外部领域专家愿意参与 schema 定义与持续审核
3. 分类体系 / 坐标策略 / 源清单连续 2–3 个月不再大改（语义趋于稳定）
4. 需要与 KYAI 类业务系统对接，把处置动作写回开阳做回放


---

## 附: 模块化改造路线 — 2026-11-24 审计结论

> 详见 `analysis/modularity-audit-2026-11-24.md`（含依赖矩阵、长函数清单、目标架构与验收度量）。
> 当前结论: 开阳不缺模块，缺的是"入口层收敛 + 接口层不越级摸库 + 脚本薄壳化"。

- [x] **S1** 拆 `main.py`（2026-12-07 合并入 main）：app factory + `interface/http/static.py` + `seeds/bootstrap.py`；`main.py` 797→50 行
- [x] **S2（events/intel 域）** 2026-12-07：`storage/repos/events.py` + 6 个合同测试；`api/events.py` 去掉直连 session（其余域待迁移）
- [ ] **S2（issues/watch/search 域）** 继续迁移（下一刀）
- [ ] **S3** 统一 taxonomy（11 类 + 版本 + 置信度），规则/AI/本地分类共用（1 天）
- [ ] **S4** `tools/` 薄壳化：`daily_brief`→`services/briefing`、`classify_local`→`services/classify`（1-1.5 天）
- [ ] **S5** MCP 与 REST 同源：registry 由 service schema 生成，`_dispatch_tool` 拆表；加 import-linter/ruff（2 天）

验收: `main.py`<200 行 / `api/*` 直连 session=0 / `tools/*` 无 `sqlite3.connect` / 长函数(>80行)≤5 / `services` 覆盖≥70% / 测试 277+ 全绿。
不动的部分: `sources` 插件层、`approval/discipline` 流程、`models/db` 基础层、种子数据（只挪位置）。

---

## W1 执行记录 — 2026-12-07（统一仓库与门禁）

> 目标: 收口分叉、可回滚、可验证。备份标签 `pre-w1-merge`（70917d9）。

- [x] **合并 S1+直播修复+S2 到 main**：fast-forward 到 `ac3a4d9`；生产 8721 重启后 `/live` 直播恢复（CCTV-13/1/12 HLS），`/live/tv/cctv13hd.m3u8` 返回 EXTM3U
- [x] **worktree 替代副本**：`F:\kaiyang-dev`（分支 `dev/main`）承接后续开发；`F:\kaiyang-modular` 仅作备份，不再提交
- [x] **测试**：源仓库 `pytest tests -q` → **283 passed**（含 S2 合同测试）
- [x] **本地 CI 门禁**：`tools/ci_check.ps1`（pytest + app import，62s 通过）；`core.hooksPath=.githooks`，push 前自动跑测试（`SKIP_CI=1` 可绕过）
- [x] **清空 pending**：17 → 0（16 条批准入链、1 条重复驳回）；美伊事件链 **55 → 71** 节点
- [x] **Git**：GitHub main 已同步；`pre-w1-merge` 标签保留回滚点。Gitee 仍因 token 过期未推（落后 17+ 提交）

**事件记录（诚实）**：合并冒烟时父 shell 残留 `KAIYANG_DATABASE_URL` 指向临时库，导致 8721 曾短暂误用空库约 2 分钟；发现 `/api/findings` 404 后立即定位、停服、删除冒烟库、用真实库重启。真实库无数据丢失（误写库仅含 2 分钟抓取，抓取器会重新抓取），后续冒烟统一显式清理 env。


---

## W2 执行记录 — 2026-12-07

- [x] **数据缺口监控**：`pipeline/gap_monitor.py` + `tools/gap_log.py`；近 7 天实测 5 段断档（最长 54h），落盘 `reports/gaps.jsonl`
- [x] **源健康 SLA**：`tools/source_health.py` → `reports/health/source-health-YYYY-MM-DD.{md,json}`（6h 停滞/24h 零产出/暂停原因）
- [x] **简报缺口提示**：`daily_brief.py` §六 增加「近 72h 数据缺口」行，区分「没开机」与「链路故障」
- [x] **测试**：新增 3 个 gap_monitor 单测，全量 **286 passed**
- [x] **载体评估**：`analysis/w2-runtime-options-2026-12-07.md` —— 推荐「云端采集 + 本地快照」，附 30 分钟试点步骤
- [ ] **云端试点**（待批准）：`/home/ubuntu/kaiyang-v2`，8722 本机监听，不碰旧实例
- [ ] **远程告警**（受阻）：dsh-email 未配置、QQ NapCat 未装 → 目前只有本地告警

- [x] **云端试点（2026-12-07）**：`/home/ubuntu/kaiyang-v2`，8722 仅本机；49 源导入、采集/简报/告警均通过；cron 已加 07:07 简报 + 每小时告警；旧实例未动
- [x] **失败告警（本地）**：`pipeline/alerting.py` + `tools/alert_scan.py`，四类告警（服务/停滞/断档/简报缺失），简报与 watchdog 已接入
- [ ] **远程告警**（受阻）：dsh-email 未配置、QQ NapCat 未装
- [ ] **云端转正**：本地每日拉云端简报 + 增量合并方案 + 鉴权，待下一轮

---

## W3 执行记录 — 2026-12-07（第一刀）

- [x] **专题指标**：`pipeline/topic_metrics.py` —— 霍尔木兹提及、里亚尔提及、油轮触雷/爆炸事件、美军基地类事件、事件链节点/关系分布、待批积压；拿不到的指标显式标 unavailable
- [x] **指标看板**：`tools/topic_dashboard.py` → `reports/topics/mei-yi-YYYY-MM-DD.{md,json}`（实测：24h 786 条 / 霍尔木兹 24h 3、7d 23 / 链 71 节点 / 24h 新增 16 节点 / 2 条阈值告警）
- [x] **事件链因果图**：`tools/chain_graph.py` → `reports/topics/mei-yi-chain.md`（Mermaid，最近 10 节点按 cause/trigger/core/consequence/response 分组）
- [x] **阈值规则**：油轮事件 ≥3、基地类事件 ≥2、待批 ≥10、链 24h 新增 ≥3 → 告警对象（`evaluate_thresholds`）
- [x] **测试**：2 个 topic_metrics 单测（最小 schema）
- [ ] **周报自动生成**（下一刀）
- [ ] **阈值告警接入 alert_scan / 定时生成看板**（下一刀）

- [x] **自动周报（2026-12-07）**：`pipeline/weekly_report.py` + `tools/weekly_report.py` → `reports/weekly/YYYY-Www.{md,json}`；Top 事件只取情报类；含链增量/美伊指标/阈值/源健康/缺口
- [x] **阈值告警接入**：`alert_scan.py` 合并美伊专题阈值（油轮≥3/基地类≥2/待批≥10/链 24h≥3）；实测 2 条新告警
- [x] **每日产物调度**：`kaiyang_brief.ps1` 现在每天生成专题看板 + 因果图，周一生成周报（实测 34s 全流程）
- [x] **产物**：`reports/topics/`（看板、因果图）、`reports/weekly/2026-W50.{md,json}`（6698 条/565 事件/5 段缺口）

---

## W4 执行记录 — 2026-12-07（第一刀）

- [x] **本地分类接入生产**：`classify_local` 选择逻辑改为"直接跳过已标注"（`raw_data NOT LIKE local/ai`），每日批从 300 → **1500**；实测一次补 1,434 条（local 6,864 → **8,298**）
- [x] **城市级地理编码**：新增 `pipeline/city_gazetteer.py`（~150 个城市/海峡，中英文别名），`auto_geocode` 在"中国地名 → 国家"之间插入城市/海峡层，并写 `raw_data.geo.precision`；历史回填 `tools/backfill_city_geo.py` 实测 **2,298 条**升到城市级
- [x] **taxonomy 修正**：生产安全事故（烟花爆竹/化工厂/厂房/瓦斯/矿井）优先判 `disaster`，不再被"爆炸"抢成 conflict；新增 4 个回归测试
- [x] **审计流水**：`tools/audit_report.py` → `reports/audit/YYYY-MM.md`（55 决定 / 46 入链 / 3 待批，可逐条回溯）
- [ ] **复盘报告模板**（下一刀）
- [ ] **远程告警**（邮箱/OAuth 未配，仍受阻）
- [x] **复盘报告（2026-12-07）**：`tools/retrospective.py` → `reports/retro/YYYY-MM.{md,json}`；自动部分（规模/链增量/美伊指标/标签复核/缺口）+ 人工判断位（明确不代填）；实测 39,580 条 / 3,835 事件 / 链 +49
- [x] **调度**：`kaiyang_brief.ps1` 每月 1 日跑复盘、每周一跑审计流水
- [x] **W4 收尾**：本地分类（8,298 标签）、城市级地理（2,298 条回填）、审计流水、复盘报告全部落地
