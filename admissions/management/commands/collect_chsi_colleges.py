from django.core.management.base import BaseCommand

from admissions.services.chsi_college import collect_chsi_college_evidence


class Command(BaseCommand):
    help = "采集阳光高考院校库列表页，并生成院校核验证据"

    def add_arguments(self, parser):
        parser.add_argument("--pages", type=int, default=1, help="采集页数，每页约20所")
        parser.add_argument("--start-page", type=int, default=1, help="起始页码，从1开始")

    def handle(self, *args, **options):
        pages = options["pages"]
        start_page = options["start_page"]
        self.stdout.write(f"开始采集阳光高考院校库：起始页 {start_page}，页数 {pages}")
        result = collect_chsi_college_evidence(pages=pages, start_page=start_page, progress=self._progress)
        self.stdout.write(
            self.style.SUCCESS(
                f"阳光高考院校库核验证据完成：处理 {result['seen']} 所，新增 {result['created']}，更新 {result['updated']}"
            )
        )

    def _progress(self, page, page_seen, page_created, page_updated, seen, created, updated):
        self.stdout.write(
            f"第 {page} 页：处理 {page_seen} 所，新增 {page_created}，更新 {page_updated}；累计 {seen} 所，新增 {created}，更新 {updated}"
        )
