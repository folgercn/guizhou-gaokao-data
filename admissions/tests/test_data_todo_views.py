from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from admissions.models import AdmissionBatch, AdmissionUnit, AdmissionUnitMajor, CharterCoverage, College, Source, VerificationStatus


class DataTodoViewTests(TestCase):
    def test_data_todo_shows_open_data_tasks(self):
        user = get_user_model().objects.create_user(username="todo-reader", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="阳光高考招生章程", url="https://example.test")
        college = College.objects.create(name="待办测试大学", verification_status=VerificationStatus.PENDING)
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="101", subject_requirement="物理")
        AdmissionUnitMajor.objects.create(
            unit=unit,
            major_code="501",
            major_name="疑似专业",
            quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT,
            review_status=AdmissionUnitMajor.ReviewStatus.PENDING,
        )
        CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_id="1001",
            school_name="暂无章程大学",
            status=CharterCoverage.Status.NO_INFO,
        )
        CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_id="1002",
            school_name="分校区大学",
            status=CharterCoverage.Status.NO_INFO,
            error_message="分校区引用主校章程：分校区大学 参考 主校大学 2026 招生章程",
        )

        response = self.client.get(reverse("data_todo"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "数据待办")
        self.assertContains(response, "补章程缺口")
        self.assertContains(response, "补录取结果缺口")
        self.assertContains(response, "复核 OCR 疑似专业")
        self.assertContains(response, "院校证据源不足")
        self.assertContains(response, "暂无章程院校")
        self.assertContains(response, "分校区引用主校章程")
        self.assertContains(response, "quality_status=ocr_suspect")
        self.assertContains(response, "gap=missing_charter")
        self.assertContains(response, "status=no_info")
        self.assertContains(response, "q=引用主校章程")

    def test_audit_data_todo_command_outputs_counts_and_urls(self):
        College.objects.create(name="命令待办大学", verification_status=VerificationStatus.PENDING)
        out = StringIO()

        call_command("audit_data_todo", stdout=out)

        output = out.getvalue()
        self.assertIn("2026 数据待办", output)
        self.assertIn("待处理合计", output)
        self.assertIn("/completeness/?year=2026&result_year=2025&gap=missing_charter", output)
        self.assertIn("/colleges/verification-issues/?status=pending", output)
