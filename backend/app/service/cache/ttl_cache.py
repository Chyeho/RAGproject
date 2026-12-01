# -*- coding: utf-8 -*-
'''通用 TTL 缓存：给「算一次能用一会儿」的只读结果用（如统计聚合）

与 AnswerCache 的区别：
- AnswerCache 面向问答语义（查询归一化 + 知识库版本号失效）
- TTLCache 只做最朴素的 key → value + 过期 + 容量控制，供统计类接口复用

两者都放在进程内存里：单实例部署够用；换 Redis 时保持 get / set / clear 三个方法即可。
'''
import threading
import time
from collections import OrderedDict

from app.service.cache.jitter import jittered_ttl


class TTLCache:
    '''线程安全的 TTL + LRU 缓存'''

    def __init__(self, ttl_seconds: int = 60, max_entries: int = 200):
        self.ttl = int(ttl_seconds)
        self.max_entries = max(1, int(max_entries))
        self._store: "OrderedDict[str, tuple[float, object]]" = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str):
        '''未命中或已过期返回 None（惰性过期，读到才删）'''
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                self.misses += 1
                return None
            expire_at, value = item
            if expire_at <= now:
                self._store.pop(key, None)
                self.misses += 1
                return None
            self._store.move_to_end(key)
            self.hits += 1
            return value

    def set(self, key: str, value) -> None:
        # TTL 带抖动：同一批写入的 key 不会在同一秒集体过期（见 jitter.py）
        expire_at = time.monotonic() + jittered_ttl(self.ttl)
        with self._lock:
            self._store[key] = (expire_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self.max_entries:
                self._store.popitem(last=False)

    def clear(self) -> None:
        '''数据变化时主动清空（比等 TTL 过期更及时）'''
        with self._lock:
            self._store.clear()

    def stats(self) -> dict:
        with self._lock:
            entries = len(self._store)
            hits, misses = self.hits, self.misses
        total = hits + misses
        return {
            "entries": entries,
            "hits": hits,
            "misses": misses,
            "hitRate": round(hits / total, 4) if total else 0.0,
            "ttlSeconds": self.ttl,
            "maxEntries": self.max_entries,
        }
