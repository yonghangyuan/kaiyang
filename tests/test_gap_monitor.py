"""W2 gap_monitor 单元测试。"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3

from kaiyang.pipeline.gap_monitor import find_gaps, recent_gaps, record_gaps

UTC = dt.timezone.utc


def _db(tmp_path):
    path = tmp_path / "gaps.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE intel_items (id TEXT, fetched_at TEXT)")
    return path, con


def _seed(con, stamps):
    con.executemany("INSERT INTO intel_items VALUES (?, ?)", [(f"i{n}", ts) for n, ts in enumerate(stamps)])
    con.commit()


def test_find_gaps_detects_multi_hour_break(tmp_path):
    path, con = _db(tmp_path)
    _seed(con, [
        "2026-12-01 10:05:00", "2026-12-01 10:40:00",
        "2026-12-01 11:10:00",
        # 11:10 → 16:20 断档
        "2026-12-01 16:20:00", "2026-12-01 16:50:00",
    ])
    con.close()
    now = dt.datetime(2026, 12, 1, 17, 10, tzinfo=UTC)
    gaps = find_gaps(path, days=7, threshold_hours=3, now=now)
    assert len(gaps) == 1
    assert gaps[0]["hours"] == 5.0
    assert gaps[0]["start"].startswith("2026-12-01T11:00")
    assert gaps[0]["end"].startswith("2026-12-01T16:00")
    assert gaps[0]["ongoing"] is False


def test_find_gaps_flags_ongoing(tmp_path):
    path, con = _db(tmp_path)
    _seed(con, ["2026-12-01 08:05:00", "2026-12-01 08:45:00"])
    con.close()
    now = dt.datetime(2026, 12, 1, 13, 0, tzinfo=UTC)
    gaps = find_gaps(path, days=7, threshold_hours=3, now=now)
    assert len(gaps) == 1 and gaps[0]["ongoing"] is True
    assert gaps[0]["hours"] >= 4


def test_record_and_recent_dedupe(tmp_path):
    log = tmp_path / "gaps.jsonl"
    gaps = [{"start": "2026-12-01T11:00:00+00:00", "end": "2026-12-01T16:00:00+00:00",
             "hours": 5.0, "ongoing": False}]
    assert record_gaps(gaps, log) == 1
    assert record_gaps(gaps, log) == 0  # 去重
    now = dt.datetime(2026, 12, 1, 17, 0, tzinfo=UTC)
    recent = recent_gaps(log, hours=72, now=now)
    assert len(recent) == 1 and recent[0]["hours"] == 5.0
    assert recent_gaps(log, hours=0.5, now=now) == []
    assert json.loads(log.read_text(encoding="utf-8").strip())["detected_at"]
