from django.core.management.base import BaseCommand

from admissions.services.batch_normalizer import normalize_admission_batches


class Command(BaseCommand):
    help = "规范化招生批次名并安全合并脏批次"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")

    def handle(self, *args, **options):
        result = normalize_admission_batches(year=options["year"], dry_run=not options["apply"])
        mode = "写入" if options["apply"] else "预览"
        self.stdout.write(f"{mode}批次规范化：检查 {result['checked']}，更新 {result['updated']}，合并 {result['merged']}，跳过 {result['skipped']}")
        for item in result["items"]:
            self.stdout.write(f"- {item['action']}: {item['from'][:80]} => {item['to']}，专业组 {item['units']}")
