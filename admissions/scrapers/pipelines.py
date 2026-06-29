import sys
import time

from admissions.scrapers.items import CharterItem


class ChsiCharterPipeline:
    def open_spider(self, spider):
        self.items = spider.crawler.settings.get("CHARTER_ITEMS")
        self.total = spider.crawler.settings.getint("CHARTER_TOTAL")
        self.log_every = max(spider.crawler.settings.getint("CHARTER_LOG_EVERY", 20), 1)
        self.started_at = time.monotonic()
        self.count = 0

    def process_item(self, item, spider):
        if isinstance(item, CharterItem):
            self.items.append(item)
            self.count += 1
            if self.count == 1 or self.count % self.log_every == 0:
                self._print_progress()
        return item

    def close_spider(self, spider):
        self._print_progress(final=True)

    def _print_progress(self, final=False):
        elapsed = max(time.monotonic() - self.started_at, 0.001)
        speed = self.count / elapsed
        remaining = max(self.total - self.count, 0)
        eta = remaining / speed if speed else 0
        label = "采集完成" if final else "采集中"
        print(f"{label}: {self.count}/{self.total}，速度 {speed:.2f} 所/秒，预计剩余 {eta/60:.1f} 分钟", file=sys.stderr)
