from django.test import TestCase

from admissions.models import AdmissionBatch, AdmissionPlanOcrRow, AdmissionUnit, AdmissionUnitMajor, College, EnrollmentPlan, Source, SourceDocument
from admissions.services.ppocr_sync import build_ppocr_sync_report, sync_ppocr_to_main


class PpocrSyncTests(TestCase):
    def setUp(self):
        self.source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        self.document = SourceDocument.objects.create(source=self.source, title="历史类招生计划", url="https://example.test/history.pdf")
        self.batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        self.college = College.objects.create(name="测试大学")
        self.unit = AdmissionUnit.objects.create(batch=self.batch, college=self.college, group_code="0001", group_name="测试大学", source_document=self.document)

    def _staged(self, **kwargs):
        defaults = {
            "source_document": self.document,
            "parser_version": "ppocr_v5_bbox_v1",
            "page_no": 1,
            "row_order": 1,
            "row_type": AdmissionPlanOcrRow.RowType.MAJOR,
            "raw_line_text": "101法学不限1不限45000",
            "year": 2026,
            "track": "history",
            "batch_name": "本科批",
            "college_code": "0001",
            "college_name": "测试大学",
            "major_code": "101",
            "major_name": "法学",
            "subject_requirement": "不限",
            "plan_count": 1,
            "language_limit": "不限",
            "study_years": "4",
            "tuition": 5000,
        }
        defaults.update(kwargs)
        return AdmissionPlanOcrRow.objects.create(**defaults)

    def test_dry_run_reports_without_writing(self):
        self._staged()

        report = sync_ppocr_to_main(document_id=self.document.id)

        self.assertFalse(report["apply"])
        self.assertEqual(report["new_candidates"], 1)
        self.assertEqual(AdmissionUnitMajor.objects.count(), 0)
        self.assertEqual(EnrollmentPlan.objects.count(), 0)

    def test_apply_creates_new_major_and_plan(self):
        self._staged()

        result = sync_ppocr_to_main(document_id=self.document.id, apply=True)

        self.assertEqual(result["created"], 1)
        major = AdmissionUnitMajor.objects.get(unit=self.unit, major_code="101")
        self.assertEqual(major.major_name, "法学")
        self.assertEqual(major.tuition, 5000)
        self.assertTrue(EnrollmentPlan.objects.filter(unit_major=major, plan_count=1).exists())

    def test_apply_null_fill_only_updates_empty_fields(self):
        old = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="法学", plan_count=1)
        self._staged(tuition=5200)

        result = sync_ppocr_to_main(document_id=self.document.id, apply=True, include_new=False, include_null_fill=True)

        old.refresh_from_db()
        self.assertEqual(result["updated"], 1)
        self.assertEqual(old.tuition, 5200)
        self.assertEqual(old.major_name, "法学")

    def test_conflicts_are_not_applied_without_flag(self):
        old = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="法学旧名", plan_count=1, tuition=5000)
        self._staged(major_name="法学")

        report = build_ppocr_sync_report(document_id=self.document.id)
        result = sync_ppocr_to_main(document_id=self.document.id, apply=True, include_new=False, include_null_fill=False, include_conflicts=False)

        old.refresh_from_db()
        self.assertEqual(report["conflict_candidates"], 1)
        self.assertEqual(result["updated"], 0)
        self.assertEqual(old.major_name, "法学旧名")

    def test_conflicts_apply_with_flag_and_skips_reviewed_or_sports(self):
        old = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="法学旧名", plan_count=1, tuition=5000)
        self._staged(major_name="法学")
        self._staged(row_order=2, major_code="102", major_name="体育教育", reviewed=False)
        self._staged(row_order=3, major_code="103", major_name="英语", reviewed=True)

        result = sync_ppocr_to_main(document_id=self.document.id, apply=True, include_new=True, include_conflicts=True)

        old.refresh_from_db()
        self.assertEqual(old.major_name, "法学")
        self.assertFalse(AdmissionUnitMajor.objects.filter(major_code="102").exists())
        self.assertFalse(AdmissionUnitMajor.objects.filter(major_code="103").exists())
        self.assertEqual(result["skipped_sports_art"], 1)
        self.assertEqual(result["skipped_reviewed"], 1)

    def test_same_college_and_major_code_in_different_batch_is_not_matched(self):
        other_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="提前批")
        other_unit = AdmissionUnit.objects.create(batch=other_batch, college=self.college, group_code="0001", group_name="测试大学", source_document=self.document)
        AdmissionUnitMajor.objects.create(unit=other_unit, major_code="101", major_name="侦查学", plan_count=2, tuition=5000)
        self._staged(batch_name="本科批", major_code="101", major_name="法学")

        report = build_ppocr_sync_report(document_id=self.document.id)

        self.assertEqual(report["new_candidates"], 1)
        self.assertEqual(report["conflict_candidates"], 0)

    def test_text_conflicts_only_does_not_apply_numeric_conflicts(self):
        text_old = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="法学旧名", plan_count=1, tuition=5000)
        numeric_old = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="102", major_name="英语", plan_count=1, tuition=5000)
        self._staged(major_code="101", major_name="法学", plan_count=1, tuition=5000)
        self._staged(row_order=2, major_code="102", major_name="英语", plan_count=2, tuition=5000)

        result = sync_ppocr_to_main(
            document_id=self.document.id,
            apply=True,
            include_new=False,
            include_null_fill=False,
            include_conflicts=True,
            text_conflicts_only=True,
        )

        text_old.refresh_from_db()
        numeric_old.refresh_from_db()
        self.assertEqual(result["updated"], 1)
        self.assertEqual(text_old.major_name, "法学")
        self.assertEqual(numeric_old.plan_count, 1)
