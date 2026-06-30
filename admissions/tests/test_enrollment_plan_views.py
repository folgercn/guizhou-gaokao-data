from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from admissions.models import AdmissionBatch, AdmissionUnit, AdmissionUnitMajor, College, EnrollmentPlan, Source, SourceDocument


class EnrollmentPlanViewTests(TestCase):
    def test_enrollment_plan_list_filters_and_keeps_pagination_params(self):
        user = get_user_model().objects.create_user(username="plan-reader", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="招生计划", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="2026招生计划", url="https://example.test/plan.pdf")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        college = College.objects.create(name="计划测试大学")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="5001", subject_requirement="物理", has_adjustment=False)
        for index in range(51):
            major = AdmissionUnitMajor.objects.create(
                unit=unit,
                major_code=f"{index:03d}",
                major_name=f"测试专业{index:03d}",
                quality_status=AdmissionUnitMajor.QualityStatus.OK,
                review_status=AdmissionUnitMajor.ReviewStatus.CONFIRMED,
                special_type=AdmissionUnitMajor.SpecialType.PREPARATORY,
                tuition=5000,
                study_years="四年",
                is_sino_foreign=True,
                source_document=document,
            )
            EnrollmentPlan.objects.create(year=2026, batch=batch, unit=unit, unit_major=major, plan_count=2, source_document=document)

        response = self.client.get(
            reverse("enrollment_plan_list"),
            {
                "q": "测试",
                "year": "2026",
                "track": "physics",
                "batch": "本科批",
                "group_code": "5001",
                "major_code": "0",
                "quality_status": "ok",
                "review_status": "confirmed",
                "special_type": "preparatory",
                "plan_min": "2",
                "plan_max": "2",
                "tuition_min": "5000",
                "tuition_max": "5000",
                "sino_foreign": "1",
                "adjustment": "0",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "招生计划")
        self.assertContains(response, "计划测试大学")
        self.assertContains(response, "000 测试专业000")
        self.assertContains(response, "5000")
        self.assertContains(response, "正常 / 已确认")
        self.assertContains(response, "预科")
        self.assertContains(response, "原文")
        self.assertContains(response, "page=2")
        self.assertContains(response, "q=%E6%B5%8B%E8%AF%95")
        self.assertContains(response, "track=physics")
        self.assertContains(response, "batch=%E6%9C%AC%E7%A7%91%E6%89%B9")
        self.assertContains(response, "group_code=5001")
        self.assertContains(response, "major_code=0")
        self.assertContains(response, "quality_status=ok")
        self.assertContains(response, "review_status=confirmed")
        self.assertContains(response, "special_type=preparatory")
        self.assertContains(response, "plan_min=2")
        self.assertContains(response, "plan_max=2")
        self.assertContains(response, "tuition_min=5000")
        self.assertContains(response, "tuition_max=5000")
        self.assertContains(response, "sino_foreign=1")
        self.assertContains(response, "adjustment=0")
