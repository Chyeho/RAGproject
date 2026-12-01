# -*- coding: utf-8 -*-
'''TTL 抖动测试：取值范围、边界、以及四个缓存是否真的用上了抖动

抖动的作用：同一批写入的缓存不在同一秒集体过期，把回源压力摊平（防"缓存雪崩"
的最小版本）。这里用「固定随机数」的方式验证边界，不依赖真实随机。
'''
import importlib

import pytest


class _FakeTime:
    def __init__(self, now: list[float]):
        self._now = now

    def monotonic(self) -> float:
        return self._now[0]


class _FixedRandom:
    '''把 random.uniform 固定成某个分位数，便于断言确切边界'''

    def __init__(self, fraction: float):
        self.fraction = fraction          # 0.0 → 下界，1.0 → 上界

    def uniform(self, low: float, high: float) -> float:
        return low + (high - low) * self.fraction


def _patch_random(monkeypatch, fraction: float):
    mod = importlib.import_module("app.service.cache.jitter")
    monkeypatch.setattr(mod, "random", _FixedRandom(fraction))


def test_jitter_within_range():
    from app.service.cache.jitter import jittered_ttl

    values = [jittered_ttl(100, 0.15) for _ in range(200)]

    assert all(85 <= v <= 115 for v in values), "TTL 抖出了 ±15% 的范围"
    assert len({round(v, 3) for v in values}) > 20, "抖动没生效，所有值都一样"


def test_zero_ttl_not_jittered():
    from app.service.cache.jitter import jittered_ttl

    assert jittered_ttl(0) == 0
    assert jittered_ttl(-5) == -5


def test_zero_ratio_not_jittered():
    from app.service.cache.jitter import jittered_ttl

    assert jittered_ttl(600, 0) == 600


def test_ttl_cache_expires_later_when_jitter_up(monkeypatch):
    '''抖动取上界：TTL=100 时，第 110 秒仍在缓存里'''
    from app.service.cache.ttl_cache import TTLCache

    now = [1000.0]
    monkeypatch.setattr("app.service.cache.ttl_cache.time", _FakeTime(now))
    _patch_random(monkeypatch, 1.0)              # 取上界 → 115 秒

    cache = TTLCache(ttl_seconds=100)
    cache.set("k", "v")

    now[0] += 110
    assert cache.get("k") == "v"


def test_ttl_cache_expires_earlier_when_jitter_down(monkeypatch):
    '''抖动取下界：TTL=100 时，第 86 秒已过期（85 秒有效期）'''
    from app.service.cache.ttl_cache import TTLCache

    now = [1000.0]
    monkeypatch.setattr("app.service.cache.ttl_cache.time", _FakeTime(now))
    _patch_random(monkeypatch, 0.0)              # 取下界 → 85 秒

    cache = TTLCache(ttl_seconds=100)
    cache.set("k", "v")

    now[0] += 86
    assert cache.get("k") is None


def test_answer_cache_uses_jitter(monkeypatch):
    '''答案缓存独立实现 TTL，也要吃到抖动'''
    from app.service.cache.answer_cache import AnswerCache

    now = [1000.0]
    # 注意：不能用字符串目标 "…answer_cache.time"，因为 app.service.cache 里
    # answer_cache 这个名字被单例实例占用，pytest 会解析到实例上而报 AttributeError
    mod = importlib.import_module("app.service.cache.answer_cache")
    monkeypatch.setattr(mod, "time", _FakeTime(now))
    _patch_random(monkeypatch, 0.0)              # 取下界 → TTL×0.85

    cache = AnswerCache(ttl_seconds=100)
    cache.put("问题", "答案")

    now[0] += 86
    assert cache.get("问题") is None
