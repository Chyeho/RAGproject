# -*- coding: utf-8 -*-
'''ReAct 工具：查询知识库统计（Agent 的「第二只手」）

为什么需要它：现有 rag_search 只能取文档片段，遇到「知识库里有多少文档」
「各类型分布如何」这类元问题只能靠模型猜。把统计接口包装成工具后，
Agent 可以先查统计再下结论，且 observation 里保留可追溯的数字证据。

工具在 ToolRegistry 的线程池里同步调用，默认实现用 asyncio.run 跑异步查询；
测试通过 stats_getter 注入假数据，全程离线。
'''
import asyncio
from decimal import Decimal

from sqlalchemy import func
from sqlmodel import select

from app.database.db import async_session
from app.models.documents import Document
from app.service.agent.tools.tool_registry import ToolResult
from app.service.cache import stats_cache, stats_cache_enabled

SUPPORTED_METRICS = ("overview", "file_type_distribution")


def _jsonable(value):
    """把 Decimal 等非 JSON 原生类型转成 int / float

    工具结果会进 trace 落盘与 LLM 消息，两者都走 json.dumps；而 SQL 的
    SUM(file_size) 返回 Decimal，不转换会抛
    「Object of type Decimal is not JSON serializable」，整次回答直接失败。
    """
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _format_size(total_size: int) -> str:
    size = float(total_size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


async def _query_stats(metric: str) -> dict:
    """复用统计接口的缓存键，Agent 与前端看到同一份数字"""
    cache_key = "overview" if metric == "overview" else "file-type-distribution"
    if stats_cache_enabled():
        cached = stats_cache.get(cache_key)
        if cached is not None:
            return _jsonable(dict(cached))

    async with async_session() as session:
        if metric == "overview":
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
        else:
            rows = (await session.exec(
                select(Document.file_type, func.count()).group_by(Document.file_type)
            )).all()
            data = {"list": [{"type": t, "count": c} for t, c in rows]}

    if stats_cache_enabled():
        stats_cache.set(cache_key, data)
    return _jsonable(data)


def build_kb_stats_tool(stats_getter=None):
    """构造 kb_stats 工具；stats_getter(metric) -> dict，便于测试注入

    action_input:
        {"metric": "overview" | "file_type_distribution"}
    """
    getter = stats_getter or (lambda metric: asyncio.run(_query_stats(metric)))

    def kb_stats(action_input: dict) -> ToolResult:
        metric = str(action_input.get("metric") or "overview").strip()
        if metric not in SUPPORTED_METRICS:
            return ToolResult({
                "error": "invalid_metric",
                "supported": list(SUPPORTED_METRICS),
            })

        try:
            data = _jsonable(getter(metric))
        except Exception as e:
            return ToolResult({"error": "stats_failed", "metric": metric, "detail": str(e)})

        if metric == "overview":
            evidence = [
                {"label": "文档总数", "text": f"{data.get('totalDocuments', 0)} 篇"},
                {"label": "总大小", "text": _format_size(data.get("totalSize", 0))},
                {"label": "向量化成功", "text": f"{data.get('vectorizeSuccess', 0)} 篇"},
                {"label": "向量化失败", "text": f"{data.get('vectorizeFailed', 0)} 篇"},
            ]
            explanation = (
                f"知识库共 {data.get('totalDocuments', 0)} 篇文档，"
                f"总大小 {_format_size(data.get('totalSize', 0))}，"
                f"向量化成功 {data.get('vectorizeSuccess', 0)} 篇、失败 {data.get('vectorizeFailed', 0)} 篇。"
            )
        else:
            rows = data.get("list") or []
            evidence = [{"label": str(r.get("type")), "text": f"{r.get('count', 0)} 篇"} for r in rows]
            explanation = "文件类型分布：" + "、".join(f"{r.get('type')} {r.get('count', 0)} 篇" for r in rows)

        return ToolResult({
            "metric": metric,
            "result": data,
            "evidence": evidence,
            "explanation": explanation,
        })

    return kb_stats
