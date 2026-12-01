# -*- coding: utf-8 -*-
'''检索结果缓存测试：命中、Document 重建、版本隔离、空结果不缓存、与 retrieve 的接线'''
import pytest
from langchain_core.documents import Document

from app.service.cache.answer_cache import answer_cache
from app.service.cache.retrieval_cache import RetrievalCache


def _docs():
    return [
        Document(page_content="考勤制度：需提前申请", metadata={"vector_id": "v1", "document_id": 1}),
        Document(page_content="报销标准：按城市分级", metadata={"vector_id": "v2", "document_id": 2}),
    ]


@pytest.fixture(autouse=True)
def _reset_kb_version():
    '''版本号是全局的，用例间保持一致，避免相互影响'''
    yield


def test_set_get_roundtrip():
    cache = RetrievalCache(ttl_seconds=60)
    cache.set("考勤怎么算", _docs())

    got = cache.get("考勤怎么算")
    assert got is not None and len(got) == 2
    assert got[0].page_content.startswith("考勤制度")
    assert got[0].metadata["document_id"] == 1


def test_returns_fresh_documents():
    '''每次命中都重建 Document，调用方改动不会污染缓存'''
    cache = RetrievalCache(ttl_seconds=60)
    cache.set("q", _docs())

    first = cache.get("q")
    first[0].metadata["document_id"] = 999          # 模拟下游篡改
    second = cache.get("q")

    assert second[0].metadata["document_id"] == 1


def test_empty_result_not_cached():
    '''检索不到时不缓存，避免新文档入库后仍长时间返回空'''
    cache = RetrievalCache(ttl_seconds=60)
    cache.set("冷门问题", [])

    assert cache.get("冷门问题") is None
    assert cache.stats()["entries"] == 0


def test_query_normalized():
    cache = RetrievalCache(ttl_seconds=60)
    cache.set("  考勤   制度 ", _docs())

    assert cache.get("考勤 制度") is not None


def test_kb_version_isolation():
    '''知识库版本变化后旧结果不再命中'''
    cache = RetrievalCache(ttl_seconds=60)
    cache.set("q", _docs())
    assert cache.get("q") is not None

    answer_cache.bump_kb_version()                  # 模拟文档上传/删除
    assert cache.get("q") is None


def test_clear():
    cache = RetrievalCache(ttl_seconds=60)
    cache.set("q", _docs())

    cache.clear()
    assert cache.get("q") is None


def test_rag_service_retrieve_uses_cache(monkeypatch):
    '''RagSummarizeService.retrieve：第二次相同 query 不再调用 retriever'''
    from app.service.rag import rag_service as module

    calls = []

    class FakeRetriever:
        def invoke(self, query):
            calls.append(query)
            return _docs()

    service = module.RagSummarizeService.__new__(module.RagSummarizeService)  # 跳过 __init__ 的重量级依赖
    service.retriever = FakeRetriever()

    monkeypatch.setattr(module, "retrieval_cache_enabled", lambda: True)
    monkeypatch.setattr(module, "retrieval_cache", RetrievalCache(ttl_seconds=60))

    first = service.retrieve("考勤怎么算")
    second = service.retrieve("考勤怎么算")

    assert len(calls) == 1, "第二次应命中缓存，不再调用检索链路"
    assert len(first) == len(second) == 2

    # top_k 在命中后本地截断，不影响缓存内容
    assert len(service.retrieve("考勤怎么算", top_k=1)) == 1
    assert len(calls) == 1
