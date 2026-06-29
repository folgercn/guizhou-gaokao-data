from django.core.management.base import BaseCommand

from admissions.services import seed_sources


class Command(BaseCommand):
    help = "初始化贵州2027普通类志愿资料库的官方采集源"

    def handle(self, *args, **options):
        result = seed_sources()
        self.stdout.write(
            self.style.SUCCESS(
                f"数据源初始化完成：新增 {result['created']}，更新 {result['updated']}，总计 {result['total']}"
            )
        )
