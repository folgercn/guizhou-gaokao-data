from django.core.management.base import BaseCommand

from admissions.models import Source, SourceDocument
from admissions.services.admission_result_parser import parse_admission_result_document


class Command(BaseCommand):
    help = "解析贵州普通类投档/录取结果 PDF 并入库（支持 2025/2026 等多年度）"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, help="只解析指定 SourceDocument ID")
        parser.add_argument("--year", type=int, help="按文档标题中的年份过滤（如 2025、2026）")
        parser.add_argument("--track", choices=["physics", "history"], help="按科类过滤（physics / history）")
        parser.add_argument("--dry-run", action="store_true", help="只解析不入库")
        parser.add_argument("--force", action="store_true", help="重新解析已标记成功的文档")
        parser.add_argument("--show", type=int, default=10, help="dry-run 时展示前 N 条")

    def handle(self, *args, **options):
        documents = SourceDocument.objects.filter(source__source_type=Source.SourceType.ADMISSION_RESULT).order_by("id")
        if options.get("document_id"):
            documents = documents.filter(id=options["document_id"])
        if options.get("year"):
            documents = documents.filter(title__contains=f"{options['year']}年")
        if options.get("track") == "physics":
            documents = documents.filter(title__contains="物理")
        elif options.get("track") == "history":
            documents = documents.filter(title__contains="历史")

        total = {"parsed": 0, "created": 0, "updated": 0}

        def progress(processed, count, created, updated):
            self.stdout.write(f"入库中: {processed}/{count}，新增 {created}，更新 {updated}")
            self.stdout.flush()

        for document in documents:
            result = parse_admission_result_document(
                document.id,
                dry_run=options["dry_run"],
                force=options["force"],
                progress=None if options["dry_run"] else progress,
            )
            if options["dry_run"]:
                for row in result["rows"][: options["show"]]:
                    self.stdout.write(
                        f"{row.year} {row.batch_name} {row.track} {row.college_code} {row.college_name} "
                        f"{row.major_code} {row.major_name} 最低分 {row.min_score or '-'} 位次 {row.min_rank or '-'}"
                    )
            total["parsed"] += result["parsed"]
            total["created"] += result["created"]
            total["updated"] += result["updated"]
            self.stdout.write(
                f"文档 {document.id} ({document.title})：识别 {result['parsed']}，新增 {result['created']}，更新 {result['updated']}"
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"投档/录取结果解析完成：识别 {total['parsed']}，新增 {total['created']}，更新 {total['updated']}"
            )
        )
