from django.core.management.base import BaseCommand

from admissions.services.vocational_major_catalog import sync_vocational_major_catalog


class Command(BaseCommand):
    help = "同步教育部职业教育专业目录"

    def handle(self, *args, **options):
        result = sync_vocational_major_catalog()
        self.stdout.write(
            self.style.SUCCESS(
                f"职业教育专业目录同步完成：解析 {result['parsed']}，新增 {result['created']}，更新 {result['updated']}，文档 {result['document_id']}"
            )
        )
