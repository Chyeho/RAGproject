# -*- coding: utf-8 -*-
'''缓存层：答案缓存（问答语义）+ 通用 TTL 缓存（统计等只读聚合）
+ 嵌入向量缓存 + 检索结果缓存

后续要接 Redis 时，保持各自的方法签名不变（AnswerCache：get/put/bump_kb_version；
TTLCache：get/set/clear；EmbeddingCache / RetrievalCache：get/set/clear），
把内部存储换掉即可，调用方无需改动。
'''
from app.service.cache.answer_cache import AnswerCache, answer_cache, cache_enabled
from app.service.cache.embedding_cache import EmbeddingCache
from app.service.cache.retrieval_cache import (
    RetrievalCache,
    retrieval_cache,
    retrieval_cache_enabled,
)
from app.service.cache.ttl_cache import TTLCache
from app.utils.config_handler import cache_conf

# 统计接口缓存：聚合查询结果，TTL 内重复访问直接复用
stats_cache = TTLCache(
    ttl_seconds=cache_conf.get("STATS_CACHE_TTL_SECONDS", 60),
    max_entries=32,
)

# 嵌入向量缓存：query → 向量，避免重复调用 DashScope 嵌入接口
embed_cache = EmbeddingCache(
    ttl_seconds=cache_conf.get("EMBED_CACHE_TTL_SECONDS", 86400),
    max_entries=cache_conf.get("EMBED_CACHE_MAX_ENTRIES", 500),
)


def stats_cache_enabled() -> bool:
    '''统计缓存开关（cache_config.yml / 同名环境变量）'''
    return bool(cache_conf.get("ENABLE_STATS_CACHE", True))


def embed_cache_enabled() -> bool:
    '''嵌入缓存开关（cache_config.yml / 同名环境变量）'''
    return bool(cache_conf.get("ENABLE_EMBED_CACHE", True))


def clear_kb_caches() -> None:
    '''知识库内容变化后的统一失效：答案缓存换版本号、检索/统计缓存直接清空

    调用点：文档上传成功、删除文档、向量化完成（见 routers/documents.py）。
    '''
    answer_cache.bump_kb_version()
    retrieval_cache.clear()
    stats_cache.clear()


_STAT_FIELDS = ("entries", "hits", "misses", "hitRate", "ttlSeconds", "maxEntries")


def cache_stats() -> dict:
    '''四个缓存当前的运行指标，供统计页展示

    命中率是"进程内累计值"，服务重启后归零——它衡量的是这段运行期内的有效性，
    不是历史总量，展示时要在界面上说清楚。
    '''
    answer_stats = answer_cache.stats()
    items = [
        ("answer", "答案缓存", cache_enabled(), answer_stats),
        ("retrieval", "检索结果缓存", retrieval_cache_enabled(), retrieval_cache.stats()),
        ("embedding", "嵌入向量缓存", embed_cache_enabled(), embed_cache.stats()),
        ("stats", "统计接口缓存", stats_cache_enabled(), stats_cache.stats()),
    ]

    rows: list[dict] = []
    for key, name, enabled, stats in items:
        row = {"key": key, "name": name, "enabled": bool(enabled)}
        row.update({field: stats.get(field, 0) for field in _STAT_FIELDS})
        if key == "answer":
            row["kbVersion"] = stats.get("kb_version", 0)
        rows.append(row)

    hits = sum(row["hits"] for row in rows)
    misses = sum(row["misses"] for row in rows)
    total = hits + misses
    return {
        "list": rows,
        "overall": {
            "hits": hits,
            "misses": misses,
            "hitRate": round(hits / total, 4) if total else 0.0,
            "entries": sum(row["entries"] for row in rows),
        },
    }


__all__ = [
    "AnswerCache", "answer_cache", "cache_enabled",
    "TTLCache", "stats_cache", "stats_cache_enabled",
    "EmbeddingCache", "embed_cache", "embed_cache_enabled",
    "RetrievalCache", "retrieval_cache", "retrieval_cache_enabled",
    "clear_kb_caches", "cache_stats",
]
