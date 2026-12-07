"""开阳 W2 — 失败告警（本地可验证版）。

职责：把"服务挂 / 数据断档 / 简报缺失 / 取数滞后"变成结构化告警，
落盘 reports/alerts.jsonl，并供 brief 展示。远程推送（邮件/QQ）等通道
配好后再接；当前不假装能推到手机。
"""

from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from pathlib import Path

UTC = _dt.timezone.utc
SEVERITY_ORDER = {"info": 1, "warn": 2, "critical": 3}


def _age_hours(value: str | None, now: _dt.datetime) -> float | None:
    if not value:
        return None
    try:
        t = _dt.datetime.fromisoformat(str(value)).replace(tzinfo=UTC)
    except ValueError:
        return None
    return (now - t).total_seconds() / 3600.0


def scan(
    db_path: str | Path,
    brief_dir: str | Path,
    now: _dt.datetime | None = None,
    service_ok: bool | None = None,
    gap_threshold_hours: float = 3.0,
    fetch_lag_hours: float = 2.0,
    brief_hour: int = 7,
) -> list[dict]:
    """返回告警列表（不写盘）。service_ok=None 表示不检查服务。"""
    now = now or _dt.datetime.now(UTC)
    alerts: list[dict] = []

    if service_ok is False:
        alerts.append({"kind": "service_down", "severity": "critical",
                       "message": "服务 8721 健康检查失败"})

    db = Path(db_path)
    latest = None
    if db.exists():
        con = sqlite3.connect(str(db), timeout=10)
        try:
            latest = con.execute("SELECT MAX(fetched_at) FROM intel_items").fetchone()[0]
        finally:
            con.close()
    else:
        alerts.append({"kind": "db_missing", "severity": "critical", "message": f"数据库不存在: {db}"})

    lag = _age_hours(latest, now)
    if lag is not None and lag > fetch_lag_hours:
        alerts.append({"kind": "fetch_stall", "severity": "warn" if lag <= 12 else "critical",
                       "message": f"最近取数已 {lag:.1f}h 未更新（阈值 {fetch_lag_hours}h）",
                       "hours": round(lag, 1)})

    if lag is not None and lag > gap_threshold_hours:
        alerts.append({"kind": "data_gap", "severity": "critical",
                       "message": f"数据断档 {lag:.1f}h（阈值 {gap_threshold_hours}h）",
                       "hours": round(lag, 1)})

    # 今日简报：07:00 之后仍缺失才算异常（凌晨不报）
    today = now.astimezone(_dt.timezone(_dt.timedelta(hours=8))).strftime("%Y-%m-%d")
    brief = Path(brief_dir) / f"{today}.md"
    cst_now = now.astimezone(_dt.timezone(_dt.timedelta(hours=8)))
    if cst_now.hour >= brief_hour and not brief.exists():
        alerts.append({"kind": "brief_missing", "severity": "warn",
                       "message": f"今日简报缺失（{today}.md），07:00 任务可能未跑"})

    return alerts


def record_alerts(alerts: list[dict], path: str | Path, now: _dt.datetime | None = None) -> int:
    """按 kind+message+日期 去重追加，返回新增条数。"""
    if not alerts:
        return 0
    now = now or _dt.datetime.now(UTC)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    day = now.strftime("%Y-%m-%d")
    seen: set[tuple[str, str, str]] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                seen.add((rec.get("kind", ""), rec.get("message", ""), rec.get("day", "")))
            except (ValueError, AttributeError):
                continue

    added = 0
    with path.open("a", encoding="utf-8") as fh:
        for alert in alerts:
            key = (alert.get("kind", ""), alert.get("message", ""), day)
            if key in seen:
                continue
            rec = dict(alert)
            rec["detected_at"] = now.isoformat()
            rec["day"] = day
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            seen.add(key)
            added += 1
    return added


def recent_alerts(path: str | Path, hours: int = 24, now: _dt.datetime | None = None) -> list[dict]:
    now = now or _dt.datetime.now(UTC)
    since = now - _dt.timedelta(hours=hours)
    path = Path(path)
    if not path.exists():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
            t = _dt.datetime.fromisoformat(rec["detected_at"])
            if t.tzinfo is None:
                t = t.replace(tzinfo=UTC)
        except (ValueError, KeyError, TypeError):
            continue
        if t >= since:
            out.append(rec)
    out.sort(key=lambda r: r.get("detected_at", ""))
    return out


def worst_severity(alerts: list[dict]) -> str:
    if not alerts:
        return "ok"
    return max(alerts, key=lambda a: SEVERITY_ORDER.get(a.get("severity", "info"), 0)).get("severity", "info")
