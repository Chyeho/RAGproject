# -*- coding: utf-8 -*-
'''多轮查询改写：启发式判定、模型输出清洗、失败回退，以及 RAG 服务的接入'''
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.service.rag.query.rewrite import (
    build_history_block,
    needs_rewrite,
    rewrite_query,
)
from app.service.rag.rag_service import RagSummarizeService
from app.service.observability import bind_trace, clear_trace
from app.service.observability.trace import Trace
from app.utils.config_handler import retrieval_conf


class FakeChat:
    '''可编程的聊天模型替身：记录调用次数，返回预设内容或抛异常'''

    def __init__(self, content="改写后的问题", raises: Exception | None = None):
        self.content = content
        self.raises = raises
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        if self.raises:
            raise self.raises
        return AIMessage(content=self.content)


def _history():
    return [
        HumanMessage(content="上海的住宿标准是多少"),
        AIMessage(content="上海每晚 800 元。"),
    ]


class TestNeedsRewrite:
    def test_short_query_with_history(self):
        assert needs_rewrite("那成都呢")

    def test_long_standalone_query_skipped(self):
        assert not needs_rewrite("请问单笔一万五千元的采购需要谁审批")

    def test_long_but_anaphora(self):
        assert needs_rewrite("如果是周末出差，那这个还能正常报销吗")

    def test_mode_always(self):
        assert needs_rewrite("单笔一万五千元的采购需要谁审批", mode="always")

    def test_empty(self):
        assert not needs_rewrite("   ")


class TestHistoryBlock:
    def test_keeps_only_last_turns(self):
        messages = []
        for i in range(5):
            messages.append(HumanMessage(content=f"问题{i}"))
            messages.append(AIMessage(content=f"回答{i}"))

        block = build_history_block(messages, max_turns=2)

        assert "问题3" in block and "问题4" in block
        assert "问题2" not in block
        assert block.startswith("用户：问题3")

    def test_truncates_long_message(self):
        block = build_history_block([HumanMessage(content="很长" * 200)], max_turns=1, max_chars=20)

        assert len(block) < 40 and block.endswith("…")

    def test_empty_history(self):
        assert build_history_block([]) == ""


class TestRewriteQuery:
    def test_no_history_skips(self):
        chat = FakeChat()
        assert rewrite_query(chat, "那成都呢", []) == ("那成都呢", "skipped")
        assert chat.calls == []

    def test_success(self):
        chat = FakeChat("成都的住宿标准是多少？")
        result, status = rewrite_query(chat, "那成都呢", _history())

        assert result == "成都的住宿标准是多少？"
        assert status == "rewritten"
        # 提示词要带上历史与最新提问，模型才知道「那」指什么
        prompt = chat.calls[0][1].content
        assert "上海" in prompt and "那成都呢" in prompt

    def test_clean_prefix_and_quotes(self):
        chat = FakeChat("改写后的问题：「成都的住宿标准是多少？」")
        result, status = rewrite_query(chat, "那成都呢", _history())

        assert result == "成都的住宿标准是多少？"
        assert status == "rewritten"

    def test_same_as_original(self):
        chat = FakeChat("那成都呢")
        assert rewrite_query(chat, "那成都呢", _history()) == ("那成都呢", "same")

    def test_model_error_falls_back(self):
        chat = FakeChat(raises=RuntimeError("401 invalid api key"))
        assert rewrite_query(chat, "那成都呢", _history()) == ("那成都呢", "failed")

    def test_empty_output_falls_back(self):
        chat = FakeChat("   ")
        assert rewrite_query(chat, "那成都呢", _history()) == ("那成都呢", "failed")

    def test_overlong_output_falls_back(self):
        '''模型开始回答问题（输出很长）时不采用，避免把答案当检索词'''
        chat = FakeChat("答" * 300)
        assert rewrite_query(chat, "那成都呢", _history()) == ("那成都呢", "failed")


class TestRewriteForRetrieval:
    def _service(self, chat_model):
        '''绕过构造（不连向量库），只装配改写需要的字段'''
        service = RagSummarizeService.__new__(RagSummarizeService)
        service.chat_model = chat_model
        return service

    def test_disabled_returns_original(self, monkeypatch):
        monkeypatch.setitem(retrieval_conf, "query_rewrite", {"enabled": False})
        chat = FakeChat("不应被调用")

        assert self._service(chat).rewrite_for_retrieval("那成都呢", _history()) == "那成都呢"
        assert chat.calls == []

    def test_no_history_returns_original(self, monkeypatch):
        monkeypatch.setitem(retrieval_conf, "query_rewrite", {"enabled": True})
        chat = FakeChat("不应被调用")

        assert self._service(chat).rewrite_for_retrieval("那成都呢", []) == "那成都呢"
        assert chat.calls == []

    def test_rewrites_and_records_trace(self, monkeypatch):
        monkeypatch.setitem(retrieval_conf, "query_rewrite", {"enabled": True, "mode": "auto"})
        service = self._service(FakeChat("成都的住宿标准是多少？"))

        trace = Trace(query="那成都呢")
        bind_trace(trace)
        try:
            result = service.rewrite_for_retrieval("那成都呢", _history())
        finally:
            clear_trace()

        assert result == "成都的住宿标准是多少？"
        assert trace.rewritten_query == "成都的住宿标准是多少？"
        assert [s["name"] for s in trace.spans] == ["查询改写"]
        assert trace.spans[0]["meta"]["changed"] is True

    def test_standalone_query_not_sent_to_model(self, monkeypatch):
        monkeypatch.setitem(retrieval_conf, "query_rewrite", {"enabled": True, "mode": "auto"})
        chat = FakeChat("不应被调用")

        query = "请问单笔一万五千元的采购需要谁审批"
        assert self._service(chat).rewrite_for_retrieval(query, _history()) == query
        assert chat.calls == []

    def test_failure_keeps_original_and_records_span(self, monkeypatch):
        monkeypatch.setitem(retrieval_conf, "query_rewrite", {"enabled": True, "mode": "always"})
        service = self._service(FakeChat(raises=TimeoutError("timeout")))

        trace = Trace(query="那成都呢")
        bind_trace(trace)
        try:
            result = service.rewrite_for_retrieval("那成都呢", _history())
        finally:
            clear_trace()

        assert result == "那成都呢"
        assert trace.rewritten_query is None
        assert trace.spans[0]["meta"]["status"] == "failed"
