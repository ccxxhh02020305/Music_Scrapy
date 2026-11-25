"""封禁识别，重试调度，指标上报

412/403  -> blocked     风控，AIMD，指数退避 + 速率减半
429      -> throttled   限速，读Retry-After + 速率打八折
5xx      -> server_err  退避重试，不动速率
200+201  -> bad_sign    签名被拒，重试
"""

from __future__ import annotations

import base64
import json
import time

from urllib.parse import urlsplit

import orjson
from scrapy.exceptions import IgnoreRequest
from scrapy_redis import picklecompat
from scrapy_redis.connection import get_redis_from_settings

from GH_scrapy import egress as egress_mod
from GH_scrapy.ratelimit import RateLimiter

BLOCK = "blocked"    # 风控
THROTTLE = "throttled"  # 限速
SERVER_ERROR = "server_error"  # 服务端故障
BAD_SIGN = "bad_sign"   # 签名被拒
OK = "ok"  # 200

def classify(request, status: int, body: bytes | None) -> str:
    if status in (403, 412):
        return BLOCK
    if status == 429:
        return THROTTLE
    if 500 <= status < 600:
        return SERVER_ERROR
    if status == 200 and body and request.meta.get("sign"):
        try:
            payload = orjson.loads(body)
        except Exception:
            return OK
        if isinstance(payload, dict) and payload.get("code") == 2001:  # isinstance：类型检查
            return BAD_SIGN
    return OK

class GuardMiddleware:
    def __init__(self, crawler):
        s = crawler.settings
        self.server = get_redis_from_settings(s)
        self.delay_key_tpl = s.get("DELAY_QUEUE_KEY")
        self.dlq_key_tpl = s.get("DLQ_KEY", "%(spider)s:dlq")
        self.max_attempts = s.getint("RETRY_MAX_ATTEMPTS", 3)

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    def process_response(self, request, response, spider):
        outcome = classify(request, response.status, response.body)
        self._record(request, response, outcome, spider)

        if outcome == OK:
            return response
        attempt = int(request.meta.get("_attempts", 0)) + 1
        if attempt > self.max_attempts:
            self._to_dlq(request, outcome, response, attempt, spider)
            raise IgnoreRequest(f"{outcome} 超过最大重试次数")

        delay = self._delay_for(outcome, request, response, attempt, spider)
        self._push_delayed(self._make_retry(request, attempt), delay, spider)
        spider.logger.warning("重试入队 outcome=%s attempt=%d delay=%.0fs url=%s",
                                      outcome, attempt, delay, request.url[:100])
        raise IgnoreRequest(f"已安排重试：{outcome}")



    # 方法
    def _delay_for(self, outcome, request, response, attempt, spider) -> float:
        if outcome == BLOCK:
            self._scale_rate(request, 0.5)
            return min(30 * (2 ** (attempt - 1)), 600)
        if outcome == THROTTLE:
            self._scale_rate(request, 0.8)
            raw = response.headers.get("Retry-After")
            try:
                return max(float(raw.decode() if isinstance(raw, bytes) else raw), 1.0)
            except (TypeError, ValueError, AttributeError):
                return 30
        if outcome == BAD_SIGN:
            try:
                from server import signer
                signer.reset_engine()
            except Exception:
                pass
            return 5
        return 5

    def _scale_rate(self, request, factor: float):
        """factor：降速至原来的 factor"""
        domain = urlsplit(request.url).hostname or "unknown"
        egress = request.meta.get("egress") or egress_mod.current()
        key = f"rate:cfg:{domain}:{egress}"
        raw = self.server.get(key)
        try:
            current = float(raw) if raw is not None else 3
        except (TypeError, ValueError):
            current = 3
        new = max(0.1, current * factor)
        self.server.set(key, f"{new:.2f}")
        # 直接改本地缓存，避免 5 秒 TTL 内继续按照旧速率打（cfg_ttl=5，target_qps hit 缓存 5 秒）
        # 为防止在 5 秒内重复的 412 请求导致持续降速至 0.5 的次方倍，直接清掉缓存旧值，防止后续 hit
        RateLimiter.clean_cache(domain, egress)

    def _make_retry(self, request, attempt: int):
        meta = dict(request.meta)
        meta["_attempts"] = attempt
        # monotonic 跨进程不可比：重试请求会经延迟队列转到别的 worker，旧的 _t0 带过去会算出负数
        meta.pop("_t0", None)

        if request.meta.get("sign"):
            meta["signed"] = False
            # 清掉 sign 和 _ 参数与加密 body，让签名中间件重新签
            return request.replace(
                url=request.url.split("?", 1)[0],
                method="POST",
                body=None,
                meta=meta,
                dont_filter=True,
            )
        return request.replace(
            meta=meta,
            dont_filter=True,
        )

    def _push_delayed(self, request, delay: float, spider):
        key = self.delay_key_tpl % {"spider": spider.name}
        payload = picklecompat.dumps(request.to_dict(spider=spider))
        self.server.zadd(key, {payload: time.time() + delay})  # 传递须延迟的 payload 与到期时间给 DelayRequeuer，到点自动回到采集队列

    # 指标
    def _record(self, request, response, outcome: str, spider):
        domain = urlsplit(request.url).hostname or "unknown"
        egress = request.meta.get("egress") or egress_mod.current()
        bucket = int(time.time() // 60)
        key = f"stat:{spider.name}:{domain}:{egress}:{bucket}"
        latency = time.monotonic() - request.meta.get("_t0", time.monotonic())

        # 批处理，四条要不间断处理
        pipe = self.server.pipeline()
        pipe.hincrby(key, "total", 1)   # HINCRBY：hash 里 total 原子 +1
        pipe.hincrby(key, outcome, 1)
        pipe.hincrbyfloat(key, "latency_sum", latency)   # HINCRBYFLOAT：浮点累加，存所有响应的延迟总和
        pipe.expire(key, 900)   # EXPIRE：设 15 分钟有效期
        pipe.execute()

    def _to_dlq(self, request, outcome, response, attempt, spider):
        key = self.dlq_key_tpl % {"spider": spider.name}
        # 不再重试，封存现场
        payload = {
            "member": base64.b64encode(
                picklecompat.dumps(request.to_dict(spider=spider))
            ).decode(),   # scrapy_redis 0.9 的 dumps 返回裸 pickle bytes，必须自己 b64encode 才能塞进 JSON
            "url": response.url,
            "outcome": outcome,
            "status": response.status,
            "attempt": attempt,
            "ts": time.time(),
        }
        self.server.rpush(key, json.dumps(payload, ensure_ascii=False))
        spider.logger.error("进入死信：outcome=%s status=%s url=%s",
                                     outcome, response.status, response.url[:100])
