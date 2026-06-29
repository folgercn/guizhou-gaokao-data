from django.core.management.base import BaseCommand

from admissions.models import Source
from admissions.services import collect_due_sources, collect_source


class Command(BaseCommand):
    help = "采集启用的数据源并保存原文、hash 和日志"

    def add_arguments(self, parser):
        parser.add_argument("--source-id", type=int, help="只采集指定数据源 ID")
        parser.add_argument("--limit", type=int, help="最多采集多少个到期数据源")

    def handle(self, *args, **options):
        source_id = options.get("source_id")
        if source_id:
            runs = [collect_source(Source.objects.get(id=source_id))]
        else:
            runs = collect_due_sources(limit=options.get("limit"))

        for run in runs:
            label = self.style.SUCCESS("OK") if run.status == run.Status.SUCCESS else self.style.ERROR("FAIL")
            self.stdout.write(f"{label} #{run.id} {run.source} {run.get_status_display()} 新增文档 {run.documents_created}")
        if not runs:
            self.stdout.write("没有到期且启用的数据源。")
