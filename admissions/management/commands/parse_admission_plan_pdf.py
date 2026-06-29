from django.core.management.base import BaseCommand

from admissions.services.admission_plan_parser import parse_admission_plan_document


class Command(BaseCommand):
    help = "解析贵州招生专业目录 PDF，生成院校/专业计划结构化数据"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, required=True, help="SourceDocument ID")
        parser.add_argument("--page-from", type=int, help="起始页")
        parser.add_argument("--page-to", type=int, help="结束页")
        parser.add_argument("--limit-pages", type=int, help="最多解析页数")
        parser.add_argument("--dry-run", action="store_true", help="只解析不入库")
        parser.add_argument("--force", action="store_true", help="重新解析已标记成功的文档")
        parser.add_argument("--show", type=int, default=10, help="dry-run 时展示前 N 条")

    def handle(self, *args, **options):
        def progress(stage, processed, total, created, updated):
            if stage == "pages":
                self.stdout.write(f"读页/OCR中: {processed}/{total}")
            else:
                self.stdout.write(f"入库中: {processed}/{total}，新增 {created}，更新 {updated}")
            self.stdout.flush()

        result = parse_admission_plan_document(
            document_id=options["document_id"],
            page_from=options.get("page_from"),
            page_to=options.get("page_to"),
            dry_run=options["dry_run"],
            limit_pages=options.get("limit_pages"),
            progress=None if options["dry_run"] else progress,
            force=options["force"],
        )
        if options["dry_run"]:
            for row in result["rows"][: options["show"]]:
                self.stdout.write(
                    f"{row.batch_name} {row.college_code} {row.college_name} {row.major_code} {row.major_name} "
                    f"{row.subject_requirement} 计划{row.plan_count or '-'} {row.language_limit} {row.study_years}年 {row.tuition or '-'}"
                )
        self.stdout.write(
            self.style.SUCCESS(
                f"招生专业目录解析完成：识别 {result['parsed']}，新增 {result['created']}，更新 {result['updated']}，跳过 {result.get('skipped', 0)}"
            )
        )
