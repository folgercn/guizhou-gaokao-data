from unittest.mock import Mock, patch

from django.conf import settings
from django.test import TestCase

from admissions.models import CharterCoverage, CollegeVerificationEvidence, CrawlRun, Source, SourceDocument
from admissions.services import collect_source, seed_sources
from admissions.services.college_verification import build_charter_evidence
from admissions.services.document_utils import document_preview


class SourceSeedTests(TestCase):
    def test_seed_sources_creates_official_sources(self):
        result = seed_sources()

        self.assertGreaterEqual(result["created"], 6)
        self.assertTrue(Source.objects.filter(source_type=Source.SourceType.CHARTER).exists())
        self.assertTrue(Source.objects.filter(source_type=Source.SourceType.SCORE_SEGMENT).count() >= 2)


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


class CollegeVerificationTests(TestCase):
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
