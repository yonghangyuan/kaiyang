"""S2 repository 合同测试 — events / intel 数据访问。

约束：由 conftest.py 先把库指向临时 sqlite，这里只验证 repo 行为。
"""

from __future__ import annotations

import asyncio

import pytest

from kaiyang.db import Base, async_session, engine
from kaiyang.models import Event, IntelItem, Source, _new_id, _utcnow
from kaiyang.storage.repos import events as repo


@pytest.fixture(scope="function")
def setup_db():
    async def _setup():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_setup())
    yield
    async def _teardown():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    asyncio.run(_teardown())


async def _seed() -> dict:
    async with async_session() as db:
        s1 = Source(id=_new_id("SRC"), name="srcA", url="http://a", type="rss", status="active")
        s2 = Source(id=_new_id("SRC"), name="srcB", url="http://b", type="rss", status="active")
        db.add_all([s1, s2])
        await db.flush()

        i1 = IntelItem(
            id=_new_id("IT"), source_id=s1.id, title="alpha quake", content="quake hit",
            url="http://1", country_code="CN", published_at=_utcnow(), fetched_at=_utcnow(),
        )
        i2 = IntelItem(
            id=_new_id("IT"), source_id=s2.id, title="beta storm", content="storm hit",
            url="http://2", country_code="US", published_at=_utcnow(), fetched_at=_utcnow(),
        )
        db.add_all([i1, i2])
        await db.flush()

        ev = Event(
            id=_new_id("EV"), title="event one", event_type="conflict", severity=5,
            country_code="CN", time_start=_utcnow(), source_items=[i1.id],
        )
        db.add(ev)
        await db.commit()
        return {"s1": s1.id, "s2": s2.id, "i1": i1.id, "i2": i2.id, "ev": ev.id}


@pytest.mark.asyncio
async def test_list_intel_pagination_and_filters(setup_db):
    ids = await _seed()
    total, items = await repo.list_intel(limit=10)
    assert total == 2 and len(items) == 2

    total_src, items_src = await repo.list_intel(limit=10, source_id=ids["s1"])
    assert total_src == 1 and items_src[0].id == ids["i1"]

    total_cn, _ = await repo.list_intel(limit=10, country_code="CN")
    assert total_cn == 1

    total_empty, items_empty = await repo.list_intel(limit=10, offset=5)
    assert total_empty == 2 and items_empty == []


@pytest.mark.asyncio
async def test_latest_rows_per_source(setup_db):
    await _seed()
    rows = await repo.latest_rows(per_source=1)
    assert len(rows) == 2
    assert {src for _, src in rows} == {"srcA", "srcB"}


@pytest.mark.asyncio
async def test_search_intel(setup_db):
    await _seed()
    hits = await repo.search_intel("quake", limit=10)
    assert len(hits) == 1 and "quake" in hits[0].title

    none = await repo.search_intel("no-such-word", limit=10)
    assert none == []


@pytest.mark.asyncio
async def test_list_events_filters(setup_db):
    await _seed()
    assert len(await repo.list_events()) == 1
    assert len(await repo.list_events(event_type="conflict")) == 1
    assert len(await repo.list_events(event_type="energy")) == 0
    assert len(await repo.list_events(min_severity=6)) == 0
    assert len(await repo.list_events(min_severity=5)) == 1


@pytest.mark.asyncio
async def test_feed_total_respects_filters(setup_db):
    await _seed()
    total, items = await repo.feed(limit=1)
    assert total == 2 and len(items) == 1

    total_cn, items_cn = await repo.feed(limit=10, country="CN")
    assert total_cn == 1 and items_cn[0].country_code == "CN"

    total_rss, _ = await repo.feed(limit=10, source_type="rss")
    assert total_rss == 2


@pytest.mark.asyncio
async def test_get_event_and_items(setup_db):
    ids = await _seed()
    ev = await repo.get_event(ids["ev"])
    assert ev is not None and ev.title == "event one"

    items = await repo.items_by_ids(list(ev.source_items or []))
    assert len(items) == 1 and items[0].id == ids["i1"]

    assert await repo.get_event("EV-not-exist") is None
    assert await repo.items_by_ids([]) == []
