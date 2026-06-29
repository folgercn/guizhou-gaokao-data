from django.core.management.base import BaseCommand

from admissions.services.special_type_marker import mark_special_plan_majors


class Command(BaseCommand):
    help = "标记招生计划专业中的预科、试验班、军警、艺术等特殊类型"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--limit", type=int)
        parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")

    def handle(self, *args, **options):
        result = mark_special_plan_majors(year=options["year"], dry_run=not options["apply"], limit=options.get("limit"))
        mode = "写入" if options["apply"] else "预览"
        self.stdout.write(f"{mode}特殊类型标记：检查 {result['total']}，变更 {result['changed']}")
        self.stdout.write("类型分布:")
        for special_type, count in result["by_type"].items():
            self.stdout.write(f"- {special_type}: {count}")
        for item in result["examples"]:
            self.stdout.write(f"- {item['id']}: {item['major_name'][:80]} {item['from']} => {item['to']}")
