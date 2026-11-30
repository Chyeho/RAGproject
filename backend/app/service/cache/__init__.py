# -*- coding: utf-8 -*-
'''缓存层：当前只做答案缓存（进程内 TTL + LRU）

后续要接 Redis 时，保持 AnswerCache 的 get / put / bump_kb_version 三个方法签名不变，
把内部存储换掉即可，调用方（chat 路由）无需改动。
'''
from app.service.cache.answer_cache import AnswerCache, answer_cache, cache_enabled

__all__ = ["AnswerCache", "answer_cache", "cache_enabled"]
