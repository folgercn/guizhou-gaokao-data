from django.core.management.base import BaseCommand

from admissions.services.admission_plan_text import extract_admission_plan_documents


class Command(BaseCommand):
    help = "抽取贵州招生专业目录 PDF 文本，生成可搜索缓存"

    def add_arguments(self, parser):
        parser.add_argument("--source-id", type=int, help="只处理指定数据源 ID")
        parser.add_argument("--limit", type=int, help="最多处理多少份文档")
        parser.add_argument("--force", action="store_true", help="重新抽取已处理文档")

    def handle(self, *args, **options):
        result = extract_admission_plan_documents(
            source_id=options.get("source_id"),
            limit=options.get("limit"),
            force=options["force"],
        )
        for item in result["results"]:
            self.stdout.write(
                f"文档 {item['document_id']}：{item['status']}，页数 {item.get('pages') or '-'}，文本 {item.get('text_chars') or 0} 字，中文 {item.get('cjk_chars') or 0} 字"
            )
            self.stdout.flush()
        self.stdout.write(self.style.SUCCESS(f"招生专业目录文本抽取完成：处理 {result['processed']} 份"))
        self.stdout.flush()
