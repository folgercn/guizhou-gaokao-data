from django.core.management.base import BaseCommand

from admissions.services.plan_reconciliation import merge_split_admission_units


class Command(BaseCommand):
    help = "合并同文档同年同科类同院校同代码的分裂招生 Unit，默认 dry-run"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, default=3183)
        parser.add_argument("--parser-version", default="ppocr_v5_bbox_v1")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        result = merge_split_admission_units(
            document_id=options["document_id"],
            parser_version=options["parser_version"],
            apply=options["apply"],
        )
        mode = "写入" if result["apply"] else "预览"
        self.stdout.write(
            f"分裂 Unit 合并{mode}: groups={result['groups']} merged_units={result['merged_units']} "
            f"moved_majors={result['moved_majors']} deleted_majors={result['deleted_majors']}"
        )
