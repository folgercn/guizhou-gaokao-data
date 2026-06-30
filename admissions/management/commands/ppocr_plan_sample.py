from django.core.management.base import BaseCommand

from admissions.services.ppocr_remote import run_ppocr_small_sample


class Command(BaseCommand):
    help = "小样本重识别贵州招生目录页面：渲染 PDF 页，调用远端 PP-OCRv5，暂存并输出差异"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, required=True)
        parser.add_argument("--pages", help="逗号分隔页码；不传则按问题页自动选")
        parser.add_argument("--page-from", type=int, help="起始页")
        parser.add_argument("--page-to", type=int, help="结束页")
        parser.add_argument("--limit", type=int, default=10)
        parser.add_argument("--run-remote", action="store_true", help="实际调用远端 GPU OCR；不传则只渲染并读取已有 JSON")
        parser.add_argument("--remote-host", default="root@172.16.0.24")
        parser.add_argument("--remote-dir", default="/root/gaokao-ocr-test")
        parser.add_argument("--remote-venv", default="/root/gaokao-ocr-test/venv")
        parser.add_argument("--dpi", type=int, default=200)
        parser.add_argument("--batch-size", type=int, default=5, help="远端 OCR 每批页数")
        parser.add_argument("--force-ocr", action="store_true", help="已有 OCR JSON 也重新跑远端")

    def handle(self, *args, **options):
        pages = _parse_pages(options.get("pages"), options.get("page_from"), options.get("page_to"))
        result = run_ppocr_small_sample(
            document_id=options["document_id"],
            pages=pages,
            limit=options["limit"],
            run_remote=options["run_remote"],
            remote_host=options["remote_host"],
            remote_dir=options["remote_dir"],
            remote_venv=options["remote_venv"],
            dpi=options["dpi"],
            batch_size=options["batch_size"],
            force_ocr=options["force_ocr"],
        )
        self.stdout.write(f"文档 {result['document_id']} 小样本页: {', '.join(str(page) for page in result['pages'])}")
        shown_context = False
        for item in result["results"]:
            self.stdout.write(f"- P{item['page_no']} image={item['image_path']} json={item['json_path']}")
            if not item["staged"]:
                self.stdout.write("  未发现 OCR JSON，已跳过暂存。")
                continue
            staged = item["staged"]
            diff = item["diff"]
            self.stdout.write(
                "  暂存: 新增 {created} 更新 {updated} 跳过已复核 {skipped_reviewed}".format(**staged)
            )
            if staged.get("deleted_stale"):
                self.stdout.write(f"  清理陈旧暂存: {staged['deleted_stale']}")
            if item.get("context") and not shown_context:
                context = item["context"]
                self.stdout.write(f"  跨页院校上下文: 更新 {context['updated']} 缺上下文 {context['missing_context']}")
                shown_context = True
            self.stdout.write(
                "  差异: staged={staged} matched={matched} new={new_rows} changed={changed} fields={field_diffs}".format(**diff)
            )
        self.stdout.write(self.style.SUCCESS("PP-OCRv5 小样本处理完成"))


def _parse_pages(value, page_from=None, page_to=None):
    if not value:
        if page_from and page_to:
            return list(range(page_from, page_to + 1))
        return None
    return [int(item.strip()) for item in value.split(",") if item.strip()]
