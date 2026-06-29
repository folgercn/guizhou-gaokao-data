from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings

from admissions.scrapers.pipelines import ChsiCharterPipeline
from admissions.scrapers.spiders.chsi_charter import ChsiCharterSpider


def run_chsi_charter_spider(source, max_pages=1, max_schools=None, year=None, skip_school_ids=None):
    stats = {}
    skip_school_ids = skip_school_ids or []
    total = int(max_schools) if max_schools else max(int(max_pages) * 100 - len(skip_school_ids), 0)
    settings = get_project_settings()
    settings.set("ITEM_PIPELINES", {f"{ChsiCharterPipeline.__module__}.{ChsiCharterPipeline.__name__}": 300})
    settings.set("DJANGO_SOURCE", source)
    settings.set("CHARTER_STATS", stats)
    settings.set("CHARTER_TOTAL", total)
    settings.set("CHARTER_LOG_EVERY", 20)
    settings.set("DOWNLOAD_TIMEOUT", source.request_timeout_seconds)
    settings.set("RETRY_TIMES", source.retry_times)
    settings.set("CONCURRENT_REQUESTS", source.concurrent_requests)
    settings.set("DOWNLOAD_DELAY", float(source.download_delay_seconds))
    settings.set("LOG_LEVEL", "WARNING")
    process = CrawlerProcess(settings)
    process.crawl(
        ChsiCharterSpider,
        max_pages=max_pages,
        max_schools=max_schools,
        year=year,
        skip_school_ids=",".join(skip_school_ids),
    )
    process.start()
    return stats
