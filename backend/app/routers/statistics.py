'''统计路由：SQL 聚合查询 document 表（结果带短 TTL 缓存）

数据变化频率低、查询是聚合，适合短缓存：默认 60 秒，可用 cache_config.yml 或
同名环境变量（ENABLE_STATS_CACHE / STATS_CACHE_TTL_SECONDS）调整。
文档增删、向量化状态变化时会主动清空（见 routers/documents.py），不必等过期。
'''
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.response import ok
from app.database.db import get_session
from app.dependencies import get_current_user
from app.models.documents import Document
from app.models.users import User
from app.service.cache import cache_stats, stats_cache, stats_cache_enabled

router = APIRouter(prefix="/api/statistics", tags=["statistics"])


@router.get("/overview")
async def overview(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """总览统计：文档总数/总大小/向量化成功数/失败数"""
    key = "overview"
    if stats_cache_enabled():
        cached = stats_cache.get(key)
        if cached is not None:
            return ok(cached)

    total = (await session.exec(select(func.count()).select_from(Document))).one()
    total_size = (await session.exec(select(func.coalesce(func.sum(Document.file_size), 0)))).one()
    success = (await session.exec(
        select(func.count()).select_from(Document).where(Document.vectorize_status == "success")
    )).one()
    failed = (await session.exec(
        select(func.count()).select_from(Document).where(Document.vectorize_status == "failed")
    )).one()

    data = {
        "totalDocuments": total,
        "totalSize": total_size,
        "vectorizeSuccess": success,
        "vectorizeFailed": failed,
    }
    if stats_cache_enabled():
        stats_cache.set(key, data)
    return ok(data)


@router.get("/file-type-distribution")
async def file_type_distribution(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """各文件类型文档数量占比"""
    key = "file-type-distribution"
    if stats_cache_enabled():
        cached = stats_cache.get(key)
        if cached is not None:
            return ok(cached)

    rows = (await session.exec(
        select(Document.file_type, func.count()).group_by(Document.file_type)
    )).all()
    data = {"list": [{"type": t, "count": c} for t, c in rows]}
    if stats_cache_enabled():
        stats_cache.set(key, data)
    return ok(data)


@router.get("/daily-trend")
async def daily_trend(
    days: int = 30,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """近 N 天每日入库趋势"""
    normalized_days = max(1, days)
    key = f"daily-trend:{normalized_days}"
    if stats_cache_enabled():
        cached = stats_cache.get(key)
        if cached is not None:
            return ok(cached)

    start = datetime.now() - timedelta(days=normalized_days)
    rows = (await session.exec(
        select(func.date(Document.created_at), func.count())
        .where(Document.created_at >= start)
        .group_by(func.date(Document.created_at))
    )).all()
    data = {"list": [
        {"date": d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d), "count": c}
        for d, c in rows
    ]}
    if stats_cache_enabled():
        stats_cache.set(key, data)
    return ok(data)


@router.get("/vectorization-status")
async def vectorization_status(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """向量化成功/失败计数（环形图）"""
    key = "vectorization-status"
    if stats_cache_enabled():
        cached = stats_cache.get(key)
        if cached is not None:
            return ok(cached)

    success = (await session.exec(
        select(func.count()).select_from(Document).where(Document.vectorize_status == "success")
    )).one()
    failed = (await session.exec(
        select(func.count()).select_from(Document).where(Document.vectorize_status == "failed")
    )).one()

    data = {"success": success, "failed": failed}
    if stats_cache_enabled():
        stats_cache.set(key, data)
    return ok(data)


@router.get("/cache")
async def cache_metrics(current_user: User = Depends(get_current_user)):
    """缓存运行指标（命中率/条目数），供统计页展示

    注意：本接口**不走**统计缓存——它本身就是缓存状态的观测入口，
    缓存了就会变成"看缓存的状态还得等缓存过期"。
    命中率是进程内累计值，服务重启后归零。
    """
    return ok(cache_stats())
