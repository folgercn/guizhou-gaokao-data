from django.db import IntegrityError
from django.test import TestCase

from admissions.models import AdmissionBatch, AdmissionUnit, College, ExamTrack, ScoreSegment


class AdmissionModelTests(TestCase):
    def test_admission_unit_unique_inside_batch_college_group(self):
        college = College.objects.create(name="测试大学", code="10001")
        batch = AdmissionBatch.objects.create(track=ExamTrack.PHYSICS, batch_name="本科批")
        AdmissionUnit.objects.create(college=college, batch=batch, group_code="001")

        with self.assertRaises(IntegrityError):
            AdmissionUnit.objects.create(college=college, batch=batch, group_code="001")

    def test_score_segment_unique_by_year_track_score(self):
        ScoreSegment.objects.create(
            year=2026,
            track=ExamTrack.HISTORY,
            score=600,
            segment_count=10,
            cumulative_count=1000,
        )

        with self.assertRaises(IntegrityError):
            ScoreSegment.objects.create(
                year=2026,
                track=ExamTrack.HISTORY,
                score=600,
                segment_count=11,
                cumulative_count=1001,
            )
