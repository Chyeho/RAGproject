# -*- coding: utf-8 -*-
'''trace 结构、截断与落盘单元测试（全离线）'''
import json
import os

from app.service.observability.trace import Trace, TraceRecorder


class TestTrace:
    def test_to_dict_fields_and_truncate(self):
        trace = Trace(query="测试问题")
        trace.set_route({"route": "react_complex", "reason": "命中对比", "matched_rules": ["compare"], "score": 2})
        trace.add_step(1, "需要检索", "rag_search", {"query": "差旅"},
                       {"passages": [{"text": "很长" * 100}]}, 12)
        trace.add_tool_call()
        trace.mark_fallback("timeout")
        trace.finish("rag_direct_fallback", 100)

        data = trace.to_dict(include_steps=True, max_text_chars=10)
        assert data["route"] == "react_complex"
        assert data["matched_rules"] == ["compare"]
        assert data["tool_calls"] == 1
        assert data["fallback"] is True
        assert data["fallback_reason"] == "timeout"
        assert data["answer_source"] == "rag_direct_fallback"
        assert data["total_ms"] == 100
        assert data["steps"][0]["observation"]["passages"][0]["text"] == "很长很长很长很长很长...(truncated)"

    def test_summary_omits_steps(self):
        trace = Trace(query="q")
        trace.add_step(1, "t", "rag_search", {}, {}, 1)
        assert "steps" not in trace.to_dict(include_steps=False)


class TestTraceRecorder:
    def test_persist_full_and_get(self, tmp_path):
        recorder = TraceRecorder(trace_dir=str(tmp_path), log_level="full", text_max_chars=20)
        trace = recorder.start("问题")
        trace.add_step(1, "thought", "rag_search", {"query": "q"}, {"text": "x" * 100}, 5)
        data = recorder.finish(trace, "react")

        assert data["steps"][0]["observation"]["text"].endswith("...(truncated)")
        files = list(tmp_path.glob("*.jsonl"))
        assert len(files) == 1
        line = files[0].read_text(encoding="utf-8").strip()
        persisted = json.loads(line)
        assert persisted["trace_id"] == trace.trace_id
        assert "steps" in persisted
        assert recorder.get(trace.trace_id)["trace_id"] == trace.trace_id

    def test_summary_persist_without_steps(self, tmp_path):
        recorder = TraceRecorder(trace_dir=str(tmp_path), log_level="summary")
        trace = recorder.start("问题")
        trace.add_step(1, "t", "rag_search", {}, {}, 1)
        recorder.finish(trace, "rag_direct")
        persisted = json.loads(next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").strip())
        assert "steps" not in persisted
        # 内存缓存仍保留完整步骤，供调试接口使用
        assert "steps" in recorder.get(trace.trace_id)

    def test_off_does_not_persist(self, tmp_path):
        recorder = TraceRecorder(trace_dir=str(tmp_path), log_level="off")
        trace = recorder.start("问题")
        recorder.finish(trace, "rag_direct")
        assert list(tmp_path.glob("*.jsonl")) == []
        assert recorder.get(trace.trace_id) is None


class TestSpans:
    '''阶段耗时（瀑布图数据源）'''

    def test_add_span_and_offsets(self):
        trace = Trace(query="q")
        trace.add_span("路由判定", 0, 3, {"route": "rag_direct"})
        trace.add_span_since("检索", trace._start_monotonic + 0.5)   # 0.5s 处开始

        spans = trace.to_dict()["spans"]
        assert spans[0]["name"] == "路由判定" and spans[0]["duration_ms"] == 3
        assert spans[1]["start_ms"] >= 400            # 允许轻微调度误差

    def test_spans_kept_when_steps_ignored(self):
        '''summary 级别不落 steps，但 spans 必须保留（瀑布图依赖）'''
        trace = Trace(query="q")
        trace.add_span("生成", 0, 100)
        data = trace.to_dict(include_steps=False)
        assert "steps" not in data
        assert data["spans"][0]["name"] == "生成"

    def test_record_span_without_trace_is_noop(self):
        from app.service.observability import clear_trace, record_span
        clear_trace()
        record_span("检索", 0.0)          # 不应该抛异常

    def test_bind_trace_and_span_context(self):
        from app.service.observability import bind_trace, clear_trace, span

        trace = Trace(query="q")
        bind_trace(trace)
        try:
            with span("生成", mode="sync"):
                pass
        finally:
            clear_trace()

        assert trace.spans[0]["name"] == "生成"
        assert trace.spans[0]["meta"]["mode"] == "sync"
        assert trace.spans[0]["duration_ms"] >= 0


class TestListTraces:
    def test_list_desc_and_filter(self, tmp_path):
        from app.service.observability.trace import list_traces

        recorder = TraceRecorder(trace_dir=str(tmp_path), log_level="summary")
        for query, route in [("考勤制度", "rag_direct"), ("你好", "non_business"), ("报销标准", "rag_direct")]:
            trace = recorder.start(query)
            trace.route = route
            recorder.finish(trace, "rag_direct")

        import app.service.observability.trace as module
        original = module._default_recorder
        module._default_recorder = recorder
        try:
            data = list_traces(page=1, size=10)
            assert data["total"] == 3
            assert data["list"][0]["query"] == "报销标准"       # 新的在前

            filtered = list_traces(page=1, size=10, keyword="考勤")
            assert filtered["total"] == 1

            by_route = list_traces(page=1, size=10, route="non_business")
            assert by_route["total"] == 1

            paged = list_traces(page=2, size=2)
            assert len(paged["list"]) == 1 and paged["total"] == 3
        finally:
            module._default_recorder = original

    def test_list_empty_when_off(self, tmp_path):
        from app.service.observability.trace import list_traces
        import app.service.observability.trace as module

        recorder = TraceRecorder(trace_dir=str(tmp_path), log_level="off")
        original = module._default_recorder
        module._default_recorder = recorder
        try:
            assert list_traces()["total"] == 0
        finally:
            module._default_recorder = original


class TestSpans:
    '''阶段耗时（瀑布图数据源）'''

    def test_add_span_and_offsets(self):
        trace = Trace(query="q")
        trace.add_span("路由判定", 0, 3, {"route": "rag_direct"})
        trace.add_span_since("检索", trace._start_monotonic + 0.5)   # 0.5s 处开始

        spans = trace.to_dict()["spans"]
        assert spans[0]["name"] == "路由判定" and spans[0]["duration_ms"] == 3
        assert spans[1]["start_ms"] >= 400            # 允许轻微调度误差

    def test_spans_kept_when_steps_ignored(self):
        '''summary 级别不落 steps，但 spans 必须保留（瀑布图依赖）'''
        trace = Trace(query="q")
        trace.add_span("生成", 0, 100)
        data = trace.to_dict(include_steps=False)
        assert "steps" not in data
        assert data["spans"][0]["name"] == "生成"

    def test_record_span_without_trace_is_noop(self):
        from app.service.observability import clear_trace, record_span
        clear_trace()
        record_span("检索", 0.0)          # 不应该抛异常

    def test_bind_trace_and_span_context(self):
        from app.service.observability import bind_trace, clear_trace, span

        trace = Trace(query="q")
        bind_trace(trace)
        try:
            with span("生成", mode="sync"):
                pass
        finally:
            clear_trace()

        assert trace.spans[0]["name"] == "生成"
        assert trace.spans[0]["meta"]["mode"] == "sync"
        assert trace.spans[0]["duration_ms"] >= 0


class TestListTraces:
    def test_list_desc_and_filter(self, tmp_path):
        from app.service.observability.trace import list_traces

        recorder = TraceRecorder(trace_dir=str(tmp_path), log_level="summary")
        for query, route in [("考勤制度", "rag_direct"), ("你好", "non_business"), ("报销标准", "rag_direct")]:
            trace = recorder.start(query)
            trace.route = route
            recorder.finish(trace, "rag_direct")

        import app.service.observability.trace as module
        original = module._default_recorder
        module._default_recorder = recorder
        try:
            data = list_traces(page=1, size=10)
            assert data["total"] == 3
            assert data["list"][0]["query"] == "报销标准"       # 新的在前

            filtered = list_traces(page=1, size=10, keyword="考勤")
            assert filtered["total"] == 1

            by_route = list_traces(page=1, size=10, route="non_business")
            assert by_route["total"] == 1

            paged = list_traces(page=2, size=2)
            assert len(paged["list"]) == 1 and paged["total"] == 3
        finally:
            module._default_recorder = original

    def test_list_empty_when_off(self, tmp_path):
        from app.service.observability.trace import list_traces
        import app.service.observability.trace as module

        recorder = TraceRecorder(trace_dir=str(tmp_path), log_level="off")
        original = module._default_recorder
        module._default_recorder = recorder
        try:
            assert list_traces()["total"] == 0
        finally:
            module._default_recorder = original
