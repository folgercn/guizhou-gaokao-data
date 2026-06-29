from unittest.mock import Mock, patch

from django.test import TestCase

from admissions.models import CrawlRun, Source, SourceDocument
from admissions.services import collect_source, seed_sources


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
