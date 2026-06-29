from django.core.management.base import BaseCommand

from admissions.services.plan_major_cleaner import clean_plan_major_names


class Command(BaseCommand):
    help = "清洗招生计划专业名中串入的备注字段"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--limit", type=int)
        parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")

    def handle(self, *args, **options):
        result = clean_plan_major_names(year=options["year"], dry_run=not options["apply"], limit=options.get("limit"))
        mode = "写入" if options["apply"] else "预览"
        self.stdout.write(f"{mode}专业名清洗：检查 {result['total']}，可清洗 {result['changed']}")
        for item in result["examples"]:
            self.stdout.write(f"- {item['id']}: {item['from'][:80]} => {item['to']} | {item['note'][:80]}")
