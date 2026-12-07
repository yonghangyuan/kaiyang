#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 · 每日情报简报（最小可用版）

不依赖 LLM、不依赖服务器进程，直接读 kaiyang.db 出 Markdown。
设计目标：5 分钟能读完、每条都有源可回溯、采集断了能一眼看出来。

用法:
    python tools/daily_brief.py                 # 过去 24h → reports/briefs/YYYY-MM-DD.md
    python tools/daily_brief.py --hours 48      # 自定义窗口
    python tools/daily_brief.py --stdout        # 只打印不落盘

时区约定: 库里是 naive UTC，展示统一转 Asia/Shanghai (+08:00)。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "kaiyang.db"
OUT_DIR = ROOT / "reports" / "briefs"
CST = timezone(timedelta(hours=8))

TYPE_LABEL = {
    "conflict": "冲突", "military": "军事", "disaster": "灾害",
    "political": "政治", "diplomacy": "外交", "economic": "经济",
    "energy": "能源", "shipping": "航运",
    "social": "社会", "tech": "科技", "other": "其他", "news": "未分类",
}
# 情报类（与 src/kaiyang/pipeline/event_classifier.INTEL_TYPES 保持一致）
INTEL_TYPES = ("conflict", "military", "disaster", "political",
               "diplomacy", "economic", "energy", "shipping")

# ── 主题标签（§三 降噪）────────────────────────────────────────
# 优先用 ai_classification.topic（LLM 标签）；没有标签的条目用规则分类器兜底。
_SRC = ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

try:  # W2: 数据缺口监控（模块缺失时简报仍可生成）
    from kaiyang.pipeline.gap_monitor import recent_gaps as _recent_gaps
except Exception:  # pragma: no cover
    _recent_gaps = None

try:  # W2: 失败告警（近 24h）
    from kaiyang.pipeline.alerting import recent_alerts as _recent_alerts
    from kaiyang.pipeline.alerting import worst_severity as _worst_severity
except Exception:  # pragma: no cover
    _recent_alerts = None
    _worst_severity = None
try:
    from kaiyang.pipeline.event_classifier import classify_event as _rule_classify
except Exception:  # 独立脚本兜底：没装源码也能出简报
    _rule_classify = None

# ai_classification.topic 的取值（ai_classifier.TOPICS）→ 是否情报类
_AI_INTEL_TOPICS = {"conflict", "military", "disaster", "political", "politics",
                    "diplomacy", "economy", "energy", "shipping"}
# ai topic 的展示名（与 TYPE_LABEL 对齐）
_AI_TOPIC_LABEL = {
    "diplomacy": "外交", "politics": "政治", "economy": "经济",
    "technology": "科技", "health": "卫生", "environment": "环境",
    "energy": "能源", "shipping": "航运",
}


def _item_topic(row: sqlite3.Row) -> tuple[str, str]:
    """返回 (topic, kind)。kind: ai=DeepSeek / local=本地小模型 / rule=规则 / other=兜底。"""
    raw: dict = {}
    try:
        raw = json.loads(row["raw_data"] or "{}")
    except (ValueError, TypeError):
        raw = {}
    ai = raw.get("ai_classification") or {}
    topic = str(ai.get("topic") or "").lower()
    if topic:
        return topic, "ai"
    # 本地小模型标签（bge-small-zh，0 token）——2026-11-01 接入
    local = raw.get("local_classification") or {}
    lt = str(local.get("topic") or "").lower()
    if lt and lt != "other":
        return lt, "local"
    if _rule_classify is not None:
        try:
            return _rule_classify(row["title"] or "", ""), "rule"
        except Exception:
            pass
    return "other", "other"


def _is_intel_topic(topic: str, kind: str) -> bool:
    if kind == "ai":
        return topic in _AI_INTEL_TOPICS
    return topic in INTEL_TYPES


def _topic_label(topic: str) -> str:
    return _AI_TOPIC_LABEL.get(topic) or TYPE_LABEL.get(topic) or topic


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _fmt_cst(value: str | None, pat: str = "%m-%d %H:%M") -> str:
    dt = _parse_utc(value)
    return dt.astimezone(CST).strftime(pat) if dt else "—"


def _one(cur: sqlite3.Cursor, sql: str, args: tuple = ()) -> object:
    row = cur.execute(sql, args).fetchone()
    return row[0] if row else None


def build(hours: int, top: int) -> tuple[str, dict]:
    now_utc = datetime.now(timezone.utc)
    since = now_utc - timedelta(hours=hours)
    since_s = since.strftime("%Y-%m-%d %H:%M:%S")
    local_now = now_utc.astimezone(CST)

    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    total_items = _one(cur, "select count(*) from intel_items") or 0
    total_sources = _one(cur, "select count(*) from sources") or 0

    new_items = cur.execute(
        """select i.id, i.title, i.content, i.url, i.published_at, i.fetched_at, i.country_code,
                  i.raw_data,
                  coalesce(s.name,'?') as source_name, coalesce(s.credibility_tier,4) as tier,
                  coalesce(s.type,'') as source_type
           from intel_items i left join sources s on s.id = i.source_id
           where i.fetched_at >= ? order by i.published_at desc""", (since_s,)
    ).fetchall()

    new_events = cur.execute(
        """select id, title, event_type, severity, importance, corroboration_count,
                  country_code, time_start, created_at
           from events where created_at >= ? order by coalesce(importance,0) desc, time_start desc""",
        (since_s,)
    ).fetchall()

    pending = cur.execute(
        "select count(*) from issue_findings where status='pending'"
    ).fetchone()[0]
    watch_issues = cur.execute(
        "select id, title, watch_keywords, watch_last_run from issues where watch=1 order by created_at desc"
    ).fetchall()
    new_findings = cur.execute(
        """select f.issue_id, f.finding_type, f.content, f.created_at, i.title as issue_title
           from issue_findings f left join issues i on i.id=f.issue_id
           where f.created_at >= ? order by f.created_at desc limit ?""",
        (since_s, top)
    ).fetchall()
    # 待审批的结构性建议（全库，不限窗口——审批闭环入口）
    pending_findings = cur.execute(
        """select f.id, f.issue_id, f.finding_type, f.content, f.created_at,
                  i.title as issue_title
           from issue_findings f left join issues i on i.id=f.issue_id
           where f.status='pending' order by f.created_at desc limit 8"""
    ).fetchall()

    src_rows = cur.execute(
        "select status, count(*) c, max(last_fetch_at) m from sources group by status"
    ).fetchall()
    src_health = {r["status"]: {"c": r["c"], "m": r["m"]} for r in src_rows}
    stale_sources = cur.execute(
        """select name, last_fetch_at, status, type from sources
           where status='active' and coalesce(type,'rss') != 'analysis'
             and (last_fetch_at is null or last_fetch_at < ?)
           order by last_fetch_at asc limit 8""",
        ((now_utc - timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S"),)
    ).fetchall()

    # 国家分布（新条目）
    countries: dict[str, int] = {}
    for r in new_items:
        cc = (r["country_code"] or "").strip() or "未标注"
        countries[cc] = countries.get(cc, 0) + 1
    top_countries = sorted(countries.items(), key=lambda kv: kv[1], reverse=True)[:8]

    active_sources = {r["source_name"] for r in new_items}
    active_today = len(active_sources)
    total_today = len(new_items)

    # ⚡ 实时快讯（live_text 源）: 单独成区，不混进 §三；近 3 小时展示
    _flash_since = now_utc - timedelta(hours=3)
    live_items = [r for r in new_items
                  if (r["source_type"] or "") == "live_text"
                  and (_parse_utc(r["published_at"]) or _flash_since) >= _flash_since]
    live_items.sort(key=lambda r: r["published_at"] or "", reverse=True)
    flash_24h = sum(1 for r in new_items if (r["source_type"] or "") == "live_text")

    # §三 降噪: 情报类优先。LLM topic 优先，无标签走规则分类器。
    # 排序: 入专题池(1) > 条目重要度(raw_data.importance) > tier > 新鲜度
    # ——纯 tier+时间序会被"中新网滚动"的民生软新闻霸榜。
    def _ts(r: sqlite3.Row) -> float:
        dt = _parse_utc(r["published_at"])
        return dt.timestamp() if dt else 0.0

    def _raw(r: sqlite3.Row) -> dict:
        try:
            return json.loads(r["raw_data"] or "{}")
        except (ValueError, TypeError):
            return {}

    def _rank_key(rt) -> tuple:
        r = rt[0]
        raw = _raw(r)
        in_pool = 1 if raw.get("issues") else 0
        importance = int(raw.get("importance") or 0)
        return (-in_pool, -importance, r["tier"] or 4, -_ts(r))

    tagged = [(r, *_item_topic(r)) for r in new_items
              if (r["source_type"] or "") != "live_text"]  # 快讯单独成区，不混进 §三
    intel_items = [(r, topic) for r, topic, kind in tagged if _is_intel_topic(topic, kind)]
    other_items = [(r, topic) for r, topic, kind in tagged if not _is_intel_topic(topic, kind)]
    intel_items.sort(key=_rank_key)
    ai_tagged = sum(1 for _r, _t, kind in tagged if kind == "ai")

    # §六 系统健康数据
    _today_start = datetime.now(CST).replace(hour=0, minute=0, second=0, microsecond=0)
    today_start_s = _today_start.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    items_today = _one(cur, "select count(*) from intel_items where fetched_at >= ?",
                       (today_start_s,)) or 0
    ai_classified_total = _one(
        cur, "select count(*) from intel_items where raw_data like '%ai_classification%'") or 0
    events_total = _one(cur, "select count(*) from events") or 0
    report_count = _one(
        cur, "select count(*) from intel_items i join sources s on s.id=i.source_id "
             "where s.name='调查报告'") or 0
    db_mb = DB_PATH.stat().st_size / 1024 / 1024 if DB_PATH.exists() else 0.0
    _wal = DB_PATH.with_name(DB_PATH.name + "-wal")
    wal_mb = _wal.stat().st_size / 1024 / 1024 if _wal.exists() else 0.0
    try:
        from kaiyang.pipeline.llm import status as _llm_status
        _lst = _llm_status()
        if _lst["configured"]:
            llm_text = (f"`{_lst['model_deep']}` · key: {_lst['key_source']}"
                        f"（{_lst['key_masked']}）")
        else:
            llm_text = f"未配置（{_lst['key_source']}）"
    except Exception:
        llm_text = "unknown"

    # 事件按「情报类优先、严重度优先」分桶（2026-10-29: event_type 规则分类落地后，
    # 体育/消费电子不再和地缘冲突挤同一个重要度榜）
    intel_events = [e for e in new_events if (e["event_type"] or "") in INTEL_TYPES]
    other_events = [e for e in new_events if (e["event_type"] or "") not in INTEL_TYPES]
    intel_events.sort(key=lambda e: (e["severity"] or 0, e["importance"] or 0), reverse=True)
    other_events.sort(key=lambda e: (e["importance"] or 0), reverse=True)

    lines: list[str] = []
    add = lines.append
    add(f"# 开阳情报简报 · {local_now:%Y-%m-%d}")
    add("")
    add(f"> 窗口: 过去 {hours} 小时（{since.astimezone(CST):%m-%d %H:%M} → {local_now:%m-%d %H:%M} CST）"
        f" · 生成: {local_now:%H:%M} · 库总量: {total_items} 条 / {total_sources} 源")
    add("")

    # 采集健康警告放在最前——简报的第一职责是告诉你"它还在工作"
    warn: list[str] = []
    if total_today == 0:
        warn.append("**窗口内新增 0 条——采集链路可能已断，先查服务器/源状态再读下文。**")
    if not src_health.get("active"):
        warn.append("**没有任何 active 源。**")
    if stale_sources:
        warn.append(f"**{len(stale_sources)} 个 active 源超过 6h 未取到数据**（见 §五）。")
    if warn:
        add("## ⚠ 采集健康")
        add("")
        for w in warn:
            add(f"- {w}")
        add("")

    # ⚡ 实时快讯：门户感来源——先把"刚刚发生"摆在最前
    if live_items:
        add(f"## ⚡ 实时快讯（近 3 小时 {len(live_items)} 条）")
        add("")
        for r in live_items[:8]:
            content = (r["content"] or r["title"] or "").replace("\n", " ")[:150]
            imp = " 🔴" if (_raw(r) or {}).get("important") else ""
            add(f"- `{_fmt_cst(r['published_at'], '%H:%M')}`{imp} {content} · {r['source_name']}")
        add("")

    add("## 一、概览")
    add("")
    add(f"- 新增情报 **{total_today}** 条，来自 **{active_today}** 个源")
    add(f"- 关联事件 **{len(new_events)}** 个（情报类 **{len(intel_events)}** 个"
        + ("，按严重度排序见 §二" if intel_events else "，窗口内无情报类事件") + "）")
    if total_today:
        src_top = sorted(
            ((k, v) for k, v in
             {s: sum(1 for r in new_items if r["source_name"] == s) for s in active_sources}.items()),
            key=lambda kv: kv[1], reverse=True)[:5]
        add("- 来源: " + " / ".join(f"{k} {v}" for k, v in src_top))
    if top_countries:
        add("- 地理: " + " / ".join(f"{k} {v}" for k, v in top_countries))
    if new_events:
        type_counts = Counter((e["event_type"] or "other") for e in new_events)
        add("- 事件类型: " + " / ".join(
            f"{TYPE_LABEL.get(k, k)} {v}" for k, v in type_counts.most_common()))
    add(f"- 追踪专题 **{len(watch_issues)}** 个，窗口内新增发现 **{len(new_findings)}** 条，待审批 **{pending}** 条")
    add(f"- 实时快讯 **{flash_24h}** 条 / 24h（近 3h {len(live_items)} 条，见 ⚡）" if flash_24h else "")
    add("")

    add(f"## 二、要闻事件 Top {min(top, len(intel_events))}（冲突/军事/灾害/政治/外交/经济/能源/航运）")
    add("")
    if intel_events:
        add("| # | 事件 | 类型 | 严重度 | 佐证源 | 重要度 | 时间 |")
        add("|---|---|---|---|---|---|---|")
        for idx, ev in enumerate(intel_events[:top], 1):
            title = (ev["title"] or "").replace("|", "｜").strip()
            et = TYPE_LABEL.get(ev["event_type"] or "", ev["event_type"] or "—")
            add(f"| {idx} | {title} | {et} | {ev['severity'] or '—'} | "
                f"{ev['corroboration_count'] or 0} | {ev['importance'] or '—'} | {_fmt_cst(ev['time_start'])} |")
    else:
        add("_窗口内无情报类事件。_")
    add("")
    if other_events:
        add(f"### 其他动态（非情报类，仅供背景，共 {len(other_events)} 条）")
        add("")
        for ev in other_events[:5]:
            title = (ev["title"] or "").strip()
            et = TYPE_LABEL.get(ev["event_type"] or "", ev["event_type"] or "—")
            add(f"- [{et}] {title} · 重要度 {ev['importance'] or '—'} · {_fmt_cst(ev['time_start'])}")
        add("")

    add(f"## 三、情报类新增 Top {min(top, len(intel_items))}")
    add("")
    if not intel_items:
        add("_窗口内无情报类新增条目。_")
        add("")
    else:
        for idx, (r, topic) in enumerate(intel_items[:top], 1):
            title = (r["title"] or "(无标题)").strip()
            url = r["url"] or ""
            cc = f"[{r['country_code']}] " if r["country_code"] else ""
            tier = f"T{r['tier']}" if r["tier"] else "T?"
            link = f"[{title}]({url})" if url else title
            add(f"{idx}. [{_topic_label(topic)}] {cc}{link}")
            add(f"   - {r['source_name']} · {tier} · 发布 {_fmt_cst(r['published_at'], '%m-%d %H:%M')}")
        add("")
    if other_items:
        add(f"> 另有 **{len(other_items)}** 条非情报类条目（科技/社会/生活等）未列出；"
            f"本窗口 AI 标签覆盖 {ai_tagged}/{total_today} 条。")
        add("")

    if watch_issues or new_findings or pending_findings:
        add("## 四、专题进展")
        add("")
        by_issue: dict[str, list] = {}
        for f in new_findings:
            by_issue.setdefault(f["issue_id"] or "?", []).append(f)
        for iss in watch_issues:
            fs = by_issue.get(iss["id"], [])
            add(f"### {iss['title']}")
            add(f"- 关键词: {iss['watch_keywords'] or '—'} · 上次批处理: {_fmt_cst(iss['watch_last_run'])}"
                f" · 窗口内新发现: {len(fs)}")
            for f in fs[:5]:
                content = (f["content"] or "").replace("\n", " ")[:160]
                add(f"  - [{f['finding_type']}] {content}")
            add("")
        if pending_findings:
            add("### 待审批建议（在 DSH 里说「批/驳 <id>」即可）")
            add("")
            for pf in pending_findings:
                content = (pf["content"] or "").replace("\n", " ")[:100]
                add(f"- [{pf['finding_type']}] {content}")
                add(f"  - id={pf['id']} · 专题: {pf['issue_title'] or '—'}"
                    f" · {_fmt_cst(pf['created_at'], '%m-%d %H:%M')}")
            add("")

    add("## 五、源健康")
    add("")
    for status, info in sorted(src_health.items()):
        add(f"- {status}: {info['c']} 个 · 最近取数 {_fmt_cst(info['m'])}")
    if stale_sources:
        add(f"- active 但 >6h 未取数（{len(stale_sources)} 个）: "
            + "; ".join(f"{s['name']}({_fmt_cst(s['last_fetch_at'], '%m-%d %H:%M')})" for s in stale_sources))
    add("")

    add("## 六、系统健康")
    add("")
    add(f"- 源: active {src_health.get('active', {}).get('c', 0)}"
        f" / paused {src_health.get('paused', {}).get('c', 0)}"
        f" · 最近取数 {_fmt_cst(src_health.get('active', {}).get('m'))}")
    add(f"- 今日累计入库 {items_today} 条（本窗口 {total_today} 条）")
    add(f"- AI 标签覆盖 {ai_classified_total}/{total_items} 条（本窗口 {ai_tagged}/{total_today}）")
    add(f"- 待审批 {pending} 条 · 事件总计 {events_total} 个 · 调查报告 {report_count} 份")
    add(f"- 实时快讯 {flash_24h} 条 / 24h（live_text 源）")
    add(f"- 库: {db_mb:.1f} MB · WAL: {wal_mb:.1f} MB")
    # W2: 数据缺口可视化（机器关机/休眠导致的时间轴断档）
    if _recent_gaps is not None:
        try:
            _gaps = _recent_gaps(ROOT / "reports" / "gaps.jsonl", hours=72)
        except Exception:
            _gaps = []
        if _gaps:
            _last = _gaps[-1]
            def _gap_ts(v):
                try:
                    return datetime.fromisoformat(str(v)).astimezone(CST).strftime("%m-%d %H:%M")
                except (ValueError, TypeError):
                    return str(v)[:16]
            add(f"- ⚠ 数据缺口（近72h）: {len(_gaps)} 段，最近 {_gap_ts(_last.get('start'))} → "
                f"{_gap_ts(_last.get('end'))}（{_last.get('hours')}h）")
        else:
            add("- 数据缺口（近72h）: 无")
    if _recent_alerts is not None:
        try:
            _alerts = _recent_alerts(ROOT / "reports" / "alerts.jsonl", hours=24)
        except Exception:
            _alerts = []
        if _alerts:
            _worst = _worst_severity(_alerts) if _worst_severity else "warn"
            add(f"- ⚠ 告警（近24h）: {len(_alerts)} 条，最高 {_worst}"
                f"（明细 reports/alerts.jsonl）")
        else:
            add("- 告警（近24h）: 无")
    add(f"- LLM: {llm_text}")
    add("")

    add("---")
    add("")
    add(f"> 数据源: `F:\\kaiyang\\kaiyang.db` · 生成器: `tools/daily_brief.py` · 仅供内部研判，转载须核源。")
    add("")

    meta = {
        "new_items": total_today,
        "intel_items": len(intel_items),
        "ai_tagged": ai_tagged,
        "flash_24h": flash_24h,
        "new_events": len(new_events),
        "sources": active_today,
        "watch_issues": len(watch_issues),
        "pending": pending,
    }
    con.close()
    return "\n".join(lines), meta


def main() -> int:
    ap = argparse.ArgumentParser(description="开阳每日情报简报")
    ap.add_argument("--hours", type=int, default=24, help="窗口小时数（默认 24）")
    ap.add_argument("--top", type=int, default=10, help="每节条数上限（默认 10）")
    ap.add_argument("--stdout", action="store_true", help="只打印，不写文件")
    args = ap.parse_args()

    if not DB_PATH.exists():
        print(f"[brief] 找不到数据库: {DB_PATH}", file=sys.stderr)
        return 2

    text, meta = build(args.hours, args.top)
    # 2026-11-22: 长时间关机后 24h 窗口可能是 0 条（今天/昨天都没采集），
    # 简报就变成"空壳 + 采集链路可能已断"的假告警。自动回填到更宽窗口，
    # 只要库里还有数据就给出可读的简报（标注回填小时数）。
    if meta.get("new_items", 0) == 0 and args.hours < 72:
        fallback = min(args.hours * 3, 72)
        print(f"[brief] 窗口内 0 条，回填 {fallback}h", file=sys.stderr)
        text2, meta2 = build(fallback, args.top)
        if meta2.get("new_items", 0) > 0:
            text, meta = text2, meta2
            meta["fallback_hours"] = fallback
    if args.stdout:
        print(text)
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    day = datetime.now(CST).strftime("%Y-%m-%d")
    out = OUT_DIR / f"{day}.md"
    out.write_text(text, encoding="utf-8")
    (OUT_DIR / "latest.md").write_text(text, encoding="utf-8")
    print(f"[brief] {out}  {json.dumps(meta, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
