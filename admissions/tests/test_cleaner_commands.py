import os
import json
from django.core.management import call_command
from django.test import TestCase

from admissions.models import (
    Source,
    SourceDocument,
    College,
    AdmissionBatch,
    AdmissionUnit,
    AdmissionUnitMajor,
    AdmissionPlanOcrRow,
    Major,
    MajorCategory,
    ExamTrack
)


class CleanerCommandsTests(TestCase):
    def setUp(self):
        # 1. 创建数据源和文档
        self.source = Source.objects.create(
            title="测试数据源",
            source_type=Source.SourceType.ADMISSION_PLAN,
            url="http://test-source.com/plan"
        )
        self.doc = SourceDocument.objects.create(
            source=self.source,
            title="测试文档3182",
            url="http://test-source.com/plan/3182",
            sha256="test-sha256"
        )

        # 2. 创建学校
        self.college = College.objects.create(
            name="贵州警察学院",
            code="0739"
        )

        # 3. 创建批次与专业组
        self.batch = AdmissionBatch.objects.create(
            year=2026,
            province="贵州",
            category="普通类",
            track=ExamTrack.PHYSICS,
            batch_name="本科批"
        )
        self.unit = AdmissionUnit.objects.create(
            college=self.college,
            batch=self.batch,
            group_code="0739-1",
            source_document=self.doc
        )

        # 4. 创建专业目录
        self.major1 = Major.objects.create(
            code="030601W",
            name="公安管理学",
            education_level=Major.EducationLevel.UNDERGRADUATE
        )
        self.major2 = Major.objects.create(
            code="030602M",
            name="治安学",
            education_level=Major.EducationLevel.UNDERGRADUATE
        )

        # 5. 创建专业组内专业 (AdmissionUnitMajor)
        # 5.1. 正常专业
        self.normal_major = AdmissionUnitMajor.objects.create(
            unit=self.unit,
            major_code="101",
            major_name="治安学",
            major=self.major2,
            plan_count=10,
            tuition=4100,
            study_years="4",
            quality_status=AdmissionUnitMajor.QualityStatus.OK,
            review_status=AdmissionUnitMajor.ReviewStatus.CONFIRMED,
            source_document=self.doc
        )

        # 5.2. 异常专业 1: plan_count 为空
        self.abnormal_major_1 = AdmissionUnitMajor.objects.create(
            unit=self.unit,
            major_code="109",
            major_name="公安管理学",
            major=self.major1,
            plan_count=None,
            tuition=4100,
            study_years="4",
            quality_status=AdmissionUnitMajor.QualityStatus.OK,
            review_status=AdmissionUnitMajor.ReviewStatus.PENDING,
            source_document=self.doc
        )

        # 5.3. 异常专业 2: OCR 噪声 (有拉丁字符 / mojibake 或者是 quality_status=ocr_suspect)
        self.abnormal_major_2 = AdmissionUnitMajor.objects.create(
            unit=self.unit,
            major_code="110",
            major_name="公安管理学[]",
            plan_count=5,
            tuition=4100,
            study_years="4",
            quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT,
            review_status=AdmissionUnitMajor.ReviewStatus.PENDING,
            source_document=self.doc
        )

        # 6. 创建 OCR 暂存行以用于关联
        self.ocr_row_1 = AdmissionPlanOcrRow.objects.create(
            source_document=self.doc,
            page_no=15,
            row_order=1,
            row_type=AdmissionPlanOcrRow.RowType.MAJOR,
            raw_line_text="109 公安管理学 不限 21 不限 4 4100",
            college_code="0739-1",
            major_code="109",
            major_name="公安管理学",
            year=2026,
            track="physics"
        )
        self.ocr_row_prev = AdmissionPlanOcrRow.objects.create(
            source_document=self.doc,
            page_no=15,
            row_order=0,
            row_type=AdmissionPlanOcrRow.RowType.COLLEGE,
            raw_line_text="0739 贵州警察学院",
            college_code="0739-1",
            year=2026,
            track="physics"
        )
        self.ocr_row_next = AdmissionPlanOcrRow.objects.create(
            source_document=self.doc,
            page_no=15,
            row_order=2,
            row_type=AdmissionPlanOcrRow.RowType.MAJOR,
            raw_line_text="110 治安学 不限 5 不限 4 4100",
            college_code="0739-1",
            major_code="110",
            major_name="治安学",
            year=2026,
            track="physics"
        )

        self.output_file = "tmp/test_exports/plan_major_review_3182.jsonl"
        self.input_file = "tmp/test_exports/plan_major_review_3182_suggestions.json"

    def tearDown(self):
        # 清理生成的临时测试文件
        for path in [self.output_file, self.input_file]:
            if os.path.exists(path):
                try:
                    os.remove(path)
                except Exception:
                    pass
        if os.path.exists("tmp/test_exports"):
            try:
                os.rmdir("tmp/test_exports")
            except Exception:
                pass
        if os.path.exists("tmp"):
            try:
                os.rmdir("tmp")
            except Exception:
                pass

    def test_export_plan_major_review_pack(self):
        # 运行导出命令
        call_command(
            "export_plan_major_review_pack",
            document_id=self.doc.id,
            track="physics",
            output=self.output_file
        )

        self.assertTrue(os.path.exists(self.output_file))

        # 读取并校验 JSONL
        records = []
        with open(self.output_file, "r", encoding="utf-8") as f:
            for line in f:
                records.append(json.loads(line.strip()))

        # 正常行 (self.normal_major) 不应该被导出。
        # 异常行 (self.abnormal_major_1 和 self.abnormal_major_2) 应该被导出。
        self.assertEqual(len(records), 2)

        # 检查 records 的键和 OCR 关联内容
        ids = [rec["unit_major_id"] for rec in records]
        self.assertIn(self.abnormal_major_1.id, ids)
        self.assertIn(self.abnormal_major_2.id, ids)

        # 检查 abnormal_major_1 的 OCR 关联
        rec1 = next(rec for rec in records if rec["unit_major_id"] == self.abnormal_major_1.id)
        self.assertEqual(rec1["source_page"], 15)
        self.assertEqual(rec1["raw_line_text"], "109 公安管理学 不限 21 不限 4 4100")
        
        # 检查 nearby_rows 是否包含 prev 和 next 行的文本（不包含自身）
        self.assertEqual(len(rec1["nearby_rows"]), 2)
        self.assertIn("0739 贵州警察学院", rec1["nearby_rows"])
        self.assertIn("110 治安学 不限 5 不限 4 4100", rec1["nearby_rows"])

        # 检查 major_catalog_candidates
        self.assertIn("公安管理学", rec1["major_catalog_candidates"])

    def test_import_plan_major_llm_suggestions_dry_run(self):
        # 准备修改建议建议 (dry run 模式不写入数据库)
        suggestions = [
            {
                "unit_major_id": self.abnormal_major_1.id,
                "action": "update",
                "confidence": 0.95,
                "auto_apply": True,
                "reason": "补全计划数",
                "suggested_fields": {
                    "plan_count": 21,
                    "major_catalog_name": "公安管理学"
                }
            }
        ]

        os.makedirs(os.path.dirname(self.input_file), exist_ok=True)
        with open(self.input_file, "w", encoding="utf-8") as f:
            json.dump(suggestions, f, ensure_ascii=False)

        # 运行导入命令 (不加 --apply)
        call_command(
            "import_plan_major_llm_suggestions",
            input=self.input_file
        )

        # 刷新数据库对象，验证没有任何变化
        self.abnormal_major_1.refresh_from_db()
        self.assertNilPlanCount = self.abnormal_major_1.plan_count
        self.assertIsNone(self.assertNilPlanCount)

    def test_import_plan_major_llm_suggestions_apply(self):
        # 准备修改建议 (apply 写入数据库)
        suggestions = [
            {
                "unit_major_id": self.abnormal_major_1.id,
                "action": "update",
                "confidence": 0.95,
                "auto_apply": True,
                "reason": "补全计划数并关联目录",
                "suggested_fields": {
                    "plan_count": 21,
                    "major_catalog_name": "公安管理学"
                }
            },
            {
                "unit_major_id": self.abnormal_major_2.id,
                "action": "needs_review",
                "confidence": 0.5,
                "auto_apply": False,
                "reason": "乱码过多，需人工看",
                "suggested_fields": {
                    "major_name": "公安管理学"
                }
            }
        ]

        os.makedirs(os.path.dirname(self.input_file), exist_ok=True)
        with open(self.input_file, "w", encoding="utf-8") as f:
            json.dump(suggestions, f, ensure_ascii=False)

        # 运行导入命令 (带 --apply)
        call_command(
            "import_plan_major_llm_suggestions",
            input=self.input_file,
            apply=True
        )

        # 验证 1：abnormal_major_1 成功自动修改，关联到专业目录且计划数更新为 21
        self.abnormal_major_1.refresh_from_db()
        self.assertEqual(self.abnormal_major_1.plan_count, 21)
        self.assertEqual(self.abnormal_major_1.major_id, self.major1.id)
        self.assertEqual(self.abnormal_major_1.review_status, AdmissionUnitMajor.ReviewStatus.FIXED)
        self.assertEqual(self.abnormal_major_1.quality_status, AdmissionUnitMajor.QualityStatus.OK)
        self.assertIn("[LLM自动修复]", self.abnormal_major_1.review_note)

        # 验证 2：abnormal_major_2 为 needs_review 且 auto_apply = False，不应该被修改，但 review_note 和状态应更新
        self.abnormal_major_2.refresh_from_db()
        # 专业名没有变成公安管理学，保持原样
        self.assertEqual(self.abnormal_major_2.major_name, "公安管理学[]")
        self.assertEqual(self.abnormal_major_2.quality_status, AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW)
        self.assertEqual(self.abnormal_major_2.review_status, AdmissionUnitMajor.ReviewStatus.PENDING)
        self.assertIn("[LLM复核标记]", self.abnormal_major_2.review_note)
        self.assertIn("乱码过多，需人工看", self.abnormal_major_2.review_note)
