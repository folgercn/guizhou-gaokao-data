from django.core.management.base import BaseCommand
from django.utils import timezone

from admissions.models import CharterCoverage, CrawlRun, Source
from admissions.scrapers.runner import run_chsi_charter_spider
from admissions.services.charter_storage import save_charter_item


class Command(BaseCommand):
    help = "从阳光高考批量采集招生章程原文，并记录院校覆盖情况"

    def add_arguments(self, parser):
        parser.add_argument("--pages", type=int, default=1, help="采集列表页数，每页约100所")
        parser.add_argument("--max-schools", type=int, help="最多处理多少所学校")
        parser.add_argument("--year", type=int, help="覆盖表年份，默认从页面识别")
        parser.add_argument("--include-fetched", action="store_true", help="重复采集已成功保存的学校")

    def handle(self, *args, **options):
        source = Source.objects.get(parser_key="chsi_charter_index")
        skip_ids = [] if options["include_fetched"] else list(_fetched_school_ids(source))
        total_estimate = options.get("max_schools") or options["pages"] * 100
        pending_estimate = total_estimate if options.get("max_schools") else max(total_estimate - len(skip_ids), 0)
        self.stdout.write(
            f"开始采集：预计扫描 {total_estimate} 所，待采约 {pending_estimate} 所，"
            f"并发 {source.concurrent_requests}，"
            f"超时 {source.request_timeout_seconds}s，重试 {source.retry_times}，间隔 {source.download_delay_seconds}s，"
            f"跳过已采 {len(skip_ids)} 所"
        )
        started_at = timezone.now()
        run = CrawlRun.objects.create(source=source, started_at=started_at)
        before_docs = source.documents.count()
        try:
            items = run_chsi_charter_spider(
                source,
                max_pages=options["pages"],
                max_schools=options.get("max_schools"),
                year=options.get("year"),
                skip_school_ids=skip_ids,
            )
            self.stdout.write(f"抓取完成：待入库 {len(items)} 条，开始单线程写入 SQLite")
            for index, item in enumerate(items, start=1):
                save_charter_item(source, item)
                if index == 1 or index % 50 == 0 or index == len(items):
                    self.stdout.write(f"入库进度：{index}/{len(items)}")
            rows = CharterCoverage.objects.filter(source=source)
            fetched = rows.filter(status=CharterCoverage.Status.FETCHED).count()
            no_info = rows.filter(status=CharterCoverage.Status.NO_INFO).count()
            failed = rows.filter(status=CharterCoverage.Status.FAILED).count()
            created = source.documents.count() - before_docs
            run.status = CrawlRun.Status.SUCCESS if failed == 0 else CrawlRun.Status.FAILED
            run.documents_found = rows.count()
            run.documents_created = max(created, 0)
            run.log_text = f"覆盖 {rows.count()}，已采 {fetched}，暂无 {no_info}，失败 {failed}"
        except Exception as exc:
            run.status = CrawlRun.Status.FAILED
            run.error_message = str(exc)
            raise
        finally:
            run.finished_at = timezone.now()
            run.save()
        self.stdout.write(
            self.style.SUCCESS(
                "招生章程采集完成："
                f"覆盖 {rows.count()}，已采 {fetched}，"
                f"新增原文 {created}，暂无 {no_info}，失败 {failed}"
            )
        )


def _fetched_school_ids(source):
    return CharterCoverage.objects.filter(source=source, status=CharterCoverage.Status.FETCHED).values_list("school_id", flat=True)
