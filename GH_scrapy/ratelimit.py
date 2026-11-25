"""按 (domain, egress) 分桶的令牌桶

rate:cfg:{domain}:{egress}  目标 QPS（裸数字字符串，Redis 侧无 TTL）
rate:tok:{domain}:{egress}  桶状态 hash{tokens: 剩余令牌数, ts: 上次刷新毫秒时间戳}，PEXPIRE 60s 闲置回收
"""

from __future__ import annotations

import asyncio
import time
from urllib.parse import urlsplit

from scrapy_redis import get_redis_from_settings

from GH_scrapy import egress as egress_mod

BUCKET_LUA = """
local cap = tonumber(ARGV[1])  -- 桶容量
local rate = tonumber(ARGV[2])  -- 令牌补充速度
local now = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])  -- 本次请求消耗令牌数
local data = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts = tonumber(data[2])
if tokens == nil then
    tokens = cap; ts = now 
end
tokens = math.min(cap, tokens + (now - ts) / 1000.0 * rate)
local allowed = 0
if tokens >= cost then
    tokens = tokens - cost
    allowed = 1
end
redis.call('HMSET', KEYS[1], 'tokens', tokens, 'ts', now)
redis.call('PEXPIRE', KEYS[1], 60000)
return allowed
"""

class RateLimiter:
    # 类级共享缓存：{(domain, egress): (qps, ts)}
    # 必须放类上而不是 __init__ 里 self._cache：GuardMiddleware 没有 limiter 引用，
    # 只能靠 RateLimiter.clean_cache(...) 清到同一个 dict；若为实例属性则类访问清不到
    _cache: dict[tuple[str, str], tuple[float, float]] = {}

    def __init__(self, server, default_qps=3, burst=1.5, cfg_ttl=5):
        self.server = server
        self.default_qps = default_qps
        self.burst = burst
        self.cfg_ttl = cfg_ttl

    def target_qps(self, domain: str, egress: str) -> float:
        key = (domain, egress)
        now = time.time()
        hit = self._cache.get(key)
        if hit and now - hit[1] < self.cfg_ttl:
            return hit[0]

        raw = self.server.get(f"rate:cfg:{domain}:{egress}")  # rate:cfg: 预设目标 QPS
        try:
            qps = float(raw) if raw is not None else self.default_qps
        except (TypeError, ValueError):
            qps = self.default_qps
        qps = max(0.05, qps)
        self._cache[key] = (qps, now)
        return qps

    def acquire(self, domain: str, egress: str, cost: float = 1.0) -> bool:
        qps = self.target_qps(domain, egress)
        cap = max(qps * self.burst, qps)
        allowed = self.server.eval(
            BUCKET_LUA, 1, f"rate:tok:{domain}:{egress}", cap, qps, time.time() * 1000, cost  # rate:tok: hash{tokens=剩余令牌数, ts=上次刷新毫秒时间戳}；PEXPIRE 60s 仅做闲置回收，不是限速窗口
        )
        return bool(allowed)

    @classmethod
    def clean_cache(cls, domain: str, egress: str) -> None:
        """只失效 (domain, egress) 这一个桶，其它桶不动；仅本进程生效"""
        cls._cache.pop((domain, egress), None)

class RateLimitMiddleware:
    """order 是 550，必须排在签名中间件 （543）之后，否则被 replace 的原始请求和替换后的请求会各扣一个令牌"""
    def __init__(self, crawler):
        s = crawler.settings
        self.limiter = RateLimiter(
            server=get_redis_from_settings(s),
            default_qps=s.getfloat("RATE_DEFAULT_QPS", 3),
            burst=s.getfloat("RATE_BURST", 1.5)
        )

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    async def process_request(self, request, spider):
        request.meta["_t0"] = time.monotonic()  # 时间不因校时而变化
        domain = urlsplit(request.url).hostname or "unknown"
        egress = request.meta.get("egress") or egress_mod.current()

        waited = 0
        while not self.limiter.acquire(domain, egress):  # 没有令牌
            qps = self.limiter.target_qps(domain, egress)  # 当前生效的目标 QPS（Redis 配置，缺省 3，缓存 5s），只用于估算重试间隔
            pause = min(1.0 / max(qps, 0.05), 0.5)
            await asyncio.sleep(pause)
            waited += pause
            if waited > 60:
                spider.logger.warning("限速等待超过 60 s，放行：%s", request.url)
                return None

        return None