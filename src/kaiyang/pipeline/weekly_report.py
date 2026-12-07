"""开阳 W3 — 自动周报（判断支持）。

聚合近 N 天：情报量、要闻 Top、专题事件链增量、美伊指标、阈值告警、
源健康、数据缺口。只读库与 reports/*.jsonl，不调用 LLM。
"""

from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from pathlib import Path

from .topic_metrics import evaluate_thresholds, mei_yi_metrics

try:  # 与简报一致：Top 事件只取情报类
    from .event_classifier import INTEL_TYPES
except Exception:  # pragma: no cover
    INTEL_TYPES = ("conflict", "military", "disaster", "political",
                   "diplomacy", "economic", "energy", "shipping")

UTC = _dt.timezone.utc
CST = _dt.timezone(_dt.timedelta(hours=8))


def _since(now: _dt.datetime, days: int) -> str:
    return (now - _dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def build_weekly(db_path: str | Path, days: int = 7, now: _dt.datetime | None = None,
                 gaps_path: str | Path | None = None) -> dict:
    now = now or _dt.datetime.now(UTC)
    since = _since(now, days)
    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    items = cur.execute("SELECT COUNT(*) FROM intel_items WHERE fetched_at >= ?", (since,)).fetchone()[0]
    events = cur.execute("SELECT COUNT(*) FROM events WHERE time_start >= ?", (since,)).fetchone()[0]
    top_events = [dict(r) for r in cur.execute(
        "SELECT id,title,event_type,severity,importance,time_start,country_code FROM events "
        "WHERE time_start >= ? AND event_type IN (" + ",".join("?" * len(INTEL_TYPES)) + ") "
        "ORDER BY COALESCE(importance,0) DESC, severity DESC LIMIT 12",
        (since, *INTEL_TYPES))]
    types = {r["event_type"]: r["n"] for r in cur.execute(
        "SELECT event_type, COUNT(*) AS n FROM events WHERE time_start >= ? GROUP BY event_type ORDER BY n DESC", (since,))}

    issues = [dict(r) for r in cur.execute("SELECT id,title FROM issues")]
    chains = []
    for iss in issues:
        total = cur.execute("SELECT COUNT(*) FROM issue_events WHERE issue_id=?", (iss["id"],)).fetchone()[0]
        if not total:
            continue
        added = cur.execute(
            "SELECT COUNT(*) FROM issue_events ie JOIN events e ON e.id=ie.event_id "
            "WHERE ie.issue_id=? AND e.time_start >= ?", (iss["id"], since)).fetchone()[0]
        chains.append({"issue": iss["title"], "id": iss["id"], "total": total, "added": added})

    findings = {r["status"]: r["n"] for r in cur.execute("SELECT status, COUNT(*) AS n FROM issue_findings GROUP BY status")}
    sources = {
        "active": cur.execute("SELECT COUNT(*) FROM sources WHERE status='active'").fetchone()[0],
        "paused": cur.execute("SELECT COUNT(*) FROM sources WHERE status='paused'").fetchone()[0],
    }
    stale6 = [dict(r) for r in cur.execute(
        "SELECT name,last_fetch_at FROM sources WHERE status='active' AND "
        "(last_fetch_at IS NULL OR last_fetch_at < ?)", (_since(now, 0.25),))]
    zero24 = [dict(r) for r in cur.execute(
        "SELECT s.name FROM sources s WHERE s.status='active' AND NOT EXISTS "
        "(SELECT 1 FROM intel_items i WHERE i.source_id=s.id AND i.fetched_at >= ?)", (_since(now, 1),))]
    con.close()

    gaps = []
    if gaps_path and Path(gaps_path).exists():
        cutoff = now - _dt.timedelta(days=days)
        for line in Path(gaps_path).read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                end = _dt.datetime.fromisoformat(rec["end"])
                if end.tzinfo is None:
                    end = end.replace(tzinfo=UTC)
            except (ValueError, KeyError, TypeError):
                continue
            if end >= cutoff:
                gaps.append(rec)

    metrics = mei_yi_metrics(db_path, days=days, now=now)
    return {
        "generated_at": now.isoformat(),
        "days": days,
        "items": items,
        "events": events,
        "top_events": top_events,
        "types": types,
        "chains": chains,
        "findings": findings,
        "sources": sources,
        "stale6": stale6,
        "zero24": zero24,
        "gaps": gaps,
        "topic": metrics,
        "topic_alerts": evaluate_thresholds(metrics),
    }


def render_weekly(data: dict) -> str:
    local = _dt.datetime.fromisoformat(data["generated_at"]).astimezone(CST)
    out = [
        f"# 开阳周报 — {local:%Y-%m-%d}（近 {data['days']} 天）",
        "",
        "## 概览",
        "",
        f"- 情报入库：**{data['items']}** 条 · 事件：**{data['events']}** 个",
        f"- 源：active {data['sources']['active']} / paused {data['sources']['paused']}"
        f" · 6h 停滞 **{len(data['stale6'])}** · 24h 零产出 **{len(data['zero24'])}**",
        f"- 审批：approved {data['findings'].get('approved', 0)} / pending {data['findings'].get('pending', 0)}"
        f" / rejected {data['findings'].get('rejected', 0)}",
        f"- 数据缺口：**{len(data['gaps'])}** 段（近 {data['days']} 天）",
        "",
        "## 要闻 Top 12（按重要度/严重度）",
        "",
        "| 严重度 | 类型 | 时间 | 事件 |",
        "|---|---|---|---|",
    ]
    for e in data["top_events"]:
        out.append(f"| {e['severity']} | {e['event_type']} | {str(e['time_start'])[:16]} | {(e['title'] or '')[:72]} |")

    out += ["", "## 专题事件链", ""]
    if data["chains"]:
        for c in sorted(data["chains"], key=lambda x: -x["added"]):
            out.append(f"- {c['issue']}：**+{c['added']}** 节点（总计 {c['total']}）")
    else:
        out.append("- 无追踪专题")

    t = data["topic"]
    out += ["", "## 美伊 / 霍尔木兹指标", "",
            f"- 情报 24h **{t['items_total_24h']}** / 近 {t['days']} 天 **{t['items_total_7d']}**",
            f"- 霍尔木兹提及 24h {t['hormuz_mentions_24h']} / 近 {t['days']} 天 {t['hormuz_mentions_7d']}",
            f"- 油轮触雷/爆炸/遇袭（{t['days']} 天）：**{t['tanker_incidents_7d']}**"
            f" · 美军基地类：**{t['base_attacks_7d']}**",
            f"- 事件链：{t.get('chain_nodes', 0)} 节点（24h +{t.get('chain_nodes_24h', 0)}）"
            f" · 待批 {t.get('pending_findings', 0)}",
            f"- 不可得指标：{', '.join(t.get('unavailable', []))}", "",
            "## 阈值告警", ""]
    if data["topic_alerts"]:
        for a in data["topic_alerts"]:
            out.append(f"- [{a['severity']}] {a['message']}")
    else:
        out.append("- 无")

    out += ["", "## 数据缺口", ""]
    if data["gaps"]:
        for g in data["gaps"][-5:]:
            out.append(f"- {str(g.get('start'))[:16]} → {str(g.get('end'))[:16]}（{g.get('hours')}h）")
    else:
        out.append("- 无")

    out += ["", "## 6h 停滞 / 24h 零产出", ""]
    out.append("- 6h 停滞：" + (", ".join(s["name"] for s in data["stale6"]) or "无"))
    out.append("- 24h 零产出：" + (", ".join(s["name"] for s in data["zero24"]) or "无"))
    out += ["", "---", "", "> 生成器：`tools/weekly_report.py` · 全部指标可复算，未引入外部行情。"]
    return "\n".join(out) + "\n"
