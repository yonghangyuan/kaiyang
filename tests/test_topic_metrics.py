"""W3 topic_metrics 单元测试（最小 schema，避免依赖完整 ORM 建表）。"""

from __future__ import annotations

import datetime as dt
import sqlite3

from kaiyang.pipeline.topic_metrics import evaluate_thresholds, mei_yi_metrics

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def _db(tmp_path):
    path = tmp_path / "topic.db"
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE intel_items(id TEXT,title TEXT,content TEXT,country_code TEXT,fetched_at TEXT,published_at TEXT);
    CREATE TABLE events(id TEXT,title TEXT,event_type TEXT,severity INT,time_start TEXT,country_code TEXT);
    CREATE TABLE issues(id TEXT,title TEXT,created_at TEXT);
    CREATE TABLE issue_events(id INTEGER PRIMARY KEY,issue_id TEXT,event_id TEXT,relation TEXT);
    CREATE TABLE issue_findings(id TEXT,issue_id TEXT,status TEXT,created_at TEXT);
    """)
    return path, con


def _seed(con):
    def ts(hours_ago):
        return (NOW - dt.timedelta(hours=hours_ago)).strftime("%Y-%m-%d %H:%M:%S")

    con.executemany("INSERT INTO intel_items VALUES (?,?,?,?,?,?)", [
        ("i1", "霍尔木兹海峡油轮爆炸", "", "IR", ts(1), ts(1)),
        ("i2", "伊朗称霍尔木兹继续关闭", "", "IR", ts(2), ts(2)),
        ("i3", "里亚尔汇率跌至历史低点", "", "IR", ts(3), ts(3)),
        ("i4", "无关新闻", "", "US", ts(1), ts(1)),
        ("i5", "十天前的霍尔木兹旧闻", "", "IR", ts(240), ts(240)),
    ])
    con.executemany("INSERT INTO events VALUES (?,?,?,?,?,?)", [
        ("e1", "两艘油轮在霍尔木兹触雷爆炸", "shipping", 5, ts(5), "IR"),
        ("e2", "第三艘油轮遇袭起火", "shipping", 5, ts(10), "IR"),
        ("e3", "油轮爆炸致瘫", "shipping", 5, ts(20), "IR"),
        ("e4", "伊朗袭击巴林美军基地", "conflict", 6, ts(8), "IR"),
        ("e5", "美军基地雷达遭袭", "conflict", 6, ts(30), "IR"),
        ("e6", "无关事件", "other", 1, ts(2), "US"),
    ])
    con.execute("INSERT INTO issues VALUES ('IS-1','美伊冲突长期追踪',?)", (ts(100),))
    con.executemany("INSERT INTO issue_events(issue_id,event_id,relation) VALUES (?,?,?)", [
        ("IS-1", "e1", "trigger"), ("IS-1", "e4", "core"), ("IS-1", "e3", "consequence"),
    ])
    con.executemany("INSERT INTO issue_findings VALUES (?,?,?,?)", [
        ("f1", "IS-1", "pending", ts(1)), ("f2", "IS-1", "pending", ts(2)),
        ("f3", "IS-1", "approved", ts(3)),
    ])
    con.commit()


def test_metrics_counts(tmp_path):
    path, con = _db(tmp_path)
    _seed(con)
    con.close()
    m = mei_yi_metrics(path, days=7, now=NOW)
    assert m["items_total_24h"] == 4
    assert m["hormuz_mentions_24h"] == 2
    assert m["hormuz_mentions_7d"] == 2  # 240h 前的不计入
    assert m["rial_mentions_24h"] == 1
    assert m["tanker_incidents_7d"] == 3
    assert m["base_attacks_7d"] == 2
    assert m["chain_nodes"] == 3
    assert m["chain_by_relation"] == {"trigger": 1, "core": 1, "consequence": 1}
    assert m["pending_findings"] == 2
    assert m["issue"]["id"] == "IS-1"


def test_thresholds(tmp_path):
    path, con = _db(tmp_path)
    _seed(con)
    con.close()
    alerts = evaluate_thresholds(mei_yi_metrics(path, days=7, now=NOW))
    kinds = {a["kind"] for a in alerts}
    assert "topic_tanker" in kinds and "topic_base_attack" in kinds
    assert "topic_backlog" not in kinds  # pending=2 < 10
