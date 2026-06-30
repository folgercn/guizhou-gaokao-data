from django.core.management.base import BaseCommand

from admissions.services.charter_status import normalize_missing_link_failures


class Command(BaseCommand):
    help = "修正招生章程覆盖状态，不重新采集原文"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="实际更新数据库；默认只预览")

    def handle(self, *args, **options):
        result = normalize_missing_link_failures(apply=options["apply"])
        action = "更新" if options["apply"] else "预览"
        self.stdout.write(
            self.style.SUCCESS(
                f"招生章程状态修正{action}完成：匹配 {result['matched']}，更新 {result['updated']}"
            )
        )
