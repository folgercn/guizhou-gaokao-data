from django.core.management.base import BaseCommand

from admissions.services.chsi_college import collect_chsi_college_evidence


class Command(BaseCommand):
    help = "采集阳光高考院校库列表页，并生成院校核验证据"

    def add_arguments(self, parser):
        parser.add_argument("--pages", type=int, default=1, help="采集页数，每页约20所")
        parser.add_argument("--start-page", type=int, default=1, help="起始页码，从1开始")

    def handle(self, *args, **options):
        result = collect_chsi_college_evidence(pages=options["pages"], start_page=options["start_page"])
        self.stdout.write(
            self.style.SUCCESS(
                f"阳光高考院校库核验证据完成：处理 {result['seen']} 所，新增 {result['created']}，更新 {result['updated']}"
            )
        )
