from django.core.management.base import BaseCommand

from admissions.services.campus_charter_reference import apply_campus_charter_references


class Command(BaseCommand):
    help = "为分校区/医学院补充引用主校招生章程的人工核验证据"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--apply", action="store_true", help="写入人工核验证据；默认只预览")

    def handle(self, *args, **options):
        result = apply_campus_charter_references(year=options["year"], apply=options["apply"])
        action = "写入" if options["apply"] else "预览"
        self.stdout.write(f"分校区章程引用{action}：新增 {result['created']}，更新 {result['updated']}，跳过 {result['skipped']}")
        for item in result["items"]:
            reason = f"；{item['reason']}" if item["reason"] else ""
            self.stdout.write(f"- {item['campus_name']} -> {item['parent_name']}：{item['status']}{reason}")
