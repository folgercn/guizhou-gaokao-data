from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from admissions.models import CharterCoverage, CharterFact, College, Source, SourceDocument


class CharterFactViewTests(TestCase):
    def test_charter_fact_list_filters_and_keeps_pagination_params(self):
        user = get_user_model().objects.create_user(username="fact-reader", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        document = SourceDocument.objects.create(source=source, title="测试大学章程", url="https://example.test/charter")
        college = College.objects.create(name="调剂测试大学")
        charter = CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name=college.name,
            school_id="1",
            status=CharterCoverage.Status.FETCHED,
            source_document=document,
        )
        for index in range(51):
            CharterFact.objects.create(
                charter=charter,
                college=college,
                source_document=document,
                fact_type=CharterFact.FactType.ADJUSTMENT,
                keyword="调剂",
                snippet=f"服从专业调剂片段{index:03d}",
            )
        CharterFact.objects.create(
            charter=charter,
            college=college,
            source_document=document,
            fact_type=CharterFact.FactType.TUITION,
            keyword="学费",
            snippet="学费片段",
        )

        response = self.client.get(
            reverse("charter_fact_list"),
            {"q": "调剂", "fact_type": CharterFact.FactType.ADJUSTMENT, "review": "pending"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "章程事实")
        self.assertContains(response, "调剂测试大学")
        self.assertContains(response, "服从专业调剂片段000")
        self.assertContains(response, "原文")
        self.assertContains(response, "page=2")
        self.assertContains(response, "q=%E8%B0%83%E5%89%82")
        self.assertContains(response, "fact_type=adjustment")
        self.assertContains(response, "review=pending")
        self.assertNotContains(response, "<td>学费</td>", html=True)
