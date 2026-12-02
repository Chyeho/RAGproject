'''调试接口：链路追踪（列表 + 单条回放），默认关闭，受 ENABLE_TRACE_API 控制

为什么加管理员鉴权：trace 里含用户提问原文与命中文档片段，属于运营数据，
不应让普通账号看到。前端「链路追踪」页也只对 admin 开放。
'''
from fastapi import APIRouter, Depends

from app.core.response import err, ok
from app.dependencies import require_admin
from app.models.users import User
from app.service.agent.tools.tool_descriptors import list_tool_descriptors
from app.service.observability import get_trace, list_traces
from app.utils.config_handler import hybrid_conf

router = APIRouter(prefix="/api/debug", tags=["debug"])


def _trace_enabled() -> bool:
    return bool(hybrid_conf.get("ENABLE_TRACE_API", False))


@router.get("/traces")
async def list_trace_records(
    page: int = 1,
    size: int = 20,
    q: str = "",
    route: str = "",
    current_user: User = Depends(require_admin),
):
    '''trace 列表（倒序，仅轻量字段；详情走 /api/debug/trace/{trace_id}）'''
    if not _trace_enabled():
        return err(4044, "调试 trace 接口未开启（hybrid_config.yml 的 ENABLE_TRACE_API）")
    return ok(list_traces(page=page, size=size, keyword=q, route=route))


@router.get("/tools")
async def list_agent_tools(current_user: User = Depends(require_admin)):
    '''MCP 风格工具清单（名称/描述/JSON Schema），供链路追踪页展示'''
    if not _trace_enabled():
        return err(4044, "调试 trace 接口未开启（hybrid_config.yml 的 ENABLE_TRACE_API）")
    tools = list_tool_descriptors()
    return ok({"list": tools, "total": len(tools)})


@router.get("/trace/{trace_id}")
async def get_trace_detail(
    trace_id: str,
    current_user: User = Depends(require_admin),
):
    '''返回完整 trace（含 route_reason / spans / steps / fallback / 总耗时）'''
    if not _trace_enabled():
        return err(4044, "调试 trace 接口未开启（hybrid_config.yml 的 ENABLE_TRACE_API）")
    data = get_trace(trace_id)
    if data is None:
        return err(4045, "trace 不存在或已过期")
    return ok(data)
