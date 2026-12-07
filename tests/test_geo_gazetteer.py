"""W4 地理 / 分类回归测试。"""

from __future__ import annotations

from kaiyang.pipeline.city_gazetteer import find_place
from kaiyang.pipeline.event_classifier import classify_event


def test_find_place_city_and_strait():
    r = find_place("伊朗首都德黑兰爆发抗议")
    assert r and r[0] == "德黑兰" and r[3] == "IR" and r[4] == "city"
    assert round(r[1], 2) == 35.69

    s = find_place("Strait of Hormuz closed after tanker blast")
    assert s and s[0] == "Strait of Hormuz" and s[4] == "strait"

    assert find_place("今日无地名") is None


def test_find_place_prefers_earlier_occurrence():
    # 德黑兰先出现，即便同时出现特拉维夫，也应落到德黑兰
    r = find_place("德黑兰与特拉维夫互相指责")
    assert r and r[0] == "德黑兰"


def test_industrial_accident_is_disaster():
    assert classify_event("江西萍乡一烟花爆竹厂发生爆炸") == "disaster"
    assert classify_event("某地化工厂发生爆炸") == "disaster"
    assert classify_event("M5.3 earthquake - 29 km WSW of Nanwalek, Alaska") == "disaster"


def test_military_attack_still_conflict():
    assert classify_event("俄军对基辅发动导弹袭击") == "conflict"
