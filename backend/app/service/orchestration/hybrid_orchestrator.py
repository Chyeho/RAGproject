# -*- coding: utf-8 -*-
'''混合编排入口：配置开关 → 规则路由 → RAG 直调 / ReAct → 降级 → trace'''
import asyncio
import threading
import time
from dataclasses import dataclass, field

from langchain_core.messages import AIMessage, HumanMessage

from app.service.agent.simple_react import SimpleReAct
from app.service.history.history_store import get_chat_history
from app.service.observability.trace import (
    TraceRecorder,
    bind_trace,
    get_trace_recorder,
    record_span,
)
from app.service.rag import registry
from app.service.rag.rag_service import ABSTAIN_ANSWER
from app.service.routing.business_intent import is_non_business
from app.service.routing.rule_router import DIRECT, RuleRouter, get_rule_router
from app.utils.config_handler import hybrid_conf, rag_conf
from app.utils.logger_handler import logger

NON_BUSINESS = "non_business"


@dataclass
class OrchestrationResult:
    '''问答编排结果：answer/docs 供路由层使用，trace 供日志与调试接口使用'''
    answer: str
    documents: list = field(default_factory=list)
    trace: dict = field(default_factory=dict)

    @property
    def trace_id(self) -> str:
        return self.trace.get("trace_id", "")


def _resolve_session_id(session_id: str | None) -> str:
    return session_id or rag_conf["session_config"]["configurable"]["session_id"]


def _dedup_documents(docs: list) -> list:
    '''按 vector_id / document_id 去重，保持首次出现顺序（引用拼装用）'''
    seen, result = set(), []
    for doc in docs:
        meta = getattr(doc, "metadata", {}) or {}
        key = meta.get("vector_id") or (meta.get("document_id"), getattr(doc, "page_content", "")[:50])
        if key in seen:
            continue
        seen.add(key)
        result.append(doc)
    return result


class HybridOrchestrator:
    '''窄路由混合编排器（所有依赖可注入，便于单测）'''

    def __init__(self, router: RuleRouter | None = None, react: SimpleReAct | None = None,
                 recorder: TraceRecorder | None = None, rag_service_getter=None):
        # 路由与 ReAct 延迟构建：ENABLE_HYBRID_ROUTER=false 时不需要加载规则/提示词
        self.router = router
        self.react = react
        self.recorder = recorder or get_trace_recorder()
        self._rag_getter = rag_service_getter or registry.get_rag_service

    def _get_router(self) -> RuleRouter:
        if self.router is None:
            self.router = get_rule_router()
        return self.router

    def _get_react(self) -> SimpleReAct:
        if self.react is None:
            self.react = SimpleReAct()
        return self.react

    def _direct(self, query: str, session_id: str | None, retrieval_query: str | None = None):
        return self._rag_getter().rag_summarize(
            query, session_id, retrieval_query=retrieval_query
        )

    def _retrieval_query(self, query: str, session_id: str | None) -> str:
        '''多轮追问：把检索用的问题补全成独立形式（单轮、关闭、失败都原样返回）

        改写只服务检索；生成仍用原问题 + 历史。异常在这里吞掉——改写是增强项，
        不能因为它把问答打挂。
        '''
        try:
            history = get_chat_history(_resolve_session_id(session_id)).messages
            if not history:
                return query
            return self._rag_getter().rewrite_for_retrieval(query, history)
        except Exception as e:
            logger.warning(f"[编排]查询改写跳过，使用原问题：{e}")
            return query

    def _direct_chat(self, query: str, session_id: str | None) -> str:
        '''非业务直达：不检索、不路由，直接用聊天模型回答（仍复用 RAG 提示词与历史）'''
        return self._rag_getter().summarize(
            query, [], session_id=_resolve_session_id(session_id), write_history=True
        )

    def answer(self, query: str, session_id: str | None = None) -> OrchestrationResult:
        '''主入口：开关关闭时纯直调；开启时按规则路由，ReAct 失败降级直调'''
        trace = self.recorder.start(query)
        bind_trace(trace)                 # 之后检索/生成等深层代码可记录阶段耗时
        # 多轮追问：先把检索用的问题补全（非业务问题不检索，跳过以免白跑一次模型调用）
        # 改写耗时单独一根 span，路由计时从改写之后开始，否则瀑布图上路由会虚高
        search_query = query if is_non_business(query) else self._retrieval_query(query, session_id)
        route_started = time.monotonic()

        # 总开关关闭：行为与改造前一致，仅额外记录 route/耗时
        if not bool(hybrid_conf.get("ENABLE_HYBRID_ROUTER", False)):
            trace.route = DIRECT
            trace.route_reason = "ENABLE_HYBRID_ROUTER=false，全部走 RAG 直调"
            record_span("路由判定", route_started, meta={"route": DIRECT, "reason": "switch_off"})
            answer, docs = self._direct(query, session_id, search_query)
            return OrchestrationResult(answer, docs, self.recorder.finish(trace, "rag_direct"))

        # 非业务问题直达：问候/自我介绍/使用咨询等，跳过检索与规则路由
        if is_non_business(query):
            trace.route = NON_BUSINESS
            trace.route_reason = "非业务问题直达：跳过检索与规则路由"
            record_span("路由判定", route_started, meta={"route": NON_BUSINESS})
            answer = self._direct_chat(query, session_id)
            return OrchestrationResult(answer, [], self.recorder.finish(trace, "direct_llm"))

        decision = self._get_router().route(query)
        trace.set_route(decision)
        record_span("路由判定", route_started,
                    meta={"route": decision.route, "score": decision.score})

        if decision.route == DIRECT:
            answer, docs = self._direct(query, session_id, search_query)
            return OrchestrationResult(answer, docs, self.recorder.finish(trace, "rag_direct"))

        # 复杂通道（工具检索同样用补全后的问题，否则追问在 ReAct 里也召回不到）
        react_result = self._get_react().run(search_query, session_id)
        for step in react_result.steps:
            trace.add_step(
                step=step.get("step", 0), thought=step.get("thought", ""),
                action=step.get("action", ""), action_input=step.get("action_input", {}),
                observation=step.get("observation", {}), elapsed_ms=step.get("elapsed_ms", 0),
            )
        trace.add_tool_call(react_result.tool_calls)

        if react_result.ok:
            _write_history(session_id, query, react_result.answer)
            docs = _dedup_documents(react_result.documents)
            return OrchestrationResult(react_result.answer, docs, self.recorder.finish(trace, "react"))

        # 降级：默认回 RAG 直调，用户无感
        trace.mark_fallback(react_result.fallback_reason or "unknown")
        logger.warning(f"[编排]ReAct 失败，降级 RAG 直调，原因：{trace.fallback_reason}")
        if bool(hybrid_conf.get("ENABLE_REACT_FALLBACK", True)):
            answer, docs = self._direct(query, session_id, search_query)
            return OrchestrationResult(answer, docs, self.recorder.finish(trace, "rag_direct_fallback"))

        answer = "复杂问题分析失败，请稍后重试或简化问题。"
        return OrchestrationResult(answer, [], self.recorder.finish(trace, "react_failed"))

    # ------------------------------------------------------------------
    # 流式通道（SSE）：判定逻辑与 answer() 完全一致，只是把"一次返回"拆成事件
    # ------------------------------------------------------------------
    async def answer_stream(self, query: str, session_id: str | None = None):
        '''流式问答入口：异步生成器，逐条 yield 事件

        事件类型：
            {"type": "status",    "stage": "retrieving" | "react"}  阶段提示
            {"type": "documents", "documents": [Document, ...]}     本次检索命中的文档
            {"type": "token",     "t": "文本增量"}                  正文增量
            {"type": "done",      "answer": str, "documents": [...], "trace": dict}

        设计取舍：ReAct 通道要等工具调用全部结束才能成文，无法逐 token 流式，
        因此先推 status 事件让前端有反馈，再把最终答案作为单个 token 推出去，
        前端表现与直调通道一致（引用/正文/结束三类事件齐全）。
        '''
        trace = self.recorder.start(query)
        bind_trace(trace)
        # 多轮追问：先把检索用的问题补全（非业务问题不检索，跳过以免白跑一次模型调用）
        # 改写耗时单独一根 span，路由计时从改写之后开始，否则瀑布图上路由会虚高
        search_query = query if is_non_business(query) else self._retrieval_query(query, session_id)
        route_started = time.monotonic()

        # 总开关关闭：行为与改造前一致，全部走流式直调
        if not bool(hybrid_conf.get("ENABLE_HYBRID_ROUTER", False)):
            trace.route = DIRECT
            trace.route_reason = "ENABLE_HYBRID_ROUTER=false，全部走 RAG 直调"
            record_span("路由判定", route_started, meta={"route": DIRECT, "reason": "switch_off"})
            async for event in self._stream_direct(query, session_id, trace, "rag_direct",
                                                   retrieval_query=search_query):
                yield event
            return

        # 非业务问题直达：跳过检索与规则路由（无文档，纯聊天模型流式输出）
        if is_non_business(query):
            trace.route = NON_BUSINESS
            trace.route_reason = "非业务问题直达：跳过检索与规则路由"
            record_span("路由判定", route_started, meta={"route": NON_BUSINESS})
            async for event in self._stream_direct(query, session_id, trace, "direct_llm",
                                                    skip_retrieval=True):
                yield event
            return

        decision = self._get_router().route(query)
        trace.set_route(decision)
        record_span("路由判定", route_started,
                    meta={"route": decision.route, "score": decision.score})

        if decision.route == DIRECT:
            async for event in self._stream_direct(query, session_id, trace, "rag_direct",
                                                   retrieval_query=search_query):
                yield event
            return

        # 复杂通道：工具调用阶段不可流式，先给阶段提示
        yield {"type": "status", "stage": "react"}
        react_result = await asyncio.to_thread(self._get_react().run, search_query, session_id)
        for step in react_result.steps:
            trace.add_step(
                step=step.get("step", 0), thought=step.get("thought", ""),
                action=step.get("action", ""), action_input=step.get("action_input", {}),
                observation=step.get("observation", {}), elapsed_ms=step.get("elapsed_ms", 0),
            )
        trace.add_tool_call(react_result.tool_calls)

        if react_result.ok:
            _write_history(session_id, query, react_result.answer)
            docs = _dedup_documents(react_result.documents)
            yield {"type": "documents", "documents": docs}
            yield {"type": "token", "t": react_result.answer}
            yield {
                "type": "done",
                "answer": react_result.answer,
                "documents": docs,
                "trace": self.recorder.finish(trace, "react"),
            }
            return

        # 降级：默认回 RAG 直调，用户无感
        trace.mark_fallback(react_result.fallback_reason or "unknown")
        logger.warning(f"[编排]ReAct 失败，降级 RAG 直调，原因：{trace.fallback_reason}")
        if bool(hybrid_conf.get("ENABLE_REACT_FALLBACK", True)):
            async for event in self._stream_direct(query, session_id, trace,
                                                   "rag_direct_fallback",
                                                   retrieval_query=search_query):
                yield event
            return

        answer = "复杂问题分析失败，请稍后重试或简化问题。"
        yield {"type": "done", "answer": answer, "documents": [],
               "trace": self.recorder.finish(trace, "react_failed")}

    async def _stream_direct(self, query: str, session_id: str | None, trace,
                             source: str, skip_retrieval: bool = False,
                             retrieval_query: str | None = None):
        '''RAG 直调通道的流式实现：检索 → 推文档 → 逐 token 推正文 → 结束

        `retrieval_query`：多轮追问补全后的问题（只有检索用它，生成仍用 query + 历史）
        '''
        rag = self._rag_getter()
        search_query = retrieval_query or query
        docs: list = []
        if not skip_retrieval:
            yield {"type": "status", "stage": "retrieving"}
            # 检索链路是同步的（Qdrant / 向量库 / 精排），必须丢线程池，否则阻塞事件循环
            docs = await asyncio.to_thread(rag.retrieve, search_query)

            # 证据不足：不调用模型，直接推固定话术
            # 改写成功后问题已可独立检索，闸门正常生效；改写没生效时仍按「有历史」放行
            has_history = bool(get_chat_history(_resolve_session_id(session_id)).messages)
            standalone = search_query != query
            if rag.evaluate_abstain(docs, has_history=has_history and not standalone):
                yield {"type": "documents", "documents": []}
                yield {"type": "token", "t": ABSTAIN_ANSWER}
                _write_history(session_id, query, ABSTAIN_ANSWER)
                yield {
                    "type": "done",
                    "answer": ABSTAIN_ANSWER,
                    "documents": [],
                    "trace": self.recorder.finish(trace, "abstain"),
                }
                return

            yield {"type": "documents", "documents": docs}

        parts: list[str] = []
        async for piece in rag.astream_answer(query, docs, session_id, write_history=True):
            if not piece:
                continue
            parts.append(piece)
            yield {"type": "token", "t": piece}

        yield {
            "type": "done",
            "answer": "".join(parts),
            "documents": docs,
            "trace": self.recorder.finish(trace, source),
        }


def _write_history(session_id: str | None, query: str, answer: str) -> None:
    '''ReAct 成功路径写回一次会话历史（工具子查询不写）'''
    try:
        get_chat_history(_resolve_session_id(session_id)).add_messages(
            [HumanMessage(content=query), AIMessage(content=answer)]
        )
    except Exception as e:
        logger.warning(f"[编排]ReAct 历史写入失败（不影响回答）：{e}")


_orchestrator_lock = threading.Lock()
_orchestrator: HybridOrchestrator | None = None


def get_orchestrator() -> HybridOrchestrator:
    '''线程安全懒加载默认编排器'''
    global _orchestrator
    if _orchestrator is None:
        with _orchestrator_lock:
            if _orchestrator is None:
                _orchestrator = HybridOrchestrator()
    return _orchestrator
