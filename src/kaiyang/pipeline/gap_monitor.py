"""开阳 W2 — 数据缺口监控。

问题：机器关机/休眠造成的采集空窗，过去只能在简报里表现为"窗口内 0 条"
（看起来像链路故障），无法区分"没数据"和"没开机"。本模块把抓取时间轴
被切成小时桶，检测 >N 小时的断档，落盘 reports/gaps.jsonl，供简报与告警使用。
"""

from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from pathlib import Path

UTC = _dt.timezone.utc
DEFAULT_THRESHOLD_HOURS = 3.0
DEFAULT_DAYS = 7


def _as_dt(value: str) -> _dt.datetime:
    return _dt.datetime.fromisoformat(value).replace(tzinfo=UTC)


def find_gaps(
    db_path: str | Path,
    days: int = DEFAULT_DAYS,
    threshold_hours: float = DEFAULT_THRESHOLD_HOURS,
    now: _dt.datetime | None = None,
) -> list[dict]:
    """返回抓取时间轴上的断档列表（按时间升序）。

    以小时为桶：正常采集时每小时都有桶，相邻桶间隔 > threshold 即视为缺口；
    末尾桶到 now 的间隔超阈值则标记 ongoing=True。
    """
    now = now or _dt.datetime.now(UTC)
    since = now - _dt.timedelta(days=days)

    con = sqlite3.connect(str(db_path), timeout=15)
    try:
        rows = con.execute(
            "SELECT strftime('%Y-%m-%d %H:00:00', fetched_at) AS bucket, COUNT(*) "
            "FROM intel_items WHERE fetched_at >= ? "
            "GROUP BY bucket ORDER BY bucket",
            (since.strftime("%Y-%m-%d %H:%M:%S"),),
        ).fetchall()
    finally:
        con.close()

    gaps: list[dict] = []
    prev: tuple[_dt.datetime, int] | None = None
    for bucket, count in rows:
        if not bucket:
            continue
        t = _as_dt(bucket)
        if prev is not None:
            gap_h = (t - prev[0]).total_seconds() / 3600.0
            if gap_h > threshold_hours:
                gaps.append({
                    "start": prev[0].isoformat(),
                    "end": t.isoformat(),
                    "hours": round(gap_h, 1),
                    "items_before": prev[1],
                    "items_after": count,
                    "ongoing": False,
                })
        prev = (t, count)

    if prev is not None:
        gap_h = (now - prev[0]).total_seconds() / 3600.0
        if gap_h > threshold_hours:
            gaps.append({
                "start": prev[0].isoformat(),
                "end": now.isoformat(),
                "hours": round(gap_h, 1),
                "items_before": prev[1],
                "items_after": 0,
                "ongoing": True,
            })
    return gaps


def record_gaps(gaps: list[dict], path: str | Path) -> int:
    """追加新缺口到 jsonl（按 start+end 去重），返回新增条数。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    seen: set[tuple[str, str]] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                seen.add((rec.get("start", ""), rec.get("end", "")))
            except (ValueError, AttributeError):
                continue

    added = 0
    detected_at = _dt.datetime.now(UTC).isoformat()
    with path.open("a", encoding="utf-8") as fh:
        for gap in gaps:
            key = (gap.get("start", ""), gap.get("end", ""))
            if key in seen:
                continue
            rec = dict(gap)
            rec["detected_at"] = detected_at
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            seen.add(key)
            added += 1
    return added


def recent_gaps(path: str | Path, hours: int = 72, now: _dt.datetime | None = None) -> list[dict]:
    """读取近 N 小时内结束/持续中的缺口记录。"""
    now = now or _dt.datetime.now(UTC)
    since = now - _dt.timedelta(hours=hours)
    path = Path(path)
    if not path.exists():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
            end = _as_dt(rec["end"])
        except (ValueError, KeyError, TypeError):
            continue
        if end >= since:
            out.append(rec)
    out.sort(key=lambda r: r.get("end", ""))
    return out
