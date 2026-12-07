#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W4 — 历史条目城市级地理回填。

只处理"已有坐标但没有 geo 精度标记"的条目：标题命中 gazetteer 的，
把坐标从国家级升级到城市/海峡级，并在 raw_data.geo 记录来源。
不删除、不改写其他字段；可重复运行。
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaiyang.pipeline.city_gazetteer import find_place  # noqa: E402

DB = ROOT / "kaiyang.db"


def main() -> int:
    if not DB.exists():
        print(f"[geo] DB not found: {DB}", file=sys.stderr)
        return 2
    con = sqlite3.connect(str(DB), timeout=20)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    rows = cur.execute(
        "SELECT id,title,raw_data FROM intel_items "
        "WHERE lat IS NOT NULL AND (raw_data IS NULL OR raw_data NOT LIKE '%\"geo\"%')"
    ).fetchall()
    updated = 0
    for r in rows:
        found = find_place(r["title"] or "")
        if not found:
            continue
        name, lat, lng, iso, kind = found
        try:
            raw = json.loads(r["raw_data"] or "{}")
        except (ValueError, TypeError):
            raw = {}
        raw["geo"] = {"name": name, "precision": kind}
        cur.execute(
            "UPDATE intel_items SET lat=?, lng=?, country_code=?, raw_data=? WHERE id=?",
            (lat, lng, iso, json.dumps(raw, ensure_ascii=False), r["id"]),
        )
        updated += 1
    con.commit()
    total = cur.execute("SELECT COUNT(*) FROM intel_items WHERE lat IS NOT NULL").fetchone()[0]
    marked = cur.execute("SELECT COUNT(*) FROM intel_items WHERE raw_data LIKE '%\"geo\"%'").fetchone()[0]
    con.close()
    print(f"[geo] scanned={len(rows)} updated={updated} geocoded_total={total} city_marked={marked}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
