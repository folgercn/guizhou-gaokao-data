from django.core.management.base import BaseCommand
from django.utils import timezone

from admissions.models import CharterCoverage, CrawlRun, Source
from admissions.scrapers.runner import run_chsi_charter_spider


class Command(BaseCommand):
    help = "从阳光高考批量采集招生章程原文，并记录院校覆盖情况"

    def add_arguments(self, parser):
        parser.add_argument("--pages", type=int, default=1, help="采集列表页数，每页约100所")
        parser.add_argument("--max-schools", type=int, help="最多处理多少所学校")
        parser.add_argument("--year", type=int, help="覆盖表年份，默认从页面识别")

    def handle(self, *args, **options):
        source = Source.objects.get(parser_key="chsi_charter_index")
        started_at = timezone.now()
        run = CrawlRun.objects.create(source=source, started_at=started_at)
        before_docs = source.documents.count()
        try:
            run_chsi_charter_spider(source, max_pages=options["pages"], max_schools=options.get("max_schools"), year=options.get("year"))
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
