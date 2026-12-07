#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W2 — 数据缺口后的"追平"动作。

检测近 24h 的缺口记录；若当前已恢复但有缺口、且最近取数已滞后 >1h，
调用生产服务的 POST /api/sources/fetch 触发一次全量抓取，并在 gaps.jsonl
追加一条 kind=resume 记录（同一缺口只触发一次）。

说明：RSS/HTML 源没有通用历史接口，无法真正"补过去"；这里做的是
"发现恢复后立刻追平"，历史数据只能靠源自身保留。报告里如实标注。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaiyang.pipeline.gap_monitor import recent_gaps  # noqa: E402

DB = ROOT / "kaiyang.db"
GAPS = ROOT / "reports" / "gaps.jsonl"
BASE = "http://127.0.0.1:8721"
UTC = timezone.utc


def _last_fetch_age_hours() -> float | None:
    import sqlite3
    if not DB.exists():
        return None
    con = sqlite3.connect(str(DB), timeout=10)
    try:
        v = con.execute("SELECT MAX(fetched_at) FROM intel_items").fetchone()[0]
    finally:
        con.close()
    if not v:
        return None
    t = datetime.fromisoformat(str(v)).replace(tzinfo=UTC)
    return (datetime.now(UTC) - t).total_seconds() / 3600.0


def main() -> int:
    ap = argparse.ArgumentParser(description="缺口恢复后的追平")
    ap.add_argument("--min-age-hours", type=float, default=1.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    gaps = recent_gaps(GAPS, hours=24)
    if not gaps:
        print("[resume] 近24h 无缺口，跳过")
        return 0
    latest = gaps[-1]
    age = _last_fetch_age_hours()
    if age is None or age < args.min_age_hours:
        print(f"[resume] 最近取数 {age and round(age, 1)}h 前，暂不追平")
        return 0

    resumes: dict[tuple, dict] = {}
    if GAPS.exists():
        for line in GAPS.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                if rec.get("kind") == "resume":
                    resumes[(rec.get("gap_start"), rec.get("gap_end"))] = rec
            except (ValueError, TypeError):
                continue
    key = (latest.get("start"), latest.get("end"))
    prev = resumes.get(key)
    if prev:
        if prev.get("ok"):
            print(f"[resume] 该缺口已追平过: {key[0]} → {key[1]}")
            return 0
        try:
            t = datetime.fromisoformat(prev.get("triggered_at", "")).replace(tzinfo=UTC)
            if (datetime.now(UTC) - t).total_seconds() < 600:
                print("[resume] 10 分钟内已尝试过，等待服务端抓取完成")
                return 0
        except (ValueError, TypeError):
            pass

    if args.dry_run:
        print(f"[resume] dry-run: 将触发 fetch（缺口 {key[0]} → {key[1]}，取数滞后 {age:.1f}h）")
        return 0

    try:
        import httpx
        r = httpx.post(f"{BASE}/api/sources/fetch", timeout=300)
        ok = r.status_code == 200 and r.json().get("ok")
        stats = r.json().get("stats") if r.status_code == 200 else {"error": r.text[:200]}
    except Exception as e:  # 客户端超时不代表服务端没在抓：查状态接口
        detail = str(e)[:120]
        running = False
        try:
            import httpx
            s = httpx.get(f"{BASE}/api/sources/fetch/status", timeout=15)
            running = bool(s.status_code == 200 and s.json().get("running"))
        except Exception:
            pass
        if running:
            ok, stats = True, {"triggered": True, "note": f"client timeout; fetch in progress ({detail})"}
        else:
            print(f"[resume] 触发失败: {detail}")
            return 1

    GAPS.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "kind": "resume",
        "gap_start": key[0],
        "gap_end": key[1],
        "triggered_at": datetime.now(UTC).isoformat(),
        "fetch_age_hours": round(age, 1),
        "ok": bool(ok),
        "stats": stats,
    }
    with GAPS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"[resume] 追平触发 ok={ok} stats={stats}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
