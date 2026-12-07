#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W3 — 美伊/霍尔木兹专题指标看板。

用法:
    python tools/topic_dashboard.py                  # 生成 md + json
    python tools/topic_dashboard.py --days 14
    python tools/topic_dashboard.py --stdout          # 只打印 md
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaiyang.pipeline.topic_metrics import evaluate_thresholds, mei_yi_metrics  # noqa: E402

DB = ROOT / "kaiyang.db"
OUT = ROOT / "reports" / "topics"
CST = timezone(timedelta(hours=8))

REL_LABEL = {"cause": "成因", "trigger": "触发", "core": "核心", "consequence": "后果", "response": "回应"}


def render(metrics: dict, alerts: list[dict]) -> str:
    m = metrics
    local = datetime.fromisoformat(m["generated_at"]).astimezone(CST)
    lines = [
        f"# 美伊 / 霍尔木兹 专题指标 — {local:%Y-%m-%d %H:%M} CST",
        "",
        "> 指标全部从 `kaiyang.db` 复算；拿不到的（真实油价/运费/汇率）明确标 unavailable。",
        "",
        "## 核心指标",
        "",
        "| 指标 | 24h | 近N天 | 阈值/说明 | 状态 |",
        "|---|---|---|---|---|",
        f"| 霍尔木兹提及（条） | {m['hormuz_mentions_24h']} | {m['hormuz_mentions_7d']} | — | — |",
        f"| 里亚尔提及（条） | {m['rial_mentions_24h']} | — | 仅新闻计数 | — |",
        f"| 油轮触雷/爆炸/遇袭（事件） | — | {m['tanker_incidents_7d']} | ≥3 预警 | {'⚠' if m['tanker_incidents_7d'] >= 3 else 'ok'} |",
        f"| 美军基地/巴林/科威特/雷达（事件） | — | {m['base_attacks_7d']} | ≥2 预警 | {'⚠' if m['base_attacks_7d'] >= 2 else 'ok'} |",
        f"| 事件链节点 | {m.get('chain_nodes_24h', 0)} | {m.get('chain_nodes', 0)} | 24h≥3 提示 | {'⚠' if m.get('chain_nodes_24h', 0) >= 3 else 'ok'} |",
        f"| 待批建议（条） | {m['pending_findings']} | — | ≥10 预警 | {'⚠' if m['pending_findings'] >= 10 else 'ok'} |",
        "",
        f"- 情报总量：24h **{m['items_total_24h']}** 条 / 近 {m.get('days', 7)} 天 **{m['items_total_7d']}** 条",
        f"- 专题：{m.get('issue', {}).get('title') if m.get('issue') else '（未找到美伊专题）'}",
        f"- 数据缺口指标：{', '.join(m.get('unavailable', []))}",
        "",
        "## 告警（阈值规则）",
        "",
    ]
    if alerts:
        for a in alerts:
            lines.append(f"- [{a['severity']}] {a['message']}")
    else:
        lines.append("- 无")
    lines += ["", "## 事件链结构", ""]
    by_rel = m.get("chain_by_relation") or {}
    if by_rel:
        for rel, n in sorted(by_rel.items(), key=lambda kv: -kv[1]):
            lines.append(f"- {REL_LABEL.get(rel, rel)}：{n} 个节点")
    else:
        lines.append("- （链数据缺失）")
    lines += ["", "## 最近 10 个链节点", "", "| 关系 | 类型 | 严重度 | 时间 | 事件 |", "|---|---|---|---|---|"]
    for e in m.get("recent_chain", []):
        lines.append(
            f"| {REL_LABEL.get(e['relation'], e['relation'])} | {e['event_type']} | {e['severity']} | "
            f"{str(e['time_start'])[:16]} | {(e['title'] or '')[:60]} |"
        )
    lines += ["", "---", "", "> 生成器：`tools/topic_dashboard.py` · 仅供内部研判。"]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="开阳专题指标看板")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()

    if not DB.exists():
        print(f"[topic] DB not found: {DB}", file=sys.stderr)
        return 2

    metrics = mei_yi_metrics(DB, days=args.days)
    alerts = evaluate_thresholds(metrics)
    text = render(metrics, alerts)
    if args.stdout:
        print(text)
        return 0

    OUT.mkdir(parents=True, exist_ok=True)
    day = datetime.now(CST).strftime("%Y-%m-%d")
    md = OUT / f"mei-yi-{day}.md"
    md.write_text(text, encoding="utf-8")
    js = OUT / f"mei-yi-{day}.json"
    js.write_text(json.dumps({"metrics": metrics, "alerts": alerts}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[topic] {md}  alerts={len(alerts)}  chain={metrics.get('chain_nodes')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
