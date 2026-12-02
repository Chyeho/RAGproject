# -*- coding: utf-8 -*-
'''缓存指标测试：四个缓存的指标聚合，以及 /api/statistics/cache 的返回结构'''
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dependencies import get_current_user
from app.models.users import User
from app.routers import statistics
from app.service.cache import answer_cache, cache_stats


def _test_app() -> FastAPI:
    '''独立 FastAPI 实例（不触发 main.py 的 lifespan 建表）'''
    app = FastAPI()
    app.include_router(statistics.router)

    async def _user():
        return User(id=1, username="tester", role="admin")

    app.dependency_overrides[get_current_user] = _user
    return app


def test_cache_stats_shape():
    data = cache_stats()

    assert [row["key"] for row in data["list"]] == ["answer", "retrieval", "embedding", "stats"]
    for row in data["list"]:
        for field in ("name", "enabled", "entries", "hits", "misses", "hitRate", "ttlSeconds", "maxEntries"):
            assert field in row, f"缺少字段 {field}"
        assert 0.0 <= row["hitRate"] <= 1.0

    # 只有答案缓存带知识库版本号（其他缓存失效靠清空，不靠版本）
    assert "kbVersion" in data["list"][0]
    assert "overall" in data


def test_miss_increases_overall_counter():
    before = cache_stats()["overall"]["misses"]

    answer_cache.get("__不存在的键__")          # 制造一次未命中

    after = cache_stats()["overall"]["misses"]
    assert after == before + 1


def test_overall_hit_rate_matches_counters():
    overall = cache_stats()["overall"]
    total = overall["hits"] + overall["misses"]

    if total:
        assert abs(overall["hitRate"] - overall["hits"] / total) < 1e-4
    else:
        assert overall["hitRate"] == 0.0


def test_cache_endpoint():
    client = TestClient(_test_app())
    resp = client.get("/api/statistics/cache")

    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert {row["key"] for row in body["data"]["list"]} == {
        "answer", "retrieval", "embedding", "stats",
    }
