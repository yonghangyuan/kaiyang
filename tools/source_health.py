#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W2 — 源健康 SLA 报告。

产出 reports/health/source-health-YYYY-MM-DD.md（人看）+ .json（机器读）：
- active 源：6h / 24h / 7d 产出、last_fetch 年龄、tier
- 6h 无取数清单；24h 零产出清单（active 但 24h 无新条目）
- paused 源：暂停原因与最后取数
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "kaiyang.db"
OUT_DIR = ROOT / "reports" / "health"
UTC = timezone.utc


def _fmt(value: str | None) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(str(value)).strftime("%m-%d %H:%M")
    except ValueError:
        return str(value)[:16]


def _age_hours(value: str | None) -> float | None:
    if not value:
        return None
    try:
        t = datetime.fromisoformat(str(value)).replace(tzinfo=UTC)
    except ValueError:
        return None
    return (datetime.now(UTC) - t).total_seconds() / 3600.0


def main() -> int:
    if not DB.exists():
        print(f"[health] DB not found: {DB}", file=sys.stderr)
        return 2

    now = datetime.now(UTC)
    since_6h = (now - timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S")
    since_24h = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    since_7d = (now - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")

    con = sqlite3.connect(str(DB), timeout=15)
    con.row_factory = sqlite3.Row
    sources = con.execute("SELECT id,name,type,status,credibility_tier,last_fetch_at,config FROM sources").fetchall()
    rows = []
    for s in sources:
        sid = s["id"]
        y6 = con.execute("SELECT COUNT(*) FROM intel_items WHERE source_id=? AND fetched_at>=?", (sid, since_6h)).fetchone()[0]
        y24 = con.execute("SELECT COUNT(*) FROM intel_items WHERE source_id=? AND fetched_at>=?", (sid, since_24h)).fetchone()[0]
        y7d = con.execute("SELECT COUNT(*) FROM intel_items WHERE source_id=? AND fetched_at>=?", (sid, since_7d)).fetchone()[0]
        cfg = {}
        try:
            cfg = json.loads(s["config"] or "{}")
        except ValueError:
            pass
        rows.append({
            "name": s["name"], "type": s["type"], "status": s["status"],
            "tier": s["credibility_tier"], "last_fetch": s["last_fetch_at"],
            "age_h": round(_age_hours(s["last_fetch_at"]) or -1, 1) if s["last_fetch_at"] else None,
            "y6": y6, "y24": y24, "y7d": y7d,
            "paused_reason": cfg.get("paused_reason") or "",
            "low_freq": bool(cfg.get("low_freq")),
        })
    con.close()

    active = [r for r in rows if r["status"] == "active"]
    paused = [r for r in rows if r["status"] == "paused"]
    stale6 = [r for r in active if r["age_h"] is None or r["age_h"] > 6]
    zero24 = [r for r in active if r["y24"] == 0]
    active.sort(key=lambda r: (r["y24"], r["y6"]), reverse=True)
    stale6.sort(key=lambda r: (r["age_h"] if r["age_h"] is not None else 9999), reverse=True)

    lines = [
        f"# 开阳源健康 SLA — {now.astimezone(timezone(timedelta(hours=8))):%Y-%m-%d %H:%M} CST",
        "",
        f"- active: **{len(active)}** / paused: **{len(paused)}**",
        f"- 6h 未取数: **{len(stale6)}** · 24h 零产出: **{len(zero24)}**",
        "",
        "## active 源（按 24h 产出排序）",
        "",
        "| 源 | 类型 | tier | 6h | 24h | 7d | 最近取数 | 状态 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in active:
        flag = "⚠6h" if (r["age_h"] is None or r["age_h"] > 6) else "ok"
        if r["y24"] == 0:
            flag += "/零产出"
        lines.append(
            f"| {r['name']} | {r['type']} | T{r['tier']} | {r['y6']} | {r['y24']} | {r['y7d']} | "
            f"{_fmt(r['last_fetch'])} | {flag} |"
        )
    lines += ["", "## 6h 未取数（active）", ""]
    lines += [f"- {r['name']}（{_fmt(r['last_fetch'])}，{r['age_h']}h）" for r in stale6] or ["- 无"]
    lines += ["", "## paused 源（原因）", ""]
    for r in paused:
        lines.append(f"- {r['name']}：{r['paused_reason'] or '—'}（最近取数 {_fmt(r['last_fetch'])}）")
    text = "\n".join(lines) + "\n"

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    day = now.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    md = OUT_DIR / f"source-health-{day}.md"
    md.write_text(text, encoding="utf-8")
    js = OUT_DIR / f"source-health-{day}.json"
    js.write_text(json.dumps({"generated_at": now.isoformat(), "active": active, "paused": paused,
                              "stale6": [r["name"] for r in stale6],
                              "zero24": [r["name"] for r in zero24]}, ensure_ascii=False, indent=2),
                  encoding="utf-8")
    print(f"[health] {md}  active={len(active)} stale6={len(stale6)} zero24={len(zero24)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
