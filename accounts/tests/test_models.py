from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase

from accounts.models import Family, FamilyMembership, StudentProfile


class FamilyModelTests(TestCase):
    def test_membership_is_unique_per_family_and_user(self):
        user = get_user_model().objects.create_user(username="father", password="x")
        family = Family.objects.create(name="付哥家庭", owner=user)
        FamilyMembership.objects.create(family=family, user=user, role=FamilyMembership.Role.OWNER)

        with self.assertRaises(IntegrityError):
            FamilyMembership.objects.create(family=family, user=user, role=FamilyMembership.Role.MEMBER)

    def test_student_defaults_to_guizhou_2027_common_track(self):
        user = get_user_model().objects.create_user(username="father", password="x")
        family = Family.objects.create(name="付哥家庭", owner=user)
        student = StudentProfile.objects.create(family=family, name="学生")

        self.assertEqual(student.exam_year, 2027)
        self.assertEqual(student.province, "贵州")
        self.assertEqual(student.track, StudentProfile.Track.PHYSICS)
