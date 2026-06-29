from django.core.management.base import BaseCommand

from admissions.services.undergraduate_major_catalog import sync_undergraduate_major_catalog


class Command(BaseCommand):
    help = "同步教育部普通高等学校本科专业目录"

    def handle(self, *args, **options):
        result = sync_undergraduate_major_catalog()
        self.stdout.write(
            self.style.SUCCESS(
                f"本科专业目录同步完成：识别 {result['parsed']}，新增 {result['created']}，更新 {result['updated']}，文档 {result['document_id']}"
            )
        )
