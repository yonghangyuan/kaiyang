"""事件 / 情报条目的数据访问（S2 repository）。

边界约定：
- 只做查询与取数，不做 HTTP 格式化、不做业务编排；
- 自己管理 session（API 层不再 import async_session）；
- 返回值保持 ORM 对象/元组，格式化留给 API 层，避免 repo 与接口耦合。

2026-11-25 从 api/events.py 抽出；顺带修正 count 忽略过滤条件的问题。
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from sqlalchemy import func, select

from ...db import async_session
from ...models import Event, IntelItem, Source


@asynccontextmanager
async def _session():
    async with async_session() as db:
        yield db


async def list_intel(
    limit: int,
    offset: int = 0,
    source_id: str | None = None,
    country_code: str | None = None,
) -> tuple[int, list[IntelItem]]:
    """分页列出情报条目，返回 (过滤后的总数, 条目列表)。"""
    async with _session() as db:
        conditions = []
        if source_id:
            conditions.append(IntelItem.source_id == source_id)
        if country_code:
            conditions.append(IntelItem.country_code == country_code)

        q = select(IntelItem)
        count_q = select(func.count(IntelItem.id))
        for c in conditions:
            q = q.where(c)
            count_q = count_q.where(c)
        q = q.order_by(IntelItem.published_at.desc()).offset(offset).limit(limit)

        result = await db.execute(q)
        items = list(result.scalars().all())
        total = await db.scalar(count_q) or 0
        return int(total), items


async def latest_rows(per_source: int = 6) -> list[tuple[IntelItem, str]]:
    """Ticker 候选池：每源取最新 per_source 条（窗口函数），过滤 analysis 源。

    轮转/去重属于展示策略，留在 API 层。
    """
    rn = (
        select(
            IntelItem.id.label("iid"),
            func.row_number()
            .over(
                partition_by=IntelItem.source_id,
                order_by=IntelItem.published_at.desc(),
            )
            .label("rn"),
        )
        .where(IntelItem.published_at.isnot(None))
        .subquery()
    )

    async with _session() as db:
        result = await db.execute(
            select(IntelItem, Source.name)
            .join(rn, IntelItem.id == rn.c.iid)
            .join(Source, IntelItem.source_id == Source.id)
            .where(
                rn.c.rn <= per_source,
                ~Source.type.in_(("analysis",)),
            )
            .order_by(IntelItem.published_at.desc())
        )
        return [(it, src_name) for it, src_name in result.all()]


async def search_intel(keyword: str, limit: int = 20) -> list[IntelItem]:
    """标题/正文 LIKE 搜索（FTS5 升级前的简单实现）。"""
    async with _session() as db:
        result = await db.execute(
            select(IntelItem)
            .where(
                (IntelItem.title.contains(keyword))
                | (IntelItem.content.contains(keyword))
            )
            .order_by(IntelItem.published_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())


async def list_events(
    limit: int = 20,
    event_type: str | None = None,
    country_code: str | None = None,
    min_severity: int = 0,
) -> list[Event]:
    async with _session() as db:
        q = select(Event)
        if event_type:
            q = q.where(Event.event_type == event_type)
        if country_code:
            q = q.where(Event.country_code == country_code)
        if min_severity > 0:
            q = q.where(Event.severity >= min_severity)
        q = q.order_by(Event.time_start.desc()).limit(limit)
        result = await db.execute(q)
        return list(result.scalars().all())


async def feed(
    limit: int = 30,
    offset: int = 0,
    country: str | None = None,
    source_type: str | None = None,
) -> tuple[int, list[IntelItem]]:
    """LIVE 标签实时情报流，返回 (过滤后总数, 条目)。"""
    async with _session() as db:
        conditions = []
        if country:
            conditions.append(IntelItem.country_code == country)
        if source_type:
            conditions.append(
                IntelItem.source_id.in_(select(Source.id).where(Source.type == source_type))
            )

        q = select(IntelItem)
        count_q = select(func.count(IntelItem.id))
        for c in conditions:
            q = q.where(c)
            count_q = count_q.where(c)
        q = q.order_by(IntelItem.published_at.desc()).offset(offset).limit(limit)

        result = await db.execute(q)
        items = list(result.scalars().all())
        total = await db.scalar(count_q) or 0
        return int(total), items


async def get_event(event_id: str) -> Event | None:
    async with _session() as db:
        result = await db.execute(select(Event).where(Event.id == event_id))
        return result.scalar_one_or_none()


async def items_by_ids(ids: list[str]) -> list[IntelItem]:
    if not ids:
        return []
    async with _session() as db:
        result = await db.execute(select(IntelItem).where(IntelItem.id.in_(ids)))
        return list(result.scalars().all())
