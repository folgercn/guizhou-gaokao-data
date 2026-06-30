from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from admissions.models import ScoreSegment, Source, SourceDocument


class ScoreSegmentViewTests(TestCase):
    def test_score_segment_list_filters_and_keeps_pagination_params(self):
        user = get_user_model().objects.create_user(username="score-reader", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="一分一段", source_type=Source.SourceType.SCORE_SEGMENT, url="https://example.test/score")
        document = SourceDocument.objects.create(source=source, title="2026一分一段", url="https://example.test/score.pdf")
        for index in range(81):
            ScoreSegment.objects.create(
                year=2026,
                province="贵州",
                track="physics",
                score=700 - index,
                segment_count=10,
                cumulative_count=(index + 1) * 10,
                source_document=document,
            )
        ScoreSegment.objects.create(year=2026, province="贵州", track="history", score=650, segment_count=8, cumulative_count=8)

        response = self.client.get(
            reverse("score_segment_list"),
            {"year": "2026", "track": "physics", "score_min": "620", "score_max": "700"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "一分一段")
        self.assertContains(response, "普通类-首选物理")
        self.assertContains(response, "700")
        self.assertContains(response, "原文")
        self.assertContains(response, "page=2")
        self.assertContains(response, "track=physics")
        self.assertContains(response, "score_min=620")
        self.assertContains(response, "score_max=700")
        self.assertNotContains(response, "<td>普通类-首选历史</td>", html=True)
