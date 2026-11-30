# -*- coding: utf-8 -*-
'''嵌入向量缓存：相同文本不重复调用 DashScope 嵌入接口

只缓存**单条查询向量**（`embed_query`），不缓存文档批量嵌入：
- 提问是高频重复动作（同一问题反复问、评测集重复问法），收益直接；
- 文档批量嵌入有 md5 去重兜底（同一文件不会重复向量化），缓存收益低，
  而一条文档动辄上百个 chunk，全缓存会吃掉几十 MB 内存。

key 含模型名：切换嵌入模型后不会拿到旧模型的向量。
'''
import hashlib

from app.service.cache.ttl_cache import TTLCache


class EmbeddingCache:
    '''文本 → 向量 的 TTL 缓存（按模型隔离）'''

    def __init__(self, ttl_seconds: int = 86400, max_entries: int = 500):
        # 直接复用通用 TTL 缓存：同样的过期 + LRU 淘汰 + 命中率统计
        self._cache = TTLCache(ttl_seconds=ttl_seconds, max_entries=max_entries)

    @staticmethod
    def _key(model: str, text: str) -> str:
        # 文本可能很长，用摘要做 key；模型名放前面防止跨模型串味
        digest = hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()
        return f"{model}:{digest}"

    def get(self, model: str, text: str) -> list[float] | None:
        return self._cache.get(self._key(model, text))

    def set(self, model: str, text: str, vector: list[float]) -> None:
        if vector:
            self._cache.set(self._key(model, text), vector)

    def clear(self) -> None:
        self._cache.clear()

    def stats(self) -> dict:
        return self._cache.stats()
