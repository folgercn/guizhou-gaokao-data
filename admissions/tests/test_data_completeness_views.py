from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from admissions.models import (
    AdmissionBatch,
    AdmissionResult,
    AdmissionUnit,
    AdmissionUnitMajor,
    CharterCoverage,
    College,
    Source,
    SourceDocument,
)


class DataCompletenessViewTests(TestCase):
    def test_data_completeness_page_shows_gaps(self):
        user = get_user_model().objects.create_user(username="completeness", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="完整大学章程", url="https://example.test/charter")
        complete_college = College.objects.create(name="完整大学")
        missing_college = College.objects.create(name="缺口大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        result_batch = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="history", batch_name="本科批")
        complete_unit = AdmissionUnit.objects.create(batch=batch, college=complete_college, group_code="0001")
        missing_unit = AdmissionUnit.objects.create(batch=batch, college=missing_college, group_code="0002")
        AdmissionUnitMajor.objects.create(unit=complete_unit, major_code="101", major_name="法学")
        AdmissionUnitMajor.objects.create(
            unit=missing_unit,
            major_code="201",
            major_name="待核专业",
            quality_status=AdmissionUnitMajor.QualityStatus.UNLINKED,
        )
        CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name=complete_college.name,
            school_id="1",
            status=CharterCoverage.Status.FETCHED,
            source_document=document,
        )
        AdmissionResult.objects.create(year=2025, batch=result_batch, college=complete_college, min_score=500, min_rank=1000)

        response = self.client.get(reverse("data_completeness"), {"year": "2026", "result_year": "2025", "track": "history"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "数据缺口")
        self.assertContains(response, "完整大学")
        self.assertContains(response, "缺口大学")
        self.assertContains(response, "已采集")
        self.assertContains(response, "缺章程")
        self.assertContains(response, "缺录取结果")
        self.assertContains(response, "charters/?q=%E7%BC%BA%E5%8F%A3%E5%A4%A7%E5%AD%A6")
        self.assertContains(response, "/admission-results/?year=2025&track=history&q=%E7%BC%BA%E5%8F%A3%E5%A4%A7%E5%AD%A6")
        self.assertContains(response, "未关联专业目录")

        gap_response = self.client.get(
            reverse("data_completeness"),
            {"year": "2026", "result_year": "2025", "track": "history", "gap": "missing_charter"},
        )

        self.assertEqual(gap_response.status_code, 200)
        self.assertContains(gap_response, "缺口大学")
        self.assertNotContains(gap_response, "完整大学")
