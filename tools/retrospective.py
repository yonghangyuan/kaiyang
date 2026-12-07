#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W4 — 月度复盘报告（自动部分 + 人工复核位）。

自动部分全部来自库内证据：规模、要闻、链增量、美伊指标、审计决定、缺口、
标签复核样本。判断层的"对/错"无法自动下结论，报告明确留出人工填写位，
不编造结论。

用法:
    python tools/retrospective.py                 # 近30天 → reports/retro/YYYY-MM.md
    python tools/retrospective.py --days 7
    python tools/retrospective.py --stdout
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaiyang.pipeline.event_classifier import INTEL_TYPES  # noqa: E402
from kaiyang.pipeline.topic_metrics import evaluate_thresholds, mei_yi_metrics  # noqa: E402

DB = ROOT / "kaiyang.db"
GAPS = ROOT / "reports" / "gaps.jsonl"
OUT = ROOT / "reports" / "retro"
CST = timezone(timedelta(hours=8))


def _ts(v) -> str:
    try:
        return datetime.fromisoformat(str(v)).replace(tzinfo=timezone.utc).astimezone(CST).strftime("%m-%d %H:%M")
    except (ValueError, TypeError):
        return str(v)[:16]


def build(days: int = 30, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(str(DB), timeout=15)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    items = cur.execute("SELECT COUNT(*) FROM intel_items WHERE fetched_at >= ?", (since,)).fetchone()[0]
    events = cur.execute("SELECT COUNT(*) FROM events WHERE time_start >= ?", (since,)).fetchone()[0]
    intel_events = cur.execute(
        "SELECT COUNT(*) FROM events WHERE time_start >= ? AND event_type IN ("
        + ",".join("?" * len(INTEL_TYPES)) + ")", (since, *INTEL_TYPES)).fetchone()[0]

    top = [dict(r) for r in cur.execute(
        "SELECT title,event_type,severity,importance,time_start FROM events "
        "WHERE time_start >= ? AND event_type IN (" + ",".join("?" * len(INTEL_TYPES)) + ") "
        "ORDER BY severity DESC, COALESCE(importance,0) DESC LIMIT 15", (since, *INTEL_TYPES))]

    issues = [dict(r) for r in cur.execute("SELECT id,title FROM issues")]
    chains = []
    for i in issues:
        total = cur.execute("SELECT COUNT(*) FROM issue_events WHERE issue_id=?", (i["id"],)).fetchone()[0]
        added = cur.execute(
            "SELECT COUNT(*) FROM issue_events ie JOIN events e ON e.id=ie.event_id "
            "WHERE ie.issue_id=? AND e.time_start >= ?", (i["id"], since)).fetchone()[0]
        if total:
            chains.append({"title": i["title"], "total": total, "added": added})

    decisions = []
    for r in cur.execute(
        "SELECT status, reviewed_at, reviewed_note, content, proposal FROM issue_findings "
        "WHERE status IN ('approved','rejected') AND reviewed_at >= ? ORDER BY reviewed_at DESC", (since,)
    ):
        d = dict(r)
        try:
            d["proposal_title"] = (json.loads(r["proposal"] or "{}") or {}).get("title")
        except (ValueError, TypeError):
            d["proposal_title"] = None
        decisions.append(d)

    # 标签复核：生产安全事故关键词是否仍被判冲突；other 高重要度事件
    mis = [dict(r) for r in cur.execute(
        "SELECT title,event_type,severity FROM events WHERE event_type='conflict' "
        "AND (title LIKE '%烟花爆竹%' OR title LIKE '%化工厂%' OR title LIKE '%瓦斯爆炸%') "
        "AND time_start >= ?", (since,))]
    other_high = [dict(r) for r in cur.execute(
        "SELECT title,event_type,importance FROM events WHERE event_type='other' "
        "AND COALESCE(importance,0) >= 50 AND time_start >= ? ORDER BY importance DESC LIMIT 10", (since,))]

    gaps = []
    if GAPS.exists():
        cutoff = now - timedelta(days=days)
        for line in GAPS.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                end = datetime.fromisoformat(rec["end"])
                if end.tzinfo is None:
                    end = end.replace(tzinfo=timezone.utc)
            except (ValueError, KeyError, TypeError):
                continue
            if end >= cutoff:
                gaps.append(rec)

    topic = mei_yi_metrics(DB, days=days, now=now)
    con.close()
    return {
        "generated_at": now.isoformat(), "days": days, "items": items, "events": events,
        "intel_events": intel_events, "top": top, "chains": chains, "decisions": decisions,
        "misclassified_disaster": mis, "other_high": other_high, "gaps": gaps,
        "topic": topic, "topic_alerts": evaluate_thresholds(topic),
    }


def render(d: dict) -> str:
    local = datetime.fromisoformat(d["generated_at"]).astimezone(CST)
    approved = sum(1 for x in d["decisions"] if x["status"] == "approved")
    rejected = sum(1 for x in d["decisions"] if x["status"] == "rejected")
    out = [
        f"# 开阳月度复盘 — {local:%Y-%m}（近 {d['days']} 天）",
        "",
        "## 一、规模与流程（自动）",
        "",
        f"- 情报入库 **{d['items']}** 条 · 事件 **{d['events']}** 个（情报类 {d['intel_events']}）",
        f"- 审批决定 **{len(d['decisions'])}** 条（批准 {approved} / 驳回 {rejected}）",
        f"- 数据缺口 **{len(d['gaps'])}** 段",
        "",
        "## 二、专题链增量（自动）",
        "",
    ]
    for c in sorted(d["chains"], key=lambda x: -x["added"]):
        out.append(f"- {c['title']}：+{c['added']}（总计 {c['total']}）")

    out += ["", "## 三、美伊 / 霍尔木兹指标（自动）", "",
            f"- 情报 24h {d['topic']['items_total_24h']} / 近 {d['topic']['days']} 天 {d['topic']['items_total_7d']}",
            f"- 霍尔木兹提及 24h {d['topic']['hormuz_mentions_24h']} / 近 {d['topic']['days']} 天 {d['topic']['hormuz_mentions_7d']}",
            f"- 油轮事件 {d['topic']['tanker_incidents_7d']} · 基地类事件 {d['topic']['base_attacks_7d']}（近 {d['topic']['days']} 天）",
            f"- 事件链 {d['topic'].get('chain_nodes', 0)} 节点 · 待批 {d['topic'].get('pending_findings', 0)}", "",
            "阈值告警："]
    out += [f"- [{a['severity']}] {a['message']}" for a in d["topic_alerts"]] or ["- 无"]

    out += ["", "## 四、要闻（按严重度取前 15，自动）", ""]
    for e in d["top"]:
        out.append(f"- ({e['severity']}) {_ts(e['time_start'])} [{e['event_type']}] {(e['title'] or '')[:78]}")

    out += ["", "## 五、标签复核（自动线索，需人工判定）", ""]
    out.append(f"- 生产安全事故仍被标 conflict：**{len(d['misclassified_disaster'])}** 条"
               + ("（" + "; ".join(x["title"][:40] for x in d["misclassified_disaster"][:3]) + "）"
                  if d["misclassified_disaster"] else ""))
    if d["other_high"]:
        out.append("- other 类但重要度 ≥50 的候选（建议人工复核）：")
        for x in d["other_high"]:
            out.append(f"  - [{x['importance']}] {(x['title'] or '')[:70]}")
    else:
        out.append("- 无 other 高重要度候选")

    out += ["", "## 六、判断复核（人工填写，自动无法判断）", "",
            "> 以下问题必须由人回答；报告不替你做结论。", "",
            "1. 本窗口哪些链节点的判断被后续事件证实？哪些被推翻？（引用节点/事件 id）",
            "2. 哪些信源/关键词产生了最多误报？是否调整源或规则？",
            "3. 美伊指标里哪个变化最值得进入下月跟踪？阈值是否要改？",
            "4. 本月最大盲区是什么（事件/地区/主题）？",
            "", "---", "",
            "> 生成器：`tools/retrospective.py` · 自动部分可复算；判断部分留空待填。"]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="开阳月度复盘")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()
    if not DB.exists():
        print(f"[retro] DB not found: {DB}", file=sys.stderr)
        return 2
    data = build(days=args.days)
    text = render(data)
    if args.stdout:
        print(text)
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    md = OUT / f"{datetime.now(CST):%Y-%m}.md"
    md.write_text(text, encoding="utf-8")
    js = OUT / f"{datetime.now(CST):%Y-%m}.json"
    js.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"[retro] {md}  items={data['items']} events={data['events']} decisions={len(data['decisions'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
