from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from admissions.models import AdmissionPlanOcrRow, Source, SourceDocument
from admissions.services.ppocr_remote import page_image_path


class PpocrReviewViewTests(TestCase):
    def test_review_page_renders_image_and_updates_row(self):
        user = get_user_model().objects.create_user(username="reviewer", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf")
        image_path = page_image_path(document, 20)
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(b"\x89PNG\r\n\x1a\n")
        row = AdmissionPlanOcrRow.objects.create(
            source_document=document,
            page_no=20,
            row_order=1,
            row_type=AdmissionPlanOcrRow.RowType.MAJOR,
            raw_line_text="101法学不限1不限45000",
            major_code="101",
            major_name="法学",
            subject_requirement="不限",
            plan_count=1,
            language_limit="不限",
            study_years="4",
            tuition=5000,
        )
        AdmissionPlanOcrRow.objects.create(
            source_document=document,
            page_no=20,
            row_order=2,
            row_type=AdmissionPlanOcrRow.RowType.UNKNOWN,
            raw_line_text="乱码",
            review_status=AdmissionPlanOcrRow.ReviewStatus.MANUAL_REVIEW,
        )

        response = self.client.get(reverse("ppocr_plan_review"), {"document_id": document.id, "page_no": 20, "issue_only": "1"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "OCR 复核")
        self.assertContains(response, "乱码")
        self.assertNotContains(response, "101法学不限1不限45000")
        self.assertContains(response, reverse("ppocr_plan_page_image", args=[document.id, 20]))

        image_response = self.client.get(reverse("ppocr_plan_page_image", args=[document.id, 20]))

        self.assertEqual(image_response.status_code, 200)
        self.assertEqual(image_response["Content-Type"], "image/png")

        post = self.client.post(
            f"{reverse('ppocr_plan_review')}?document_id={document.id}&page_no=20",
            {
                "row_id": row.id,
                "row_type": AdmissionPlanOcrRow.RowType.MAJOR,
                "review_status": AdmissionPlanOcrRow.ReviewStatus.OK,
                "issue_reason": "",
                "college_code": "0001",
                "college_name": "测试大学",
                "major_code": "101",
                "major_name": "法学类",
                "subject_requirement": "不限",
                "plan_count": "2",
                "language_limit": "不限",
                "study_years": "4",
                "tuition": "5200",
                "notes": "已核验",
            },
        )

        self.assertEqual(post.status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.college_code, "0001")
        self.assertEqual(row.major_name, "法学类")
        self.assertEqual(row.plan_count, 2)
        self.assertEqual(row.tuition, 5200)
        self.assertTrue(row.reviewed)
