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

    def test_score_segment_list_defaults_latest_year_and_keeps_zero_filter(self):
        user = get_user_model().objects.create_user(username="score-reader-2025", password="secret")
        self.client.force_login(user)
        ScoreSegment.objects.create(year=2025, province="贵州", track="physics", score=683, segment_count=52, cumulative_count=52, cumulative_ratio=None)
        ScoreSegment.objects.create(year=2026, province="贵州", track="physics", score=0, segment_count=10, cumulative_count=220000, cumulative_ratio=100.0)

        resp_default = self.client.get(reverse("score_segment_list"), {"score_min": "0"})
        self.assertEqual(resp_default.status_code, 200)
        self.assertContains(resp_default, 'value="2026" selected')
        self.assertContains(resp_default, 'value="0"')

        resp_2025 = self.client.get(reverse("score_segment_list"), {"year": "2025"})
        self.assertEqual(resp_2025.status_code, 200)
        self.assertContains(resp_2025, "683")
        self.assertContains(resp_2025, "<td>-</td>", html=True)
