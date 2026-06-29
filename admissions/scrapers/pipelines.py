import sys
import time

from asgiref.sync import sync_to_async

from admissions.scrapers.items import CharterItem
from admissions.services.charter_storage import save_charter_item


class ChsiCharterPipeline:
    def open_spider(self, spider):
        self.source = spider.crawler.settings.get("DJANGO_SOURCE")
        self.stats = spider.crawler.settings.get("CHARTER_STATS")
        if self.stats is None:
            self.stats = {}
        self.total = spider.crawler.settings.getint("CHARTER_TOTAL")
        self.log_every = max(spider.crawler.settings.getint("CHARTER_LOG_EVERY", 20), 1)
        self.started_at = time.monotonic()
        self.count = 0
        self.saved = 0
        self.stats.update({"seen": 0, "saved": 0})

    async def process_item(self, item, spider):
        if isinstance(item, CharterItem):
            await sync_to_async(save_charter_item, thread_sensitive=True)(self.source, item)
            self.count += 1
            self.saved += 1
            self.stats.update({"seen": self.count, "saved": self.saved})
            if self.count == 1 or self.count % self.log_every == 0:
                self._print_progress()
        return item

    def close_spider(self, spider):
        self.stats.update({"seen": self.count, "saved": self.saved})
        self._print_progress(final=True)

    def _print_progress(self, final=False):
        elapsed = max(time.monotonic() - self.started_at, 0.001)
        speed = self.count / elapsed
        if final:
            print(f"采集完成: 处理 {self.count} 条，已入库 {self.saved}，平均速度 {speed:.2f} 所/秒", file=sys.stderr)
            return
        remaining = max(self.total - self.count, 0)
        eta = remaining / speed if speed else 0
        print(f"采集中: {self.count}/{self.total}，已入库 {self.saved}，速度 {speed:.2f} 所/秒，预计剩余 {eta/60:.1f} 分钟", file=sys.stderr)
