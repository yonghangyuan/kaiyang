#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W3 — 自动周报。

用法:
    python tools/weekly_report.py                 # 近7天 → reports/weekly/YYYY-Www.md
    python tools/weekly_report.py --days 14
    python tools/weekly_report.py --stdout
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaiyang.pipeline.weekly_report import build_weekly, render_weekly  # noqa: E402

DB = ROOT / "kaiyang.db"
GAPS = ROOT / "reports" / "gaps.jsonl"
OUT = ROOT / "reports" / "weekly"
CST = timezone(__import__("datetime").timedelta(hours=8))


def main() -> int:
    ap = argparse.ArgumentParser(description="开阳自动周报")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()

    if not DB.exists():
        print(f"[weekly] DB not found: {DB}", file=sys.stderr)
        return 2

    data = build_weekly(DB, days=args.days, gaps_path=GAPS)
    text = render_weekly(data)
    if args.stdout:
        print(text)
        return 0

    OUT.mkdir(parents=True, exist_ok=True)
    local = datetime.now(CST)
    iso = local.isocalendar()
    md = OUT / f"{iso.year}-W{iso.week:02d}.md"
    md.write_text(text, encoding="utf-8")
    js = OUT / f"{iso.year}-W{iso.week:02d}.json"
    js.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"[weekly] {md}  items={data['items']} events={data['events']} gaps={len(data['gaps'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
