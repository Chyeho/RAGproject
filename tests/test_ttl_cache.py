# -*- coding: utf-8 -*-
'''通用 TTL 缓存单元测试：命中、过期、清空、容量淘汰'''
import importlib


class _FakeTime:
    '''time 模块替身：只提供 monotonic'''

    def __init__(self, now: list[float]):
        self._now = now

    def monotonic(self) -> float:
        return self._now[0]


def _patch_time(monkeypatch, now):
    mod = importlib.import_module("app.service.cache.ttl_cache")
    monkeypatch.setattr(mod, "time", _FakeTime(now))


def test_set_get_hit(monkeypatch):
    from app.service.cache.ttl_cache import TTLCache

    now = [100.0]
    _patch_time(monkeypatch, now)
    cache = TTLCache(ttl_seconds=60)
    cache.set("overview", {"total": 3})

    assert cache.get("overview") == {"total": 3}
    assert cache.stats()["hits"] == 1


def test_miss_counts(monkeypatch):
    from app.service.cache.ttl_cache import TTLCache

    now = [100.0]
    _patch_time(monkeypatch, now)
    cache = TTLCache(ttl_seconds=60)

    assert cache.get("nope") is None
    assert cache.stats()["misses"] == 1


def test_expiry(monkeypatch):
    from app.service.cache.ttl_cache import TTLCache

    now = [100.0]
    _patch_time(monkeypatch, now)
    # 关掉 TTL 抖动，聚焦过期语义（抖动由 test_cache_jitter 覆盖）
    mod = importlib.import_module("app.service.cache.ttl_cache")
    monkeypatch.setattr(mod, "jittered_ttl", lambda ttl: float(ttl))
    cache = TTLCache(ttl_seconds=60)
    cache.set("k", "v")

    now[0] += 59
    assert cache.get("k") == "v"        # 未过期

    now[0] += 2                          # 累计 61s
    assert cache.get("k") is None        # 惰性过期
    assert cache.stats()["entries"] == 0


def test_clear(monkeypatch):
    from app.service.cache.ttl_cache import TTLCache

    now = [100.0]
    _patch_time(monkeypatch, now)
    cache = TTLCache(ttl_seconds=60)
    cache.set("a", 1)
    cache.set("b", 2)

    cache.clear()
    assert cache.get("a") is None
    assert cache.stats()["entries"] == 0


def test_eviction_keeps_latest(monkeypatch):
    from app.service.cache.ttl_cache import TTLCache

    now = [100.0]
    _patch_time(monkeypatch, now)
    cache = TTLCache(ttl_seconds=60, max_entries=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.get("a")          # a 变为最近使用
    cache.set("c", 3)       # 淘汰 b

    assert cache.get("a") == 1
    assert cache.get("b") is None
    assert cache.get("c") == 3


def test_stats_hit_rate(monkeypatch):
    from app.service.cache.ttl_cache import TTLCache

    now = [100.0]
    _patch_time(monkeypatch, now)
    cache = TTLCache(ttl_seconds=30)
    cache.set("k", "v")
    cache.get("k")
    cache.get("miss")

    stats = cache.stats()
    assert stats["hitRate"] == 0.5
    assert stats["ttlSeconds"] == 30
