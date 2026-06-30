from django.core.management.base import BaseCommand

from admissions.services.plan_reconciliation import purge_ghost_plan_majors


class Command(BaseCommand):
    help = "清理主表中没有 PP-OCR 暂存证据的招生专业，默认 dry-run"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, default=3183)
        parser.add_argument("--parser-version", default="ppocr_v5_bbox_v1")
        parser.add_argument("--include-sports-art", action="store_true")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        result = purge_ghost_plan_majors(
            document_id=options["document_id"],
            parser_version=options["parser_version"],
            include_sports_art=options["include_sports_art"],
            apply=options["apply"],
        )
        mode = "写入" if result["apply"] else "预览"
        self.stdout.write(
            f"幽灵专业清理{mode}: ghosts={result['ghosts']} purgeable={result['purgeable']} "
            f"protected={result['protected']} deleted={result['deleted']}"
        )
