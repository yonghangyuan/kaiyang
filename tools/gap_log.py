#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W2 — 数据缺口检测 CLI。

用法:
    python tools/gap_log.py                      # 近 7 天、>3h 断档，追加 reports/gaps.jsonl
    python tools/gap_log.py --check              # 有 ongoing 缺口则 exit 1（供 watchdog 用）
    python tools/gap_log.py --days 14 --threshold 2
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaiyang.pipeline.gap_monitor import (  # noqa: E402
    DEFAULT_DAYS,
    DEFAULT_THRESHOLD_HOURS,
    find_gaps,
    record_gaps,
)

DB = ROOT / "kaiyang.db"
GAP_LOG = ROOT / "reports" / "gaps.jsonl"


def main() -> int:
    ap = argparse.ArgumentParser(description="开阳数据缺口检测")
    ap.add_argument("--days", type=int, default=DEFAULT_DAYS)
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD_HOURS)
    ap.add_argument("--check", action="store_true", help="存在 ongoing 缺口时返回 1")
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()

    if not DB.exists():
        print(f"[gap] DB not found: {DB}", file=sys.stderr)
        return 2

    gaps = find_gaps(DB, days=args.days, threshold_hours=args.threshold)
    added = record_gaps(gaps, GAP_LOG)
    ongoing = [g for g in gaps if g.get("ongoing")]

    summary = {
        "gaps": len(gaps),
        "ongoing": len(ongoing),
        "added": added,
        "latest": gaps[-1] if gaps else None,
        "log": str(GAP_LOG),
    }
    if args.stdout:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"[gap] found={len(gaps)} ongoing={len(ongoing)} added={added}")
        for g in gaps[-3:]:
            flag = " (ongoing)" if g.get("ongoing") else ""
            print(f"  - {g['start']} → {g['end']}  {g['hours']}h{flag}")
    if args.check and ongoing:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
