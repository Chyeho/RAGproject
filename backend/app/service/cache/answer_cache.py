# -*- coding: utf-8 -*-
'''答案缓存：进程内 TTL + LRU，按知识库版本号隔离

为什么不用 functools.lru_cache：
- 需要**按条目过期**（知识库可能半小时不变，也可能刚改过）
- 需要在运行期让旧结果失效（bump 版本号即可，不必遍历删除）
- 需要命中率统计（演示时能直接亮出"命中率 62%"）

失效设计：知识库变更（上传 / 删除文档）→ 版本号 +1 → 缓存 key 前缀变化，
旧内容即使还在内存里也不会被命中；同时顺手清空存储，避免内存长期占用。

并发：uvicorn 单进程多协程，dict 操作本身很快，一把 threading.Lock 足够；
不要在锁内做 IO —— 这里存的都是已生成好的字符串与引用列表。
'''
import threading
import time
from collections import OrderedDict

from app.service.cache.jitter import jittered_ttl
from app.utils.config_handler import cache_conf
from app.utils.logger_handler import logger


def normalize_query(query: str) -> str:
    '''归一化查询：去首尾空白 + 合并连续空白

    避免"  考勤制度是什么  "与"考勤制度是什么"被当成两个不同问题。
    不做同义词/语义归一——那是查询改写该干的活，放这里会掩盖检索问题。
    '''
    return " ".join((query or "").split())


class AnswerCache:
    '''线程安全的答案缓存（TTL 过期 + LRU 淘汰 + 版本号隔离）'''

    def __init__(self, ttl_seconds: int = 1800, max_entries: int = 500):
        self.ttl = int(ttl_seconds)
        self.max_entries = max(1, int(max_entries))
        # key -> (过期时间 monotonic, {"answer": str, "citations": list})
        self._store: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()
        self._lock = threading.Lock()
        self._kb_version = 1
        self.hits = 0
        self.misses = 0

    # ---------------- 知识库版本（失效控制） ----------------
    def bump_kb_version(self) -> int:
        '''知识库变更后调用：版本号 +1 并清空，旧答案立刻失效'''
        with self._lock:
            self._kb_version += 1
            dropped = len(self._store)
            self._store.clear()
            version = self._kb_version
        logger.info(f"[缓存]知识库变更，答案缓存已清空（version={version}，丢弃 {dropped} 条）")
        return version

    @property
    def kb_version(self) -> int:
        return self._kb_version

    def _key(self, query: str, context: str = "") -> str:
        '''缓存键：版本号 + 归一化问题 +（可选）上下文指纹

        多轮问答的答案取决于对话历史，所以历史必须进 key。调用方传历史指纹
        （见 routers/chat.py），历史一变 key 就变——既不会答非所问，也让
        "刷新页面再问一遍同一个追问"这种重复操作能命中。
        '''
        base = f"v{self._kb_version}:{normalize_query(query)}"
        return f"{base}\x1f{context}" if context else base

    # ---------------- 读写 ----------------
    def get(self, query: str, context: str = "") -> dict | None:
        '''命中返回 {"answer":..., "citations":[...]}；未命中或过期返回 None'''
        key = self._key(query, context)
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                self.misses += 1
                return None
            expire_at, value = item
            if expire_at <= now:
                # 惰性过期：读到才删，避免额外线程
                self._store.pop(key, None)
                self.misses += 1
                return None
            self._store.move_to_end(key)   # 命中即刷新为最近使用
            self.hits += 1
            return value

    def put(self, query: str, answer: str, citations: list[dict] | None = None,
            context: str = "") -> None:
        '''写入缓存；空答案不入缓存（错误信息不该被缓存）'''
        if not answer:
            return
        key = self._key(query, context)
        # TTL 带抖动：避免同一批问答在同一秒集体过期（见 jitter.py）
        expire_at = time.monotonic() + jittered_ttl(self.ttl)
        with self._lock:
            self._store[key] = (expire_at, {"answer": answer, "citations": citations or []})
            self._store.move_to_end(key)
            while len(self._store) > self.max_entries:
                self._store.popitem(last=False)   # 淘汰最久未使用
        logger.info(f"[缓存]写入答案缓存：{normalize_query(query)[:30]}（当前 {len(self._store)} 条）")

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    # ---------------- 观测 ----------------
    def stats(self) -> dict:
        '''命中率等指标：可直接暴露给统计页或调试接口'''
        with self._lock:
            entries = len(self._store)
            hits, misses = self.hits, self.misses
        total = hits + misses
        return {
            "enabled": cache_enabled(),
            "kb_version": self.kb_version,
            "entries": entries,
            "hits": hits,
            "misses": misses,
            "hitRate": round(hits / total, 4) if total else 0.0,
            "ttlSeconds": self.ttl,
            "maxEntries": self.max_entries,
        }


def cache_enabled() -> bool:
    '''缓存总开关（cache_config.yml / 同名环境变量）'''
    return bool(cache_conf.get("ENABLE_ANSWER_CACHE", True))


answer_cache = AnswerCache(
    ttl_seconds=cache_conf.get("ANSWER_CACHE_TTL_SECONDS", 1800),
    max_entries=cache_conf.get("ANSWER_CACHE_MAX_ENTRIES", 500),
)
