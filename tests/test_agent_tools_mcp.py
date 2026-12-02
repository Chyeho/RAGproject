# -*- coding: utf-8 -*-
'''Agent 工具调用 / MCP 风格工具清单测试（模型与 DB 全 mock，全离线）'''
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dependencies import require_admin
from app.models.users import User
from app.routers import debug
from app.service.agent.react_parser import parse_react_output
from app.service.agent.simple_react import SimpleReAct
from app.service.agent.tools.kb_stats_tool import build_kb_stats_tool
from app.service.agent.tools.tool_descriptors import list_tool_descriptors
from app.service.agent.tools.tool_registry import ToolRegistry
from app.utils.config_handler import hybrid_conf


def test_kb_stats_overview_uses_injected_getter():
    getter_calls = []

    def fake_getter(metric):
        getter_calls.append(metric)
        return {"totalDocuments": 12, "totalSize": 2048, "vectorizeSuccess": 11, "vectorizeFailed": 1}

    result = build_kb_stats_tool(fake_getter)({"metric": "overview"})
    assert getter_calls == ["overview"]
    assert result.observation["result"]["totalDocuments"] == 12
    assert "12 篇文档" in result.observation["explanation"]
    assert any(e["label"] == "文档总数" for e in result.observation["evidence"])


def test_kb_stats_file_type_distribution():
    result = build_kb_stats_tool(lambda _m: {"list": [{"type": "pdf", "count": 8}, {"type": "png", "count": 4}]})(
        {"metric": "file_type_distribution"}
    )
    assert "pdf 8 篇" in result.observation["explanation"]
    assert result.observation["evidence"][1]["label"] == "png"


def test_kb_stats_invalid_metric_and_getter_error():
    tool = build_kb_stats_tool(lambda _m: {})
    assert tool({"metric": "unknown"}).observation["error"] == "invalid_metric"

    def boom(_m):
        raise RuntimeError("db down")

    failed = build_kb_stats_tool(boom)({})
    assert failed.observation["error"] == "stats_failed"
    assert "db down" in failed.observation["detail"]


def test_kb_stats_decimal_result_is_json_serializable():
    '''SQL 的 SUM(file_size) 返回 Decimal，工具结果要能进 trace 与 LLM 消息

    回归点：曾报「回答生成失败：Object of type Decimal is not JSON serializable」，
    因为 observation 会被 json.dumps 写进 trace 与提示词。
    '''
    import json
    from decimal import Decimal

    result = build_kb_stats_tool(
        lambda _m: {
            "totalDocuments": 11,
            "totalSize": Decimal("494647"),
            "vectorizeSuccess": 10,
            "vectorizeFailed": 1,
        }
    )({"metric": "overview"})

    json.dumps(result.observation, ensure_ascii=False)  # 不应抛异常
    assert result.observation["result"]["totalSize"] == 494647
    assert isinstance(result.observation["result"]["totalSize"], int)
    assert "483.1 KB" in result.observation["explanation"]


def test_kb_stats_decimal_fraction_kept_as_float():
    '''非整数 Decimal 要转 float，不能悄悄丢小数'''
    from decimal import Decimal

    result = build_kb_stats_tool(
        lambda _m: {"totalDocuments": 1, "totalSize": Decimal("1536.5")}
    )({"metric": "overview"})

    assert result.observation["result"]["totalSize"] == 1536.5
    assert isinstance(result.observation["result"]["totalSize"], float)


def test_react_parser_accepts_kb_stats():
    decision = parse_react_output(
        '{"thought":"查统计","action":"kb_stats","action_input":{"metric":"overview"}}'
    )
    assert decision.action == "kb_stats"
    assert decision.action_input["metric"] == "overview"


def test_react_can_call_kb_stats_then_final_answer():
    class FakeModel:
        def __init__(self):
            self.outputs = [
                '{"thought":"先查统计","action":"kb_stats","action_input":{"metric":"overview"}}',
                '{"thought":"已有数字证据","action":"final_answer","action_input":{"answer":"共 12 篇文档"}}',
            ]

        def invoke(self, _prompt):
            return SimpleNamespace(content=self.outputs.pop(0))

    registry = ToolRegistry()
    registry.register("kb_stats", build_kb_stats_tool(
        lambda _m: {"totalDocuments": 12, "totalSize": 1024, "vectorizeSuccess": 12, "vectorizeFailed": 0}
    ))
    react = SimpleReAct(
        chat_model=FakeModel(), tools=registry, max_steps=3,
        timeout_ms=30000, tool_timeout_ms=10000, prompt_template="<<HISTORY>><<QUERY>><<OBSERVATIONS>>",
    )
    result = react.run("知识库里有多少文档")

    assert result.ok is True
    assert result.answer == "共 12 篇文档"
    assert result.tool_calls == 1
    assert result.steps[0]["action"] == "kb_stats"
    assert "12 篇文档" in str(result.steps[0]["observation"])


def test_descriptors_are_mcp_style():
    tools = list_tool_descriptors()
    assert [t["name"] for t in tools] == ["rag_search", "compare_calc", "kb_stats"]
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"
        assert isinstance(tool["inputSchema"]["properties"], dict)
    stats = tools[2]
    assert stats["inputSchema"]["properties"]["metric"]["enum"] == ["overview", "file_type_distribution"]

    # 返回副本，避免调用方污染模块级常量
    tools[0]["name"] = "changed"
    assert list_tool_descriptors()[0]["name"] == "rag_search"


def test_prompt_and_router_rules_mention_kb_stats():
    prompt_path = Path(__file__).resolve().parents[1] / "backend/app/prompts/react_complex.txt"
    rules_path = Path(__file__).resolve().parents[1] / "backend/app/config/router_rules.yml"
    assert "kb_stats" in prompt_path.read_text(encoding="utf-8")
    assert "kb_stats" in rules_path.read_text(encoding="utf-8")


def test_debug_tools_endpoint(monkeypatch):
    monkeypatch.setitem(hybrid_conf, "ENABLE_TRACE_API", True)
    app = FastAPI()
    app.include_router(debug.router)

    async def _admin():
        return User(id=1, username="admin", role="admin")

    app.dependency_overrides[require_admin] = _admin
    body = TestClient(app).get("/api/debug/tools").json()

    assert body["code"] == 0
    assert body["data"]["total"] == 3
    assert body["data"]["list"][2]["name"] == "kb_stats"


def test_debug_tools_blocked_when_disabled(monkeypatch):
    monkeypatch.setitem(hybrid_conf, "ENABLE_TRACE_API", False)
    app = FastAPI()
    app.include_router(debug.router)

    async def _admin():
        return User(id=1, username="admin", role="admin")

    app.dependency_overrides[require_admin] = _admin
    body = TestClient(app).get("/api/debug/tools").json()
    assert body["code"] == 4044
