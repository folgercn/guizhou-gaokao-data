import json
from tempfile import NamedTemporaryFile

from django.test import TestCase

from admissions.models import AdmissionBatch, AdmissionPlanOcrRow, AdmissionUnit, AdmissionUnitMajor, College, EnrollmentPlan, Major, Source, SourceDocument
from admissions.services.plan_reconciliation import (
    build_plan_reconciliation,
    deduplicate_enrollment_plans,
    merge_split_admission_units,
    purge_ghost_plan_majors,
    sync_enrollment_plan_counts,
)
from admissions.services.plan_llm_suggestions import import_plan_major_llm_suggestions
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

    def test_ignore_batch_name_matches_polluted_batch(self):
        polluted_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批视力要求")
        polluted_unit = AdmissionUnit.objects.create(batch=polluted_batch, college=self.college, group_code="0001", group_name="测试大学", source_document=self.document)
        old = AdmissionUnitMajor.objects.create(unit=polluted_unit, major_code="101", major_name="法学", plan_count=1)
        self._staged(batch_name="本科批", plan_count=2)

        strict = build_ppocr_sync_report(document_id=self.document.id)
        robust = sync_ppocr_to_main(document_id=self.document.id, apply=True, include_new=False, include_null_fill=False, include_conflicts=True, match_batch_name=False)

        old.refresh_from_db()
        self.assertEqual(strict["new_candidates"], 1)
        self.assertEqual(robust["conflict_candidates"], 1)
        self.assertEqual(old.plan_count, 2)

    def test_reused_major_code_matches_by_name_when_ambiguous(self):
        AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="英语", plan_count=8)
        target = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="汉语言文学", plan_count=4)
        self._staged(major_code="101", major_name="汉语言文学", plan_count=5)

        result = sync_ppocr_to_main(document_id=self.document.id, apply=True, include_new=False, include_null_fill=False, include_conflicts=True)

        target.refresh_from_db()
        self.assertEqual(result["conflict_candidates"], 1)
        self.assertEqual(target.plan_count, 5)
        self.assertEqual(AdmissionUnitMajor.objects.get(unit=self.unit, major_code="101", major_name="英语").plan_count, 8)


class PlanReconciliationTests(TestCase):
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
            "plan_count": 1,
        }
        defaults.update(kwargs)
        return AdmissionPlanOcrRow.objects.create(**defaults)

    def test_reconciliation_reports_ghost_and_missing(self):
        self._staged(major_code="101")
        self._staged(row_order=2, major_code="101", plan_count=1)
        AdmissionUnitMajor.objects.create(unit=self.unit, major_code="102", major_name="幽灵专业", plan_count=3, source_document=self.document)

        report = build_plan_reconciliation(document_id=self.document.id)

        self.assertEqual(report["missing_in_main"], 1)
        self.assertEqual(report["ghost_majors"], 1)
        self.assertEqual(report["duplicate_staged_keys"], 1)
        self.assertEqual(report["staged_plan_total"], 1)
        self.assertEqual(report["main_plan_total"], 3)

    def test_reconciliation_allows_reused_major_code_with_different_names(self):
        self._staged(major_code="101", major_name="英语", plan_count=8)
        self._staged(row_order=2, major_code="101", major_name="汉语言文学", plan_count=5)
        AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="英语", plan_count=8, source_document=self.document)
        AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="汉语言文学", plan_count=5, source_document=self.document)

        report = build_plan_reconciliation(document_id=self.document.id)

        self.assertEqual(report["duplicate_staged_keys"], 0)
        self.assertEqual(report["matched"], 2)
        self.assertEqual(report["missing_in_main"], 0)
        self.assertEqual(report["ghost_majors"], 0)

    def test_purge_ghost_plan_majors_deletes_plan_then_major(self):
        self._staged(major_code="101")
        ghost = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="102", major_name="幽灵专业", plan_count=3, source_document=self.document)
        EnrollmentPlan.objects.create(year=2026, batch=self.batch, unit=self.unit, unit_major=ghost, plan_count=3, source_document=self.document)

        preview = purge_ghost_plan_majors(document_id=self.document.id)
        result = purge_ghost_plan_majors(document_id=self.document.id, apply=True)

        self.assertEqual(preview["purgeable"], 1)
        self.assertEqual(result["deleted"], 1)
        self.assertFalse(AdmissionUnitMajor.objects.filter(id=ghost.id).exists())
        self.assertFalse(EnrollmentPlan.objects.filter(unit_major=ghost).exists())

    def test_deduplicate_enrollment_plans_keeps_one_and_syncs_count(self):
        major = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="法学", plan_count=2, source_document=self.document)
        EnrollmentPlan.objects.create(year=2026, batch=self.batch, unit=self.unit, unit_major=major, plan_count=1, source_document=self.document)
        EnrollmentPlan.objects.create(year=2026, batch=self.batch, unit=self.unit, unit_major=major, plan_count=9, source_document=self.document)

        preview = deduplicate_enrollment_plans(document_id=self.document.id)
        result = deduplicate_enrollment_plans(document_id=self.document.id, apply=True)

        self.assertEqual(preview["groups"], 1)
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(EnrollmentPlan.objects.get(unit_major=major).plan_count, 2)

    def test_sync_enrollment_plan_counts_updates_mismatched_plan(self):
        major = AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="法学", plan_count=2, source_document=self.document)
        plan = EnrollmentPlan.objects.create(year=2026, batch=self.batch, unit=self.unit, unit_major=major, plan_count=9, source_document=self.document)

        preview = sync_enrollment_plan_counts(document_id=self.document.id)
        result = sync_enrollment_plan_counts(document_id=self.document.id, apply=True)

        plan.refresh_from_db()
        self.assertEqual(preview["mismatches"], 1)
        self.assertEqual(result["updated"], 1)
        self.assertEqual(plan.plan_count, 2)

    def test_merge_split_admission_units_moves_major_to_target(self):
        polluted_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批视力要求")
        split_unit = AdmissionUnit.objects.create(batch=polluted_batch, college=self.college, group_code="0001", group_name="测试大学", source_document=self.document)
        split_major = AdmissionUnitMajor.objects.create(unit=split_unit, major_code="101", major_name="法学", plan_count=1, source_document=self.document)
        self._staged(major_code="101", batch_name="本科批")

        preview = merge_split_admission_units(document_id=self.document.id)
        result = merge_split_admission_units(document_id=self.document.id, apply=True)

        split_major.refresh_from_db()
        self.assertEqual(preview["groups"], 1)
        self.assertEqual(result["merged_units"], 1)
        self.assertEqual(split_major.unit, self.unit)

    def test_reconciliation_without_staging_base_does_not_report_ghosts(self):
        AdmissionUnitMajor.objects.create(unit=self.unit, major_code="101", major_name="法学", plan_count=2, source_document=self.document)

        report = build_plan_reconciliation(document_id=self.document.id, parser_version="missing_parser")

        self.assertFalse(report["has_staging_base"])
        self.assertEqual(report["main_majors"], 1)
        self.assertEqual(report["ghost_majors"], 0)
        self.assertEqual(report["missing_in_main"], 0)

    def test_import_llm_suggestions_applies_valid_updates_only(self):
        major = Major.objects.create(code="030101K", name="法学")
        row = AdmissionUnitMajor.objects.create(
            unit=self.unit,
            major_code="101",
            major_name="法学高职（专科）",
            plan_count=2,
            quality_status=AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW,
            source_document=self.document,
        )
        review_row = AdmissionUnitMajor.objects.create(
            unit=self.unit,
            major_code="102",
            major_name="疑似专业",
            plan_count=1,
            quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT,
            source_document=self.document,
        )
        suggestions = [
            {
                "unit_major_id": row.id,
                "action": "update",
                "confidence": 0.95,
                "auto_apply": True,
                "reason": "去掉串入层次文字并关联目录。",
                "suggested_fields": {
                    "major_name": "法学",
                    "quality_status": "ok",
                    "review_status": "confirmed",
                    "major_catalog_name": "法学",
                },
            },
            {
                "unit_major_id": review_row.id,
                "action": "needs_review",
                "confidence": 0.5,
                "auto_apply": False,
                "reason": "需要人工看原文。",
                "suggested_fields": {"quality_status": "ok"},
            },
        ]
        with NamedTemporaryFile("w+", suffix=".json", encoding="utf-8") as file:
            json.dump(suggestions, file, ensure_ascii=False)
            file.flush()
            preview = import_plan_major_llm_suggestions(file.name, document_id=self.document.id)
            result = import_plan_major_llm_suggestions(file.name, document_id=self.document.id, apply=True)

        row.refresh_from_db()
        self.assertEqual(preview["eligible"], 2)
        self.assertEqual(result["updated"], 2)
        self.assertEqual(row.major_name, "法学")
        self.assertEqual(row.quality_status, AdmissionUnitMajor.QualityStatus.OK)
        self.assertEqual(row.review_status, AdmissionUnitMajor.ReviewStatus.CONFIRMED)
        self.assertEqual(row.major, major)
        review_row.refresh_from_db()
        self.assertEqual(review_row.quality_status, AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW)
        self.assertIn("[LLM复核标记]", review_row.review_note)
