from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class DashboardViewTests(TestCase):
    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_dashboard_and_logs_render_for_logged_in_user(self):
        user = get_user_model().objects.create_user(username="father", password="secret")
        self.client.force_login(user)

        dashboard = self.client.get(reverse("dashboard"))
        logs = self.client.get(reverse("crawl_logs"))

        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, "数据完整性概览")
        self.assertEqual(logs.status_code, 200)
        self.assertContains(logs, "采集日志")
