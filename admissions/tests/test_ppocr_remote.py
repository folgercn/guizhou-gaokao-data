import json
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase

from admissions.models import AdmissionPlanOcrRow, Source, SourceDocument
from admissions.services.ppocr_remote import ocr_json_path, run_ppocr_small_sample, staged_issue_pages_for_sample


def _payload():
    return [
        {
            "res": {
                "rec_texts": ["本科批", "0199", "示例大学（贵州贵阳）1", "101", "法学", "不限", "1", "不限", "4", "5000"],
                "rec_scores": [0.99, 0.99, 0.98, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99, 0.99],
                "rec_boxes": [
                    [100, 100, 1400, 130],
                    [100, 150, 150, 180],
                    [160, 150, 420, 180],
                    [100, 200, 145, 230],
                    [160, 200, 220, 230],
                    [450, 200, 500, 230],
                    [540, 200, 560, 230],
                    [580, 200, 630, 230],
                    [640, 200, 660, 230],
                    [680, 200, 740, 230],
                ],
            }
        }
    ]


class PpocrRemoteSampleTests(TestCase):
    def test_small_sample_uses_existing_json_and_stages_rows_without_remote(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf", metadata={"admission_plan_text": {"pages": 30}})
        json_path = ocr_json_path(document, 20)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(_payload(), ensure_ascii=False), encoding="utf-8")

        with patch("admissions.services.ppocr_remote.render_pdf_page") as render, patch("admissions.services.ppocr_remote.run_remote_ppocr") as remote:
            render.return_value = settings.DATA_DIR / "ocr" / "ppocr" / str(document.id) / "pages" / "page_0020.png"
            result = run_ppocr_small_sample(document.id, pages=[20], run_remote=False)

        remote.assert_not_called()
        self.assertEqual(result["pages"], [20])
        self.assertEqual(result["results"][0]["staged"]["created"], 3)
        self.assertTrue(AdmissionPlanOcrRow.objects.filter(source_document=document, page_no=20, major_code="101", major_name="法学").exists())

    def test_command_accepts_manual_pages(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf", metadata={"admission_plan_text": {"pages": 30}})
        json_path = ocr_json_path(document, 20)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(_payload(), ensure_ascii=False), encoding="utf-8")

        with patch("admissions.services.ppocr_remote.render_pdf_page") as render:
            render.return_value = settings.DATA_DIR / "ocr" / "ppocr" / str(document.id) / "pages" / "page_0020.png"
            call_command("ppocr_plan_sample", "--document-id", str(document.id), "--pages", "20")

        self.assertEqual(AdmissionPlanOcrRow.objects.filter(source_document=document, page_no=20, row_type=AdmissionPlanOcrRow.RowType.MAJOR).count(), 1)

    def test_small_sample_calls_remote_once_for_multiple_pages(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf", metadata={"admission_plan_text": {"pages": 30}})

        with patch("admissions.services.ppocr_remote.render_pdf_page") as render, patch("admissions.services.ppocr_remote.run_remote_ppocr_batch") as remote:
            render.side_effect = [
                settings.DATA_DIR / "ocr" / "ppocr" / str(document.id) / "pages" / "page_0020.png",
                settings.DATA_DIR / "ocr" / "ppocr" / str(document.id) / "pages" / "page_0021.png",
            ]
            run_ppocr_small_sample(document.id, pages=[20, 21], run_remote=True, force_ocr=True)

        self.assertEqual(render.call_count, 2)
        remote.assert_called_once()
        self.assertEqual([item[0] for item in remote.call_args.args[0]], [20, 21])

    def test_small_sample_skips_existing_json_unless_forced(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf", metadata={"admission_plan_text": {"pages": 30}})
        json_path = ocr_json_path(document, 20)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(_payload(), ensure_ascii=False), encoding="utf-8")

        with patch("admissions.services.ppocr_remote.render_pdf_page") as render, patch("admissions.services.ppocr_remote.run_remote_ppocr_batch") as remote:
            render.return_value = settings.DATA_DIR / "ocr" / "ppocr" / str(document.id) / "pages" / "page_0020.png"
            run_ppocr_small_sample(document.id, pages=[20], run_remote=True)

        remote.assert_called_once_with([], remote_host="root@172.16.0.24", remote_dir="/root/gaokao-ocr-test", remote_venv="/root/gaokao-ocr-test/venv")

        with patch("admissions.services.ppocr_remote.render_pdf_page") as render, patch("admissions.services.ppocr_remote.run_remote_ppocr_batch") as forced_remote:
            render.return_value = settings.DATA_DIR / "ocr" / "ppocr" / str(document.id) / "pages" / "page_0020.png"
            run_ppocr_small_sample(document.id, pages=[20], run_remote=True, force_ocr=True)

        self.assertEqual([item[0] for item in forced_remote.call_args.args[0]], [20])

    def test_small_sample_batches_remote_calls(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf", metadata={"admission_plan_text": {"pages": 30}})

        with patch("admissions.services.ppocr_remote.render_pdf_page") as render, patch("admissions.services.ppocr_remote.run_remote_ppocr_batch") as remote:
            render.side_effect = [
                settings.DATA_DIR / "ocr" / "ppocr" / str(document.id) / "pages" / f"page_{page:04d}.png"
                for page in [20, 21, 22]
            ]
            run_ppocr_small_sample(document.id, pages=[20, 21, 22], run_remote=True, batch_size=2, force_ocr=True)

        self.assertEqual(remote.call_count, 2)
        self.assertEqual([item[0] for item in remote.call_args_list[0].args[0]], [20, 21])
        self.assertEqual([item[0] for item in remote.call_args_list[1].args[0]], [22])

    def test_staged_issue_pages_for_sample_prioritizes_bad_staged_pages(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf")
        AdmissionPlanOcrRow.objects.create(source_document=document, page_no=20, row_order=1, row_type=AdmissionPlanOcrRow.RowType.UNKNOWN, raw_line_text="乱码")
        AdmissionPlanOcrRow.objects.create(source_document=document, page_no=20, row_order=2, row_type=AdmissionPlanOcrRow.RowType.MAJOR, raw_line_text="101法学", major_code="101", major_name="法学")
        AdmissionPlanOcrRow.objects.create(
            source_document=document,
            page_no=21,
            row_order=1,
            row_type=AdmissionPlanOcrRow.RowType.MAJOR,
            raw_line_text="102英语",
            major_code="102",
            major_name="英语",
            review_status=AdmissionPlanOcrRow.ReviewStatus.OCR_SUSPECT,
        )
        AdmissionPlanOcrRow.objects.create(source_document=document, page_no=22, row_order=1, row_type=AdmissionPlanOcrRow.RowType.MAJOR, raw_line_text="103历史", college_code="0001", major_code="103", major_name="历史")
        AdmissionPlanOcrRow.objects.create(source_document=document, page_no=2, row_order=1, row_type=AdmissionPlanOcrRow.RowType.UNKNOWN, raw_line_text="目录说明")

        pages = staged_issue_pages_for_sample(document, limit=2)

        self.assertEqual([item["page_no"] for item in pages], [20, 21])
