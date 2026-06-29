from django.core.management.base import BaseCommand

from admissions.services.college_duplicates import merge_duplicate_colleges_by_normalized_name


class Command(BaseCommand):
    help = "审计并可合并全角/半角等规范化后同名的重复院校"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="执行合并；默认只预览")

    def handle(self, *args, **options):
        result = merge_duplicate_colleges_by_normalized_name(dry_run=not options["apply"])
        mode = "执行" if options["apply"] else "预览"
        self.stdout.write(f"重复院校{mode}：检查 {result['checked']} 组，合并 {result['merged']}，跳过 {result['skipped']}")
        for item in result["items"]:
            canonical = item["canonical"]
            canonical_label = f"#{canonical.id} {canonical.name}" if canonical else "-"
            duplicates = " / ".join(item["duplicate_labels"]) or "-"
            self.stdout.write(f"- {item['action']}；主院校 {canonical_label}；重复 {duplicates}")
