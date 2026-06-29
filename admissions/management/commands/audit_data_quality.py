from django.core.management.base import BaseCommand

from admissions.services.data_quality import build_data_quality_report, format_data_quality_report


class Command(BaseCommand):
    help = "汇总资料库核心数据量和明显解析异常"

    def handle(self, *args, **options):
        report = build_data_quality_report()
        self.stdout.write(format_data_quality_report(report))
