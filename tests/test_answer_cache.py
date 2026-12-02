# -*- coding: utf-8 -*-
'''答案缓存单元测试：TTL 过期、LRU 淘汰、版本号失效、查询归一化'''
import pytest

from app.service.cache.answer_cache import AnswerCache, normalize_query


def _cache(ttl=1800, max_entries=500):
    return AnswerCache(ttl_seconds=ttl, max_entries=max_entries)


class _FakeTime:
    '''time 模块替身：只提供 monotonic，避免改动全局 time 影响其它测试'''

    def __init__(self, now: list[float]):
        self._now = now

    def monotonic(self) -> float:
        return self._now[0]


def test_put_get_hit():
    cache = _cache()
    cache.put("考勤制度是什么", "员工需提前申请。", [{"documentName": "制度.pdf"}])
    got = cache.get("考勤制度是什么")

    assert got["answer"] == "员工需提前申请。"
    assert got["citations"][0]["documentName"] == "制度.pdf"
    assert cache.stats()["hits"] == 1


def test_miss_returns_none_and_counts():
    cache = _cache()
    assert cache.get("不存在的问题") is None
    assert cache.stats()["misses"] == 1


def test_query_normalized():
    '''首尾空白与多余空格不应产生两个 key'''
    cache = _cache()
    cache.put("  考勤   制度  ", "答案")
    assert cache.get("考勤 制度")["answer"] == "答案"
    assert normalize_query("  a   b  ") == "a b"


def test_empty_answer_not_cached():
    cache = _cache()
    cache.put("q", "")
    assert cache.get("q") is None


def test_ttl_expiry(monkeypatch):
    now = [1000.0]
    # 替换模块内引用的 time 对象，避免真的等 10 秒
    import importlib
    mod = importlib.import_module("app.service.cache.answer_cache")
    monkeypatch.setattr(mod, "time", _FakeTime(now))
    # 本用例只验证"过期"语义，把 TTL 抖动固定为 0（抖动本身由 test_cache_jitter 覆盖）
    monkeypatch.setattr(mod, "jittered_ttl", lambda ttl: float(ttl))
    cache = _cache(ttl=10)

    cache.put("q", "答案")
    now[0] += 5
    assert cache.get("q") is not None       # 未过期

    now[0] += 6                              # 累计 11s > ttl
    assert cache.get("q") is None            # 惰性过期
    assert cache.stats()["entries"] == 0


def test_lru_eviction():
    cache = _cache(max_entries=2)
    cache.put("q1", "a1")
    cache.put("q2", "a2")
    cache.get("q1")            # q1 变成最近使用
    cache.put("q3", "a3")      # 应淘汰 q2

    assert cache.get("q1") is not None
    assert cache.get("q2") is None
    assert cache.get("q3") is not None


def test_bump_version_invalidates_all():
    cache = _cache()
    cache.put("q", "旧答案")
    assert cache.get("q") is not None

    cache.bump_kb_version()                   # 知识库变更
    assert cache.get("q") is None             # 旧 key 不再命中
    assert cache.stats()["entries"] == 0
    assert cache.kb_version == 2


def test_stats_hit_rate():
    cache = _cache()
    cache.put("q", "a")
    cache.get("q")      # hit
    cache.get("x")      # miss
    stats = cache.stats()

    assert stats["hits"] == 1 and stats["misses"] == 1
    assert stats["hitRate"] == 0.5
    assert stats["ttlSeconds"] == 1800


@pytest.mark.parametrize("query,expected", [
    ("", ""),
    ("  a  ", "a"),
    ("a\t\nb", "a b"),
])
def test_normalize_query(query, expected):
    assert normalize_query(query) == expected


class TestContextKey:
    '''多轮缓存：历史指纹进 key，历史变了不能复用旧答案'''

    def test_same_context_hits(self):
        cache = _cache()
        cache.put("那成都呢", "成都 600 元。", context="abc123")

        assert cache.get("那成都呢", context="abc123")["answer"] == "成都 600 元。"

    def test_different_context_misses(self):
        cache = _cache()
        cache.put("那成都呢", "成都 600 元。", context="abc123")

        assert cache.get("那成都呢", context="def456") is None

    def test_no_context_does_not_see_multi_turn_entry(self):
        '''首轮 key 与多轮 key 不能互相命中'''
        cache = _cache()
        cache.put("那成都呢", "成都 600 元。", context="abc123")

        assert cache.get("那成都呢") is None


def test_history_fingerprint():
    from langchain_core.messages import AIMessage, HumanMessage

    from app.routers.chat import _history_fingerprint

    assert _history_fingerprint([]) == ""

    first = [HumanMessage(content="上海的住宿标准是多少"), AIMessage(content="800 元")]
    first_again = [HumanMessage(content="上海的住宿标准是多少"), AIMessage(content="800 元")]
    longer = first + [HumanMessage(content="那成都呢"), AIMessage(content="600 元")]

    assert _history_fingerprint(first) == _history_fingerprint(first_again)
    assert _history_fingerprint(first) != _history_fingerprint(longer)
