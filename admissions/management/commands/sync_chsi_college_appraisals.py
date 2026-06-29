from django.core.management.base import BaseCommand

from admissions.services.chsi_college_appraisal import sync_chsi_college_appraisals


class Command(BaseCommand):
    help = "从已采阳光高考专业评价 JSON 中同步院校满意度评价"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="最多处理多少份原文")

    def handle(self, *args, **options):
        result = sync_chsi_college_appraisals(limit=options.get("limit"))
        self.stdout.write(
            self.style.SUCCESS(
                f"院校满意度同步完成：新增 {result['created']}，更新 {result['updated']}，跳过 {result['skipped']}"
            )
        )
