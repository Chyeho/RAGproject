# -*- coding: utf-8 -*-
'''TTL 抖动：让同一批写入的缓存不在同一秒集体过期

为什么需要
----------
缓存条目若用固定 TTL，同一批写入（例如一次页面加载同时命中的 4 个统计接口）
会在同一秒到期。到期瞬间并发请求全部回源，就是「缓存雪崩」的最小版本。
给每条 TTL 乘一个随机系数后，过期点被摊平到一个时间窗内，回源压力也随之摊平。

取值范围：默认 ±15%。下限不设得太小，否则缓存实际寿命明显短于配置值，
排查"为什么 10 分钟的缓存 8 分钟就没了"会很困惑。
'''
import random

#: 抖动比例：实际 TTL = 配置 TTL × U(1-r, 1+r)
DEFAULT_JITTER_RATIO = 0.15


def jittered_ttl(ttl: int | float, ratio: float = DEFAULT_JITTER_RATIO) -> float:
    '''返回叠加抖动后的 TTL（秒）

    Args:
        ttl: 配置的有效期（秒）
        ratio: 抖动比例，0 表示不抖动

    Returns:
        实际有效期；`ttl <= 0` 或 `ratio <= 0` 时原样返回
    '''
    if ttl is None or ttl <= 0 or ratio <= 0:
        return float(ttl or 0)

    delta = ttl * ratio
    return random.uniform(ttl - delta, ttl + delta)
