"""W2 alerting 单元测试。"""

from __future__ import annotations

import datetime as dt
import sqlite3

from kaiyang.pipeline.alerting import record_alerts, recent_alerts, scan, worst_severity

UTC = dt.timezone.utc


def _db(tmp_path, latest):
    path = tmp_path / "a.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE intel_items (id TEXT, fetched_at TEXT)")
    con.execute("INSERT INTO intel_items VALUES ('x', ?)", (latest,))
    con.commit()
    con.close()
    return path


def test_scan_flags_fetch_stall_and_brief_missing(tmp_path):
    now = dt.datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    db = _db(tmp_path, "2026-12-07 04:00:00")  # 8h ago
    briefs = tmp_path / "briefs"
    briefs.mkdir()
    alerts = scan(db, briefs, now=now, service_ok=True)
    kinds = {a["kind"] for a in alerts}
    assert "fetch_stall" in kinds
    assert "data_gap" in kinds
    assert "brief_missing" in kinds
    assert worst_severity(alerts) == "critical"


def test_scan_no_alert_when_fresh_and_brief_exists(tmp_path):
    now = dt.datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    db = _db(tmp_path, "2026-12-07 11:30:00")
    briefs = tmp_path / "briefs"
    briefs.mkdir()
    (briefs / "2026-12-07.md").write_text("# brief", encoding="utf-8")
    assert scan(db, briefs, now=now, service_ok=True) == []


def test_record_dedupe_and_recent(tmp_path):
    path = tmp_path / "alerts.jsonl"
    now = dt.datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    alerts = [{"kind": "service_down", "severity": "critical", "message": "down"}]
    assert record_alerts(alerts, path, now=now) == 1
    assert record_alerts(alerts, path, now=now) == 0
    recent = recent_alerts(path, hours=24, now=now)
    assert len(recent) == 1 and recent[0]["kind"] == "service_down"
    assert recent_alerts(path, hours=1, now=now + dt.timedelta(hours=2)) == []
