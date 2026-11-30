# -*- coding: utf-8 -*-
'''缓存层：答案缓存（问答语义）+ 通用 TTL 缓存（统计等只读聚合）

后续要接 Redis 时，保持各自的方法签名不变（AnswerCache：get/put/bump_kb_version；
TTLCache：get/set/clear），把内部存储换掉即可，调用方无需改动。
'''
from app.service.cache.answer_cache import AnswerCache, answer_cache, cache_enabled
from app.service.cache.ttl_cache import TTLCache
from app.utils.config_handler import cache_conf

# 统计接口缓存：聚合查询结果，TTL 内重复访问直接复用
stats_cache = TTLCache(
    ttl_seconds=cache_conf.get("STATS_CACHE_TTL_SECONDS", 60),
    max_entries=32,
)


def stats_cache_enabled() -> bool:
    '''统计缓存开关（cache_config.yml / 同名环境变量）'''
    return bool(cache_conf.get("ENABLE_STATS_CACHE", True))


__all__ = [
    "AnswerCache", "answer_cache", "cache_enabled",
    "TTLCache", "stats_cache", "stats_cache_enabled",
]
