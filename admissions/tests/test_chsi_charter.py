from django.test import TestCase
from asgiref.sync import async_to_sync
from scrapy.settings import Settings

from admissions.management.commands.collect_charters import _completed_school_ids
from admissions.models import CharterCoverage, Source, SourceDocument
from admissions.scrapers.items import CharterItem
from admissions.scrapers.spiders.chsi_charter import ChsiCharterSpider
from admissions.scrapers.pipelines import ChsiCharterPipeline
from admissions.services.chsi_parser import parse_latest_charter_link, parse_school_cards, parse_year
from admissions.services.charter_storage import save_charter_item
from admissions.services.charter_status import MISSING_LINK_ERROR, normalize_missing_link_failures


LIST_HTML = """
<div class="sch-list-container">
  <div class="sch-item" @click="onSchItemClick($event, '48')">
    <span class="name">南开大学</span>
    <div class="sch-department">天津|主管部门：教育部</div>
    <div class="sch-level-tag">本科</div><div class="sch-level-tag">“双一流”建设高校</div>
  </div>
  <div class="sch-item no-info" @click="onSchItemClick($event, '999')">
    <span class="name">暂无大学</span><div class="sch-department">贵州|主管部门：贵州省</div>
  </div>
</div>
<div class="hidden-year">2026</div>
"""

DETAIL_HTML = """
<a class="zszc-zc-title" href="/zsgs/zhangcheng/listVerifedZszc--infoId-1,method-view,schId-48.dhtml">
南开大学2026年本科招生章程</a>
"""


class ChsiParserTests(TestCase):
    def test_parse_school_cards_and_year(self):
        schools = parse_school_cards(LIST_HTML)

        self.assertEqual(parse_year(LIST_HTML), 2026)
        self.assertEqual(len(schools), 2)
        self.assertEqual(schools[0].school_id, "48")
        self.assertTrue(schools[0].has_info)
        self.assertFalse(schools[1].has_info)

    def test_parse_latest_charter_link(self):
        title, url = parse_latest_charter_link(DETAIL_HTML, "https://gaokao.chsi.com.cn/x")

        self.assertEqual(title, "南开大学2026年本科招生章程")
        self.assertIn("infoId-1", url)


class ChsiPipelineTests(TestCase):
    def test_pipeline_saves_each_item_immediately(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        pipeline = ChsiCharterPipeline()
        pipeline.source = source
        pipeline.stats = {}
        pipeline.total = 1
        pipeline.log_every = 20
        pipeline.started_at = 1
        pipeline.count = 0
        pipeline.saved = 0

        async_to_sync(pipeline.process_item)(_charter_item(), None)

        self.assertEqual(pipeline.stats["saved"], 1)
        self.assertEqual(CharterCoverage.objects.filter(status=CharterCoverage.Status.FETCHED).count(), 1)
        self.assertEqual(SourceDocument.objects.count(), 1)

    def test_open_spider_preserves_runner_stats_dict(self):
        stats = {}
        pipeline = ChsiCharterPipeline()
        spider = _fake_spider(Settings({"DJANGO_SOURCE": None, "CHARTER_STATS": stats, "CHARTER_TOTAL": 1}))

        pipeline.open_spider(spider)
        pipeline.stats["seen"] = 3

        self.assertEqual(stats["seen"], 3)


class ChsiSpiderTests(TestCase):
    def test_missing_detail_link_becomes_no_info_item(self):
        spider = ChsiCharterSpider()
        item = _charter_item()

        results = list(spider.parse_detail(_fake_response("<html></html>", item.detail_url), item))

        self.assertFalse(results[0].has_info)
        self.assertEqual(results[0].error_message, "")


class CharterStorageTests(TestCase):
    def test_save_charter_item_records_coverage_and_document(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")

        save_charter_item(source, _charter_item())

        self.assertEqual(CharterCoverage.objects.filter(status=CharterCoverage.Status.FETCHED).count(), 1)
        self.assertEqual(SourceDocument.objects.count(), 1)

    def test_completed_school_ids_include_fetched_and_no_info(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        CharterCoverage.objects.create(source=source, year=2026, school_name="已采大学", school_id="1", status=CharterCoverage.Status.FETCHED)
        CharterCoverage.objects.create(source=source, year=2026, school_name="暂无大学", school_id="2", status=CharterCoverage.Status.NO_INFO)
        CharterCoverage.objects.create(source=source, year=2026, school_name="失败大学", school_id="3", status=CharterCoverage.Status.FAILED)

        self.assertEqual(set(_completed_school_ids(source)), {"1", "2"})

    def test_normalize_missing_link_failures_requires_apply(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        row = CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="暂无链接大学",
            school_id="4",
            status=CharterCoverage.Status.FAILED,
            error_message=MISSING_LINK_ERROR,
        )

        preview = normalize_missing_link_failures()
        row.refresh_from_db()

        self.assertEqual(preview, {"matched": 1, "updated": 0})
        self.assertEqual(row.status, CharterCoverage.Status.FAILED)

        applied = normalize_missing_link_failures(apply=True)
        row.refresh_from_db()

        self.assertEqual(applied, {"matched": 1, "updated": 1})
        self.assertEqual(row.status, CharterCoverage.Status.NO_INFO)
        self.assertEqual(row.error_message, "")


def _charter_item():
    return CharterItem(
        year=2026,
        list_page=1,
        school_id="48",
        school_name="南开大学",
        province="天津",
        authority="教育部",
        tags=["本科"],
        has_info=True,
        detail_url="https://example.test/detail",
        charter_url="https://example.test/doc",
        charter_title="南开大学2026年本科招生章程",
        html="<html><title>章程原文</title><body>招生章程正文</body></html>".encode(),
        status_code=200,
    )


def _fake_spider(settings):
    class Crawler:
        pass

    class Spider:
        pass

    crawler = Crawler()
    crawler.settings = settings
    spider = Spider()
    spider.crawler = crawler
    return spider


def _fake_response(text, url):
    class Response:
        pass

    response = Response()
    response.text = text
    response.url = url
    return response
