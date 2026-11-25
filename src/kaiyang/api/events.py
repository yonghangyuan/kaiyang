"""开阳 (Kaiyang) — 事件 & 情报 API（S2：数据访问走 storage.repos）。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ..storage.repos import events as repo
from .services import pipeline_service

router = APIRouter(prefix="/api", tags=["events"])


@router.get("/intel")
async def list_intel(
    limit: int = Query(20, ge=1, le=100),
    offset: int = 0,
    source_id: str | None = None,
    country_code: str | None = None,
):
    """列出原始情报条目。"""
    total, items = await repo.list_intel(
        limit=limit, offset=offset, source_id=source_id, country_code=country_code
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "id": i.id,
                "title": i.title,
                "url": i.url,
                "published_at": i.published_at.isoformat() if i.published_at else None,
                "source_id": i.source_id,
                "country_code": i.country_code,
                "lat": i.lat,
                "lng": i.lng,
            }
            for i in items
        ],
    }


@router.get("/intel/latest")
async def latest_intel(
    limit: int = Query(30, ge=1, le=100),
    per_source: int = Query(6, ge=1, le=20),
):
    """Ticker 专用：最新情报流，按源轮换取样（防单源刷屏）。

    与 /api/intel 的区别：
    - 带信源名与语言，过滤分析报告类静态条目（简报不是新闻）
    - 均衡策略：先按发布时间倒序取每源头部 per_source 条，再逐源轮流
      交错输出（A1→B1→C1→A2→B2…）——任何一段滚动都不会被单一高产源
      （如 TASS）霸屏，中文低产源获得等量露出位。
    """
    rows = await repo.latest_rows(per_source)

    # 按源分桶（保持时间倒序，每桶已 ≤ per_source）
    # 指纹去重（2026-09-02）: 库里历史遗留的同指纹条目在展示层过滤——
    # 入库去重门只对新条目生效, 老重复用 raw_data.fp 现场归并
    by_source: dict[str, list] = {}
    seen_fp: set[str] = set()
    for it, src_name in rows:
        fp = ((it.raw_data or {}).get("fp") if isinstance(it.raw_data, dict) else None)
        if fp:
            if fp in seen_fp:
                continue
            seen_fp.add(fp)
        by_source.setdefault(src_name, []).append((it, src_name))

    # 轮转交错: 每轮从各源各取一条（桶序按各源最新条目时间排）
    sources = sorted(by_source, key=lambda s: by_source[s][0][0].published_at, reverse=True)
    mixed: list = []
    round_idx = 0
    while len(mixed) < limit:
        took_any = False
        for s in sources:
            if round_idx < len(by_source[s]) and len(mixed) < limit:
                mixed.append(by_source[s][round_idx])
                took_any = True
        if not took_any:
            break
        round_idx += 1

    return {
        "count": len(mixed),
        "items": [
            {
                "id": it.id,
                "title": it.title,
                "url": it.url,
                "published_at": it.published_at.isoformat() if it.published_at else None,
                "source": src_name,
                "country_code": it.country_code,
                "language": it.language,
            }
            for it, src_name in mixed
        ],
    }


class IntelSearchRequest(BaseModel):
    keyword: str = ""
    limit: int = 20


@router.post("/intel/search")
async def search_intel(req: IntelSearchRequest):
    """关键词搜索情报条目（简单 SQL LIKE，Phase 2 升级 FTS5）。"""
    items = await repo.search_intel(req.keyword, req.limit)
    return {
        "keyword": req.keyword,
        "count": len(items),
        "items": [
            {"id": i.id, "title": i.title, "url": i.url,
             "published_at": i.published_at.isoformat() if i.published_at else None}
            for i in items
        ],
    }


@router.get("/events")
async def list_events(
    limit: int = Query(20, ge=1, le=100),
    event_type: str | None = None,
    country_code: str | None = None,
    min_severity: int = 0,
):
    """列出事件。"""
    events = await repo.list_events(
        limit=limit, event_type=event_type, country_code=country_code, min_severity=min_severity
    )
    return {
        "count": len(events),
        "events": [
            {
                "id": e.id,
                "title": e.title,
                "event_type": e.event_type,
                "country_code": e.country_code,
                "lat": e.lat,
                "lng": e.lng,
                "severity": e.severity,
                "confidence": e.confidence,
                "source_count": len(e.source_items or []),
                "time_start": e.time_start.isoformat() if e.time_start else None,
            }
            for e in events
        ],
    }


@router.post("/events/aggregate")
async def trigger_aggregation(limit: int = 200):
    """手动触发事件聚合。"""
    result = await pipeline_service.trigger_aggregate(limit)
    return {"ok": True, "result": result}


@router.get("/feed")
async def intel_feed(
    limit: int = 30, offset: int = 0,
    country: str | None = None, source_type: str | None = None,
):
    """实时情报流——LIVE 标签默认视图。"""
    total, items = await repo.feed(
        limit=limit, offset=offset, country=country, source_type=source_type
    )
    return {
        "total": total, "limit": limit, "offset": offset,
        "items": [
            {
                "id": i.id, "title": i.title, "url": i.url,
                "published_at": i.published_at.isoformat() if i.published_at else "",
                "country_code": i.country_code,
                "source_id": i.source_id, "language": i.language,
                "lat": i.lat, "lng": i.lng,
                "raw_data": i.raw_data,
            }
            for i in items
        ],
    }


@router.get("/events/{event_id}/items")
async def get_event_items(event_id: str):
    """获取事件关联的原始情报条目。"""
    event = await repo.get_event(event_id)
    if not event:
        raise HTTPException(404, f"Event {event_id} not found")

    items = await repo.items_by_ids(list(event.source_items or []))
    return {
        "event_id": event_id,
        "event_title": event.title,
        "importance": event.severity,
        "item_count": len(items),
        "items": [
            {
                "id": item.id, "title": item.title, "url": item.url,
                "source_id": item.source_id,
                "published_at": item.published_at.isoformat() if item.published_at else None,
            }
            for item in items
        ],
    }


@router.post("/events/rescore")
async def trigger_rescore():
    """重新计算所有事件的重要性评分。"""
    from ..pipeline.scoring import rescore_all_events
    result = await rescore_all_events()
    return {"ok": True, "result": result}
