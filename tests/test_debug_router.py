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
