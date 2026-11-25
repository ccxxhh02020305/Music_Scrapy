"""把到点的延迟请求放回采集队列； 延迟队列非空时阻止爬虫关闭"""

from __future__ import annotations

import logging
import time

from scrapy import signals
from scrapy.exceptions import DontCloseSpider
from scrapy_redis import picklecompat
from scrapy_redis.connection import get_redis_from_settings
from twisted.internet import task, threads

logger = logging.getLogger(__name__)

class DelayRequeuer:
    def __init__(self, crawler):
        s = crawler.settings
        self.server = get_redis_from_settings(s)
        self.delay_key_tpl = s.get("DELAY_QUEUE_KEY", "%(spider)s:delayed")
        self.requests_key_tpl = s.get("SCHEDULER_QUEUE_KEY", "%(spider)s:requests")
        self.interval = s.getint("DELAY_REQUEUE_INTERVAL", 15)  # 隔 15 秒查询一遍延迟队列
        self.spider_name = None
        self.loop = None

    @classmethod
    def from_crawler(cls, crawler):
        ext = cls(crawler)
        crawler.signals.connect(ext.spider_opened, signal=signals.spider_opened)
        crawler.signals.connect(ext.spider_closed, signal=signals.spider_closed)
        crawler.signals.connect(ext.on_idle, signal=signals.spider_idle)
        return ext

    def spider_opened(self, spider):
        self.spider_name = spider.name
        self.loop = task.LoopingCall(self._tick)
        self.loop.start(self.interval, now=False).addErrback(lambda f: None)  # now=False：第一次不立马跑，等一个 interval 再跑

    def _tick(self):
        d = threads.deferToThread(self._move_due)
        d.addErrback(lambda f: logger.warning("延迟队列搬运失败：%s", f.value))
        return d

    def _move_due(self):
        delay_key = self.delay_key_tpl % {"spider": self.spider_name}  # ZSET
        requests_key = self.requests_key_tpl % {"spider": self.spider_name}
        # zrangebyscore：按升序返回，先到期的先回（score = time.time() - 0，越小越早）
        due = self.server.zrangebyscore(delay_key, 0, time.time(), start=0, num=200)  # 提取已到期的延迟请求，选择 (0, time.time()) 就是已到期
        if not due:
            return

        pipe = self.server.pipeline()
        for member in due:
            try:
                priority = picklecompat.loads(member).get("priority", 0)
            except Exception:
                priority = 0
            pipe.zadd(requests_key, {member: -priority})  # 反向 score：score 越小越早到期，反向后可以先插队（！！暂时不用）
            pipe.zrem(delay_key, member) # 把已投进请求队列的 -> 从延迟队列清掉（没设TTL）
        pipe.execute()
        logger.info("延迟队列放回 %d 条", len(due))

    def on_idle(self, spider):
        delay_key = self.delay_key_tpl % {"spider": self.spider_name}
        if self.server.zcard(delay_key) > 0:  # 延迟队列非空爬虫就不关
            raise DontCloseSpider

    def spider_closed(self, spider, reason):
        if self.loop and self.loop.running:
            self.loop.stop()