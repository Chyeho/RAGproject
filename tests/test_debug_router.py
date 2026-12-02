# -*- coding: utf-8 -*-
'''调试路由（/api/debug）测试：开关、鉴权依赖、列表与详情返回结构'''
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dependencies import require_admin
from app.models.users import User
from app.routers import debug
from app.utils.config_handler import hybrid_conf


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(debug.router)

    async def _admin():
        return User(id=1, username="admin", role="admin")

    app.dependency_overrides[require_admin] = _admin
    return TestClient(app)


@pytest.fixture
def trace_enabled(monkeypatch):
    monkeypatch.setitem(hybrid_conf, "ENABLE_TRACE_API", True)


def test_list_returns_ok(trace_enabled):
    rows = {"list": [{"trace_id": "t1", "query": "考勤", "total_ms": 1200}], "total": 1, "page": 1, "size": 20}
    with patch("app.routers.debug.list_traces", return_value=rows):
        resp = _client().get("/api/debug/traces?page=1&size=20")

    body = resp.json()
    assert resp.status_code == 200
    assert body["code"] == 0
    assert body["data"]["total"] == 1


def test_list_blocked_when_disabled(monkeypatch):
    monkeypatch.setitem(hybrid_conf, "ENABLE_TRACE_API", False)
    body = _client().get("/api/debug/traces").json()

    assert body["code"] == 4044
    assert "ENABLE_TRACE_API" in body["message"]


def test_detail_not_found(trace_enabled):
    with patch("app.routers.debug.get_trace", return_value=None):
        body = _client().get("/api/debug/trace/not-exist").json()

    assert body["code"] == 4045


def test_detail_returns_spans(trace_enabled):
    detail = {"trace_id": "t1", "spans": [{"name": "检索", "start_ms": 3, "duration_ms": 420}]}
    with patch("app.routers.debug.get_trace", return_value=detail):
        body = _client().get("/api/debug/trace/t1").json()

    assert body["data"]["spans"][0]["name"] == "检索"


def test_detail_finds_record_from_yesterday(tmp_path):
    '''列表会跨天展示记录（今天+昨天），详情必须同样能查到

    回归点：曾出现「列表里点开昨天的记录 → trace 不存在或已过期」，
    原因是 list_traces 读今天+昨天、get 只读今天。
    '''
    import json
    from datetime import datetime, timedelta

    from app.service.observability import trace as trace_mod

    recorder = trace_mod.TraceRecorder(trace_dir=str(tmp_path), log_level="full")
    yesterday = datetime.now() - timedelta(days=1)
    record = {
        "trace_id": "old-1",
        "query": "昨天的问题",
        "route": "rag_direct",
        "total_ms": 100,
        "spans": [],
    }
    (tmp_path / f"{yesterday.strftime('%Y%m%d')}.jsonl").write_text(
        json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    with patch.object(trace_mod, "get_trace_recorder", return_value=recorder):
        detail = trace_mod.get_trace("old-1")
        rows = trace_mod.list_traces()

    assert detail is not None, "昨天落盘的 trace 必须能被详情接口查到"
    assert detail["query"] == "昨天的问题"
    assert any(item["trace_id"] == "old-1" for item in rows["list"]), "列表与详情口径应一致"


def test_detail_returns_none_for_unknown_id(tmp_path):
    '''确实不存在的 id 仍应返回 None，不能因为多扫几天就误判为存在'''
    from app.service.observability import trace as trace_mod

    recorder = trace_mod.TraceRecorder(trace_dir=str(tmp_path), log_level="full")
    with patch.object(trace_mod, "get_trace_recorder", return_value=recorder):
        assert trace_mod.get_trace("no-such-trace") is None
