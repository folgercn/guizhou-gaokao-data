from django.core.management.base import BaseCommand

from admissions.services.plan_quality_marker import mark_plan_major_quality


class Command(BaseCommand):
    help = "标记招生计划专业的数据质量状态"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--limit", type=int)
        parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")

    def handle(self, *args, **options):
        result = mark_plan_major_quality(year=options["year"], dry_run=not options["apply"], limit=options.get("limit"))
        mode = "写入" if options["apply"] else "预览"
        self.stdout.write(f"{mode}质量状态标记：检查 {result['total']}，变更 {result['changed']}")
        self.stdout.write("状态分布:")
        for status, count in result["by_status"].items():
            self.stdout.write(f"- {status}: {count}")
        for item in result["examples"]:
            self.stdout.write(f"- {item['id']}: {item['major_name'][:80]} {item['from']} => {item['to']}")
