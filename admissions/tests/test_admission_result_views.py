from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from admissions.models import AdmissionBatch, AdmissionResult, AdmissionUnit, AdmissionUnitMajor, College, Source, SourceDocument


class AdmissionResultViewTests(TestCase):
    def test_admission_result_list_filters_and_keeps_pagination_params(self):
        user = get_user_model().objects.create_user(username="result-reader", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="录取结果", source_type=Source.SourceType.ADMISSION_RESULT, url="https://example.test/result")
        document = SourceDocument.objects.create(source=source, title="2025录取结果", url="https://example.test/result.pdf")
        batch = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="history", batch_name="本科批")
        for index in range(51):
            college = College.objects.create(name=f"测试大学{index:03d}")
            unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code=f"{index:04d}")
            major = AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="法学")
            AdmissionResult.objects.create(
                year=2025,
                batch=batch,
                college=college,
                unit=unit,
                unit_major=major,
                min_score=500,
                min_rank=1000 + index,
                source_document=document,
            )

        response = self.client.get(
            reverse("admission_result_list"),
            {
                "q": "测试",
                "year": "2025",
                "track": "history",
                "batch": "本科批",
                "rank_min": "1000",
                "rank_max": "1050",
                "score_min": "500",
                "score_max": "500",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "录取结果")
        self.assertContains(response, "测试大学000")
        self.assertContains(response, "101 法学")
        self.assertContains(response, "原文")
        self.assertContains(response, "page=2")
        self.assertContains(response, "q=%E6%B5%8B%E8%AF%95")
        self.assertContains(response, "track=history")
        self.assertContains(response, "batch=%E6%9C%AC%E7%A7%91%E6%89%B9")
        self.assertContains(response, "rank_min=1000")
        self.assertContains(response, "rank_max=1050")
        self.assertContains(response, "score_min=500")
        self.assertContains(response, "score_max=500")

    def test_admission_result_list_defaults_to_latest_year_and_shows_notes(self):
        user = get_user_model().objects.create_user(username="result-reader-2026", password="secret")
        self.client.force_login(user)
        college = College.objects.create(name="贵州大学")
        batch_2025 = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="physics", batch_name="本科批")
        batch_2026 = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit_2025 = AdmissionUnit.objects.create(batch=batch_2025, college=college, group_code="0715")
        unit_2026 = AdmissionUnit.objects.create(batch=batch_2026, college=college, group_code="0715")
        major_2025 = AdmissionUnitMajor.objects.create(unit=unit_2025, major_code="501", major_name="软件工程")
        major_2026 = AdmissionUnitMajor.objects.create(unit=unit_2026, major_code="501", major_name="软件工程")
        AdmissionResult.objects.create(
            year=2025, batch=batch_2025, college=college, unit=unit_2025, unit_major=major_2025, min_score=570, min_rank=17000, notes="投档；招考类型：一般统考生"
        )
        AdmissionResult.objects.create(
            year=2026, batch=batch_2026, college=college, unit=unit_2026, unit_major=major_2026, min_score=585, min_rank=16284, notes="投档；招考类型：国家专项计划"
        )

        response = self.client.get(reverse("admission_result_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "16284")
        self.assertContains(response, "国家专项计划")
        self.assertNotContains(response, "17000")

    def test_admission_result_list_renders_zero_admitted_count_without_dash(self):
        user = get_user_model().objects.create_user(username="result-reader-zero", password="secret")
        self.client.force_login(user)
        college = College.objects.create(name="零投档测试学院")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0999")
        major = AdmissionUnitMajor.objects.create(unit=unit, major_code="501", major_name="测绘工程")
        AdmissionResult.objects.create(
            year=2026, batch=batch, college=college, unit=unit, unit_major=major, plan_count=4, admitted_count=0, min_score=None, min_rank=None
        )

        response = self.client.get(reverse("admission_result_list"), {"year": "2026"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<td>4 / 0</td>", html=True)
        response_zero = self.client.get(reverse("admission_result_list"), {"year": "2026", "rank_min": "0"})
        self.assertContains(response_zero, 'value="0"')
