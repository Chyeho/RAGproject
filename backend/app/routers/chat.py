'''会话路由：会话 CRUD、消息收发（非流式 / 流式 SSE）、引用来源 citations'''
import asyncio
import hashlib
import json
import time
from datetime import datetime

import anyio
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.response import err, ok
from app.database.db import async_session, get_session
from app.dependencies import get_current_user
from app.models.chat_conversation import ChatConversation
from app.models.chat_message import ChatMessage
from app.models.documents import Document
from app.models.users import User
from app.service.cache import answer_cache, cache_enabled
from app.service.history.history_store import delete_chat_history, get_chat_history
from app.service.observability import bind_trace, get_trace_recorder, record_span
from app.service.orchestration import get_orchestrator
from app.utils.logger_handler import logger

router = APIRouter(prefix="/api/chat", tags=["chat"])


class CreateConversationReq(BaseModel):
    title: str = Field(default="新会话", description="会话标题，可省略")


class SendMessageReq(BaseModel):
    conversationId: int = Field(description="会话ID")
    content: str = Field(description="用户消息内容")


def conv_to_dict(conv: ChatConversation) -> dict:
    """会话对象 → 契约格式"""
    return {
        "id": conv.id,
        "title": conv.title,
        "createdAt": conv.created_at.strftime("%Y-%m-%d %H:%M:%S") if conv.created_at else "",
        "updatedAt": conv.updated_at.strftime("%Y-%m-%d %H:%M:%S") if conv.updated_at else "",
    }


def msg_to_dict(msg: ChatMessage) -> dict:
    """消息对象 → 契约格式"""
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "citations": msg.citations or [],
        "createdAt": msg.created_at.strftime("%Y-%m-%d %H:%M:%S") if msg.created_at else "",
    }


async def get_owned_conversation(conversation_id: int, user: User, session: AsyncSession) -> ChatConversation | None:
    """按 ID 与归属校验查询会话"""
    conv = await session.get(ChatConversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        return None
    return conv


def rag_session_id(user_id: int, conversation_id: int) -> str:
    """RAG 历史文件 / 编排会话标识（发送、删除、清空三处必须一致）"""
    return f"user_{user_id}_conv_{conversation_id}"


@router.get("/conversations")
async def get_conversations(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """会话列表（按 updatedAt 降序）"""
    rows = (await session.exec(
        select(ChatConversation)
        .where(ChatConversation.user_id == current_user.id)
        .order_by(ChatConversation.updated_at.desc())
    )).all()
    return ok({"list": [conv_to_dict(c) for c in rows]})


@router.post("/conversations")
async def create_conversation(
    req: CreateConversationReq,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """新建会话"""
    conv = ChatConversation(
        user_id=current_user.id,
        title=req.title or "新会话",
    )
    session.add(conv)
    await session.commit()
    await session.refresh(conv)
    logger.info(f"[会话]用户{current_user.id}新建会话(id={conv.id})")
    return ok(conv_to_dict(conv))


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """删除会话（级联删除消息 + 清理历史文件）"""
    conv = await get_owned_conversation(conversation_id, current_user, session)
    if conv is None:
        return err(5001, "会话不存在")
    await session.delete(conv)
    await session.commit()
    # 同步删除该会话的 RAG 历史文件，避免残留（文件不存在时静默跳过）
    delete_chat_history(rag_session_id(current_user.id, conversation_id))
    logger.info(f"[会话]用户{current_user.id}删除会话(id={conversation_id})")
    return ok(None, "删除成功")


@router.get("/conversations/{conversation_id}/messages")
async def get_messages(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """会话消息列表（按创建时间正序）"""
    conv = await get_owned_conversation(conversation_id, current_user, session)
    if conv is None:
        return err(5001, "会话不存在")
    rows = (await session.exec(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation_id)
        .order_by(ChatMessage.created_at.asc())
    )).all()
    return ok({"list": [msg_to_dict(m) for m in rows]})


@router.delete("/conversations/{conversation_id}/messages")
async def clear_messages(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """清空会话消息（同时清空 RAG 历史，避免回答仍记忆旧上下文）"""
    conv = await get_owned_conversation(conversation_id, current_user, session)
    if conv is None:
        return err(5001, "会话不存在")
    rows = (await session.exec(
        select(ChatMessage).where(ChatMessage.conversation_id == conversation_id)
    )).all()
    for m in rows:
        await session.delete(m)
    await session.commit()
    delete_chat_history(rag_session_id(current_user.id, conversation_id))
    logger.info(f"[会话]用户{current_user.id}清空会话(id={conversation_id})消息")
    return ok(None, "清空成功")


async def build_citations_from_docs(docs, session: AsyncSession) -> list[dict]:
    """用与回答同一次检索的命中文档拼装引用来源（P4：删除 build_citations 二次检索）

    引用按 document_id 去重（每篇文档取排序最靠前的命中块），携带章节路径与页码。
    """
    citations = []
    seen = set()
    for doc in docs:
        meta = doc.metadata or {}
        doc_id = meta.get("document_id")
        if doc_id is None:
            continue
        try:
            doc_id = int(doc_id)
        except (TypeError, ValueError):
            continue
        if doc_id in seen:
            continue
        seen.add(doc_id)
        try:
            db_doc = await session.get(Document, doc_id)
        except Exception as e:
            logger.warning(f"[会话]引用来源反查文档(id={doc_id})失败：{str(e)}")
            continue
        if db_doc is None:
            continue
        citations.append({
            "documentId": db_doc.id,
            "documentName": db_doc.file_name,
            "sectionPath": meta.get("section_path"),
            "pageStart": meta.get("page_start"),
            "pageEnd": meta.get("page_end"),
            "snippet": (doc.page_content or "")[:200],
        })
    return citations




# ======================================================================
# 流式问答（SSE）
# ======================================================================
def _history_fingerprint(messages: list) -> str:
    """对话历史指纹：多轮答案缓存的 key 组成部分

    多轮答案依赖完整历史，所以历史必须进 key。历史一变（追加一轮问答）fingerprint
    就变，旧缓存自然不命中——既不会答非所问，也让「刷新页面再问一次」能命中。
    首轮历史为空时返回空串，key 与改造前完全一致。
    """
    if not messages:
        return ""
    raw = "\n".join(
        f"{getattr(m, 'type', '')}:{getattr(m, 'content', '')}" for m in messages
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _sse(payload: dict) -> str:
    '''拼一条 SSE 事件：data: {json}\\n\\n（必须双换行，前端按空行切事件）'''
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


# 模型/网络类异常 → 用户可读提示。顺序敏感：先匹配更具体的特征
_ERROR_RULES: list[tuple[tuple[str, ...], str]] = [
    (
        ("incorrect api key", "invalid_api_key", "invalidapikey", "api key provided"),
        "模型 API Key 无效或未配置：请在 docker/env/.env.dev 中填写 OPENAI_API_KEY（聊天模型）"
        "与 DASHSCOPE_API_KEY（嵌入/精排），改完后重启后端",
    ),
    (
        ("401", "unauthorized", "authentication"),
        "模型服务鉴权失败（401）：请检查 docker/env/.env.dev 中的 API Key 是否有效",
    ),
    (
        ("429", "rate limit", "throttl", "quota"),
        "模型调用超出频率或额度限制，请稍后重试",
    ),
    (
        ("403",),
        "模型服务拒绝访问（403）：当前 Key 可能没有该模型的调用权限",
    ),
    (
        ("404", "model_not_found", "does not exist"),
        "模型或接口不存在（404）：请检查 OPENAI_CHAT_MODEL 与 OPENAI_BASE_URL 配置",
    ),
    (
        ("timeout", "timed out"),
        "模型服务响应超时，请稍后重试；若频繁出现可检查网络或换用更快的模型",
    ),
    (
        ("connection", "connect", "name or service not known", "network", "ssl"),
        "无法连接模型服务：请检查网络，以及 OPENAI_BASE_URL / Qdrant 地址是否可达",
    ),
]


def _friendly_error(exc: Exception) -> str:
    '''把模型厂商的原始报错（常是一大段 JSON）翻译成一句用户能照做的话

    完整堆栈仍由 logger 记录，这里只负责"给用户看什么"。
    '''
    raw = str(exc) or exc.__class__.__name__
    low = raw.lower()
    for keywords, hint in _ERROR_RULES:
        if any(k in low for k in keywords):
            return hint
    # 兜底：截断，避免把整段 JSON / 堆栈糊到界面上
    short = raw if len(raw) <= 80 else raw[:80] + "…（完整信息见后端日志）"
    return f"回答生成失败：{short}"



async def _save_assistant_message(session: AsyncSession, conversation_id: int,
                                  content: str, citations: list[dict]) -> ChatMessage:
    '''入库助手消息（流式结束后统一写入，保证与引用同源）'''
    msg = ChatMessage(
        conversation_id=conversation_id,
        role="assistant",
        content=content,
        citations=citations,
    )
    session.add(msg)
    await session.commit()
    await session.refresh(msg)
    return msg


@router.post("/messages/stream")
async def send_message_stream(
    req: SendMessageReq,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    '''发送消息（流式）：先推引用来源，再逐字推正文，结束后入库

    与非流式 /messages 的差异只在传输方式，业务语义完全一致：
    - 用户消息先入库，再开始生成（首条消息同时作为会话标题）
    - 引用来源来自同一次检索结果，走 documents 事件先行下发
    - 助手消息在结束时写库；浏览器中途断开也会保存已生成部分

    事件序列：status → citations → token* → done（出错时为 error）
    '''
    if not req.content.strip():
        return err(1001, "消息内容不能为空")

    conv = await get_owned_conversation(req.conversationId, current_user, session)
    if conv is None:
        return err(5001, "会话不存在")

    # 1. 入库用户消息
    user_msg = ChatMessage(
        conversation_id=conv.id,
        role="user",
        content=req.content,
        citations=[],
    )
    session.add(user_msg)
    await session.commit()

    # 2. 首条消息时以用户内容作为会话标题
    if conv.title == "新会话":
        conv.title = req.content.strip()[:20]
    conv.updated_at = datetime.now()
    session.add(conv)
    await session.commit()

    conv_id = conv.id
    rag_session = rag_session_id(current_user.id, conv_id)

    async def event_gen():
        '''SSE 事件生成器：独立数据库会话，避免请求级会话在流式期间被回收'''
        citations: list[dict] = []
        parts: list[str] = []
        saved = False
        # 多轮也参与缓存，但 key 带上历史指纹：历史一变即失效，不会答非所问
        cache_context = _history_fingerprint(get_chat_history(rag_session).messages)
        use_cache = cache_enabled()
        try:
            async with async_session() as stream_session:
                # ---------- 命中缓存：直接推送已生成的答案，跳过检索与模型调用 ----------
                cache_started = time.monotonic()
                cached = answer_cache.get(req.content, context=cache_context) if use_cache else None
                if cached:
                    # 缓存命中同样进 trace：瀑布图上就是一根通栏条，便于对比耗时
                    trace = get_trace_recorder().start(req.content)
                    bind_trace(trace)
                    trace.route = "cache_hit"
                    trace.route_reason = "命中答案缓存：跳过检索与模型调用"
                    record_span("缓存命中", cache_started, meta={"source": "answer_cache"})

                    answer = cached.get("answer") or ""
                    citations = cached.get("citations") or []
                    yield _sse({"type": "status", "stage": "cache"})
                    if citations:
                        yield _sse({"type": "citations", "citations": citations})
                    yield _sse({"type": "token", "t": answer})
                    # 补写会话历史，保证后续多轮对话的上下文连续
                    try:
                        get_chat_history(rag_session).add_messages([
                            HumanMessage(content=req.content),
                            AIMessage(content=answer),
                        ])
                    except Exception as e:
                        logger.warning(f"[缓存]命中后写会话历史失败（不影响回答）：{e}")
                    saved_msg = await _save_assistant_message(
                        stream_session, conv_id, answer, citations
                    )
                    saved = True
                    get_trace_recorder().finish(trace, "answer_cache")
                    yield _sse({"type": "done", "message": msg_to_dict(saved_msg)})
                    logger.info(
                        f"[会话]用户{current_user.id}会话(id={conv_id})命中答案缓存，"
                        f"引用 {len(citations)} 条，kb_version={answer_cache.kb_version}"
                    )
                    return

                async for event in get_orchestrator().answer_stream(req.content, rag_session):
                    etype = event.get("type")
                    if etype == "status":
                        yield _sse({"type": "status", "stage": event.get("stage", "")})
                    elif etype == "documents":
                        citations = await build_citations_from_docs(
                            event.get("documents") or [], stream_session
                        )
                        yield _sse({"type": "citations", "citations": citations})
                    elif etype == "token":
                        piece = event.get("t") or ""
                        parts.append(piece)
                        yield _sse({"type": "token", "t": piece})
                    elif etype == "done":
                        answer = (event.get("answer") or "".join(parts)).strip()
                        if not citations and event.get("documents"):
                            citations = await build_citations_from_docs(
                                event["documents"], stream_session
                            )
                            yield _sse({"type": "citations", "citations": citations})
                        saved_msg = await _save_assistant_message(
                            stream_session, conv_id, answer, citations
                        )
                        saved = True
                        # 回填缓存：答案非空且不是拒答
                        # （拒答不缓存：调整阈值或补传文档后应立即生效）
                        abstained = bool(event.get("trace", {}).get("abstain"))
                        if use_cache and answer and not abstained:
                            answer_cache.put(req.content, answer, citations, context=cache_context)
                        yield _sse({"type": "done", "message": msg_to_dict(saved_msg)})
                        logger.info(
                            f"[会话]用户{current_user.id}会话(id={conv_id})流式问答完成，"
                            f"引用 {len(citations)} 条，"
                            f"route={event.get('trace', {}).get('route')} "
                            f"source={event.get('trace', {}).get('answer_source')}"
                        )
        except asyncio.CancelledError:
            # 浏览器断开 / 用户切页：把已生成的内容存下来，避免会话出现空洞
            with anyio.CancelScope(shield=True):
                partial = "".join(parts).strip()
                if not saved and partial:
                    try:
                        async with async_session() as rescue_session:
                            await _save_assistant_message(
                                rescue_session, conv_id, f"{partial}\n\n（生成被中断）", citations
                            )
                        logger.warning(f"[会话]流式回答被中断，已保存已生成部分（会话id={conv_id}）")
                    except Exception as e:
                        logger.error(f"[会话]中断内容入库失败：{str(e)}", exc_info=True)
            raise
        except Exception as e:
            # 日志留完整堆栈，前端只给一句可照做的提示（厂商原始 JSON 对用户无意义）
            logger.error(f"[会话]流式回答生成失败：{str(e)}", exc_info=True)
            yield _sse({"type": "error", "message": _friendly_error(e)})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            # 关掉 Nginx 的响应缓冲，否则会被攒到最后一次性下发（流式失效）
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )

