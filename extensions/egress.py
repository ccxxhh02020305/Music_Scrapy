from __future__ import annotations

import logging

from scrapy import signals
from twisted.internet import task, threads

from GH_scrapy import egress

logger = logging.getLogger(__name__)

class EgressTracker:
    def __init__(self, crawler):
        self.crawler = crawler
        self.interval = crawler.settings.getint("EGRESS_REFRESH_INTERVAL", 600)
        self.loop = None

    @classmethod
    def from_crawler(cls, crawler):
        ext = cls(crawler)
        crawler.signals.connect(ext.spider_open, signal=signals.spider_opened)
        crawler.signals.connect(ext.spider_closed, signal=signals.spider_closed)
        return ext

    def spider_open(self, spider):
        self._start()
        self.loop = task.LoopingCall(self._tick)
        self.loop.start(self.interval, now=False).addErrback(lambda f: None)

    def _start(self):
        d = threads.deferToThread(egress.refresh, True)
        d.addCallback(lambda ip: logger.info("出口 IP ：%s", ip))
        d.addErrback(lambda f: logger.warning("出口 IP 探测失败：%s", f.value))

    def _tick(self):
        d = threads.deferToThread(egress.refresh, True)
        d.addCallback(lambda ip: logger.info("出口 IP 刷新：%s", ip))
        d.addErrback(lambda f: logger.warning("出口 IP 刷新失败：%s", f.value))
        return d

    def spider_closed(self, spider, reason):
        if self.loop and self.loop.running:
            self.loop.stop()
