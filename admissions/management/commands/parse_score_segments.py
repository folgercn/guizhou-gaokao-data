from django.core.management.base import BaseCommand

from admissions.models import Source, SourceDocument
from admissions.services.score_segment_parser import parse_score_segment_document


class Command(BaseCommand):
    help = "解析贵州普通类一分一段 PDF 并入库"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, help="只解析指定 SourceDocument ID")
        parser.add_argument("--force", action="store_true", help="重新解析已标记成功的文档")

    def handle(self, *args, **options):
        documents = SourceDocument.objects.filter(source__source_type=Source.SourceType.SCORE_SEGMENT).order_by("id")
        if options.get("document_id"):
            documents = documents.filter(id=options["document_id"])
        total = {"parsed": 0, "created": 0, "updated": 0}
        for document in documents:
            result = parse_score_segment_document(document.id, force=options["force"])
            total["parsed"] += result["parsed"]
            total["created"] += result["created"]
            total["updated"] += result["updated"]
            self.stdout.write(
                f"文档 {document.id}：识别 {result['parsed']}，新增 {result['created']}，更新 {result['updated']}"
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"一分一段解析完成：识别 {total['parsed']}，新增 {total['created']}，更新 {total['updated']}"
            )
        )
