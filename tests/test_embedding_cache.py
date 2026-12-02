# -*- coding: utf-8 -*-
'''嵌入向量缓存测试：命中、模型隔离、空向量不入缓存、工厂接线'''
import importlib

import pytest


class _FakeTime:
    def __init__(self, now: list[float]):
        self._now = now

    def monotonic(self) -> float:
        return self._now[0]


@pytest.fixture
def clean_embed_cache():
    '''每个用例前后清空全局嵌入缓存，避免相互污染'''
    from app.service.cache import embed_cache
    embed_cache.clear()
    yield embed_cache
    embed_cache.clear()


def test_set_get(clean_embed_cache):
    from app.service.cache.embedding_cache import EmbeddingCache

    cache = EmbeddingCache(ttl_seconds=60)
    cache.set("m1", "考勤制度", [0.1, 0.2])

    assert cache.get("m1", "考勤制度") == [0.1, 0.2]
    assert cache.get("m1", "别的问题") is None


def test_model_isolation(clean_embed_cache):
    '''换嵌入模型后不能拿到旧模型的向量'''
    from app.service.cache.embedding_cache import EmbeddingCache

    cache = EmbeddingCache(ttl_seconds=60)
    cache.set("text-embedding-v4", "同一句话", [0.1])

    assert cache.get("bge-m3", "同一句话") is None


def test_empty_vector_not_cached(clean_embed_cache):
    from app.service.cache.embedding_cache import EmbeddingCache

    cache = EmbeddingCache(ttl_seconds=60)
    cache.set("m1", "空", [])
    assert cache.get("m1", "空") is None


def test_ttl_expiry(clean_embed_cache):
    from app.service.cache.embedding_cache import EmbeddingCache

    now = [100.0]
    mod = importlib.import_module("app.service.cache.ttl_cache")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(mod, "time", _FakeTime(now))
        # 关掉 TTL 抖动，聚焦过期语义（抖动由 test_cache_jitter 覆盖）
        mp.setattr(mod, "jittered_ttl", lambda ttl: float(ttl))
        cache = EmbeddingCache(ttl_seconds=10)
        cache.set("m1", "t", [1.0])
        assert cache.get("m1", "t") == [1.0]

        now[0] += 11
        assert cache.get("m1", "t") is None


def test_factory_embed_query_hits_cache(clean_embed_cache, monkeypatch):
    '''embed_query 第二次相同文本不再调用接口'''
    from app.modelFactory.factory import DashScopeTextEmbeddings

    embedder = DashScopeTextEmbeddings(model="cache-test-model")
    calls: list[list[str]] = []

    def fake_call(texts):
        calls.append(list(texts))
        return [[0.1, 0.2, 0.3] for _ in texts]

    monkeypatch.setattr(embedder, "_call_api", fake_call)

    first = embedder.embed_query("同一个问题")
    second = embedder.embed_query("同一个问题")
    assert first == second == [0.1, 0.2, 0.3]
    assert len(calls) == 1, "第二次应命中缓存，不应再调用接口"

    embedder.embed_query("另一个问题")
    assert len(calls) == 2


def test_factory_embed_documents_not_cached(clean_embed_cache, monkeypatch):
    '''文档批量嵌入不缓存：重复调用仍走接口（体量大，且有 md5 去重兜底）'''
    from app.modelFactory.factory import DashScopeTextEmbeddings

    embedder = DashScopeTextEmbeddings(model="cache-test-model")
    calls: list[list[str]] = []

    def fake_call(texts):
        calls.append(list(texts))
        return [[0.5] for _ in texts]

    monkeypatch.setattr(embedder, "_call_api", fake_call)

    embedder.embed_documents(["文档块"])
    embedder.embed_documents(["文档块"])
    assert len(calls) == 2
