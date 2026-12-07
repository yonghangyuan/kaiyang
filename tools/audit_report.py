#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W4 — 审计流水 / 复盘底稿。

从库内既有记录生成可核对的审批审计报告：
- 谁（reviewed_by 不记录时标 reviewed_at 时间）、何时、对哪条建议做了什么决定；
- 决定对应的专题与建议标题；
- 该窗口内新入链的事件；
- 仍未审批的积压。
输出 reports/audit/YYYY-MM.md（默认近 30 天）。

用法:
    python tools/audit_report.py
    python tools/audit_report.py --days 7
    python tools/audit_report.py --stdout
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "kaiyang.db"
OUT = ROOT / "reports" / "audit"
CST = timezone(timedelta(hours=8))


def build(days: int = 30, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(str(DB), timeout=15)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    decisions = []
    for r in cur.execute(
        "SELECT f.id, f.issue_id, f.finding_type, f.status, f.content, f.proposal, "
        "f.reviewed_at, f.reviewed_note, i.title AS issue_title "
        "FROM issue_findings f LEFT JOIN issues i ON i.id=f.issue_id "
        "WHERE f.status IN ('approved','rejected') AND f.reviewed_at >= ? "
        "ORDER BY f.reviewed_at DESC", (since,)
    ):
        d = dict(r)
        try:
            d["proposal_title"] = (json.loads(r["proposal"] or "{}") or {}).get("title")
        except (ValueError, TypeError):
            d["proposal_title"] = None
        decisions.append(d)

    chain = [dict(r) for r in cur.execute(
        "SELECT ie.added_at, ie.relation, i.title AS issue_title, e.title AS event_title, e.severity "
        "FROM issue_events ie LEFT JOIN issues i ON i.id=ie.issue_id "
        "LEFT JOIN events e ON e.id=ie.event_id "
        "WHERE ie.added_at >= ? ORDER BY ie.added_at DESC", (since,))]

    pending = cur.execute("SELECT COUNT(*) FROM issue_findings WHERE status='pending'").fetchone()[0]
    con.close()
    return {"generated_at": now.isoformat(), "days": days, "since": since,
            "decisions": decisions, "chain": chain, "pending": pending}


def render(data: dict) -> str:
    local = datetime.fromisoformat(data["generated_at"]).astimezone(CST)
    approved = sum(1 for d in data["decisions"] if d["status"] == "approved")
    rejected = sum(1 for d in data["decisions"] if d["status"] == "rejected")
    lines = [
        f"# 开阳审计流水 — {local:%Y-%m-%d}（近 {data['days']} 天）",
        "",
        f"- 审批决定：**{len(data['decisions'])}** 条（批准 {approved} / 驳回 {rejected}）",
        f"- 新入链事件：**{len(data['chain'])}** 个",
        f"- 仍未审批：**{data['pending']}** 条",
        "",
        "## 审批流水",
        "",
        "| 时间 (CST) | 决定 | 建议 | 专题 | 备注 |",
        "|---|---|---|---|---|",
    ]
    for d in data["decisions"]:
        ts = d["reviewed_at"]
        try:
            ts = datetime.fromisoformat(str(ts)).replace(tzinfo=timezone.utc).astimezone(CST).strftime("%m-%d %H:%M")
        except (ValueError, TypeError):
            ts = str(ts)[:16]
        title = (d.get("proposal_title") or d["content"] or "")[:60].replace("|", "/")
        note = (d.get("reviewed_note") or "").replace("|", "/")[:40]
        action = "批准" if d["status"] == "approved" else "驳回"
        lines.append(f"| {ts} | {action} | {title} | {d.get('issue_title') or '—'} | {note} |")

    lines += ["", "## 新入链事件", ""]
    if data["chain"]:
        lines += ["| 时间 (CST) | 关系 | 专题 | 事件 | 严重度 |", "|---|---|---|---|---|"]
        for c in data["chain"]:
            ts = c["added_at"]
            try:
                ts = datetime.fromisoformat(str(ts)).replace(tzinfo=timezone.utc).astimezone(CST).strftime("%m-%d %H:%M")
            except (ValueError, TypeError):
                ts = str(ts)[:16]
            lines.append(f"| {ts} | {c['relation']} | {c['issue_title'] or '—'} | "
                         f"{(c['event_title'] or '')[:60]} | {c['severity']} |")
    else:
        lines.append("- 无")

    lines += ["", "---", "", "> 生成器：`tools/audit_report.py` · 记录来自 issue_findings / issue_events，可逐条回溯。"]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="开阳审计流水")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()
    if not DB.exists():
        print(f"[audit] DB not found: {DB}", file=sys.stderr)
        return 2
    data = build(days=args.days)
    text = render(data)
    if args.stdout:
        print(text)
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    local = datetime.now(CST)
    md = OUT / f"{local:%Y-%m}.md"
    md.write_text(text, encoding="utf-8")
    print(f"[audit] {md}  decisions={len(data['decisions'])} chain={len(data['chain'])} pending={data['pending']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
