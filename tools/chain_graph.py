#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W3 — 美伊事件链因果图（Mermaid）。

输出 reports/topics/mei-yi-chain.md：
- 按 relation 分组（成因/触发/核心/后果/回应）
- 节点标注严重度与时间，便于在 GitHub/支持 Mermaid 的查看器直接看
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaiyang.pipeline.topic_metrics import mei_yi_metrics  # noqa: E402

OUT = ROOT / "reports" / "topics"
CST = timezone(timedelta(hours=8))
REL_ORDER = ["cause", "trigger", "core", "consequence", "response"]
REL_LABEL = {"cause": "成因", "trigger": "触发", "core": "核心", "consequence": "后果", "response": "回应"}


def _nid(idx: int) -> str:
    return f"N{idx}"


def render(metrics: dict) -> str:
    recent = list(reversed(metrics.get("recent_chain", [])))
    lines = [
        f"# 美伊事件链（最近 {len(recent)} 个节点）",
        "",
        "> 自动导出，供快速看结构；完整链在 `/api/issues/<id>/timeline`。",
        "",
        "```mermaid",
        "flowchart LR",
    ]
    groups: dict[str, list[tuple[str, dict]]] = {r: [] for r in REL_ORDER}
    for i, e in enumerate(recent):
        rel = e.get("relation") or "core"
        groups.setdefault(rel, []).append((_nid(i), e))
        label = (e.get("title") or "")[:42].replace('"', "'")
        lines.append(f'  {_nid(i)}["{REL_LABEL.get(rel, rel)} · sev{e.get("severity")} · {label}"]')
        lines.append(f"  class {_nid(i)} {rel}")
    # 同组内按时间串起来，组间用虚线表示"结构关系"
    relations = [r for r in REL_ORDER if groups.get(r)]
    for r in relations:
        items = groups[r]
        for a, b in zip(items, items[1:]):
            lines.append(f"  {a[0]} --> {b[0]}")
    for a, b in zip(relations, relations[1:]):
        if groups[a] and groups[b]:
            lines.append(f"  {groups[a][-1][0]} -.-> {groups[b][0][0]}")
    lines += [
        "  classDef cause fill:#eef,stroke:#557;",
        "  classDef trigger fill:#ffe,stroke:#a80;",
        "  classDef core fill:#fdd,stroke:#a33;",
        "  classDef consequence fill:#efe,stroke:#373;",
        "  classDef response fill:#eef7ff,stroke:#369;",
        "```",
        "",
        f"生成时间：{datetime.now(CST):%Y-%m-%d %H:%M} CST · 节点总数：{metrics.get('chain_nodes')}",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="美伊事件链因果图")
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()
    metrics = mei_yi_metrics(ROOT / "kaiyang.db", days=7)
    text = render(metrics)
    if args.stdout:
        print(text)
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / "mei-yi-chain.md"
    out.write_text(text, encoding="utf-8")
    print(f"[chain] {out}  nodes={len(metrics.get('recent_chain', []))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
