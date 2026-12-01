# -*- coding: utf-8 -*-
'''流式问答通道单元测试：编排器 answer_stream 的事件序列（全离线）

覆盖三条分支：
1. rag_direct：status → documents → token* → done
2. 非业务问题：跳过检索，直接 token 流
3. ReAct 复杂通道：先推 status(react)，工具调用结束后推 documents + 整段答案
'''
import pytest
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage

from app.service.agent.simple_react import ReActResult
from app.service.observability.trace import TraceRecorder
from app.service.orchestration.hybrid_orchestrator import HybridOrchestrator
from app.service.routing.rule_router import COMPLEX, DIRECT, RouteDecision


class FakeRouter:
    def __init__(self, route):
        self.decision = RouteDecision(route=route, reason="fake", matched_rules=("test",), score=2)

    def route(self, query):
        return self.decision


class FakeReact:
    def __init__(self, result):
        self.result = result

    def run(self, query, session_id=None):
        return self.result


class FakeRagService:
    '''流式服务替身：astream_answer 逐块产出，模拟真实链路的 chunk 行为'''

    def __init__(self, pieces=None):
        self.pieces = pieces or ["直调", "答案"]
        self.retrieve_calls = []
        self.astream_calls = []

    def retrieve(self, query, top_k=None):
        self.retrieve_calls.append(query)
        return [Document(page_content="直调文档", metadata={"vector_id": "d1"})]

    async def astream_answer(self, query, docs, session_id=None, write_history=True):
        self.astream_calls.append((query, len(docs), write_history))
        for piece in self.pieces:
            yield piece

    # 拒答判定：默认放行（需要拒答行为时由用例覆盖）
    def evaluate_abstain(self, docs, has_history=False):
        return None

    # 多轮改写：默认不改写（需要验证改写时由用例覆盖）
    def rewrite_for_retrieval(self, query, history_messages):
        return query

    # 非流式接口仍保留，防止其它分支误用时报 AttributeError
    def summarize(self, query, docs, session_id=None, write_history=False):
        return "非业务直达答案"

    def rag_summarize(self, query, session_id=None, retrieval_query=None):
        return "直调答案", []


def _recorder(tmp_path):
    return TraceRecorder(trace_dir=str(tmp_path), log_level="off")


def _build(tmp_path, router=None, react=None, rag=None):
    rag = rag or FakeRagService()
    return HybridOrchestrator(
        router=router, react=react, recorder=_recorder(tmp_path),
        rag_service_getter=lambda: rag,
    ), rag


async def _collect(orchestrator, query):
    return [event async for event in orchestrator.answer_stream(query, "s1")]


@pytest.mark.anyio
async def test_direct_stream_event_sequence(tmp_path):
    '''直调通道：先推检索文档，再逐块推正文，最后 done 带完整答案'''
    orch, rag = _build(tmp_path, router=FakeRouter(DIRECT))
    events = await _collect(orch, "考勤制度是什么")

    types = [e["type"] for e in events]
    assert types[0] == "status"
    assert events[0]["stage"] == "retrieving"
    assert types[1] == "documents"
    # 两块 token + done
    assert types[2:4] == ["token", "token"]
    assert types[-1] == "done"
    assert events[-1]["answer"] == "直调答案"
    assert rag.retrieve_calls == ["考勤制度是什么"]
    assert rag.astream_calls[0][2] is True  # write_history


@pytest.mark.anyio
async def test_non_business_skips_retrieval(tmp_path):
    '''非业务问题：不检索、不产生 documents 事件'''
    orch, rag = _build(tmp_path, router=FakeRouter(DIRECT))
    events = await _collect(orch, "你好")
    types = [e["type"] for e in events]

    assert "documents" not in types
    assert types[-1] == "done"
    assert rag.retrieve_calls == []


@pytest.mark.anyio
async def test_react_stream_pushes_status_then_answer(tmp_path, monkeypatch):
    '''复杂通道：工具调用阶段不可流式，先 status(react)，结束后一次性推答案'''
    monkeypatch.setattr(
        "app.service.orchestration.hybrid_orchestrator._write_history",
        lambda *a, **kw: None,
    )
    react_result = ReActResult(
        answer="复杂答案",
        documents=[Document(page_content="对比文档", metadata={"vector_id": "v9"})],
        steps=[], tool_calls=2,
    )
    orch, rag = _build(tmp_path, router=FakeRouter(COMPLEX), react=FakeReact(react_result))
    events = await _collect(orch, "对比 A 和 B 的差异")

    types = [e["type"] for e in events]
    assert types[0] == "status"
    assert events[0]["stage"] == "react"
    assert "documents" in types
    assert types[-1] == "done"
    assert events[-1]["answer"] == "复杂答案"
    # ReAct 成功路径自己写历史，不再走直调的 astream
    assert rag.astream_calls == []


@pytest.mark.anyio
async def test_react_failure_falls_back_to_direct_stream(tmp_path):
    '''ReAct 失败：降级为直调流式，用户仍能看到逐字回答'''
    react_result = ReActResult(
        answer="", documents=[], steps=[], tool_calls=1, fallback_reason="timeout"
    )
    orch, _ = _build(tmp_path, router=FakeRouter(COMPLEX), react=FakeReact(react_result))
    events = await _collect(orch, "对比 A 和 B 的差异")

    types = [e["type"] for e in events]
    assert types[0] == "status" and events[0]["stage"] == "react"
    assert types[-1] == "done"
    assert events[-1]["answer"] == "直调答案"
    assert events[-1]["trace"]["fallback"] is True


@pytest.mark.anyio
async def test_abstain_short_circuits_generation(tmp_path, monkeypatch):
    '''证据不足：推空引用 + 固定话术，且不调用生成链（省一次模型调用）'''
    import app.service.orchestration.hybrid_orchestrator as orch_mod
    from app.service.rag.rag_service import ABSTAIN_ANSWER

    class _History:
        messages = []
        def add_messages(self, messages):
            pass

    monkeypatch.setattr(orch_mod, "get_chat_history", lambda sid: _History())
    monkeypatch.setattr(orch_mod, "_write_history", lambda *a, **k: None)

    orch, rag = _build(tmp_path, router=FakeRouter(DIRECT))
    rag.evaluate_abstain = lambda docs, has_history=False: {
        "reason": "below_threshold", "score": 0.05, "threshold": 0.2,
    }

    events = await _collect(orch, "公司的年终奖怎么算")
    types = [e["type"] for e in events]

    assert types == ["status", "documents", "token", "done"]
    assert events[1]["documents"] == []
    assert events[2]["t"] == ABSTAIN_ANSWER
    assert events[-1]["answer"] == ABSTAIN_ANSWER
    assert rag.astream_calls == [], "拒答路径不应调用生成链"


@pytest.mark.anyio
async def test_rewritten_query_drives_retrieval_only(tmp_path, monkeypatch):
    '''多轮追问：检索用改写后的问题，生成仍用原问题，且改写后拒答闸门正常生效'''
    orch, rag = _build(tmp_path, router=FakeRouter(DIRECT))
    rag.rewrite_for_retrieval = lambda query, history: "成都的住宿标准是多少？"

    captured = {}

    def _abstain(docs, has_history=False):
        captured["has_history"] = has_history
        return None

    rag.evaluate_abstain = _abstain

    class _History:
        messages = [HumanMessage(content="上海的住宿标准是多少"), AIMessage(content="800 元")]

    monkeypatch.setattr(
        "app.service.orchestration.hybrid_orchestrator.get_chat_history",
        lambda sid: _History(),
    )

    await _collect(orch, "那成都呢")

    assert rag.retrieve_calls == ["成都的住宿标准是多少？"]
    assert rag.astream_calls[0][0] == "那成都呢"
    # 改写生效 = 问题已可独立检索，不该再按「有历史」放行闸门
    assert captured["has_history"] is False
