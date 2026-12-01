# -*- coding: utf-8 -*-
'''检索结果缓存：query → 命中片段，跳过 Qdrant + BM25 + 精排

定位与取舍
----------
答案缓存（AnswerCache）命中时整条链路都不跑，命中率取决于问题重复度与历史是否一致；
本缓存服务的是它覆盖不到的场景：
- 同一问题在有历史的会话里再次提问
- 开关关闭答案缓存时（如需要每次换模型重答）

价值低于答案缓存（只省检索那 0.8~1.5 秒，生成照跑），所以容量与 TTL 都取较小值。

失效：知识库变更（上传/删除/向量化完成）与检索参数热更新都会 clear()；
另外 key 里带 AnswerCache 的知识库版本号，双保险。

存储：不缓存 LangChain Document 对象本身，只存 (page_content, metadata) 并重建，
避免把带引用关系的对象长期留在内存里被意外修改。
'''
import hashlib

from langchain_core.documents import Document

from app.service.cache.answer_cache import answer_cache
from app.service.cache.ttl_cache import TTLCache
from app.utils.config_handler import cache_conf


def normalize_query(query: str) -> str:
    '''归一化查询：去首尾空白 + 合并连续空白（与答案缓存保持一致）'''
    return " ".join((query or "").split())


class RetrievalCache:
    '''按知识库版本隔离的检索结果缓存'''

    def __init__(self, ttl_seconds: int = 600, max_entries: int = 200):
        self._cache = TTLCache(ttl_seconds=ttl_seconds, max_entries=max_entries)

    @staticmethod
    def _key(query: str) -> str:
        digest = hashlib.sha256(normalize_query(query).encode("utf-8")).hexdigest()
        return f"v{answer_cache.kb_version}:{digest}"

    def get(self, query: str) -> list[Document] | None:
        '''命中返回重建后的 Document 列表；未命中返回 None'''
        raw = self._cache.get(self._key(query))
        if raw is None:
            return None
        return [Document(page_content=item["page_content"], metadata=item["metadata"]) for item in raw]

    def set(self, query: str, docs: list[Document]) -> None:
        '''只缓存非空结果：检索不到时的空列表很快会因为新文档入库而失效，
        缓存下来只会让"刚上传就问不到"的现象更明显。'''
        if not docs:
            return
        self._cache.set(self._key(query), [
            {"page_content": doc.page_content, "metadata": dict(doc.metadata or {})}
            for doc in docs
        ])

    def clear(self) -> None:
        self._cache.clear()

    def stats(self) -> dict:
        return self._cache.stats()


def retrieval_cache_enabled() -> bool:
    '''检索缓存开关（cache_config.yml / 同名环境变量）'''
    return bool(cache_conf.get("ENABLE_RETRIEVAL_CACHE", True))


retrieval_cache = RetrievalCache(
    ttl_seconds=cache_conf.get("RETRIEVAL_CACHE_TTL_SECONDS", 600),
    max_entries=cache_conf.get("RETRIEVAL_CACHE_MAX_ENTRIES", 200),
)
