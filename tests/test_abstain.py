# -*- coding: utf-8 -*-
'''拒答阈值测试：判定逻辑、放行规则、同步链路行为

重点是「宁可漏拒，不可误拒」的三条放行规则：
关闭/阈值 0、有对话历史、分数来源不是精排（降级为 RRF 分数时量级完全不同）。
'''
from unittest.mock import patch

import pytest
from langchain_core.documents import Document

from app.service.observability import bind_trace, clear_trace
from app.service.observability.trace import Trace
from app.service.rag import rag_service as module
from app.utils.config_handler import retrieval_conf


class _FakeHistory:
    '''get_chat_history 的替身：只提供 messages 与 add_messages'''

    def __init__(self, messages=None):
        self.messages = messages or []
        self.added = []

    def add_messages(self, messages):
        self.added.extend(messages)


def _service():
    '''跳过 __init__ 的重量级依赖（向量库、模型），只测判定与流程'''
    return module.RagSummarizeService.__new__(module.RagSummarizeService)


def _docs(score, source="rerank"):
    return [Document(page_content="片段内容", metadata={"rerank_score": score, "score_source": source})]


@pytest.fixture
def set_conf(monkeypatch):
    def _set(enabled=True, threshold=0.2):
        monkeypatch.setitem(retrieval_conf, "rerank", {
            "enabled": True, "top_k": 5,
            "abstain_enabled": enabled, "abstain_min_score": threshold,
        })
    return _set


def test_disabled_passes(set_conf):
    set_conf(enabled=False)
    assert _service().evaluate_abstain(_docs(0.01)) is None


def test_zero_threshold_passes(set_conf):
    set_conf(threshold=0)
    assert _service().evaluate_abstain(_docs(0.01)) is None


def test_below_threshold_abstains(set_conf):
    set_conf()
    decision = _service().evaluate_abstain(_docs(0.15))

    assert decision["reason"] == "below_threshold"
    assert decision["score"] == pytest.approx(0.15)
    assert decision["threshold"] == pytest.approx(0.2)


def test_above_threshold_passes(set_conf):
    set_conf()
    assert _service().evaluate_abstain(_docs(0.26)) is None


def test_empty_docs_abstains(set_conf):
    set_conf()
    decision = _service().evaluate_abstain([])

    assert decision["reason"] == "no_docs"


def test_history_skips_abstain(set_conf):
    '''多轮追问「那成都呢」检索不到东西，但结合上文能答，不能拦'''
    set_conf()
    assert _service().evaluate_abstain(_docs(0.05), has_history=True) is None


def test_rrf_score_skips_abstain(set_conf):
    '''精排降级时分数是 RRF（0.01~0.03），与阈值不可比，必须放行'''
    set_conf()
    assert _service().evaluate_abstain(_docs(0.016, source="rrf")) is None


def test_unknown_source_skips_abstain(set_conf):
    '''没有分数来源标记（例如精排关闭）时同样放行，避免误拒'''
    set_conf()
    docs = [Document(page_content="片段", metadata={"rerank_score": 0.02})]
    assert _service().evaluate_abstain(docs) is None


def test_abstain_marks_trace(set_conf):
    set_conf()
    trace = Trace(query="年终奖怎么算")
    bind_trace(trace)
    try:
        _service().evaluate_abstain(_docs(0.05))
    finally:
        clear_trace()

    assert trace.abstain is True
    assert trace.abstain_reason == "below_threshold"
    assert trace.abstain_score == pytest.approx(0.05)


def test_rag_summarize_refuses_without_calling_model(set_conf, monkeypatch):
    '''同步链路：证据不足时返回固定话术、清空引用，且不调用生成链'''
    set_conf()
    service = _service()
    service.retrieve = lambda query, top_k=None: _docs(0.05)
    generated = []
    service._generate = lambda q, docs, history: generated.append(q) or "模型编的答案"

    fake_history = _FakeHistory()
    monkeypatch.setattr(module, "get_chat_history", lambda sid: fake_history)

    answer, docs = service.rag_summarize("公司的年终奖怎么算")

    assert answer == module.ABSTAIN_ANSWER
    assert docs == []
    assert generated == [], "拒答路径不应调用生成链"
    # 拒答也要写入会话历史，保证多轮上下文连续
    assert len(fake_history.added) == 2


def test_rag_summarize_answers_when_evidence_enough(set_conf, monkeypatch):
    set_conf()
    service = _service()
    service.retrieve = lambda query, top_k=None: _docs(0.62)
    service._generate = lambda q, docs, history: "按制度回答"

    monkeypatch.setattr(module, "get_chat_history", lambda sid: _FakeHistory())

    answer, docs = service.rag_summarize("上海住宿标准是多少")

    assert answer == "按制度回答"
    assert len(docs) == 1
