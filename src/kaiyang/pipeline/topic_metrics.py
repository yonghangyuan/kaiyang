"""开阳 W3 — 专题指标（判断支持层，第一版：美伊/霍尔木兹）。

目标：把"堆新闻"变成"看指标"。所有指标都从库里可复算，不引入外部行情源；
拿不到的（真实油价/运费）明确标注 unavailable，不编造。
"""

from __future__ import annotations

import datetime as _dt
import sqlite3
from pathlib import Path

UTC = _dt.timezone.utc

MEI_YI_ISSUE_HINT = "%美伊%"


def _since(now: _dt.datetime, hours: int) -> str:
    return (now - _dt.timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def _count(cur: sqlite3.Cursor, sql: str, args: tuple = ()) -> int:
    row = cur.execute(sql, args).fetchone()
    return int(row[0] or 0) if row else 0


def mei_yi_metrics(
    db_path: str | Path,
    days: int = 7,
    now: _dt.datetime | None = None,
) -> dict:
    """返回美伊/霍尔木兹专题指标（24h 与 N 天两个窗口）。"""
    now = now or _dt.datetime.now(UTC)
    con = sqlite3.connect(str(db_path), timeout=15)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    s24 = _since(now, 24)
    s7 = _since(now, days * 24)

    issue = cur.execute(
        "SELECT id, title FROM issues WHERE title LIKE ? ORDER BY created_at DESC LIMIT 1",
        (MEI_YI_ISSUE_HINT,),
    ).fetchone()
    issue_id = issue["id"] if issue else None

    hormuz_sql = (
        "FROM intel_items WHERE fetched_at >= ? "
        "AND (title LIKE '%霍尔木兹%' OR content LIKE '%霍尔木兹%')"
    )
    rial_sql = (
        "FROM intel_items WHERE fetched_at >= ? "
        "AND (title LIKE '%里亚尔%' OR content LIKE '%里亚尔%')"
    )
    tanker_sql = (
        "FROM events WHERE time_start >= ? AND title LIKE '%油轮%' "
        "AND (title LIKE '%触雷%' OR title LIKE '%爆炸%' OR title LIKE '%遇袭%' OR title LIKE '%起火%')"
    )
    base_sql = (
        "FROM events WHERE time_start >= ? AND ("
        "title LIKE '%美军基地%' OR title LIKE '%巴林%' OR title LIKE '%科威特%' OR title LIKE '%雷达%')"
    )

    metrics = {
        "generated_at": now.isoformat(),
        "days": days,
        "issue": dict(issue) if issue else None,
        "items_total_24h": _count(cur, "SELECT COUNT(*) FROM intel_items WHERE fetched_at >= ?", (s24,)),
        "items_total_7d": _count(cur, "SELECT COUNT(*) FROM intel_items WHERE fetched_at >= ?", (s7,)),
        "hormuz_mentions_24h": _count(cur, "SELECT COUNT(*) " + hormuz_sql, (s24,)),
        "hormuz_mentions_7d": _count(cur, "SELECT COUNT(*) " + hormuz_sql, (s7,)),
        "rial_mentions_24h": _count(cur, "SELECT COUNT(*) " + rial_sql, (s24,)),
        "tanker_incidents_7d": _count(cur, "SELECT COUNT(*) " + tanker_sql, (s7,)),
        "base_attacks_7d": _count(cur, "SELECT COUNT(*) " + base_sql, (s7,)),
        "pending_findings": _count(cur, "SELECT COUNT(*) FROM issue_findings WHERE status='pending'"),
        "approved_findings_7d": _count(
            cur,
            "SELECT COUNT(*) FROM issue_findings WHERE status='approved' AND created_at >= ?",
            (s7,),
        ),
        "unavailable": ["真实油价/布伦特", "LNG 运费", "里亚尔真实汇率（仅新闻提及计数）"],
    }

    if issue_id:
        metrics["chain_nodes"] = _count(
            cur, "SELECT COUNT(*) FROM issue_events WHERE issue_id = ?", (issue_id,)
        )
        metrics["chain_nodes_24h"] = _count(
            cur,
            "SELECT COUNT(*) FROM issue_events ie JOIN events e ON e.id = ie.event_id "
            "WHERE ie.issue_id = ? AND e.time_start >= ?",
            (issue_id, s24),
        )
        metrics["chain_by_relation"] = {
            r["relation"]: r["n"]
            for r in cur.execute(
                "SELECT relation, COUNT(*) AS n FROM issue_events WHERE issue_id = ? GROUP BY relation",
                (issue_id,),
            )
        }
        metrics["recent_chain"] = [
            dict(r) for r in cur.execute(
                "SELECT e.id, e.title, e.event_type, e.severity, e.time_start, ie.relation "
                "FROM issue_events ie JOIN events e ON e.id = ie.event_id "
                "WHERE ie.issue_id = ? ORDER BY ie.id DESC LIMIT 10",
                (issue_id,),
            )
        ]
    else:
        metrics.update({"chain_nodes": 0, "chain_nodes_24h": 0,
                        "chain_by_relation": {}, "recent_chain": []})
        metrics["issue_missing"] = True

    con.close()
    return metrics


def evaluate_thresholds(metrics: dict) -> list[dict]:
    """把指标变成可执行的告警（阈值先保守，可调）。"""
    alerts: list[dict] = []
    if metrics.get("tanker_incidents_7d", 0) >= 3:
        alerts.append({"kind": "topic_tanker", "severity": "warn",
                       "message": f"近7天油轮触雷/爆炸/遇袭事件 {metrics['tanker_incidents_7d']} 起（阈值 3）"})
    if metrics.get("base_attacks_7d", 0) >= 2:
        alerts.append({"kind": "topic_base_attack", "severity": "warn",
                       "message": f"近7天美军基地/巴林/科威特/雷达相关事件 {metrics['base_attacks_7d']} 起（阈值 2）"})
    if metrics.get("pending_findings", 0) >= 10:
        alerts.append({"kind": "topic_backlog", "severity": "warn",
                       "message": f"专题待批积压 {metrics['pending_findings']} 条（阈值 10）"})
    if metrics.get("chain_nodes_24h", 0) >= 3:
        alerts.append({"kind": "topic_chain_burst", "severity": "info",
                       "message": f"事件链 24h 新增 {metrics['chain_nodes_24h']} 个节点（阈值 3），可能进入快变期"})
    return alerts
