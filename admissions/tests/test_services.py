import shutil
import sqlite3
import subprocess
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import TestCase

from accounts.models import Family, StudentProfile
from admissions.models import AdmissionBatch, AdmissionResult, AdmissionUnit, AdmissionUnitMajor, CharterCoverage, CharterFact, College, CollegeMajorMetric, CollegeRank, CollegeVerificationEvidence, CrawlRun, EnrollmentPlan, Major, MajorCategory, RiskNote, ScoreSegment, Source, SourceDocument, VolunteerChoice, VolunteerPlan
from admissions.services import collect_source, seed_sources
from admissions.services.admission_plan_text import extract_admission_plan_text
from admissions.services.admission_plan_parser import ocr_tsv_column_lines, parse_admission_plan_document, parse_plan_lines, save_plan_rows
from admissions.services.admission_integrity import cleaned_college_name_candidate, purge_rejected_plan_unit, purge_rejected_plan_units, rejected_college_admission_units, rejected_unit_repair_candidates, rejected_unit_source_context, repair_rejected_admission_unit_to_college, repair_rejected_admission_units, repair_rejected_admission_units_from_same_code, repair_rejected_admission_units_from_weak_candidates, same_code_candidate_colleges, weak_candidate_names_from_context, weak_candidate_names_from_major_examples, weak_candidates_from_context
from admissions.services.admission_result_audit import audit_admission_results, reconcile_with_excel
from admissions.services.admission_result_parser import ParsedAdmissionResult, _document_context, parse_bbox_xml, parse_result_lines, save_admission_result_rows
from admissions.services.batch_normalizer import normalize_admission_batches, normalize_batch_name
from admissions.services.college_audit import audit_college_verification, college_verification_issue_summary, college_verification_issues, normalized_evidence_conflicts
from admissions.services.college_duplicates import audit_duplicate_colleges_by_normalized_name, merge_duplicate_colleges_by_normalized_name, normalize_college_name_key
from admissions.services.college_integrity import audit_invalid_colleges, mark_invalid_colleges
from admissions.services.college_name import suspicious_college_name_reasons
from admissions.services.chsi_college import collect_chsi_college_evidence, parse_chsi_college_list, save_chsi_college_evidence
from admissions.services.chsi_college_appraisal import parse_college_appraisal_rows, sync_chsi_college_appraisals
from admissions.services.chsi_major_metrics import parse_major_metric_rows, save_major_metric_rows
from admissions.services.chsi_profile_detail import parse_chsi_profile_detail, parse_intro_url
from admissions.services.college_project_tags import parse_project_names, save_project_tags
from admissions.services.college_verification import build_charter_evidence
from admissions.services.campus_charter_reference import REFERENCE_NOTE_PREFIX, apply_campus_charter_references
from admissions.services.charter_facts import parse_all_charter_facts, parse_charter_facts, snippets_for_keyword
from admissions.services.data_quality import build_data_quality_report, format_data_quality_report
from admissions.services.document_utils import document_preview
from admissions.services.moe_college import parse_moe_college_rows, save_moe_college_evidence
from admissions.services.major_linker import _normalize_major_name, link_admission_majors_to_catalog
from admissions.services.ocr_noise_audit import ocr_noise_reasons
from admissions.services.plan_major_cleaner import clean_plan_major_name, clean_plan_major_names
from admissions.services.plan_major_review import audit_plan_major_review, bulk_update_plan_major_review, plan_major_review_info, update_plan_major_review
from admissions.services.plan_quality_audit import audit_plan_major_quality
from admissions.services.plan_quality_marker import classify_quality_status, mark_plan_major_quality
from admissions.services.public_dataset_exporter import export_public_dataset, write_verification_report
from admissions.services.score_segment_parser import extract_score_segment_rows, parse_score_segment_document
from admissions.services.special_type_marker import classify_special_type, mark_special_plan_majors
from admissions.services.undergraduate_major_catalog import parse_undergraduate_major_catalog_text, save_major_catalog_rows
from admissions.services.unlinked_major_audit import audit_unlinked_plan_majors, classify_unlinked_major, classify_unlinked_major_name
from admissions.services.vocational_major_catalog import parse_vocational_major_catalog_docx, save_vocational_major_catalog_rows


def _docx_with_blocks(blocks):
    def paragraph(text):
        return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"

    def table(rows):
        row_xml = []
        for row in rows:
            cells = "".join(f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>" for cell in row)
            row_xml.append(f"<w:tr>{cells}</w:tr>")
        return f"<w:tbl>{''.join(row_xml)}</w:tbl>"

    body = []
    for kind, payload in blocks:
        body.append(paragraph(payload) if kind == "p" else table(payload))
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body)}</w:body></w:document>"
    )
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return data.getvalue()


class SourceSeedTests(TestCase):
    def test_seed_sources_creates_official_sources(self):
        result = seed_sources()

        self.assertGreaterEqual(result["created"], 6)
        self.assertTrue(Source.objects.filter(source_type=Source.SourceType.CHARTER).exists())
        self.assertTrue(Source.objects.filter(source_type=Source.SourceType.SCORE_SEGMENT).count() >= 2)


class UnlinkedMajorAuditTests(TestCase):
    def test_classify_unlinked_major_name(self):
        cases = {
            "少数民族预科": "preparatory",
            "作战指挥（特种兵分队指挥军官）": "military_police",
            "音乐表演（民族）": "art",
            "计算机类": "major_category",
            "经济管理试验班": "experimental_class",
            "金融学学地点:校区": "ocr_noise",
            "历史学类]": "ocr_noise",
            "环境设计": "art",
            "机械设计制造及其自动": "manual_review",
            "英语学限限": "ocr_noise",
            "护理学色弱考生不予录取，学地": "ocr_noise",
            "低空智联网技术高职（专科）": "ocr_noise",
            "云计算技术应用Q1828泉州经贸职业技术学院（福建20泉州）R": "ocr_noise",
            "互联网金融应用、代码Bete+专业再选科目计划语种学”学费": "ocr_noise",
            "AS限": "ocr_noise",
            "供应链管理H507审计学不限4不限44800": "ocr_noise",
            "国际政治女生低160cm;、与哲学": "ocr_noise",
            "汉语言文学思想政治": "subject_suffix",
            "司法警务": "military_police",
        }

        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(classify_unlinked_major_name(name), expected)

    def test_classify_unlinked_major_prefers_marked_special_type(self):
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        row = AdmissionUnitMajor.objects.create(
            unit=unit,
            major_code="101",
            major_name="少数民族预科",
            special_type=AdmissionUnitMajor.SpecialType.MANUAL_REVIEW,
        )

        self.assertEqual(classify_unlinked_major(row), AdmissionUnitMajor.SpecialType.MANUAL_REVIEW)

    def test_audit_unlinked_plan_majors_filters_by_reason(self):
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="少数民族预科")
        AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="未知专业")
        AdmissionUnitMajor.objects.create(
            unit=unit,
            major_code="103",
            major_name="少数民族预科",
            review_status=AdmissionUnitMajor.ReviewStatus.CONFIRMED,
        )

        report = audit_unlinked_plan_majors(
            year=2026,
            reason="preparatory",
            review_status=AdmissionUnitMajor.ReviewStatus.PENDING,
        )

        self.assertEqual(report["total"], 1)
        self.assertEqual(report["review_status"], AdmissionUnitMajor.ReviewStatus.PENDING)
        self.assertEqual(report["by_reason"], {"preparatory": 1})
        self.assertEqual(report["top_names"], [("少数民族预科", 1)])
        self.assertEqual(report["details"][0]["major_code"], "101")
        self.assertEqual(report["details"][0]["reason"], "preparatory")


class SpecialTypeMarkerTests(TestCase):
    def test_classify_special_type(self):
        self.assertEqual(classify_special_type("少数民族预科"), AdmissionUnitMajor.SpecialType.PREPARATORY)
        self.assertEqual(classify_special_type("工科试验班（未来能源）"), AdmissionUnitMajor.SpecialType.EXPERIMENTAL_CLASS)
        self.assertEqual(classify_special_type("作战指挥（特种兵分队指挥军官）"), AdmissionUnitMajor.SpecialType.MILITARY_POLICE)
        self.assertEqual(classify_special_type("音乐表演（民族）"), AdmissionUnitMajor.SpecialType.ART)
        self.assertEqual(classify_special_type("环境设计"), AdmissionUnitMajor.SpecialType.ART)
        self.assertEqual(classify_special_type("机械设计制造及其自动"), "")
        self.assertEqual(classify_special_type("计算机科学与技术"), "")

    def test_mark_special_plan_majors_updates_rows(self):
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="少数民族预科")

        result = mark_special_plan_majors(year=2026, dry_run=False)

        row.refresh_from_db()
        self.assertEqual(result["changed"], 1)
        self.assertEqual(row.special_type, AdmissionUnitMajor.SpecialType.PREPARATORY)


class PlanQualityMarkerTests(TestCase):
    def test_ocr_noise_reasons_allows_known_major_acronyms(self):
        clean_names = [
            "会计学（ACCA方向）",
            "金融学（CFA方向）",
            "电子信息类（IEEE试点班，含双学士学位项目）",
            "软件工程（NIIT班）",
            "土木工程（BIM智慧建造方向）",
            "财务管理（CIMA方向）",
            "大数据管理与应用（CDA数据分析师）",
            "会计学（数智与ESG会计方向）",
            "会计学（含ACA方向、税务会计方向）",
        ]

        for name in clean_names:
            self.assertNotIn("latin_run", ocr_noise_reasons(name), name)

        self.assertIn("latin_run", ocr_noise_reasons("哲学Deacemensattyacal"))
        self.assertIn("latin_run", ocr_noise_reasons("思想政治教育me湖南y农业入学aCAPESsp0AM45000学限限"))

    def test_ocr_noise_reasons_allows_simple_campus_suffixes(self):
        self.assertNotIn("field_leak", ocr_noise_reasons("护理学（东莞校区）"))
        self.assertNotIn("field_leak", ocr_noise_reasons("人工智能（中卫校区）"))
        self.assertNotIn("field_leak", ocr_noise_reasons("制药工程（国家卓越工程师学院）"))
        self.assertNotIn("field_leak", ocr_noise_reasons("环境工程（绿色钛现代产业学院）"))
        self.assertNotIn("field_leak", ocr_noise_reasons("计算机科学与技术（知行创新班101计划拔尖基地班）"))
        self.assertNotIn("field_leak", ocr_noise_reasons("资源勘查工程（国家一流及特色专业，卓越工程师培养计划）"))
        self.assertEqual(ocr_noise_reasons("人工智能AI方向"), [])

        self.assertIn("field_leak", ocr_noise_reasons("财务管理年校区"))
        self.assertIn("field_leak", ocr_noise_reasons("学前教育类，学点:校区"))
        self.assertIn("field_leak", ocr_noise_reasons("酒店管理(数智酒店与运营管理方向)泉州校区]"))
        self.assertIn("field_leak", ocr_noise_reasons("英语学限限"))
        self.assertIn("field_leak", ocr_noise_reasons("护理学色弱考生不予录取，学地"))
        self.assertIn("field_leak", ocr_noise_reasons("低空智联网技术高职（专科）"))
        self.assertIn("field_leak", ocr_noise_reasons("云计算技术应用Q1828泉州经贸职业技术学院（福建20泉州）R"))
        self.assertIn("field_leak", ocr_noise_reasons("互联网金融应用、代码Bete+专业再选科目计划语种学”学费"))
        self.assertIn("latin_fragment", ocr_noise_reasons("AS限"))
        self.assertIn("field_leak", ocr_noise_reasons("供应链管理H507审计学不限4不限44800"))
        self.assertIn("field_leak", ocr_noise_reasons("国际政治女生低160cm;、与哲学"))

    def test_classify_quality_status(self):
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        linked = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="哲学", major=Major.objects.create(code="010101", name="哲学"))
        noisy = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="哲学Deacemensattyacal")
        special = AdmissionUnitMajor.objects.create(unit=unit, major_code="103", major_name="少数民族预科", special_type=AdmissionUnitMajor.SpecialType.PREPARATORY)
        unlinked = AdmissionUnitMajor.objects.create(unit=unit, major_code="104", major_name="未知专业")
        rejected_college = College.objects.create(name="", verification_status="rejected")
        rejected_unit = AdmissionUnit.objects.create(batch=batch, college=rejected_college, group_code="0002")
        rejected = AdmissionUnitMajor.objects.create(unit=rejected_unit, major_code="105", major_name="哲学", major=linked.major)

        self.assertEqual(classify_quality_status(linked), AdmissionUnitMajor.QualityStatus.OK)
        self.assertEqual(classify_quality_status(noisy), AdmissionUnitMajor.QualityStatus.OCR_SUSPECT)
        self.assertEqual(classify_quality_status(special), AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW)
        self.assertEqual(classify_quality_status(unlinked), AdmissionUnitMajor.QualityStatus.UNLINKED)
        self.assertEqual(classify_quality_status(rejected), AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW)

    def test_mark_plan_major_quality_updates_rows(self):
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="哲学Deacemensattyacal")

        result = mark_plan_major_quality(year=2026, dry_run=False)

        row.refresh_from_db()
        self.assertEqual(result["changed"], 1)
        self.assertEqual(row.quality_status, AdmissionUnitMajor.QualityStatus.OCR_SUSPECT)


class PlanMajorReviewTests(TestCase):
    def test_plan_major_review_info_returns_ocr_reason_and_source_context(self):
        source = Source.objects.create(title="招生计划", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        text_path = settings.DATA_DIR / "extracted" / "tests" / "review_context.txt"
        text_path.parent.mkdir(parents=True, exist_ok=True)
        text_path.write_text("0001测试大学101英语学限限不限2不限45000\n", encoding="utf-8")
        document = SourceDocument.objects.create(
            source=source,
            title="2026计划",
            url="https://example.test/plan.pdf",
            metadata={"admission_plan_text": {"text_path": "extracted/tests/review_context.txt"}},
        )
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001", source_document=document)
        row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="英语学限限")

        info = plan_major_review_info(row)

        self.assertEqual(info["catalog_status"], "未关联目录")
        self.assertEqual(info["source_document"], document)
        self.assertIn("字段串入", [item["label"] for item in info["ocr_reasons"]])
        self.assertIn("L1:", info["source_context"])
        self.assertIn("英语学限限", info["source_context"])

    def test_update_plan_major_review_records_user_and_note(self):
        user = get_user_model().objects.create_user(username="reviewer", password="secret")
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="英语学限限")

        update_plan_major_review(row, user, AdmissionUnitMajor.ReviewStatus.CONFIRMED, "对照原文确认")

        row.refresh_from_db()
        self.assertEqual(row.review_status, AdmissionUnitMajor.ReviewStatus.CONFIRMED)
        self.assertEqual(row.review_note, "对照原文确认")
        self.assertEqual(row.reviewed_by, user)
        self.assertIsNotNone(row.reviewed_at)

    def test_audit_plan_major_review_groups_progress(self):
        user = get_user_model().objects.create_user(username="reviewer", password="secret")
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        physics_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        physics_unit = AdmissionUnit.objects.create(batch=physics_batch, college=college, group_code="0002")
        pending = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="英语学限限", quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT)
        confirmed = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="法学", review_status=AdmissionUnitMajor.ReviewStatus.CONFIRMED, reviewed_by=user)
        AdmissionUnitMajor.objects.create(unit=physics_unit, major_code="501", major_name="物理专业")

        report = audit_plan_major_review(year=2026, track="history")
        issue_report = audit_plan_major_review(year=2026, track="history", issues_only=True)

        self.assertEqual(report["total"], 2)
        self.assertEqual(report["pending"], 1)
        self.assertEqual(report["reviewed"], 1)
        self.assertEqual(report["by_status"], [{"review_status": "confirmed", "total": 1}, {"review_status": "pending", "total": 1}])
        self.assertEqual(report["pending_by_quality"], [{"quality_status": AdmissionUnitMajor.QualityStatus.OCR_SUSPECT, "total": 1}])
        self.assertEqual(report["reviewers"], [{"reviewed_by__username": "reviewer", "total": 1}])
        self.assertEqual(report["pending_examples"][0]["id"], pending.id)
        self.assertEqual(confirmed.review_status, AdmissionUnitMajor.ReviewStatus.CONFIRMED)
        self.assertTrue(issue_report["issues_only"])
        self.assertEqual(issue_report["total"], 1)
        self.assertEqual(issue_report["pending"], 1)

    def test_bulk_update_plan_major_review_previews_then_updates_filtered_rows(self):
        user = get_user_model().objects.create_user(username="reviewer", password="secret")
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        issue = AdmissionUnitMajor.objects.create(
            unit=unit,
            major_code="101",
            major_name="英语学限限",
            quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT,
            special_type=AdmissionUnitMajor.SpecialType.PREPARATORY,
        )
        normal = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="法学", quality_status=AdmissionUnitMajor.QualityStatus.OK)
        other_issue = AdmissionUnitMajor.objects.create(
            unit=unit,
            major_code="103",
            major_name="公安学",
            quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT,
            special_type=AdmissionUnitMajor.SpecialType.MILITARY_POLICE,
        )

        preview = bulk_update_plan_major_review(
            year=2026,
            issues_only=True,
            special_type=AdmissionUnitMajor.SpecialType.PREPARATORY,
            user=user,
            review_note="批量确认",
        )

        issue.refresh_from_db()
        normal.refresh_from_db()
        other_issue.refresh_from_db()
        self.assertEqual(preview["matched"], 1)
        self.assertEqual(preview["updated"], 0)
        self.assertEqual(issue.review_status, AdmissionUnitMajor.ReviewStatus.PENDING)
        self.assertEqual(normal.review_status, AdmissionUnitMajor.ReviewStatus.PENDING)
        self.assertEqual(other_issue.review_status, AdmissionUnitMajor.ReviewStatus.PENDING)

        result = bulk_update_plan_major_review(
            year=2026,
            issues_only=True,
            special_type=AdmissionUnitMajor.SpecialType.PREPARATORY,
            user=user,
            review_note="批量确认",
            dry_run=False,
        )

        issue.refresh_from_db()
        normal.refresh_from_db()
        other_issue.refresh_from_db()
        self.assertEqual(result["updated"], 1)
        self.assertEqual(result["special_type"], AdmissionUnitMajor.SpecialType.PREPARATORY)
        self.assertEqual(issue.review_status, AdmissionUnitMajor.ReviewStatus.CONFIRMED)
        self.assertEqual(issue.review_note, "批量确认")
        self.assertEqual(issue.reviewed_by, user)
        self.assertIsNotNone(issue.reviewed_at)
        self.assertEqual(normal.review_status, AdmissionUnitMajor.ReviewStatus.PENDING)
        self.assertEqual(other_issue.review_status, AdmissionUnitMajor.ReviewStatus.PENDING)


class PlanQualityAuditTests(TestCase):
    def test_audit_plan_major_quality_returns_groups(self):
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="哲学", quality_status=AdmissionUnitMajor.QualityStatus.OK)
        AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="哲学Deacemensattyacal", quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT)

        report = audit_plan_major_quality(year=2026)

        self.assertEqual(report["total"], 2)
        self.assertEqual(report["quality"][0]["quality_status"], AdmissionUnitMajor.QualityStatus.OCR_SUSPECT)
        self.assertIn(AdmissionUnitMajor.QualityStatus.OCR_SUSPECT, report["examples"])


class BatchNormalizerTests(TestCase):
    def test_normalize_batch_name(self):
        cases = {
            "本科提前批CBE": "本科提前批C段",
            "高职〈专科、)提前批": "高职（专科）提前批",
            "2026年学费标准以上级主管部门批高职（专科）": "高职(专科)批",
            "本科批普通类〈非定向)计划最低": "本科批",
            "普通类": "普通类",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_batch_name(raw), expected)

    def test_normalize_admission_batches_merges_when_no_unit_conflict(self):
        college = College.objects.create(name="测试大学")
        target = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科提前批C段")
        dirty = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科提前批CBE")
        unit = AdmissionUnit.objects.create(batch=dirty, college=college, group_code="0001")
        plan = EnrollmentPlan.objects.create(year=2026, batch=dirty, unit=unit, plan_count=1)

        result = normalize_admission_batches(year=2026, dry_run=False)

        unit.refresh_from_db()
        plan.refresh_from_db()
        self.assertEqual(result["merged"], 1)
        self.assertEqual(unit.batch, target)
        self.assertEqual(plan.batch, target)
        self.assertFalse(AdmissionBatch.objects.filter(id=dirty.id).exists())

    def test_normalize_admission_batches_skips_unit_conflict(self):
        college = College.objects.create(name="测试大学")
        target = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        dirty = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批BBR")
        target_unit = AdmissionUnit.objects.create(batch=target, college=college, group_code="0001")
        dirty_unit = AdmissionUnit.objects.create(batch=dirty, college=college, group_code="0001")
        AdmissionUnitMajor.objects.create(unit=target_unit, major_code="101", major_name="法学")
        AdmissionUnitMajor.objects.create(unit=dirty_unit, major_code="101", major_name="法学")

        result = normalize_admission_batches(year=2026, dry_run=False)

        self.assertEqual(result["skipped"], 1)
        self.assertTrue(AdmissionBatch.objects.filter(id=dirty.id).exists())

    def test_normalize_admission_batches_merges_conflicting_units_when_majors_differ(self):
        college = College.objects.create(name="测试大学")
        target = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        dirty = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批BBR")
        target_unit = AdmissionUnit.objects.create(batch=target, college=college, group_code="0001")
        dirty_unit = AdmissionUnit.objects.create(batch=dirty, college=college, group_code="0001")
        AdmissionUnitMajor.objects.create(unit=target_unit, major_code="101", major_name="法学")
        dirty_major = AdmissionUnitMajor.objects.create(unit=dirty_unit, major_code="102", major_name="新闻学")
        plan = EnrollmentPlan.objects.create(year=2026, batch=dirty, unit=dirty_unit, unit_major=dirty_major, plan_count=1)

        result = normalize_admission_batches(year=2026, dry_run=False)

        dirty_major.refresh_from_db()
        plan.refresh_from_db()
        self.assertEqual(result["merged"], 1)
        self.assertEqual(dirty_major.unit, target_unit)
        self.assertEqual(plan.batch, target)
        self.assertEqual(plan.unit, target_unit)
        self.assertFalse(AdmissionUnit.objects.filter(id=dirty_unit.id).exists())


class OcrNoiseAuditTests(TestCase):
    def test_ocr_noise_reasons(self):
        self.assertIn("latin_run", ocr_noise_reasons("ABERweep金融职业(广西"))
        self.assertIn("field_leak", ocr_noise_reasons("传播学学地点校区]"))
        self.assertIn("unbalanced_bracket", ocr_noise_reasons("国际新闻与传播CEH:杭州钱塘校区]"))
        self.assertEqual(ocr_noise_reasons("计算机科学与技术"), [])


class PlanMajorCleanerTests(TestCase):
    def test_clean_plan_major_name_moves_note_out_of_name(self):
        cleaned = clean_plan_major_name("环境工程高校专项计划[不招色弱、色盲；办学地点：奉贤校区]")

        self.assertEqual(cleaned["major_name"], "环境工程高校专项计划")
        self.assertIn("办学地点", cleaned["note"])

    def test_clean_plan_major_name_strips_leaked_location_suffix(self):
        cleaned = clean_plan_major_name("档案学本科[办学地点：蒲河校区]")

        self.assertEqual(cleaned["major_name"], "档案学")
        self.assertIn("办学地点", cleaned["note"])

    def test_clean_plan_major_name_keeps_valid_english_direction(self):
        cleaned = clean_plan_major_name("会计学（ACCA方向）")

        self.assertEqual(cleaned["major_name"], "会计学（ACCA方向）")
        self.assertEqual(cleaned["note"], "")

    def test_clean_plan_major_name_skips_unsafe_table_leak(self):
        raw = "阿拉伯语《国际商贸复合”BRE校选|代码院S|再科目计划语种学“学费)，2341外交学院"
        cleaned = clean_plan_major_name(raw)

        self.assertEqual(cleaned["major_name"], raw)
        self.assertEqual(cleaned["note"], "")

    def test_clean_plan_major_names_updates_rows(self):
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="档案学本科[办学地点：蒲河校区]")

        result = clean_plan_major_names(year=2026, dry_run=False)

        row.refresh_from_db()
        self.assertEqual(result["changed"], 1)
        self.assertEqual(row.major_name, "档案学")
        self.assertIn("蒲河校区", row.body_limit)


class CollectorTests(TestCase):
    @patch("admissions.services.collector.requests.get")
    def test_collect_source_saves_document_and_deduplicates_by_hash(self, mocked_get):
        response = Mock()
        response.content = b"<html><title>Test Source</title></html>"
        response.headers = {"content-type": "text/html; charset=utf-8"}
        response.status_code = 200
        response.raise_for_status.return_value = None
        mocked_get.return_value = response
        source = Source.objects.create(
            title="测试源",
            source_type=Source.SourceType.POLICY,
            publisher="测试",
            url="https://example.test/source",
        )

        first_run = collect_source(source)
        second_run = collect_source(source)

        self.assertEqual(first_run.status, CrawlRun.Status.SUCCESS)
        self.assertEqual(second_run.status, CrawlRun.Status.SUCCESS)
        self.assertEqual(SourceDocument.objects.count(), 1)
        self.assertEqual(first_run.documents_created, 1)
        self.assertEqual(second_run.documents_created, 0)

    def test_document_preview_does_not_truncate_normal_charter_html(self):
        source = Source.objects.create(title="测试源", source_type=Source.SourceType.CHARTER, url="https://example.test")
        path = settings.DATA_DIR / "raw" / "tests" / "long.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        tail = "（二）民族预科生预科期间学费：历史类（专项类）</span>"
        path.write_text("<html><body>" + "招生章程" * 5000 + tail + "</body></html>", encoding="utf-8")
        document = SourceDocument.objects.create(
            source=source,
            title="长章程",
            url="https://example.test/long",
            content_type="text/html",
            storage_path="raw/tests/long.html",
        )

        preview = document_preview(document)

        self.assertIn(tail, preview["raw"])
        self.assertFalse(preview["raw_truncated"])

    @patch("admissions.services.admission_plan_text.subprocess.run")
    def test_extract_admission_plan_text_creates_searchable_cache(self, mocked_run):
        def fake_run(args, **kwargs):
            if args[0] == "pdftotext":
                Path(args[-1]).write_text("贵州省招生专业目录\n" + "专业组 专业 " * 600, encoding="utf-8")
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(args, 0, "Pages: 12\n", "")

        mocked_run.side_effect = fake_run
        source = Source.objects.create(
            title="贵州省2026年普通高校招生专业目录（物理类）",
            source_type=Source.SourceType.ADMISSION_PLAN,
            url="https://example.test/plan.pdf",
        )
        path = settings.DATA_DIR / "raw" / "tests" / "plan.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-1.7 test")
        document = SourceDocument.objects.create(
            source=source,
            title="招生专业目录",
            url="https://example.test/plan.pdf",
            content_type="application/pdf",
            storage_path="raw/tests/plan.pdf",
        )

        result = extract_admission_plan_text(document)
        preview = document_preview(document)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["pages"], 12)
        self.assertIn("贵州省招生专业目录", preview["text"])


class CollegeVerificationTests(TestCase):
    def test_apply_campus_charter_references_previews_without_writing(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        parent_doc = SourceDocument.objects.create(source=source, title="上海交通大学章程", url="https://example.test/sjtu")
        College.objects.create(name="上海交通大学医学院", province="上海", authority="教育部")
        CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="上海交通大学医学院",
            school_id="208",
            province="上海",
            authority="教育部",
            status=CharterCoverage.Status.NO_INFO,
        )
        CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="上海交通大学",
            school_id="207",
            province="上海",
            authority="教育部",
            charter_url="https://example.test/sjtu",
            status=CharterCoverage.Status.FETCHED,
            source_document=parent_doc,
        )

        result = apply_campus_charter_references()

        item = [row for row in result["items"] if row["campus_name"] == "上海交通大学医学院"][0]
        self.assertEqual(item["status"], "ready")
        self.assertEqual(result["created"], 0)
        self.assertFalse(CollegeVerificationEvidence.objects.exists())
        self.assertEqual(CharterCoverage.objects.get(school_name="上海交通大学医学院").error_message, "")

    def test_apply_campus_charter_references_writes_manual_evidence(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        parent_doc = SourceDocument.objects.create(source=source, title="上海交通大学章程", url="https://example.test/sjtu")
        college = College.objects.create(name="上海交通大学医学院", province="上海", authority="教育部")
        campus = CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="上海交通大学医学院",
            school_id="208",
            province="上海",
            authority="教育部",
            status=CharterCoverage.Status.NO_INFO,
        )
        CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="上海交通大学",
            school_id="207",
            province="上海",
            authority="教育部",
            charter_url="https://example.test/sjtu",
            status=CharterCoverage.Status.FETCHED,
            source_document=parent_doc,
        )

        result = apply_campus_charter_references(apply=True)

        campus.refresh_from_db()
        self.assertEqual(result["created"], 3)
        self.assertTrue(campus.error_message.startswith(REFERENCE_NOTE_PREFIX))
        evidence = CollegeVerificationEvidence.objects.get(college=college, field_name=CollegeVerificationEvidence.FieldName.NAME)
        self.assertEqual(evidence.source_kind, CollegeVerificationEvidence.SourceKind.MANUAL)
        self.assertEqual(evidence.source_url, "https://example.test/sjtu")
        self.assertTrue(evidence.is_manual_confirmed)

    def test_build_charter_evidence_creates_basic_evidence(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="章程", url="https://example.test/doc")
        CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="测试大学",
            school_id="1",
            province="贵州",
            authority="贵州省教育厅",
            tags=["本科", "双一流"],
            charter_url="https://example.test/doc",
            status=CharterCoverage.Status.FETCHED,
            source_document=document,
        )

        result = build_charter_evidence()

        self.assertEqual(result["created"], 4)
        self.assertTrue(
            CollegeVerificationEvidence.objects.filter(
                college__name="测试大学",
                field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
                field_value="贵州省教育厅",
            ).exists()
        )

    def test_parse_chsi_college_list_and_merge_existing_college(self):
        source = Source.objects.create(title="阳光高考院校库", source_type=Source.SourceType.COLLEGE_PROFILE, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="院校库", url="https://example.test/sch")
        College.objects.create(name="北京大学", code="", province="", authority="")

        item = parse_chsi_college_list(CHSI_COLLEGE_HTML, "https://gaokao.chsi.com.cn/sch/")[0]
        result = save_chsi_college_evidence(item, document)

        self.assertEqual(item.school_id, "1")
        self.assertEqual(item.code, "10001")
        self.assertEqual(item.province, "北京")
        self.assertEqual(College.objects.filter(name="北京大学").count(), 1)
        college = College.objects.get(name="北京大学")
        self.assertEqual(college.code, "10001")
        self.assertTrue(college.is_double_first_class)
        self.assertEqual(result["created"], 6)

    @patch("admissions.services.chsi_college.fetch_url_document")
    def test_collect_chsi_college_evidence_reports_progress(self, mocked_fetch):
        source = Source.objects.create(
            title="阳光高考院校库",
            source_type=Source.SourceType.COLLEGE_PROFILE,
            url="https://gaokao.chsi.com.cn/sch/",
            parser_key="chsi_college_index",
        )
        path = settings.DATA_DIR / "raw" / "tests" / "chsi_college.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(CHSI_COLLEGE_HTML, encoding="utf-8")
        document = SourceDocument.objects.create(source=source, title="院校库", url="https://example.test/sch", storage_path="raw/tests/chsi_college.html")
        mocked_fetch.return_value = (document, True)
        calls = []

        result = collect_chsi_college_evidence(progress=lambda *args: calls.append(args))

        self.assertEqual(result["seen"], 1)
        self.assertEqual(calls[0][1], 1)

    def test_parse_moe_college_rows_and_save_ownership_evidence(self):
        source = Source.objects.create(title="教育部全国高等学校名单", source_type=Source.SourceType.COLLEGE_PROFILE, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="教育部名单", url="https://example.test/moe")
        College.objects.create(name="宁波诺丁汉大学", code="")

        item = parse_moe_college_rows(MOE_COLLEGE_HTML)[0]
        result = save_moe_college_evidence(item, document)

        college = College.objects.get(name="宁波诺丁汉大学")
        self.assertEqual(college.code, "")
        self.assertEqual(college.city, "宁波市")
        self.assertEqual(college.ownership, College.Ownership.SINO_FOREIGN)
        self.assertEqual(result["created"], 6)
        self.assertTrue(
            CollegeVerificationEvidence.objects.filter(
                college=college,
                field_name=CollegeVerificationEvidence.FieldName.OWNERSHIP,
                field_value="中外合作办学",
            ).exists()
        )

    def test_college_audit_ignores_format_differences_and_flags_real_conflicts(self):
        same = College.objects.create(name="格式大学")
        same_name = College.objects.create(name="名称格式大学")
        authority_same = College.objects.create(name="主管部门格式大学")
        unknown_level = College.objects.create(name="未知层次大学")
        real = College.objects.create(name="冲突大学")
        for value in ["高职(专科)", "专科"]:
            CollegeVerificationEvidence.objects.create(
                college=same,
                field_name=CollegeVerificationEvidence.FieldName.EDUCATION_LEVEL,
                field_value=value,
                source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
            )
        for value in ["中国地质大学(北京)", "中国地质大学（北京）"]:
            CollegeVerificationEvidence.objects.create(
                college=same_name,
                field_name=CollegeVerificationEvidence.FieldName.NAME,
                field_value=value,
                source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
            )
        for value in ["国家民委", "国家民族事务委员会"]:
            CollegeVerificationEvidence.objects.create(
                college=authority_same,
                field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
                field_value=value,
                source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
            )
        for value in ["未知", "本科"]:
            CollegeVerificationEvidence.objects.create(
                college=unknown_level,
                field_name=CollegeVerificationEvidence.FieldName.EDUCATION_LEVEL,
                field_value=value,
                source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
            )
        for value in ["贵州省教育厅", "教育部"]:
            CollegeVerificationEvidence.objects.create(
                college=real,
                field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
                field_value=value,
                source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
            )

        result = audit_college_verification()

        same.refresh_from_db()
        real.refresh_from_db()
        self.assertEqual(normalized_evidence_conflicts(same), [])
        self.assertEqual(normalized_evidence_conflicts(same_name), [])
        self.assertEqual(normalized_evidence_conflicts(authority_same), [])
        self.assertEqual(normalized_evidence_conflicts(unknown_level), [])
        self.assertEqual(same.verification_status, "pending")
        self.assertEqual(real.verification_status, "needs_review")
        self.assertEqual(result["processed"], 5)
        self.assertEqual(result["needs_review"], 1)

    def test_college_audit_keeps_invalid_colleges_rejected(self):
        invalid = College.objects.create(name="0元/年；办学地点：滨海校区]")

        result = audit_college_verification()

        invalid.refresh_from_db()
        self.assertEqual(result["rejected"], 1)
        self.assertEqual(invalid.verification_status, "rejected")

    def test_college_verification_issues_explains_conflicts_and_missing_sources(self):
        conflict = College.objects.create(name="冲突大学")
        pending = College.objects.create(name="待核验大学")
        candidate = College.objects.create(name="待核验大学分校", verification_status="verified")
        College.objects.create(name="待核验大学废弃校区", verification_status="rejected")
        CollegeVerificationEvidence.objects.create(
            college=candidate,
            field_name=CollegeVerificationEvidence.FieldName.NAME,
            field_value="待核验大学分校",
            source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
        )
        CollegeVerificationEvidence.objects.create(
            college=candidate,
            field_name=CollegeVerificationEvidence.FieldName.NAME,
            field_value="待核验大学分校",
            source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
        )
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        AdmissionUnit.objects.create(batch=batch, college=pending, group_code="0001")
        for value in ["贵州省教育厅", "教育部"]:
            CollegeVerificationEvidence.objects.create(
                college=conflict,
                field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
                field_value=value,
                source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
            )
        CollegeVerificationEvidence.objects.create(
            college=pending,
            field_name=CollegeVerificationEvidence.FieldName.NAME,
            field_value="待核验大学",
            source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
        )

        issues = college_verification_issues()

        self.assertEqual(len(issues), 2)
        self.assertEqual(issues[0]["reason"], "字段冲突")
        self.assertIn("主管部门", issues[0]["details"])
        self.assertEqual(issues[1]["reason"], "证据源不足")
        self.assertEqual(issues[1]["source_count"], 1)
        self.assertEqual(issues[1]["plan_usage"], "2026: 1")
        self.assertEqual(issues[1]["name_candidates"], [candidate])
        self.assertEqual(issues[1]["name_flags"], [])

        summary = college_verification_issue_summary()

        self.assertEqual(summary["by_reason"], {"字段冲突": 1, "证据源不足": 1})
        self.assertEqual(summary["by_source_count"], {1: 2})

    def test_college_verification_issues_can_prioritize_2026_plan_usage(self):
        used = College.objects.create(name="乙待核验大学")
        unused = College.objects.create(name="甲待核验大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        AdmissionUnit.objects.create(batch=batch, college=used, group_code="0001")

        issues = college_verification_issues(priority=True)

        self.assertEqual([item["college"] for item in issues], [used, unused])
        self.assertEqual(issues[0]["plan_usage_2026"], 1)

    def test_suspicious_college_name_reasons_flags_ocr_and_org_names(self):
        self.assertEqual(suspicious_college_name_reasons("桂林生命与健康职业技术学H院"), ["英文夹入中文"])
        self.assertEqual(suspicious_college_name_reasons("江西财经大学现代经济管理24J学院"), ["数字英文夹入中文"])
        self.assertEqual(suspicious_college_name_reasons("重庆三峡医药高等专科学校40C"), ["末尾数字英文疑似OCR"])
        self.assertEqual(suspicious_college_name_reasons("德阳城市轨道交通职业学院E"), ["末尾英文疑似OCR"])
        self.assertEqual(suspicious_college_name_reasons("空军招飞局"), ["机构名非院校"])

    def test_duplicate_college_audit_merges_parenthesis_variants_without_units(self):
        canonical = College.objects.create(name="中国地质大学(北京)", verification_status="verified")
        duplicate = College.objects.create(name="中国地质大学（北京）", verification_status="pending")
        evidence = CollegeVerificationEvidence.objects.create(
            college=duplicate,
            field_name=CollegeVerificationEvidence.FieldName.NAME,
            field_value="中国地质大学（北京）",
            source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
        )

        rows = audit_duplicate_colleges_by_normalized_name()

        self.assertEqual(normalize_college_name_key(duplicate.name), normalize_college_name_key(canonical.name))
        self.assertEqual(rows[0]["canonical"], canonical)
        self.assertEqual(rows[0]["duplicates"], [duplicate])
        self.assertTrue(rows[0]["actionable"])

        result = merge_duplicate_colleges_by_normalized_name(dry_run=False)

        evidence.refresh_from_db()
        self.assertEqual(result["merged"], 1)
        self.assertEqual(evidence.college, canonical)
        self.assertFalse(College.objects.filter(id=duplicate.id).exists())

    def test_invalid_college_audit_marks_obvious_ocr_fragments_only(self):
        invalid = College.objects.create(name="0元/年）；办学地点：滨海校区]")
        ocr_invalid = College.objects.create(name="德阳城市轨道交通职业学院E")
        used_invalid = College.objects.create(name="桂林生命与健康职业技术学H院")
        valid = College.objects.create(name="正常大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        AdmissionUnit.objects.create(batch=batch, college=used_invalid, group_code="0001")
        CollegeVerificationEvidence.objects.create(
            college=valid,
            field_name=CollegeVerificationEvidence.FieldName.NAME,
            field_value="正常大学",
            source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
        )

        rows = audit_invalid_colleges()
        result = mark_invalid_colleges()

        invalid.refresh_from_db()
        ocr_invalid.refresh_from_db()
        used_invalid.refresh_from_db()
        valid.refresh_from_db()
        self.assertEqual([item["college"] for item in rows], [invalid, ocr_invalid, used_invalid])
        self.assertEqual(rows[1]["reason"], "末尾英文疑似OCR")
        self.assertEqual(result["marked"], 3)
        self.assertEqual(invalid.verification_status, "rejected")
        self.assertEqual(ocr_invalid.verification_status, "rejected")
        self.assertEqual(used_invalid.verification_status, "rejected")
        self.assertNotEqual(valid.verification_status, "rejected")

    def test_invalid_college_mark_can_skip_used_rows(self):
        unused_invalid = College.objects.create(name="德阳城市轨道交通职业学院E")
        used_invalid = College.objects.create(name="桂林生命与健康职业技术学H院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        AdmissionUnit.objects.create(batch=batch, college=used_invalid, group_code="0001")

        result = mark_invalid_colleges(only_unused=True)

        unused_invalid.refresh_from_db()
        used_invalid.refresh_from_db()
        self.assertEqual(result["marked"], 1)
        self.assertEqual(unused_invalid.verification_status, "rejected")
        self.assertNotEqual(used_invalid.verification_status, "rejected")

    def test_invalid_college_audit_skips_already_rejected_by_default(self):
        rejected = College.objects.create(name="德阳城市轨道交通职业学院E", verification_status="rejected")

        rows = audit_invalid_colleges()
        rows_with_rejected = audit_invalid_colleges(include_rejected=True)
        result = mark_invalid_colleges()

        self.assertEqual(rows, [])
        self.assertEqual([item["college"] for item in rows_with_rejected], [rejected])
        self.assertEqual(result["marked"], 0)


class ChsiProfileDetailTests(TestCase):
    def test_parse_intro_url_uses_school_specific_category(self):
        html = """
        <html><body>
        <a href="/sch/schoolInfoMain--schId-5410609.dhtml">学校首页</a>
        <a href="/sch/schoolInfo--schId-5410609,categoryId-5410626,mindex-1.dhtml">学校简介</a>
        </body></html>
        """

        result = parse_intro_url(html, "https://gaokao.chsi.com.cn/sch/schoolInfoMain--schId-5410609.dhtml")

        self.assertEqual(result, "https://gaokao.chsi.com.cn/sch/schoolInfo--schId-5410609,categoryId-5410626,mindex-1.dhtml")

    def test_parse_chsi_profile_detail_extracts_intro(self):
        html = """
        <html><body>
        <title>北京大学_院校信息库_阳光高考</title>
        官方网址：<span>https://www.pku.edu.cn</span>
        招生网址：<span>https://www.gotopku.cn</span>
        <nav>学校简介</nav>
        <h2>院校简介</h2>
        <p>学校信息更新时间：2026-05-12 14:33</p>
        <h3>学校简介</h3>
        <p>北京大学创办于1898年，是中国近现代第一所国立综合性大学。</p>
        <p>学校长期坚持基础研究、人才培养和社会服务并重，形成多学科协调发展的办学格局，为国家现代高等教育发展提供了重要支撑。</p>
        <h3>周边环境</h3>
        <p>燕园。</p>
        </body></html>
        """

        result = parse_chsi_profile_detail(html)

        self.assertIn("北京大学创办于1898年", result["intro"])
        self.assertNotIn("燕园", result["intro"])
        self.assertEqual(result["official_site"], "https://www.pku.edu.cn")
        self.assertEqual(result["admission_site"], "https://www.gotopku.cn")

    def test_parse_chsi_profile_detail_extracts_real_page_intro_shape(self):
        html = """
        <html><body>
        <h2>院校简介</h2>
        <p>学校信息更新时间：2026-04-27 14:52</p>
        <p>学校领导</p>
        <p>七台河职业学院成立于2005年。</p>
        <p>学院面向多个省区招生，建有实训基地和校企合作平台，办学坚持以立德树人为己任，持续服务地方产业和技术技能人才培养，形成了较为稳定的职业教育办学基础。</p>
        <p>学校简介</p>
        <h3>周边环境</h3>
        <p>环境内容。</p>
        </body></html>
        """

        result = parse_chsi_profile_detail(html)

        self.assertIn("七台河职业学院成立于2005年", result["intro"])
        self.assertNotIn("环境内容", result["intro"])

    def test_parse_chsi_profile_detail_ignores_empty_js_site_labels(self):
        html = """
        <html><body>
        官方网址：<a class="gfwz" href="" target="_blank"></a>
        招生网址：<a class="zswz" href="" target="_blank"></a>
        官方电话：<span class="gfdh"></span>
        <nav>学校简介</nav>
        <h3>学校简介</h3>
        <p>测试大学简介。</p>
        </body></html>
        """

        result = parse_chsi_profile_detail(html)

        self.assertEqual(result["official_site"], "")
        self.assertEqual(result["admission_site"], "")

    def test_parse_chsi_profile_detail_rejects_too_short_intro(self):
        html = """
        <html><body>
        <h2>院校简介</h2>
        <p>学校简介</p>
        <p>党委书记：测试</p>
        </body></html>
        """

        result = parse_chsi_profile_detail(html)

        self.assertEqual(result["intro"], "")


class CollegeProjectTagTests(TestCase):
    def test_parse_project_names_extracts_only_school_lines(self):
        html = """
        <html><body>
        <p>信息名称：</p><p>“211工程”学校名单</p>
        <h1>“211工程”学校名单</h1>
        <p>北京大学</p>
        <p>中国地质大学</p>
        <p>内容概述：经批准建设的学校名单</p>
        <p>点击右上角</p>
        </body></html>
        """

        result = parse_project_names(html, "“211工程”学校名单")

        self.assertEqual(result, ["北京大学", "中国地质大学"])

    def test_save_project_tags_maps_aliases_and_creates_evidence(self):
        source = Source.objects.create(title="教育部名单", source_type=Source.SourceType.COLLEGE_PROFILE, url="https://example.test/moe")
        document = SourceDocument.objects.create(source=source, title="211", url="https://example.test/211")
        College.objects.create(name="中国地质大学(武汉)")
        College.objects.create(name="中国地质大学(北京)")
        College.objects.create(name="国防科技大学")

        result = save_project_tags("211", ["中国地质大学", "国防科学技术大学", "不存在大学"], document, reset=True)

        self.assertEqual(result.matched, 3)
        self.assertEqual(result.unmatched, ["不存在大学"])
        self.assertEqual(College.objects.filter(is_211=True).count(), 3)
        self.assertEqual(CollegeVerificationEvidence.objects.filter(field_name=CollegeVerificationEvidence.FieldName.IS_211).count(), 3)


class ChsiMajorMetricTests(TestCase):
    def test_parse_major_metric_rows_extracts_three_metric_types(self):
        payload = {
            "flag": True,
            "msg": {
                "specappraisalinfo": [{"zymc": "计算机科学与技术", "avgRank": 4.8, "count": 20, "hasInfo": True, "specId": "1"}],
                "zytjcountinfo": [{"zymc": "法学", "avgRank": 4.6, "count": 120, "hasInfo": True, "specId": "2"}],
                "zytjzsinfo": [{"zymc": "经济学", "avgRank": 5.0, "count": 12, "hasInfo": False, "specId": "3"}],
            },
        }

        rows = parse_major_metric_rows(payload)

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0].metric_type, CollegeMajorMetric.MetricType.SATISFACTION)
        self.assertEqual(rows[1].metric_type, CollegeMajorMetric.MetricType.RECOMMEND_COUNT)
        self.assertEqual(rows[2].metric_type, CollegeMajorMetric.MetricType.RECOMMEND_SCORE)

    def test_save_major_metric_rows_upserts_metrics(self):
        source = Source.objects.create(title="阳光高考专业评价", source_type=Source.SourceType.COLLEGE_PROFILE, url="https://example.test/metrics")
        document = SourceDocument.objects.create(source=source, title="专业评价", url="https://example.test/metrics/1")
        college = College.objects.create(name="测试大学")
        rows = parse_major_metric_rows(
            {
                "flag": True,
                "msg": {"zytjcountinfo": [{"zymc": "法学", "avgRank": 4.6, "count": 120, "hasInfo": True, "specId": "2"}]},
            }
        )

        first = save_major_metric_rows(college, rows, document, "https://example.test/metrics/1")
        second = save_major_metric_rows(college, rows, document, "https://example.test/metrics/1")

        self.assertEqual(first, 1)
        self.assertEqual(second, 1)
        self.assertEqual(CollegeMajorMetric.objects.count(), 1)
        metric = CollegeMajorMetric.objects.get()
        self.assertEqual(metric.major_name, "法学")
        self.assertEqual(metric.vote_count, 120)


class ChsiCollegeAppraisalTests(TestCase):
    def test_parse_college_appraisal_rows_extracts_score_rows(self):
        rows = parse_college_appraisal_rows(
            {
                "flag": True,
                "msg": {"schappraisalinfo": [{"type": "综合", "avgRank": 4.6, "count": 1902}, {"type": "生活", "avgRank": 4.3, "count": 1872}]},
            }
        )

        self.assertEqual(rows, [{"category": "综合", "score": 4.6, "count": 1902}, {"category": "生活", "score": 4.3, "count": 1872}])

    def test_sync_chsi_college_appraisals_uses_saved_json_documents(self):
        college = College.objects.create(name="测试大学")
        source = Source.objects.create(
            title="阳光高考院校专业评价接口",
            source_type=Source.SourceType.COLLEGE_PROFILE,
            url="https://example.test/appraisal",
            parser_key="chsi_major_metrics",
        )
        path = settings.DATA_DIR / "raw" / "tests" / "college_appraisal.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"flag": true, "msg": {"schappraisalinfo": [{"type": "综合", "avgRank": 4.6, "count": 1902}]}}', encoding="utf-8")
        SourceDocument.objects.create(
            source=source,
            title="阳光高考专业评价 测试大学",
            url="https://example.test/appraisal/1",
            storage_path="raw/tests/college_appraisal.json",
            metadata={"school_name": college.name},
        )

        result = sync_chsi_college_appraisals()

        self.assertEqual(result["created"], 1)
        rank = CollegeRank.objects.get(college=college)
        self.assertEqual(rank.ranking_name, "阳光高考院校满意度")
        self.assertEqual(rank.category, "综合")
        self.assertEqual(rank.rank_text, "4.6")


class AdmissionPlanParserTests(TestCase):
    def test_ocr_tsv_column_lines_splits_two_columns(self):
        tsv = "\n".join(
            [
                "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
                "1\t1\t0\t0\t0\t0\t0\t0\t1700\t2200\t-1\t",
                "5\t1\t1\t1\t1\t1\t100\t200\t30\t20\t90\t0001",
                "5\t1\t1\t1\t1\t2\t150\t200\t80\t20\t90\t测试大学",
                "5\t1\t1\t1\t2\t1\t100\t240\t30\t20\t90\t101",
                "5\t1\t1\t1\t2\t2\t150\t240\t40\t20\t90\t法学",
                "5\t1\t1\t1\t2\t3\t500\t240\t30\t20\t90\t不限",
                "5\t1\t1\t1\t2\t4\t600\t240\t10\t20\t90\t2",
                "5\t1\t1\t1\t3\t1\t950\t200\t30\t20\t90\t0002",
                "5\t1\t1\t1\t3\t2\t1000\t200\t80\t20\t90\t示例大学",
            ]
        )

        lines = ocr_tsv_column_lines(tsv)

        self.assertEqual(lines, ["0001测试大学", "101法学不限2", "0002示例大学"])

    def test_parse_plan_lines_extracts_college_and_major_rows(self):
        rows = parse_plan_lines(
            [
                "本科提前批B段",
                "0183北京语言大学（北京）2",
                "501外国语言文学类（小语种）不限1英语46000",
                "[单科成绩要求：外语口试",
                "不低于60分]",
                "502法语不限1英语46000",
            ]
        )

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].batch_name, "本科提前批B段")
        self.assertEqual(rows[0].college_code, "0183")
        self.assertEqual(rows[0].major_code, "501")
        self.assertEqual(rows[0].plan_count, 1)
        self.assertIn("外语口试", rows[0].notes[0])
        self.assertIn("不低于60分", rows[0].notes[1])

    def test_save_plan_rows_uses_group_code_without_overwriting_college_code(self):
        source = Source.objects.create(title="专业目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="物理类专业目录", url="https://example.test/plan.pdf")
        rows = parse_plan_lines(["本科提前批B段", "0183北京语言大学（北京）2", "501外国语言文学类不限1英语46000"])

        result = save_plan_rows(rows, document, "physics")

        college = College.objects.get(name="北京语言大学")
        self.assertEqual(college.code, "")
        self.assertEqual(result["created"], 1)
        self.assertTrue(AdmissionUnitMajor.objects.filter(unit__group_code="0183", major_code="501").exists())

    def test_save_plan_rows_can_skip_unknown_ocr_colleges(self):
        source = Source.objects.create(title="专业目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="历史类专业目录", url="https://example.test/plan.pdf")
        rows = parse_plan_lines(["9999OCR乱码大学1", "101法学不限1不限45000"])

        result = save_plan_rows(rows, document, "history", create_missing_colleges=False)

        self.assertEqual(result["skipped"], 1)
        self.assertFalse(College.objects.filter(name="OCR乱码大学").exists())

    def test_parse_plan_lines_skips_invalid_college_fragments(self):
        rows = parse_plan_lines(["30210元/年；办学地点：滨海校区]", "101法学不限1不限45000"])

        self.assertEqual(rows, [])

    def test_parse_plan_lines_skips_empty_base_college_name(self):
        rows = parse_plan_lines(["1234（北京）1", "101法学不限1不限45000"])

        self.assertEqual(rows, [])
        self.assertFalse(College.objects.filter(name="").exists())

    def test_rejected_college_admission_unit_audit_lists_polluted_units(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        normal = College.objects.create(name="正常大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        rejected_unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0001")
        normal_unit = AdmissionUnit.objects.create(batch=batch, college=normal, group_code="0002")
        AdmissionUnitMajor.objects.create(unit=rejected_unit, major_code="101", major_name="法学")
        AdmissionUnitMajor.objects.create(unit=normal_unit, major_code="101", major_name="法学")

        result = rejected_college_admission_units()
        rows = result["rows"]

        self.assertEqual(result["total"], 1)
        self.assertEqual(result["with_candidates"], 0)
        self.assertEqual(result["without_candidates"], 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["unit"], rejected_unit)
        self.assertEqual(rows[0]["major_count"], 1)
        self.assertEqual(rows[0]["triage"]["label"], "缺少上下文")

    def test_rejected_college_admission_unit_audit_suggests_same_code_candidate(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        candidate_college = College.objects.create(name="候选大学")
        cross_batch_college = College.objects.create(name="跨批次大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        other_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="专科批")
        rejected_unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0001")
        candidate_unit = AdmissionUnit.objects.create(batch=batch, college=candidate_college, group_code="0001")
        AdmissionUnit.objects.create(batch=other_batch, college=cross_batch_college, group_code="0001")

        candidates = rejected_unit_repair_candidates(rejected_unit)

        self.assertEqual(candidates, [candidate_unit])
        self.assertEqual(same_code_candidate_colleges(rejected_unit), [candidate_college, cross_batch_college])

        result = rejected_college_admission_units()
        self.assertEqual(result["rows"][0]["same_code_candidates"], [candidate_college, cross_batch_college])
        self.assertEqual(result["rows"][0]["triage"]["label"], "可自动修复")
        self.assertIn("候选大学", result["rows"][0]["triage"]["detail"])

        safe_result = rejected_college_admission_units(triage_level="safe")

        self.assertEqual(safe_result["total"], 1)
        self.assertEqual(safe_result["displayed"], 1)
        self.assertEqual(safe_result["rows"][0]["unit"], rejected_unit)

    def test_rejected_college_admission_unit_audit_keeps_multiple_same_code_candidates(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        candidate_a = College.objects.create(name="同代码大学A")
        candidate_b = College.objects.create(name="同代码大学B")
        history_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        physics_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        rejected_unit = AdmissionUnit.objects.create(batch=history_batch, college=rejected, group_code="0001")
        AdmissionUnit.objects.create(batch=physics_batch, college=candidate_a, group_code="0001")
        AdmissionUnit.objects.create(batch=physics_batch, college=candidate_b, group_code="0001")

        result = rejected_college_admission_units()

        self.assertEqual(result["rows"][0]["same_code_candidates"], [candidate_a, candidate_b])

    def test_rejected_college_admission_unit_triage_flags_low_quality_context_gap(self):
        source = Source.objects.create(title="招生计划", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(
            source=source,
            title="低质计划",
            url="https://example.test/plan.pdf",
            metadata={"admission_plan_text": {"status": "low_quality", "text_path": "missing.txt"}},
        )
        rejected = College.objects.create(name="", verification_status="rejected")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0001", source_document=document)
        AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="法学")

        result = rejected_college_admission_units()

        self.assertEqual(result["rows"][0]["triage"]["label"], "低质文本")

        manual_result = rejected_college_admission_units(triage_level="manual")

        self.assertEqual(manual_result["total"], 1)
        self.assertEqual(manual_result["displayed"], 0)

    def test_rejected_college_admission_unit_audit_extracts_source_context(self):
        source = Source.objects.create(title="招生计划", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        text_path = settings.DATA_DIR / "extracted" / "tests" / "plan_context.txt"
        text_path.parent.mkdir(parents=True, exist_ok=True)
        text_path.write_text("上一行\n0001测试大学101法学不限1不限45000\n下一行\n", encoding="utf-8")
        document = SourceDocument.objects.create(
            source=source,
            title="2026计划",
            url="https://example.test/plan.pdf",
            metadata={"admission_plan_text": {"text_path": "extracted/tests/plan_context.txt"}},
        )
        rejected = College.objects.create(name="", verification_status="rejected")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0001", source_document=document)

        context = rejected_unit_source_context(unit, [("101", "法学")])

        self.assertIn("L2:0001测试大学101法学", context)
        self.assertIn("L1:上一行", context)

    def test_weak_candidate_names_from_context_extracts_college_headers(self):
        context = "L2113:508药学化学1不限450400846合肥工业大学（安徽合肥）1\nL2114:501土木工程"

        names = weak_candidate_names_from_context(context)

        self.assertEqual(names, ["合肥工业大学"])

    def test_weak_candidates_from_context_links_unique_college(self):
        college = College.objects.create(name="合肥工业大学")
        context = "L2113:508药学化学1不限450400846合肥工业大学（安徽合肥）1"

        candidates = weak_candidates_from_context(context)

        self.assertEqual(candidates[0]["college"], college)
        self.assertEqual(candidates[0]["match_count"], 1)

    def test_weak_candidate_names_from_major_examples_handles_shifted_college_suffix(self):
        College.objects.create(name="北京科技大学天津学院")
        College.objects.create(name="成都理工大学工程技术学院")
        College.objects.create(name="北京师范大学(珠海校区)")
        College.objects.create(name="东北大学秦皇岛分校")
        College.objects.create(name="大连理工大学")
        College.objects.create(name="北京交通大学")

        names = weak_candidate_names_from_major_examples(
            [
                ("101", "国际经济与贸易学院北京科技大学天津"),
                ("102", "会计学技术学院成都理工大学工程"),
                ("103", "北京师范大学汉语言文学(高校专项计划(国家公费师范(珠海校区)生))"),
                ("104", "工商管理类校东北大学秦皇岛分"),
                ("105", "工商管理学院大连理工大学城市"),
                ("106", "会计学(中外合作办学)北京交通大学(威海校区)"),
            ]
        )

        self.assertIn("北京科技大学天津学院", names)
        self.assertIn("成都理工大学工程技术学院", names)
        self.assertIn("北京师范大学(珠海校区)", names)
        self.assertIn("东北大学秦皇岛分校", names)
        self.assertNotIn("大连理工大学", names)
        self.assertNotIn("北京交通大学", names)

    def test_weak_candidate_names_from_major_examples_handles_truncated_college_names(self):
        College.objects.create(name="黑龙江八一农垦大学")
        College.objects.create(name="辽宁特殊教育师范高等专科学校")
        College.objects.create(name="湖南国防工业职业技术学院")
        College.objects.create(name="上海外国语大学贤达经济人文学院")

        names = weak_candidate_names_from_major_examples(
            [
                ("101", "供应链管理学黑龙江八一农垦大"),
                ("102", "学前教育校辽宁特殊教育师范高等专科学"),
                ("103", "应用化工技术军士生院定向培养湖南国防工业职业技术学"),
                ("104", "英语达经济人文学院上海外国语大学贤"),
            ]
        )

        self.assertIn("黑龙江八一农垦大学", names)
        self.assertIn("辽宁特殊教育师范高等专科学校", names)
        self.assertIn("湖南国防工业职业技术学院", names)
        self.assertIn("上海外国语大学贤达经济人文学院", names)

    def test_rejected_college_admission_unit_uses_major_examples_as_weak_candidates(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        college = College.objects.create(name="北京科技大学天津学院")
        batch = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0148")
        AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="国际经济与贸易学院北京科技大学天津")

        result = rejected_college_admission_units(year=2025, track="history")

        self.assertEqual(result["rows"][0]["triage"]["label"], "弱候选核验")
        self.assertEqual(result["rows"][0]["weak_candidates"][0]["college"], college)
        self.assertEqual(result["rows"][0]["weak_candidates"][0]["source"], "专业名样例")

        filtered = rejected_college_admission_units(year=2025, track="history", weak_candidate_count=1)

        self.assertEqual(filtered["displayed"], 1)
        self.assertEqual(filtered["rows"][0]["linked_weak_candidate_count"], 1)

    def test_weak_candidates_from_rejected_college_name_uses_cleaned_name(self):
        college = College.objects.create(name="重庆三峡医药高等专科学校")

        self.assertEqual(cleaned_college_name_candidate("重庆三峡医药高等专科学校40C"), "重庆三峡医药高等专科学校")
        self.assertEqual(cleaned_college_name_candidate("桂林生命与健康职业技术学H院"), "桂林生命与健康职业技术学院")

        candidates = weak_candidates_from_context("", "重庆三峡医药高等专科学校40C")

        self.assertEqual(candidates[0]["name"], college.name)
        self.assertEqual(candidates[0]["college"], college)

    def test_repair_rejected_admission_units_moves_majors_and_plans(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        candidate_college = College.objects.create(name="候选大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        rejected_unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0001")
        candidate_unit = AdmissionUnit.objects.create(batch=batch, college=candidate_college, group_code="0001")
        major = AdmissionUnitMajor.objects.create(unit=rejected_unit, major_code="101", major_name="法学")
        plan = EnrollmentPlan.objects.create(year=2026, batch=batch, unit=rejected_unit, unit_major=major, plan_count=1)

        result = repair_rejected_admission_units(year=2026, track="history", dry_run=False)

        major.refresh_from_db()
        plan.refresh_from_db()
        self.assertEqual(result["repaired"], 1)
        self.assertEqual(major.unit, candidate_unit)
        self.assertEqual(plan.unit, candidate_unit)
        self.assertFalse(AdmissionUnit.objects.filter(id=rejected_unit.id).exists())

    def test_repair_rejected_admission_unit_to_college_retargets_unit_without_existing_target(self):
        rejected = College.objects.create(name="重庆三峡医药高等专科学校40C", verification_status="rejected")
        target_college = College.objects.create(name="重庆三峡医药高等专科学校")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="高职(专科)批")
        unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0361")
        AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="临床医学")

        result = repair_rejected_admission_unit_to_college(unit.id, target_college.id, dry_run=False)

        unit.refresh_from_db()
        self.assertEqual(result["action"], "repaired")
        self.assertEqual(result["target_college"], target_college.name)
        self.assertEqual(unit.college, target_college)

    def test_repair_rejected_admission_units_from_weak_candidates(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        target_college = College.objects.create(name="北京科技大学天津学院")
        batch = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0148")
        AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="国际经济与贸易学院北京科技大学天津")
        result_row = AdmissionResult.objects.create(year=2025, batch=batch, college=rejected, unit=unit, min_score=450, min_rank=50000)

        preview = repair_rejected_admission_units_from_weak_candidates(year=2025, track="history", dry_run=True)

        unit.refresh_from_db()
        self.assertEqual(preview["checked"], 1)
        self.assertEqual(preview["repaired"], 1)
        self.assertEqual(unit.college, rejected)

        result = repair_rejected_admission_units_from_weak_candidates(year=2025, track="history", dry_run=False)

        unit.refresh_from_db()
        result_row.refresh_from_db()
        self.assertEqual(result["repaired"], 1)
        self.assertEqual(unit.college, target_college)
        self.assertEqual(result_row.college, target_college)

    def test_repair_rejected_admission_units_from_same_code_candidate(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        target_college = College.objects.create(name="目标大学")
        history_batch = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="history", batch_name="本科批")
        physics_batch = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=history_batch, college=rejected, group_code="0123")
        AdmissionUnit.objects.create(batch=physics_batch, college=target_college, group_code="0123")
        result_row = AdmissionResult.objects.create(year=2025, batch=history_batch, college=rejected, unit=unit, min_score=450, min_rank=50000)

        result = repair_rejected_admission_units_from_same_code(year=2025, track="history", dry_run=False)

        unit.refresh_from_db()
        result_row.refresh_from_db()
        self.assertEqual(result["repaired"], 1)
        self.assertEqual(unit.college, target_college)
        self.assertEqual(result_row.college, target_college)

    def test_repair_rejected_admission_units_from_same_code_skips_multiple_colleges(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        target_a = College.objects.create(name="目标大学A")
        target_b = College.objects.create(name="目标大学B")
        history_batch = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="history", batch_name="本科批")
        physics_batch = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=history_batch, college=rejected, group_code="0123")
        AdmissionUnit.objects.create(batch=physics_batch, college=target_a, group_code="0123")
        AdmissionUnit.objects.create(batch=physics_batch, college=target_b, group_code="0123")

        result = repair_rejected_admission_units_from_same_code(year=2025, track="history", dry_run=False)

        unit.refresh_from_db()
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(unit.college, rejected)

    def test_repair_rejected_admission_unit_to_college_merges_existing_target_unit(self):
        rejected = College.objects.create(name="德阳城市轨道交通职业学院E", verification_status="rejected")
        target_college = College.objects.create(name="德阳城市轨道交通职业学院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="高职(专科)批")
        rejected_unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0430")
        target_unit = AdmissionUnit.objects.create(batch=batch, college=target_college, group_code="0430")
        major = AdmissionUnitMajor.objects.create(unit=rejected_unit, major_code="502", major_name="城市轨道交通通信信号技术")
        plan = EnrollmentPlan.objects.create(year=2026, batch=batch, unit=rejected_unit, unit_major=major, plan_count=2)

        result = repair_rejected_admission_unit_to_college(rejected_unit.id, target_college.id, dry_run=False)

        major.refresh_from_db()
        plan.refresh_from_db()
        self.assertEqual(result["action"], "repaired")
        self.assertEqual(major.unit, target_unit)
        self.assertEqual(plan.unit, target_unit)
        self.assertFalse(AdmissionUnit.objects.filter(id=rejected_unit.id).exists())

    def test_repair_rejected_admission_units_skips_major_conflicts(self):
        rejected = College.objects.create(name="", verification_status="rejected")
        candidate_college = College.objects.create(name="候选大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        rejected_unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="0001")
        candidate_unit = AdmissionUnit.objects.create(batch=batch, college=candidate_college, group_code="0001")
        AdmissionUnitMajor.objects.create(unit=rejected_unit, major_code="101", major_name="法学")
        AdmissionUnitMajor.objects.create(unit=candidate_unit, major_code="101", major_name="法学")

        result = repair_rejected_admission_units(year=2026, track="history", dry_run=False)

        self.assertEqual(result["repaired"], 0)
        self.assertEqual(result["skipped"], 1)
        self.assertTrue(AdmissionUnit.objects.filter(id=rejected_unit.id).exists())

    def test_purge_rejected_plan_units_dry_run_preserves_rows(self):
        rejected = College.objects.create(name="污染", verification_status="rejected")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="4200")
        major = AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="误识别专业")
        EnrollmentPlan.objects.create(year=2026, batch=batch, unit=unit, unit_major=major, plan_count=1)

        result = purge_rejected_plan_units(year=2026, track="physics", dry_run=True)

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["purged"], 1)
        self.assertTrue(AdmissionUnit.objects.filter(id=unit.id).exists())
        self.assertTrue(EnrollmentPlan.objects.filter(unit=unit).exists())

    def test_purge_rejected_plan_unit_deletes_plan_major_and_unit(self):
        rejected = College.objects.create(name="污染", verification_status="rejected")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="4200")
        major = AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="误识别专业")
        EnrollmentPlan.objects.create(year=2026, batch=batch, unit=unit, unit_major=major, plan_count=1)

        result = purge_rejected_plan_unit(unit.id, dry_run=False)

        self.assertEqual(result["action"], "purged")
        self.assertFalse(EnrollmentPlan.objects.filter(unit_id=unit.id).exists())
        self.assertFalse(AdmissionUnitMajor.objects.filter(id=major.id).exists())
        self.assertFalse(AdmissionUnit.objects.filter(id=unit.id).exists())

    def test_purge_rejected_plan_unit_skips_admission_results(self):
        rejected = College.objects.create(name="污染", verification_status="rejected")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=rejected, group_code="4200")
        AdmissionResult.objects.create(year=2026, batch=batch, college=rejected, unit=unit, min_score=500, min_rank=10000)

        result = purge_rejected_plan_unit(unit.id, dry_run=False)

        self.assertEqual(result["action"], "skipped")
        self.assertEqual(result["reason"], "has_admission_results")
        self.assertTrue(AdmissionUnit.objects.filter(id=unit.id).exists())

    def test_parse_admission_plan_document_skips_marked_success_without_force(self):
        source = Source.objects.create(title="专业目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test")
        document = SourceDocument.objects.create(
            source=source,
            title="物理类专业目录",
            url="https://example.test/plan.pdf",
            metadata={"admission_plan_parse": {"status": "success"}},
        )

        result = parse_admission_plan_document(document.id)

        self.assertTrue(result["skipped"])
        self.assertEqual(result["parsed"], 0)


class UndergraduateMajorCatalogTests(TestCase):
    def test_parse_undergraduate_major_catalog_text(self):
        rows = parse_undergraduate_major_catalog_text(
            """
            01 学科门类：哲学
            0101 哲学类
            010101 哲学
            010103K 宗教学
            02 学科门类：经济学
            0203 金融学类
            020306T 信用管理（注：可授经济学或管理学学士学位）
            """
        )

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0].code, "010101")
        self.assertEqual(rows[0].discipline, "哲学")
        self.assertEqual(rows[0].category, "哲学类")
        self.assertEqual(rows[2].name, "信用管理")
        self.assertIn("经济学或管理学", rows[2].notes)

    def test_save_major_catalog_rows_upserts_major(self):
        rows = parse_undergraduate_major_catalog_text("01 学科门类：哲学\n0101 哲学类\n010101 哲学")

        first = save_major_catalog_rows(rows)
        second = save_major_catalog_rows(rows)

        self.assertEqual(first["created"], 1)
        self.assertEqual(second["updated"], 1)
        major = Major.objects.get(code="010101")
        self.assertEqual(major.name, "哲学")
        self.assertEqual(major.education_level, Major.EducationLevel.UNDERGRADUATE)
        category = MajorCategory.objects.get(code="0101")
        self.assertEqual(category.name, "哲学类")
        self.assertEqual(category.education_level, Major.EducationLevel.UNDERGRADUATE)


class VocationalMajorCatalogTests(TestCase):
    def test_parse_vocational_major_catalog_docx(self):
        rows = parse_vocational_major_catalog_docx(
            _docx_with_blocks(
                [
                    ("p", "高等职业教育专科专业"),
                    (
                        "tbl",
                        [
                            ["序号", "专业代码", "专业名称"],
                            ["41农林牧渔大类"],
                            ["4101农业类"],
                            ["1", "410101", "种子生产与经营"],
                            ["2", "520101K", "临床医学"],
                        ],
                    ),
                    ("p", "高等职业教育本科专业"),
                    (
                        "tbl",
                        [
                            ["序号", "专业代码", "专业名称"],
                            ["21农林牧渔大类"],
                            ["2101农业类"],
                            ["1", "210101", "现代种业技术"],
                        ],
                    ),
                ]
            )
        )

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0].education_level, Major.EducationLevel.VOCATIONAL_COLLEGE)
        self.assertEqual(rows[0].discipline, "农林牧渔大类")
        self.assertEqual(rows[0].category, "农业类")
        self.assertEqual(rows[1].code, "520101K")
        self.assertEqual(rows[2].education_level, Major.EducationLevel.VOCATIONAL_UNDERGRADUATE)

    def test_save_vocational_major_catalog_rows_upserts_level(self):
        rows = parse_vocational_major_catalog_docx(
            _docx_with_blocks(
                [
                    ("p", "高等职业教育专科专业"),
                    ("tbl", [["序号", "专业代码", "专业名称"], ["53财经商贸大类"], ["5307电子商务类"], ["1", "530701", "电子商务"]]),
                ]
            )
        )

        result = save_vocational_major_catalog_rows(rows)

        self.assertEqual(result["created"], 1)
        major = Major.objects.get(code="530701")
        self.assertEqual(major.name, "电子商务")
        self.assertEqual(major.education_level, Major.EducationLevel.VOCATIONAL_COLLEGE)
        category = MajorCategory.objects.get(code="5307")
        self.assertEqual(category.name, "电子商务类")
        self.assertEqual(category.education_level, Major.EducationLevel.VOCATIONAL_COLLEGE)


class MajorLinkerTests(TestCase):
    def test_normalize_major_name_removes_direction_suffix(self):
        self.assertEqual(_normalize_major_name("计算机科学与技术(国家专项计划)"), "计算机科学与技术")
        self.assertEqual(_normalize_major_name("护理〈康复护理)"), "护理")

    def test_link_admission_majors_to_catalog_links_exact_normalized_names(self):
        major = Major.objects.create(code="080901", name="计算机科学与技术", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        unit_major = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="计算机科学与技术(国家专项计划)")
        AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="计算机类")

        result = link_admission_majors_to_catalog()

        unit_major.refresh_from_db()
        self.assertEqual(result["linked"], 1)
        self.assertEqual(unit_major.major, major)
        self.assertEqual(AdmissionUnitMajor.objects.filter(major__isnull=True).count(), 1)

    def test_link_admission_majors_dry_run_does_not_write(self):
        major = Major.objects.create(code="080901", name="计算机科学与技术", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        unit_major = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="计算机科学与技术")

        result = link_admission_majors_to_catalog(dry_run=True)

        unit_major.refresh_from_db()
        self.assertEqual(result["linked"], 1)
        self.assertIsNone(unit_major.major)
        self.assertIsNone(unit_major.major_category)
        self.assertEqual(major.name, "计算机科学与技术")
        self.assertEqual(result["changed"], 1)

    def test_link_admission_majors_filters_by_year(self):
        major = Major.objects.create(code="080901", name="计算机科学与技术", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学")
        batch_2025 = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="physics", batch_name="本科批")
        batch_2026 = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit_2025 = AdmissionUnit.objects.create(batch=batch_2025, college=college, group_code="0001")
        unit_2026 = AdmissionUnit.objects.create(batch=batch_2026, college=college, group_code="0002")
        row_2025 = AdmissionUnitMajor.objects.create(unit=unit_2025, major_code="101", major_name="计算机科学与技术")
        row_2026 = AdmissionUnitMajor.objects.create(unit=unit_2026, major_code="101", major_name="计算机科学与技术")

        result = link_admission_majors_to_catalog(year=2026)

        row_2025.refresh_from_db()
        row_2026.refresh_from_db()
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["changed"], 1)
        self.assertEqual(result["examples"][0]["target_type"], "major")
        self.assertEqual(result["examples"][0]["to"], "计算机科学与技术")
        self.assertIsNone(row_2025.major)
        self.assertEqual(row_2026.major, major)

    def test_link_admission_majors_does_not_link_vocational_batches_to_undergraduate_catalog(self):
        Major.objects.create(code="120801", name="电子商务", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试职业学院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="高职(专科)批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        unit_major = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="电子商务")

        result = link_admission_majors_to_catalog()

        unit_major.refresh_from_db()
        self.assertEqual(result["total"], 1)
        self.assertIsNone(unit_major.major)

    def test_link_admission_majors_links_vocational_batches_to_vocational_catalog(self):
        undergraduate = Major.objects.create(code="120801", name="电子商务", education_level=Major.EducationLevel.UNDERGRADUATE)
        vocational = Major.objects.create(code="530701", name="电子商务", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        college = College.objects.create(name="测试职业学院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="高职(专科)批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        unit_major = AdmissionUnitMajor.objects.create(unit=unit, major=undergraduate, major_code="101", major_name="电子商务")

        result = link_admission_majors_to_catalog(force=True)

        unit_major.refresh_from_db()
        self.assertEqual(result["linked"], 1)
        self.assertEqual(unit_major.major, vocational)

    def test_link_admission_majors_force_clears_wrong_level_links(self):
        wrong = Major.objects.create(code="530701", name="电子商务", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        unit_major = AdmissionUnitMajor.objects.create(unit=unit, major=wrong, major_code="101", major_name="电子商务")

        result = link_admission_majors_to_catalog(force=True)

        unit_major.refresh_from_db()
        self.assertEqual(result["cleared"], 1)
        self.assertIsNone(unit_major.major)

    def test_link_admission_majors_uses_study_years_when_batch_is_plain_category(self):
        undergraduate = Major.objects.create(code="080901", name="计算机科学与技术", education_level=Major.EducationLevel.UNDERGRADUATE)
        vocational = Major.objects.create(code="530701", name="电子商务", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="普通类")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        undergraduate_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="计算机科学与技术", study_years="4")
        vocational_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="电子商务", study_years="3")

        result = link_admission_majors_to_catalog()

        undergraduate_row.refresh_from_db()
        vocational_row.refresh_from_db()
        self.assertEqual(result["linked"], 2)
        self.assertEqual(undergraduate_row.major, undergraduate)
        self.assertEqual(vocational_row.major, vocational)

    def test_link_admission_majors_uses_college_level_when_batch_and_study_year_are_ambiguous(self):
        undergraduate = Major.objects.create(code="080703", name="通信工程", education_level=Major.EducationLevel.UNDERGRADUATE)
        vocational = Major.objects.create(code="510215", name="动漫制作技术", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        undergraduate_college = College.objects.create(name="测试本科大学", education_level="本科")
        vocational_college = College.objects.create(name="测试职业学院", education_level="高职(专科)")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="普通类")
        undergraduate_unit = AdmissionUnit.objects.create(batch=batch, college=undergraduate_college, group_code="0001")
        vocational_unit = AdmissionUnit.objects.create(batch=batch, college=vocational_college, group_code="0002")
        undergraduate_row = AdmissionUnitMajor.objects.create(unit=undergraduate_unit, major_code="101", major_name="通信工程", study_years="1")
        vocational_row = AdmissionUnitMajor.objects.create(unit=vocational_unit, major_code="102", major_name="动漫制作技术", study_years="")

        result = link_admission_majors_to_catalog()

        undergraduate_row.refresh_from_db()
        vocational_row.refresh_from_db()
        self.assertEqual(result["linked"], 2)
        self.assertEqual(undergraduate_row.major, undergraduate)
        self.assertEqual(vocational_row.major, vocational)

    def test_link_admission_majors_strips_ocr_subject_suffix_by_level(self):
        undergraduate = Major.objects.create(code="100201K", name="临床医学", education_level=Major.EducationLevel.UNDERGRADUATE)
        vocational = Major.objects.create(code="520101K", name="临床医学", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        plant_category = MajorCategory.objects.create(code="0901", name="植物生产类", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试医学院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="普通类")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        undergraduate_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="临床医学生物", study_years="5")
        vocational_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="临床医学生物", study_years="3")
        category_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="103", major_name="植物生产类生物", study_years="4")

        result = link_admission_majors_to_catalog()

        undergraduate_row.refresh_from_db()
        vocational_row.refresh_from_db()
        category_row.refresh_from_db()
        self.assertEqual(result["linked"] + result["category_linked"], 3)
        self.assertEqual(undergraduate_row.major, undergraduate)
        self.assertEqual(vocational_row.major, vocational)
        self.assertEqual(category_row.major_category, plant_category)

    def test_link_admission_majors_strips_subject_suffix_noise(self):
        clinical = Major.objects.create(code="520101K", name="临床医学", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        lab = Major.objects.create(code="520501", name="医学检验技术", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        vehicle = Major.objects.create(code="500211", name="汽车检测与维修技术", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        college = College.objects.create(name="测试职业学院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="普通类")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        clinical_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="临床医学Q生物", study_years="3")
        lab_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="医学检验技术生物普通类", study_years="3")
        vehicle_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="103", major_name="汽车检测与维修技术航海类", study_years="3")

        result = link_admission_majors_to_catalog()

        clinical_row.refresh_from_db()
        lab_row.refresh_from_db()
        vehicle_row.refresh_from_db()
        self.assertEqual(result["linked"], 3)
        self.assertEqual(clinical_row.major, clinical)
        self.assertEqual(lab_row.major, lab)
        self.assertEqual(vehicle_row.major, vehicle)

    def test_link_admission_majors_strips_single_letter_and_short_subject_tail(self):
        engineering = Major.objects.create(code="080201", name="机械工程", education_level=Major.EducationLevel.UNDERGRADUATE)
        audit = Major.objects.create(code="120207", name="审计学", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学", education_level="本科")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="普通类")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        engineering_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="机械工程B", study_years="4")
        audit_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="审计学化", study_years="4")

        result = link_admission_majors_to_catalog()

        engineering_row.refresh_from_db()
        audit_row.refresh_from_db()
        self.assertEqual(result["linked"], 2)
        self.assertEqual(engineering_row.major, engineering)
        self.assertEqual(audit_row.major, audit)

    def test_link_admission_majors_strips_short_subject_suffix(self):
        undergraduate = Major.objects.create(code="100701", name="药学", education_level=Major.EducationLevel.UNDERGRADUATE)
        vocational = Major.objects.create(code="520201", name="护理", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        chinese = Major.objects.create(code="050101", name="汉语言文学", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="普通类")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        pharmacy_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="药学生物", study_years="4")
        nursing_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="护理生物", study_years="3")
        chinese_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="103", major_name="汉语言文学思想政治", study_years="4")

        result = link_admission_majors_to_catalog()

        pharmacy_row.refresh_from_db()
        nursing_row.refresh_from_db()
        chinese_row.refresh_from_db()
        self.assertEqual(result["linked"], 3)
        self.assertEqual(pharmacy_row.major, undergraduate)
        self.assertEqual(nursing_row.major, vocational)
        self.assertEqual(chinese_row.major, chinese)

    def test_link_admission_majors_uses_noisy_prefix_candidates(self):
        philosophy = Major.objects.create(code="010101", name="哲学", education_level=Major.EducationLevel.UNDERGRADUATE)
        finance = Major.objects.create(code="120204", name="财务管理", education_level=Major.EducationLevel.UNDERGRADUATE)
        museum = Major.objects.create(code="060104", name="文物与博物馆学", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        philosophy_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="哲学Deacemensattyacal", study_years="4")
        finance_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="财务管理年校区", study_years="4")
        museum_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="103", major_name="文物与博物馆学代码Bete+专业再选科目计划语种学”学费", study_years="4")

        result = link_admission_majors_to_catalog()

        philosophy_row.refresh_from_db()
        finance_row.refresh_from_db()
        museum_row.refresh_from_db()
        self.assertEqual(result["linked"], 3)
        self.assertEqual(philosophy_row.major, philosophy)
        self.assertEqual(finance_row.major, finance)
        self.assertEqual(museum_row.major, museum)

    def test_link_admission_majors_uses_punctuation_and_stream_suffix_candidates(self):
        labor = Major.objects.create(code="120403", name="劳动与社会保障", education_level=Major.EducationLevel.UNDERGRADUATE)
        accounting = Major.objects.create(code="120203K", name="会计学", education_level=Major.EducationLevel.UNDERGRADUATE)
        preschool = Major.objects.create(code="040106", name="学前教育", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        labor_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="”劳动与社会保障", study_years="4")
        accounting_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="会、计学", study_years="4")
        preschool_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="103", major_name="学前教育理", study_years="4")

        result = link_admission_majors_to_catalog()

        labor_row.refresh_from_db()
        accounting_row.refresh_from_db()
        preschool_row.refresh_from_db()
        self.assertEqual(result["linked"], 3)
        self.assertEqual(labor_row.major, labor)
        self.assertEqual(accounting_row.major, accounting)
        self.assertEqual(preschool_row.major, preschool)

    def test_link_admission_majors_links_major_category(self):
        category = MajorCategory.objects.create(code="0809", name="计算机类", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        unit_major = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="计算机类")

        result = link_admission_majors_to_catalog()

        unit_major.refresh_from_db()
        self.assertEqual(result["category_linked"], 1)
        self.assertIsNone(unit_major.major)
        self.assertEqual(unit_major.major_category, category)

    def test_link_admission_majors_prefers_category_for_class_names(self):
        major = Major.objects.create(code="120201K", name="工商管理", education_level=Major.EducationLevel.UNDERGRADUATE)
        category = MajorCategory.objects.create(code="1202", name="工商管理类", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学", education_level="本科")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="普通类")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        unit_major = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="工商管理类F", study_years="4")

        result = link_admission_majors_to_catalog()

        unit_major.refresh_from_db()
        self.assertEqual(result["category_linked"], 1)
        self.assertEqual(unit_major.major_category, category)
        self.assertIsNone(unit_major.major)
        self.assertEqual(major.name, "工商管理")

    def test_link_admission_majors_strips_project_and_noise_tails(self):
        nursing = Major.objects.create(code="101101", name="护理学", education_level=Major.EducationLevel.UNDERGRADUATE)
        trade = Major.objects.create(code="020401", name="国际经济与贸易", education_level=Major.EducationLevel.UNDERGRADUATE)
        preschool = Major.objects.create(code="040106", name="学前教育", education_level=Major.EducationLevel.UNDERGRADUATE)
        college = College.objects.create(name="测试大学", education_level="本科")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        nursing_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="护理学地方专项计划", study_years="4")
        trade_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="102", major_name="国际经济与贸易用", study_years="4")
        preschool_row = AdmissionUnitMajor.objects.create(unit=unit, major_code="103", major_name="学前教育C=", study_years="4")

        result = link_admission_majors_to_catalog()

        nursing_row.refresh_from_db()
        trade_row.refresh_from_db()
        preschool_row.refresh_from_db()
        self.assertEqual(result["linked"], 3)
        self.assertEqual(nursing_row.major, nursing)
        self.assertEqual(trade_row.major, trade)
        self.assertEqual(preschool_row.major, preschool)

    def test_link_admission_majors_uses_category_prefix_and_compacted_punctuation(self):
        category = MajorCategory.objects.create(code="0501", name="中国语言文学类", education_level=Major.EducationLevel.UNDERGRADUATE)
        unsafe_category = MajorCategory.objects.create(code="0201", name="经济学类", education_level=Major.EducationLevel.UNDERGRADUATE)
        geography_category = MajorCategory.objects.create(code="0705", name="地理科学类", education_level=Major.EducationLevel.UNDERGRADUATE)
        tourism = Major.objects.create(code="540113", name="休闲服务与管理", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        nursing = Major.objects.create(code="520201", name="护理", education_level=Major.EducationLevel.VOCATIONAL_COLLEGE)
        college = College.objects.create(name="测试职业学院", education_level="高职(专科)")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="高职(专科)批")
        undergraduate_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        undergraduate_unit = AdmissionUnit.objects.create(batch=undergraduate_batch, college=College.objects.create(name="测试大学", education_level="本科"), group_code="0002")
        vocational_unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        category_row = AdmissionUnitMajor.objects.create(unit=undergraduate_unit, major_code="101", major_name="中国语言文学类、;学", study_years="4")
        unsafe_row = AdmissionUnitMajor.objects.create(unit=undergraduate_unit, major_code="104", major_name="经济学类锦校区)大连理工大学", study_years="4")
        unsafe_short_row = AdmissionUnitMajor.objects.create(unit=undergraduate_unit, major_code="105", major_name="地理科学类国际经济与贸易", study_years="4")
        tourism_row = AdmissionUnitMajor.objects.create(unit=vocational_unit, major_code="102", major_name="休闲，服务与管理", study_years="3")
        nursing_row = AdmissionUnitMajor.objects.create(unit=vocational_unit, major_code="103", major_name="护理2", study_years="3")

        result = link_admission_majors_to_catalog()

        category_row.refresh_from_db()
        unsafe_row.refresh_from_db()
        unsafe_short_row.refresh_from_db()
        tourism_row.refresh_from_db()
        nursing_row.refresh_from_db()
        self.assertEqual(result["linked"], 2)
        self.assertEqual(result["category_linked"], 1)
        self.assertEqual(category_row.major_category, category)
        self.assertIsNone(unsafe_row.major_category)
        self.assertIsNone(unsafe_short_row.major_category)
        self.assertEqual(tourism_row.major, tourism)
        self.assertEqual(nursing_row.major, nursing)
        self.assertEqual(unsafe_category.name, "经济学类")
        self.assertEqual(geography_category.name, "地理科学类")


class ScoreSegmentParserTests(TestCase):
    @patch("admissions.services.score_segment_parser.subprocess.check_output")
    def test_parse_score_segment_document_saves_rows_and_skips_next_run(self, mocked_output):
        mocked_output.return_value = """
贵州省2026年高考普通类分数段统计表(首选物理类)
 分数 691及以上 690
本段人数 53 6
累计人数 53 59
累计比例% 0.025 0.028
"""
        source = Source.objects.create(title="一分一段", source_type=Source.SourceType.SCORE_SEGMENT, url="https://example.test")
        path = settings.DATA_DIR / "raw" / "tests" / "score.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF")
        document = SourceDocument.objects.create(
            source=source,
            title="贵州省2026年高考普通类分数段统计表(首选物理类)",
            url="https://example.test/score.pdf",
            storage_path="raw/tests/score.pdf",
        )

        result = parse_score_segment_document(document.id)
        skipped = parse_score_segment_document(document.id)

        self.assertEqual(result["created"], 2)
        self.assertEqual(skipped["parsed"], 0)
        self.assertTrue(ScoreSegment.objects.filter(track="physics", score=691, cumulative_count=53).exists())

    @patch("admissions.services.score_segment_parser.subprocess.check_output")
    def test_extract_score_segment_rows_detects_history_track(self, mocked_output):
        mocked_output.return_value = " 分数 662及以上\n本段人数 31\n累计人数 31\n累计比例% 0.037\n"
        source = Source.objects.create(title="一分一段", source_type=Source.SourceType.SCORE_SEGMENT, url="https://example.test")
        path = settings.DATA_DIR / "raw" / "tests" / "score_history.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF")
        document = SourceDocument.objects.create(
            source=source,
            title="贵州省2026年高考普通类分数段统计表(首选历史类)",
            url="https://example.test/score.pdf",
            storage_path="raw/tests/score_history.pdf",
        )

        rows = extract_score_segment_rows(document)

        self.assertEqual(rows[0]["track"], "history")
        self.assertEqual(rows[0]["score"], 662)


class AdmissionResultParserTests(TestCase):
    def test_parse_result_lines_merges_wrapped_major_names(self):
        rows = parse_result_lines(
            [
                "贵州省2025年高考普通类本科提前批A段录取情况",
                "                            计算机科学与技术(只招女",
                "7    0124   北京电子科技学院   507                  1 1   641  1370",
                "                                   生)",
                "                           计算机科学与技术(国家专项",
                "11   0124   北京电子科技学院   511                  1 1   645  1102",
                "                              计划)(只招男生)",
                "                            网络空间安全(国家专项计",
                "12   0124   北京电子科技学院   512                  1 1   635  1810",
                "                               划)(只招男生)",
                "8    0124   北京电子科技学院   508 网络空间安全(只招女生)    2 1   636  1743",
            ],
            {"batch_name": "本科提前批A段", "track": "physics", "result_kind": "录取"},
        )

        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0].major_name, "计算机科学与技术(只招女生)")
        self.assertEqual(rows[1].major_name, "计算机科学与技术(国家专项计划)(只招男生)")
        self.assertEqual(rows[2].major_name, "网络空间安全(国家专项计划)(只招男生)")
        self.assertEqual(rows[0].admitted_count, 1)
        self.assertEqual(rows[0].lowest_volunteer, 1)
        self.assertEqual(rows[0].min_rank, 1370)

    def test_save_admission_result_rows_creates_result_without_overwriting_college_code(self):
        source = Source.objects.create(title="录取结果", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="贵州省2025年高考普通类本科批投档情况（首选科目物理）", url="https://example.test/result.pdf")
        rows = parse_result_lines(
            ["1   0001   阿坝师范学院   501       数学与应用数学       一般统考生    1  1  513 43548"],
            {"batch_name": "本科批", "track": "physics", "result_kind": "投档"},
        )

        result = save_admission_result_rows(rows, document)

        college = College.objects.get(name="阿坝师范学院")
        self.assertEqual(college.code, "")
        self.assertEqual(rows[0].major_name, "数学与应用数学")
        self.assertEqual(rows[0].exam_type, "一般统考生")
        self.assertEqual(result["created"], 1)
        self.assertTrue(AdmissionResult.objects.filter(college=college, min_score=513, min_rank=43548, notes__contains="招考类型：一般统考生").exists())

    def test_save_admission_result_rows_skips_invalid_college_names(self):
        source = Source.objects.create(title="录取结果", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="贵州省2025年高考普通类本科批投档情况（首选科目物理）", url="https://example.test/result.pdf")
        rows = parse_result_lines(
            ["1   3021   0元/年；办学地点：滨海校区]   501       法学       一般统考生    1  1  513 43548"],
            {"batch_name": "本科批", "track": "physics", "result_kind": "投档"},
        )

        result = save_admission_result_rows(rows, document)

        self.assertEqual(result["skipped"], 1)
        self.assertFalse(College.objects.filter(name__contains="办学地点").exists())

    def test_parse_result_lines_supports_three_number投档_table(self):
        rows = parse_result_lines(
            [
                "                              计算机科学与技术(国家公",
                "1    0162   北京师范大学      501                    国家公费师范生   6    643   1258",
                "                                   费师范生)",
                "2    0163 北京师范大学(珠海校区) 502       英语(优师专项)       优师专项     6    613   4589",
            ],
            {"batch_name": "本科提前批C段", "track": "physics", "result_kind": "投档"},
        )

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].major_name, "计算机科学与技术(国家公费师范生)")
        self.assertEqual(rows[0].exam_type, "国家公费师范生")
        self.assertIsNone(rows[0].plan_count)
        self.assertEqual(rows[0].admitted_count, 6)
        self.assertEqual(rows[1].major_name, "英语(优师专项)")
        self.assertEqual(rows[1].exam_type, "优师专项")

    def test_parse_result_lines_supports_zero投档_without_score(self):
        rows = parse_result_lines(
            [
                "4211   2034 上海建桥学院   102           日语     一般统考生        4    0",
                "4212   2034 上海建桥学院   103           英语     一般统考生        6",
                "                           法学试验班(含双学士学位项",
                "4228 2037   上海交通大学   101                  一般统考生        2    2    664    46",
                "                                  目)",
            ],
            {"batch_name": "本科批", "track": "history", "result_kind": "投档"},
        )

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0].major_name, "日语")
        self.assertEqual(rows[0].min_score, None)
        self.assertEqual(rows[0].min_rank, None)
        self.assertEqual(rows[1].major_name, "英语")
        self.assertEqual(rows[1].plan_count, 6)
        self.assertEqual(rows[1].admitted_count, 0)
        self.assertEqual(rows[2].major_name, "法学试验班(含双学士学位项目)")

    def test_document_context_extracts_year_and_recollection_batch(self):
        ctx = _document_context("贵州省2026年高考普通类本科批第2次征集志愿投档情况（首选科目物理）")
        self.assertEqual(ctx, {"year": 2026, "track": "physics", "result_kind": "投档", "batch_name": "本科批第2次征集志愿"})

    def test_parse_bbox_xml_handles_multiline_centroid_alphanumeric_code_and_column_order(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head/><body/><doc>
<page width="841.89" height="595.28">
  <word xMin="220" yMin="20" xMax="600" yMax="36">贵州省2026年高考普通类本科提前批A段录取情况</word>
  <word xMin="360" yMin="40" xMax="475" yMax="54">（首选科目物理）</word>
  <word xMin="20" yMin="68" xMax="42" yMax="79">序号</word>
  <word xMin="55" yMin="68" xMax="85" yMax="79">类别</word>
  <word xMin="103" yMin="61" xMax="125" yMax="72">院校</word>
  <word xMin="103" yMin="74" xMax="125" yMax="85">代码</word>
  <word xMin="155" yMin="68" xMax="200" yMax="79">院校名称</word>
  <word xMin="230" yMin="61" xMax="252" yMax="72">专业</word>
  <word xMin="230" yMin="74" xMax="252" yMax="85">代码</word>
  <word xMin="360" yMin="68" xMax="420" yMax="79">专业名称</word>
  <word xMin="595" yMin="68" xMax="645" yMax="79">招考类型</word>
  <word xMin="670" yMin="61" xMax="695" yMax="72">录取</word>
  <word xMin="670" yMin="74" xMax="695" yMax="85">志愿</word>
  <word xMin="705" yMin="61" xMax="730" yMax="72">录取</word>
  <word xMin="705" yMin="74" xMax="730" yMax="85">人数</word>
  <word xMin="740" yMin="61" xMax="770" yMax="72">录取最</word>
  <word xMin="740" yMin="74" xMax="770" yMax="85">低分</word>
  <word xMin="780" yMin="61" xMax="816" yMax="72">录取</word>
  <word xMin="780" yMin="74" xMax="816" yMax="85">最低位次</word>

  <!-- Row 1: 1-line cell -->
  <word xMin="26" yMin="90" xMax="36" yMax="101">1</word>
  <word xMin="52" yMin="90" xMax="92" yMax="101">军队院校</word>
  <word xMin="103" yMin="90" xMax="125" yMax="101">0717</word>
  <word xMin="145" yMin="90" xMax="210" yMax="101">贵州财经大学</word>
  <word xMin="233" yMin="90" xMax="250" yMax="101">5A0</word>
  <word xMin="340" yMin="90" xMax="430" yMax="101">金融学</word>
  <word xMin="600" yMin="90" xMax="640" yMax="101">军籍生</word>
  <word xMin="678" yMin="90" xMax="688" yMax="101">1</word>
  <word xMin="712" yMin="90" xMax="722" yMax="101">2</word>
  <word xMin="745" yMin="90" xMax="765" yMax="101">610</word>
  <word xMin="785" yMin="90" xMax="810" yMax="101">8500</word>

  <!-- Row 2: 3-line wrapped major + 2-line college centered at y=(118,129) -->
  <word xMin="26" yMin="118" xMax="36" yMax="129">2</word>
  <word xMin="52" yMin="118" xMax="92" yMax="129">军队院校</word>
  <word xMin="103" yMin="118" xMax="125" yMax="129">2761</word>
  <word xMin="140" yMin="111" xMax="215" yMax="122">网络空间部队信息</word>
  <word xMin="155" yMin="125" xMax="200" yMax="136">工程大学</word>
  <word xMin="233" yMin="118" xMax="250" yMax="129">501</word>
  <word xMin="290" yMin="104" xMax="490" yMax="115">电子信息工程(电子信息处理</word>
  <word xMin="290" yMin="118" xMax="490" yMax="129">与分析初级指挥与技术军官)</word>
  <word xMin="370" yMin="132" xMax="410" yMax="143">(招男生)</word>
  <word xMin="600" yMin="118" xMax="640" yMax="129">军籍生</word>
  <word xMin="673" yMin="118" xMax="693" yMax="129">征集</word>
  <word xMin="712" yMin="118" xMax="722" yMax="129">0</word>

  <word xMin="380" yMin="575" xMax="450" yMax="587">第1页，共1页</word>
</page>
</doc></html>""".encode("utf-8")

        rows, stats = parse_bbox_xml(xml, {"year": 2026, "track": "physics", "result_kind": "录取", "batch_name": "本科提前批A段"})
        self.assertEqual(stats["max_seq"], 2)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].major_code, "5A0")
        self.assertEqual(rows[0].major_name, "金融学")
        self.assertEqual(rows[0].lowest_volunteer, 1)
        self.assertEqual(rows[0].admitted_count, 2)
        self.assertEqual(rows[1].college_name, "网络空间部队信息工程大学")
        self.assertEqual(rows[1].major_name, "电子信息工程(电子信息处理与分析初级指挥与技术军官)(招男生)")
        self.assertEqual(rows[1].lowest_volunteer, "征集")
        self.assertEqual(rows[1].admitted_count, 0)
        self.assertIsNone(rows[1].min_score)

    def test_parse_bbox_xml_raises_on_missing_seq(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head/><body/><doc>
<page width="595" height="841">
  <word xMin="20" yMin="68" xMax="42" yMax="79">序号</word>
  <word xMin="50" yMin="68" xMax="74" yMax="79">院校代码</word>
  <word xMin="100" yMin="68" xMax="148" yMax="79">院校名称</word>
  <word xMin="180" yMin="68" xMax="204" yMax="79">专业代码</word>
  <word xMin="260" yMin="68" xMax="308" yMax="79">专业名称</word>
  <word xMin="470" yMin="68" xMax="495" yMax="79">投档数</word>
  <word xMin="510" yMin="68" xMax="540" yMax="79">投档最低分</word>
  <word xMin="550" yMin="68" xMax="585" yMax="79">投档最低位次</word>
  <word xMin="26" yMin="100" xMax="34" yMax="111">1</word>
  <word xMin="50" yMin="100" xMax="74" yMax="111">0001</word>
  <word xMin="95" yMin="100" xMax="155" yMax="111">测试大学</word>
  <word xMin="184" yMin="100" xMax="202" yMax="111">501</word>
  <word xMin="260" yMin="100" xMax="310" yMax="111">计算机</word>
  <word xMin="480" yMin="100" xMax="486" yMax="111">1</word>
  <word xMin="515" yMin="100" xMax="535" yMax="111">500</word>
  <word xMin="555" yMin="100" xMax="580" yMax="111">30000</word>
  <word xMin="26" yMin="120" xMax="34" yMax="131">3</word>
  <word xMin="50" yMin="120" xMax="74" yMax="131">0001</word>
  <word xMin="95" yMin="120" xMax="155" yMax="131">测试大学</word>
  <word xMin="184" yMin="120" xMax="202" yMax="131">502</word>
  <word xMin="260" yMin="120" xMax="310" yMax="131">软件工程</word>
  <word xMin="480" yMin="120" xMax="486" yMax="131">1</word>
  <word xMin="515" yMin="120" xMax="535" yMax="131">510</word>
  <word xMin="555" yMin="120" xMax="580" yMax="131">25000</word>
</page>
</doc></html>""".encode("utf-8")

        with self.assertRaisesRegex(ValueError, "缺号数=1"):
            parse_bbox_xml(xml, {"year": 2026, "track": "physics", "result_kind": "投档", "batch_name": "本科批"})

    def test_save_admission_result_rows_preserves_existing_plan_unit_major_source_and_records_year(self):
        plan_source = Source.objects.create(title="计划", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        plan_doc = SourceDocument.objects.create(source=plan_source, title="2026计划", url="https://example.test/plan.pdf")
        result_source = Source.objects.create(title="结果", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test/res")
        result_doc = SourceDocument.objects.create(source=result_source, title="贵州省2026年高考普通类本科批投档情况（首选科目物理）", url="https://example.test/res.pdf")

        college = College.objects.create(name="阿坝师范学院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001", source_document=plan_doc)
        unit_major = AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="数学与应用数学", tuition=4800, source_document=plan_doc)

        rows = parse_result_lines(
            ["1   0001   阿坝师范学院   501       数学与应用数学       一般统考生    1  523 45832"],
            {"year": 2026, "batch_name": "本科批", "track": "physics", "result_kind": "投档"},
        )
        rows[0].seq = 1
        rows[0].plan_count = None
        rows[0].admitted_count = 1
        save_result = save_admission_result_rows(rows, result_doc)

        unit_major.refresh_from_db()
        self.assertEqual(unit_major.source_document_id, plan_doc.id)
        self.assertEqual(unit_major.tuition, 4800)
        self.assertEqual(save_result["created"], 1)
        self.assertTrue(AdmissionResult.objects.filter(year=2026, unit_major=unit_major, min_score=523, min_rank=45832).exists())

    def test_audit_admission_results_and_excel_reconciliation(self):
        source = Source.objects.create(title="2026结果", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test/2026")
        doc = SourceDocument.objects.create(
            source=source,
            title="贵州省2026年高考普通类本科批投档情况（首选科目物理）",
            url="https://example.test/2026.pdf",
            status=SourceDocument.Status.PARSED,
            metadata={"admission_result_parse": {"status": "success", "parser": "pdftotext_bbox_v2", "parsed_rows": 1, "max_seq": 1, "missing_seqs": [], "skipped_rows": 0}},
        )
        college = College.objects.create(name="贵州大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0715")
        major = AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="软件工程")
        AdmissionResult.objects.create(
            year=2026,
            batch=batch,
            college=college,
            unit=unit,
            unit_major=major,
            admitted_count=5,
            min_score=585,
            min_rank=16284,
            source_document=doc,
            notes="投档；招考类型：一般统考生；序号：1",
        )
        ScoreSegment.objects.create(year=2026, province="贵州", track="physics", score=586, segment_count=300, cumulative_count=16004)
        ScoreSegment.objects.create(year=2026, province="贵州", track="physics", score=585, segment_count=346, cumulative_count=16350)

        xlsx_path = settings.BASE_DIR / "tmp" / "test_recon.xlsx"
        xlsx_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with ZipFile(xlsx_path, "w") as zf:
                zf.writestr(
                    "xl/workbook.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    '<sheets><sheet name="物理类" sheetId="1" r:id="rId1"/></sheets></workbook>',
                )
                zf.writestr(
                    "xl/_rels/workbook.xml.rels",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                    "</Relationships>",
                )
                zf.writestr(
                    "xl/worksheets/sheet1.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                    '<row r="1">'
                    '<c r="A1" t="inlineStr"><is><t>批次</t></is></c>'
                    '<c r="B1" t="inlineStr"><is><t>院校代码</t></is></c>'
                    '<c r="C1" t="inlineStr"><is><t>院校名称</t></is></c>'
                    '<c r="D1" t="inlineStr"><is><t>专业代码</t></is></c>'
                    '<c r="E1" t="inlineStr"><is><t>专业名称</t></is></c>'
                    '<c r="F1" t="inlineStr"><is><t>招考类型</t></is></c>'
                    '<c r="G1" t="inlineStr"><is><t>投档数</t></is></c>'
                    '<c r="H1" t="inlineStr"><is><t>投档最低分</t></is></c>'
                    '<c r="I1" t="inlineStr"><is><t>投档最低位次</t></is></c>'
                    "</row>"
                    '<row r="2">'
                    '<c r="A2" t="inlineStr"><is><t>本科批</t></is></c>'
                    '<c r="B2" t="inlineStr"><is><t>0715</t></is></c>'
                    '<c r="C2" t="inlineStr"><is><t>贵州大学</t></is></c>'
                    '<c r="D2" t="inlineStr"><is><t>501</t></is></c>'
                    '<c r="E2" t="inlineStr"><is><t>软件工程</t></is></c>'
                    '<c r="F2" t="inlineStr"><is><t>一般统考生</t></is></c>'
                    '<c r="G2"><v>5</v></c>'
                    '<c r="H2"><v>585</v></c>'
                    '<c r="I2"><v>16284</v></c>'
                    "</row>"
                    "</sheetData></worksheet>",
                )

            report = audit_admission_results(2026, excel_path=xlsx_path)
            self.assertFalse(report.has_blocking_errors)
            self.assertEqual(report.segment_checked_count, 1)
            self.assertEqual(report.excel_reconciliation["exact_matches"], 1)
            self.assertEqual(report.excel_reconciliation["value_mismatches"], [])
            self.assertEqual(report.excel_reconciliation["count_mismatches"], [])
        finally:
            if xlsx_path.exists():
                xlsx_path.unlink()

    def test_score_segment_parser_extracts_year_from_document_title(self):
        source = Source.objects.create(title="2025一分一段", source_type=Source.SourceType.SCORE_SEGMENT, url="https://example.test/seg2025")
        doc = SourceDocument.objects.create(
            source=source,
            title="贵州省2025年高考普通类分数段统计表(首选科目物理)",
            url="https://example.test/seg2025.pdf",
            storage_path="raw/score_segment/mock2025.pdf",
        )
        sample_txt = (
            "贵州省2025年高考普通类分数段统计表(首选科目物理)\n"
            "分数 683及以上 682\n"
            "本段人数 52 2\n"
            "累计人数 52 54\n"
            "累计比例% 0.025 0.026\n"
        )
        with patch("admissions.services.score_segment_parser.document_storage_path", return_value=Path(__file__)), \
             patch("admissions.services.score_segment_parser.subprocess.check_output", return_value=sample_txt):
            res = parse_score_segment_document(doc.id)

        self.assertEqual(res["created"], 2)
        self.assertTrue(ScoreSegment.objects.filter(year=2025, track="physics", score=683, cumulative_count=52).exists())

    def test_export_public_dataset_and_load_site_db_roundtrip_without_user_pii(self):
        user = get_user_model().objects.create_user(username="secret_admin", password="secret")
        family = Family.objects.create(name="保密家庭", owner=user)
        student = StudentProfile.objects.create(family=family, name="张同学", track="physics", estimated_score=585)
        source = Source.objects.create(title="2026投档", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test/ar2026")
        doc = SourceDocument.objects.create(
            source=source,
            title="贵州省2026年高考普通类本科批投档情况（首选科目物理）",
            url="https://example.test/ar2026.pdf",
            metadata={"admission_result_parse": {"status": "success", "parser": "pdftotext_bbox_v2", "parsed_rows": 1, "max_seq": 1, "missing_seqs": [], "skipped_rows": 0}},
        )
        college = College.objects.create(name="贵州大学", code="10657", province="贵州", ownership=College.Ownership.INDEPENDENT, is_211=True)
        Major.objects.create(education_level=Major.EducationLevel.VOCATIONAL_COLLEGE, code="510201", name="计算机应用技术", discipline="电子与信息大类")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0715")
        um = AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="软件工程", tuition=5000, reviewed_by=user)
        EnrollmentPlan.objects.create(year=2026, batch=batch, unit=unit, unit_major=um, plan_count=10, source_document=doc)
        charter = CharterCoverage.objects.create(year=2026, school_name="贵州大学", school_id="1001", source=source, source_document=doc)
        CharterFact.objects.create(charter=charter, college=college, source_document=doc, fact_type=CharterFact.FactType.BODY_LIMIT, keyword="色弱", snippet="色弱考生慎报")
        CollegeMajorMetric.objects.create(college=college, source_document=doc, metric_type=CollegeMajorMetric.MetricType.SATISFACTION, major_name="软件工程", score=4.8, vote_count=120)
        AdmissionResult.objects.create(
            year=2026, batch=batch, college=college, unit=unit, unit_major=um,
            admitted_count=3, min_score=585, min_rank=16284, source_document=doc,
            notes="投档；招考类型：一般统考生；序号：1",
        )
        ScoreSegment.objects.create(year=2026, province="贵州", track="physics", score=585, segment_count=300, cumulative_count=16350)
        vplan = VolunteerPlan.objects.create(family=family, student=student, title="测试个人方案XYZ", year=2026, track="physics")
        vchoice = VolunteerChoice.objects.create(plan=vplan, order=1, unit=unit, strategy=VolunteerChoice.Strategy.STEADY)
        RiskNote.objects.create(college=college, unit=unit, volunteer_choice=vchoice, category="调剂", title="个人风险备注", detail="隐私说明", verified_by=user)

        out_dir = settings.BASE_DIR / "tmp" / "test_export_bundle"
        shutil.rmtree(out_dir, ignore_errors=True)
        try:
            exported = export_public_dataset(output_dir=out_dir, include_site_db=True)
            rel_paths = {item["rel_path"] for item in exported["files"]}
            self.assertIn("excel/贵州省2026年高考普通类投档录取汇总.xlsx", rel_paths)
            self.assertIn("sql/04_admission_results_2026.sql", rel_paths)
            self.assertIn("sql/05_enrollment_plans_2026.sql", rel_paths)
            self.assertIn("sql/optional/06_charter_facts_and_major_metrics.sql.gz", rel_paths)
            self.assertIn("site_db/guizhou_gaokao_site_public.sql.gz", rel_paths)

            # Verify enum labels in Excel are translated Chinese (no raw English enum codes)
            from openpyxl import load_workbook
            wb_col = load_workbook(out_dir / "excel" / "全国普通高校基础信息与专业目录.xlsx", read_only=True)
            col_row = list(wb_col["全国普通高校"].iter_rows(values_only=True))[1]
            major_row = list(wb_col["国家专业目录"].iter_rows(values_only=True))[1]
            self.assertEqual(col_row[4], "独立学院")
            self.assertEqual(major_row[0], "高职专科")

            # Verify exported site DB snapshot stripped auth_user, accounts, volunteer_plan, risknote, reviewed_by_id
            import gzip
            sql_text = gzip.open(out_dir / "site_db" / "guizhou_gaokao_site_public.sql.gz", "rt", encoding="utf-8").read()
            for forbidden in ("secret_admin", "auth_user", "张同学", "保密家庭", "测试个人方案XYZ", "个人风险备注", "admissions_volunteerplan", "admissions_risknote"):
                self.assertNotIn(forbidden, sql_text)

            # Verify standard SQL bundle including 05 and optional/06 executes cleanly
            sql_db = sqlite3.connect(":memory:")
            for fname in ("00_schema.sql", "01_colleges_and_majors.sql", "02_score_segments_2025_2026.sql", "04_admission_results_2026.sql", "05_enrollment_plans_2026.sql"):
                sql_db.executescript((out_dir / "sql" / fname).read_text(encoding="utf-8"))
            opt_sql = gzip.open(out_dir / "sql" / "optional" / "06_charter_facts_and_major_metrics.sql.gz", "rt", encoding="utf-8").read()
            sql_db.executescript(opt_sql)
            self.assertEqual(sql_db.execute("SELECT COUNT(*) FROM v_admission_results_2025_2026 WHERE min_rank_2026 = 16284").fetchone()[0], 1)
            self.assertEqual(sql_db.execute("SELECT COUNT(*) FROM enrollment_plans_2026").fetchone()[0], 1)
            self.assertEqual(sql_db.execute("SELECT COUNT(*) FROM charter_facts").fetchone()[0], 1)
            self.assertEqual(sql_db.execute("SELECT COUNT(*) FROM college_major_metrics").fetchone()[0], 1)

            # Verify write_verification_report outputs dynamic check results
            rep_path = out_dir / "verification-report.md"
            with patch("admissions.services.public_dataset_exporter.settings.BASE_DIR", out_dir):
                write_verification_report(output_path=rep_path)
            self.assertIn("1/1 通过", rep_path.read_text(encoding="utf-8"))

            # Verify load_public_site_db rejects non-empty DB without --force, then restores cleanly with --force
            from django.core.management import call_command
            from django.core.management.base import CommandError
            with self.assertRaises(CommandError):
                call_command("load_public_site_db", path=str(out_dir / "site_db" / "guizhou_gaokao_site_public.sql.gz"))
            call_command("load_public_site_db", path=str(out_dir / "site_db" / "guizhou_gaokao_site_public.sql.gz"), force=True)
            um.refresh_from_db()
            self.assertIsNone(um.reviewed_by_id)
            self.assertEqual(AdmissionResult.objects.count(), 1)
        finally:
            shutil.rmtree(out_dir, ignore_errors=True)

    def test_save_admission_result_rows_handles_duplicate_college_names_and_multi_exam_types_idempotently(self):
        source = Source.objects.create(title="2026结果", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test/dup")
        doc = SourceDocument.objects.create(source=source, title="贵州省2026年高考普通类本科批投档情况（首选科目物理）", url="https://example.test/dup.pdf")
        College.objects.create(name="贵州大学", code="")
        c_with_code = College.objects.create(name="贵州大学", code="10657")
        rows = [
            ParsedAdmissionResult(
                year=2026,
                batch_name="本科批",
                track="physics",
                result_kind="投档",
                college_code="0715",
                college_name="贵州大学",
                major_code="501",
                major_name="计算机",
                plan_count=None,
                admitted_count=5,
                min_score=580,
                min_rank=18000,
                exam_type="一般统考生",
                seq=1,
            ),
            ParsedAdmissionResult(
                year=2026,
                batch_name="本科批",
                track="physics",
                result_kind="投档",
                college_code="0715",
                college_name="贵州大学",
                major_code="501",
                major_name="计算机",
                plan_count=None,
                admitted_count=2,
                min_score=560,
                min_rank=26000,
                exam_type="国家专项计划",
                seq=2,
            ),
        ]

        first = save_admission_result_rows(rows, doc)
        second = save_admission_result_rows(rows, doc)
        self.assertEqual(first["created"], 2)
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["updated"], 2)
        self.assertEqual(AdmissionResult.objects.filter(source_document=doc, college=c_with_code).count(), 2)

    def test_parse_bbox_xml_multipage_same_line_ymin_jitter_sparse_column_and_empty_raises(self):
        # 1) Empty XML raises
        empty_xml = b'<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml"><doc><page width="595" height="841"></page></doc></html>'
        with self.assertRaisesRegex(ValueError, "未解析到任何有效数据行"):
            parse_bbox_xml(empty_xml, {"year": 2026, "track": "physics", "result_kind": "投档", "batch_name": "本科批"})

        # 2) Multipage + yMin jitter on same visual line + sparse wrapped category column
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><doc>
<page width="841" height="595">
  <word xMin="20" yMin="68" xMax="42" yMax="79">序号</word>
  <word xMin="55" yMin="68" xMax="85" yMax="79">类别</word>
  <word xMin="103" yMin="68" xMax="125" yMax="79">院校代码</word>
  <word xMin="155" yMin="68" xMax="200" yMax="79">院校名称</word>
  <word xMin="230" yMin="68" xMax="252" yMax="79">专业代码</word>
  <word xMin="360" yMin="68" xMax="420" yMax="79">专业名称</word>
  <word xMin="670" yMin="68" xMax="695" yMax="79">录取人数</word>
  <word xMin="740" yMin="68" xMax="770" yMax="79">录取最低分</word>
  <word xMin="780" yMin="68" xMax="816" yMax="79">录取最低位次</word>
  <word xMin="26" yMin="90" xMax="36" yMax="101">1</word>
  <word xMin="52" yMin="85" xMax="92" yMax="96">定向培养</word>
  <word xMin="56" yMin="96" xMax="88" yMax="107">军士</word>
  <word xMin="103" yMin="90" xMax="125" yMax="101">0026</word>
  <word xMin="145" yMin="90" xMax="210" yMax="101">安徽交通学院</word>
  <word xMin="233" yMin="90" xMax="250" yMax="101">501</word>
  <word xMin="320" yMin="90.4" xMax="360" yMax="101.4">航海技术</word>
  <word xMin="360" yMin="89.8" xMax="400" yMax="100.8">(招男生)</word>
  <word xMin="678" yMin="90" xMax="688" yMax="101">5</word>
  <word xMin="745" yMin="90" xMax="765" yMax="101">385</word>
  <word xMin="785" yMin="90" xMax="810" yMax="101">159082</word>
</page>
<page width="841" height="595">
  <word xMin="220" yMin="20" xMax="600" yMax="36">贵州省2026年高考普通类高职（专科）提前批录取情况</word>
  <word xMin="26" yMin="90" xMax="36" yMax="101">2</word>
  <word xMin="103" yMin="90" xMax="125" yMax="101">0817</word>
  <word xMin="145" yMin="90" xMax="210" yMax="101">海南科技大学</word>
  <word xMin="233" yMin="90" xMax="250" yMax="101">502</word>
  <word xMin="330" yMin="90" xMax="390" yMax="101">轮机工程</word>
  <word xMin="678" yMin="90" xMax="688" yMax="101">3</word>
  <word xMin="745" yMin="90" xMax="765" yMax="101">400</word>
  <word xMin="785" yMin="90" xMax="810" yMax="101">145000</word>
</page>
</doc></html>""".encode("utf-8")
        rows, stats = parse_bbox_xml(xml, {"year": 2026, "track": "physics", "result_kind": "录取", "batch_name": "高职(专科)提前批"})
        self.assertEqual(stats["max_seq"], 2)
        self.assertEqual(rows[0].category, "定向培养军士")
        self.assertEqual(rows[0].major_name, "航海技术(招男生)")
        self.assertEqual(rows[1].college_name, "海南科技大学")
        self.assertEqual(rows[1].category, "")

    def test_audit_admission_results_detects_anomalies_and_excel_mismatches(self):
        source = Source.objects.create(title="2026异常测试", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test/anom")
        doc = SourceDocument.objects.create(
            source=source,
            title="贵州省2026年高考普通类本科批投档情况（首选科目物理）",
            url="https://example.test/anom.pdf",
            status=SourceDocument.Status.PARSED,
            metadata={"admission_result_parse": {"status": "success", "parser": "pdftotext_bbox_v2", "parsed_rows": 2, "max_seq": 2, "missing_seqs": [], "skipped_rows": 0}},
        )
        college = College.objects.create(name="测试工学院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0901")
        m1 = AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="专业A")
        m2 = AdmissionUnitMajor.objects.create(unit=unit, major_code="502", major_name="专业B")
        AdmissionResult.objects.create(
            year=2026, batch=batch, college=college, unit=unit, unit_major=m1,
            admitted_count=1, min_score=600, min_rank=9000, source_document=doc, notes="投档；招考类型：一般统考生",
        )
        AdmissionResult.objects.create(
            year=2026, batch=batch, college=college, unit=unit, unit_major=m2,
            admitted_count=0, min_score=590, min_rank=8000, source_document=doc, notes="投档；招考类型：一般统考生",
        )
        ScoreSegment.objects.create(year=2026, province="贵州", track="physics", score=600, segment_count=100, cumulative_count=5000)
        ScoreSegment.objects.create(year=2026, province="贵州", track="physics", score=590, segment_count=100, cumulative_count=8500)

        xlsx_path = settings.BASE_DIR / "tmp" / "test_recon_err.xlsx"
        xlsx_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with ZipFile(xlsx_path, "w") as zf:
                zf.writestr(
                    "xl/workbook.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    '<sheets><sheet name="物理类" sheetId="1" r:id="rId1"/></sheets></workbook>',
                )
                zf.writestr(
                    "xl/_rels/workbook.xml.rels",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                    "</Relationships>",
                )
                zf.writestr(
                    "xl/worksheets/sheet1.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                    '<row r="1"><c r="A1" t="inlineStr"><is><t>批次</t></is></c><c r="B1" t="inlineStr"><is><t>院校代码</t></is></c>'
                    '<c r="C1" t="inlineStr"><is><t>院校名称</t></is></c><c r="D1" t="inlineStr"><is><t>专业代码</t></is></c>'
                    '<c r="E1" t="inlineStr"><is><t>专业名称</t></is></c><c r="F1" t="inlineStr"><is><t>招考类型</t></is></c>'
                    '<c r="G1" t="inlineStr"><is><t>投档数</t></is></c><c r="H1" t="inlineStr"><is><t>投档最低分</t></is></c>'
                    '<c r="I1" t="inlineStr"><is><t>投档最低位次</t></is></c></row>'
                    '<row r="2"><c r="A2" t="inlineStr"><is><t>本科批</t></is></c><c r="B2" t="inlineStr"><is><t>0901</t></is></c>'
                    '<c r="C2" t="inlineStr"><is><t>测试工学院</t></is></c><c r="D2" t="inlineStr"><is><t>501</t></is></c>'
                    '<c r="E2" t="inlineStr"><is><t>专业A</t></is></c><c r="F2" t="inlineStr"><is><t>一般统考生</t></is></c>'
                    '<c r="G2"><v>1</v></c><c r="H2"><v>600</v></c><c r="I2"><v>4999</v></c></row>'
                    '<row r="3"><c r="A3" t="inlineStr"><is><t>本科批</t></is></c><c r="B3" t="inlineStr"><is><t>0902</t></is></c>'
                    '<c r="C3" t="inlineStr"><is><t>缺失学校</t></is></c><c r="D3" t="inlineStr"><is><t>501</t></is></c>'
                    '<c r="E3" t="inlineStr"><is><t>专业C</t></is></c><c r="F3" t="inlineStr"><is><t>一般统考生</t></is></c>'
                    '<c r="G3"><v>1</v></c><c r="H3"><v>580</v></c><c r="I3"><v>10000</v></c></row>'
                    "</sheetData></worksheet>",
                )

            report = audit_admission_results(2026, excel_path=xlsx_path)
            self.assertTrue(report.has_blocking_errors)
            self.assertEqual([i.category for i in report.field_issues], ["zero_admitted_has_score"])
            self.assertEqual([i.category for i in report.monotonicity_issues], ["rank_inversion"])
            self.assertEqual([i.category for i in report.segment_issues], ["rank_out_of_segment"])
            self.assertEqual(len(report.excel_reconciliation["value_mismatches"]), 1)
            self.assertEqual(len(report.excel_reconciliation["only_in_excel"]), 1)
        finally:
            if xlsx_path.exists():
                xlsx_path.unlink()

    def test_score_segment_parser_extracts_year_from_document_title(self):
        source = Source.objects.create(title="2025一分一段", source_type=Source.SourceType.SCORE_SEGMENT, url="https://example.test/seg2025")
        doc = SourceDocument.objects.create(
            source=source,
            title="贵州省2025年高考普通类分数段统计表(首选科目物理)",
            url="https://example.test/seg2025.pdf",
            storage_path="raw/score_segment/mock2025.pdf",
        )
        sample_txt = (
            "贵州省2025年高考普通类分数段统计表(首选科目物理)\n"
            "分数 683及以上 682\n"
            "本段人数 52 2\n"
            "累计人数 52 54\n"
            "累计比例% 0.025 0.026\n"
        )
        with patch("admissions.services.score_segment_parser.document_storage_path", return_value=Path(__file__)), \
             patch("admissions.services.score_segment_parser.subprocess.check_output", return_value=sample_txt):
            res = parse_score_segment_document(doc.id)

        self.assertEqual(res["created"], 2)
        self.assertTrue(ScoreSegment.objects.filter(year=2025, track="physics", score=683, cumulative_count=52).exists())

    def test_export_public_dataset_and_load_site_db_roundtrip_without_user_pii(self):
        user = get_user_model().objects.create_user(username="secret_admin", password="secret")
        family = Family.objects.create(name="保密家庭", owner=user)
        student = StudentProfile.objects.create(family=family, name="张同学", track="physics", estimated_score=585)
        source = Source.objects.create(title="2026投档", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test/ar2026")
        doc = SourceDocument.objects.create(
            source=source,
            title="贵州省2026年高考普通类本科批投档情况（首选科目物理）",
            url="https://example.test/ar2026.pdf",
            metadata={"admission_result_parse": {"status": "success", "parser": "pdftotext_bbox_v2", "parsed_rows": 1, "max_seq": 1, "missing_seqs": [], "skipped_rows": 0}},
        )
        college = College.objects.create(name="贵州大学", code="10657", province="贵州", ownership=College.Ownership.INDEPENDENT, is_211=True)
        Major.objects.create(education_level=Major.EducationLevel.VOCATIONAL_COLLEGE, code="510201", name="计算机应用技术", discipline="电子与信息大类")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0715")
        um = AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="软件工程", tuition=5000, reviewed_by=user)
        EnrollmentPlan.objects.create(year=2026, batch=batch, unit=unit, unit_major=um, plan_count=10, source_document=doc)
        charter = CharterCoverage.objects.create(year=2026, school_name="贵州大学", school_id="1001", source=source, source_document=doc)
        CharterFact.objects.create(charter=charter, college=college, source_document=doc, fact_type=CharterFact.FactType.BODY_LIMIT, keyword="色弱", snippet="色弱考生慎报")
        CollegeMajorMetric.objects.create(college=college, source_document=doc, metric_type=CollegeMajorMetric.MetricType.SATISFACTION, major_name="软件工程", score=4.8, vote_count=120)
        AdmissionResult.objects.create(
            year=2026, batch=batch, college=college, unit=unit, unit_major=um,
            admitted_count=3, min_score=585, min_rank=16284, source_document=doc,
            notes="投档；招考类型：一般统考生；序号：1",
        )
        ScoreSegment.objects.create(year=2026, province="贵州", track="physics", score=585, segment_count=300, cumulative_count=16350)
        vplan = VolunteerPlan.objects.create(family=family, student=student, title="测试个人方案XYZ", year=2026, track="physics")
        vchoice = VolunteerChoice.objects.create(plan=vplan, order=1, unit=unit, strategy=VolunteerChoice.Strategy.STEADY)
        RiskNote.objects.create(college=college, unit=unit, volunteer_choice=vchoice, category="调剂", title="个人风险备注", detail="隐私说明", verified_by=user)

        out_dir = settings.BASE_DIR / "tmp" / "test_export_bundle"
        shutil.rmtree(out_dir, ignore_errors=True)
        try:
            exported = export_public_dataset(output_dir=out_dir, include_site_db=True)
            rel_paths = {item["rel_path"] for item in exported["files"]}
            self.assertIn("excel/贵州省2026年高考普通类投档录取汇总.xlsx", rel_paths)
            self.assertIn("sql/04_admission_results_2026.sql", rel_paths)
            self.assertIn("sql/05_enrollment_plans_2026.sql", rel_paths)
            self.assertIn("sql/optional/06_charter_facts_and_major_metrics.sql.gz", rel_paths)
            self.assertIn("site_db/guizhou_gaokao_site_public.sql.gz", rel_paths)

            # Verify enum labels in Excel are translated Chinese (no raw English enum codes)
            from openpyxl import load_workbook
            wb_col = load_workbook(out_dir / "excel" / "全国普通高校基础信息与专业目录.xlsx", read_only=True)
            col_row = list(wb_col["全国普通高校"].iter_rows(values_only=True))[1]
            major_row = list(wb_col["国家专业目录"].iter_rows(values_only=True))[1]
            self.assertEqual(col_row[4], "独立学院")
            self.assertEqual(major_row[0], "高职专科")

            # Verify exported site DB snapshot stripped auth_user, accounts, volunteer_plan, risknote, reviewed_by_id
            import gzip
            sql_text = gzip.open(out_dir / "site_db" / "guizhou_gaokao_site_public.sql.gz", "rt", encoding="utf-8").read()
            for forbidden in ("secret_admin", "auth_user", "张同学", "保密家庭", "测试个人方案XYZ", "个人风险备注", "admissions_volunteerplan", "admissions_risknote"):
                self.assertNotIn(forbidden, sql_text)

            # Verify standard SQL bundle including 05 and optional/06 executes cleanly
            sql_db = sqlite3.connect(":memory:")
            for fname in ("00_schema.sql", "01_colleges_and_majors.sql", "02_score_segments_2025_2026.sql", "04_admission_results_2026.sql", "05_enrollment_plans_2026.sql"):
                sql_db.executescript((out_dir / "sql" / fname).read_text(encoding="utf-8"))
            opt_sql = gzip.open(out_dir / "sql" / "optional" / "06_charter_facts_and_major_metrics.sql.gz", "rt", encoding="utf-8").read()
            sql_db.executescript(opt_sql)
            self.assertEqual(sql_db.execute("SELECT COUNT(*) FROM v_admission_results_2025_2026 WHERE min_rank_2026 = 16284").fetchone()[0], 1)
            self.assertEqual(sql_db.execute("SELECT COUNT(*) FROM enrollment_plans_2026").fetchone()[0], 1)
            self.assertEqual(sql_db.execute("SELECT COUNT(*) FROM charter_facts").fetchone()[0], 1)
            self.assertEqual(sql_db.execute("SELECT COUNT(*) FROM college_major_metrics").fetchone()[0], 1)

            # Verify write_verification_report outputs dynamic check results
            rep_path = out_dir / "verification-report.md"
            with patch("admissions.services.public_dataset_exporter.settings.BASE_DIR", out_dir):
                write_verification_report(output_path=rep_path)
            self.assertIn("1/1 通过", rep_path.read_text(encoding="utf-8"))

            # Verify load_public_site_db rejects non-empty DB without --force, then restores cleanly with --force
            from django.core.management import call_command
            from django.core.management.base import CommandError
            with self.assertRaises(CommandError):
                call_command("load_public_site_db", path=str(out_dir / "site_db" / "guizhou_gaokao_site_public.sql.gz"))
            call_command("load_public_site_db", path=str(out_dir / "site_db" / "guizhou_gaokao_site_public.sql.gz"), force=True)
            um.refresh_from_db()
            self.assertIsNone(um.reviewed_by_id)
            self.assertEqual(AdmissionResult.objects.count(), 1)
        finally:
            shutil.rmtree(out_dir, ignore_errors=True)


class DataQualityTests(TestCase):
    def test_data_quality_report_flags_empty_core_tables(self):
        report = build_data_quality_report()
        text = format_data_quality_report(report)

        self.assertIn("一分一段为空", report["warnings"])
        self.assertIn("录取/投档结果为空", text)

    def test_data_quality_report_accepts_ocr_parsed_low_quality_plan_text(self):
        source = Source.objects.create(title="历史类招生计划", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/history.pdf")
        SourceDocument.objects.create(
            source=source,
            title="历史类招生计划",
            url="https://example.test/history.pdf",
            metadata={
                "admission_plan_text": {"status": "low_quality"},
                "admission_plan_parse": {"status": "success", "parser": "tesseract_tsv_v1"},
            },
        )

        report = build_data_quality_report()

        self.assertNotIn("存在低质量招生计划 PDF 文本，需 OCR 或寻找可复制版本", report["warnings"])

    def test_data_quality_plan_counts_are_limited_to_2026(self):
        major = Major.objects.create(code="010101", name="哲学")
        college = College.objects.create(name="测试大学")
        batch_2025 = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="history", batch_name="本科批")
        batch_2026 = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit_2025 = AdmissionUnit.objects.create(batch=batch_2025, college=college, group_code="0001")
        unit_2026 = AdmissionUnit.objects.create(batch=batch_2026, college=college, group_code="0001")
        AdmissionUnitMajor.objects.create(unit=unit_2025, major=major, major_code="101", major_name="哲学")
        AdmissionUnitMajor.objects.create(unit=unit_2026, major_code="101", major_name="哲学")

        report = build_data_quality_report()

        self.assertEqual(report["counts"]["plan_majors_2026"], 1)
        self.assertEqual(report["counts"]["plan_majors_linked_to_catalog"], 0)

    def test_data_quality_warns_rejected_college_admission_units(self):
        college = College.objects.create(name="", verification_status="rejected")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")

        report = build_data_quality_report()
        text = format_data_quality_report(report)

        self.assertEqual(report["counts"]["rejected_college_admission_units"], 1)
        self.assertEqual(report["rejected_admission_units"], [{"batch__year": 2026, "batch__track": "history", "count": 1}])
        self.assertIn("污染招生单元:\n- 2026 history: 1", text)
        self.assertIn("存在 1 个招生单元关联已废弃院校，需回看原文修复归属", report["warnings"])


class CharterFactTests(TestCase):
    def test_snippets_for_keyword_limits_and_extracts_context(self):
        snippets = snippets_for_keyword("第一条 服从调剂的考生可在专业组内调剂录取。第二条 体检要求按规定执行。", "调剂")

        self.assertEqual(len(snippets), 1)
        self.assertIn("专业组内", snippets[0])

    def test_parse_charter_facts_creates_keyword_facts(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        path = settings.DATA_DIR / "raw" / "tests" / "charter_fact.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("<html><body>录取规则：服从调剂的考生可调剂录取。体检要求按国家规定执行。学费每年5000元。</body></html>", encoding="utf-8")
        document = SourceDocument.objects.create(
            source=source,
            title="测试章程",
            url="https://example.test/charter",
            content_type="text/html",
            storage_path="raw/tests/charter_fact.html",
        )
        charter = CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="测试大学",
            school_id="1",
            status=CharterCoverage.Status.FETCHED,
            source_document=document,
        )

        result = parse_charter_facts(charter)

        self.assertGreaterEqual(result["created"], 3)
        self.assertTrue(CharterFact.objects.filter(fact_type=CharterFact.FactType.ADJUSTMENT, keyword="服从调剂").exists())

    def test_parse_all_charter_facts_skips_existing_by_default(self):
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        path = settings.DATA_DIR / "raw" / "tests" / "charter_fact_skip.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("<html><body>录取规则：服从调剂。学费5000元。</body></html>", encoding="utf-8")
        document = SourceDocument.objects.create(
            source=source,
            title="测试章程",
            url="https://example.test/charter",
            content_type="text/html",
            storage_path="raw/tests/charter_fact_skip.html",
        )
        charter = CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="测试大学",
            school_id="1",
            status=CharterCoverage.Status.FETCHED,
            source_document=document,
        )
        parse_charter_facts(charter)

        result = parse_all_charter_facts()

        self.assertEqual(result["processed"], 0)


CHSI_COLLEGE_HTML = """
<div class="sch-list-container">
  <div class="sch-item" @click="window.open('/sch/schoolInfo--schId-1.dhtml', '_blank')">
    <img src='https://t1.chei.com.cn/common/xh/10001.jpg'>
    <div class="info-box">
      <div class="sch-title"><span class="name js-yxk-yxmc">北京大学</span></div>
      <div class="sch-department">北京<span class="col-line">|</span><span class="item-depart-title">主管部门：</span>教育部</div>
      <div class="sch-level">
        <div class="sch-level-tag">本科</div>
        <div class="sch-level-tag">“双一流”建设高校</div>
      </div>
    </div>
  </div>
</div>
"""


MOE_COLLEGE_HTML = """
<tr class='bgcolor'>
  <td>988</td><td>宁波诺丁汉大学</td><td>4133016301</td><td>浙江省教育厅</td><td>宁波市</td><td>本科</td><td>中外合作办学及内地与港澳合作办学</td>
</tr>
"""
