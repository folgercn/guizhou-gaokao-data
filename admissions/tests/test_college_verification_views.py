from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from admissions.models import AdmissionBatch, AdmissionUnit, College, CollegeVerificationEvidence


class CollegeVerificationIssueViewTests(TestCase):
    def test_college_verification_issue_list_shows_reasons_and_candidates(self):
        user = get_user_model().objects.create_user(username="college-issue-reader", password="secret")
        self.client.force_login(user)
        pending = College.objects.create(name="中国地质大学", verification_status="pending")
        candidate = College.objects.create(name="中国地质大学(北京)", verification_status="verified")
        conflict = College.objects.create(name="冲突大学", verification_status="needs_review")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        AdmissionUnit.objects.create(batch=batch, college=pending, group_code="0001")
        CollegeVerificationEvidence.objects.create(
            college=conflict,
            field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
            field_value="贵州省教育厅",
            source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
        )
        CollegeVerificationEvidence.objects.create(
            college=conflict,
            field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
            field_value="教育部",
            source_kind=CollegeVerificationEvidence.SourceKind.CHSI_COLLEGE,
        )
        CollegeVerificationEvidence.objects.create(
            college=conflict,
            field_name=CollegeVerificationEvidence.FieldName.NAME,
            field_value=conflict.name,
            source_kind=CollegeVerificationEvidence.SourceKind.CHSI_CHARTER,
        )

        response = self.client.get(reverse("college_verification_issue_list"), {"status": "pending", "reason": "证据源不足"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "院校核验问题")
        self.assertContains(response, pending.name)
        self.assertContains(response, candidate.name)
        self.assertContains(response, "证据源不足")
        self.assertContains(response, "2026: 1")
        self.assertNotContains(response, conflict.name)

        conflict_response = self.client.get(reverse("college_verification_issue_list"), {"reason": "字段冲突"})

        self.assertEqual(conflict_response.status_code, 200)
        self.assertContains(conflict_response, conflict.name)
        self.assertContains(conflict_response, "主管部门")
