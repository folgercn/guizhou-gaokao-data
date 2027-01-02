import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from admissions.models import (
    AdmissionBatch,
    AdmissionResult,
    AdmissionUnit,
    AdmissionUnitMajor,
    CharterCoverage,
    CharterFact,
    College,
    EnrollmentPlan,
    Major,
    ScoreSegment,
    Source,
    SourceDocument,
    VerificationStatus,
)


class StudentPortalViewTests(TestCase):
    def setUp(self):
        self.source = Source.objects.create(
            title="贵州省招生考试院",
            source_type=Source.SourceType.ADMISSION_RESULT,
            url="https://example.test/source",
        )
        self.doc = SourceDocument.objects.create(
            source=self.source,
            title="2026投档线",
            url="https://example.test/2026.pdf",
        )
        self.public_college = College.objects.create(
            name="贵州测试大学",
            province="贵州",
            city="贵阳",
            ownership=College.Ownership.PUBLIC,
            is_211=True,
            is_double_first_class=True,
        )
        self.private_college = College.objects.create(
            name="民办测试学院",
            province="四川",
            city="成都",
            ownership=College.Ownership.PRIVATE,
        )
        self.batch_2026 = AdmissionBatch.objects.create(
            year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批"
        )
        self.batch_2025 = AdmissionBatch.objects.create(
            year=2025, province="贵州", category="普通类", track="physics", batch_name="本科批"
        )
        self.unit_2026 = AdmissionUnit.objects.create(
            batch=self.batch_2026, college=self.public_college, group_code="0101"
        )
        self.unit_2025 = AdmissionUnit.objects.create(
            batch=self.batch_2025, college=self.public_college, group_code="0101"
        )
        self.unit_private_2026 = AdmissionUnit.objects.create(
            batch=self.batch_2026, college=self.private_college, group_code="0201"
        )
        self.major_2026 = AdmissionUnitMajor.objects.create(
            unit=self.unit_2026, major_code="501", major_name="计算机科学与技术"
        )
        self.major_special_2026 = AdmissionUnitMajor.objects.create(
            unit=self.unit_2026, major_code="502", major_name="软件工程"
        )
        self.major_2025 = AdmissionUnitMajor.objects.create(
            unit=self.unit_2025, major_code="501", major_name="计算机科学与技术"
        )
        self.major_private_2026 = AdmissionUnitMajor.objects.create(
            unit=self.unit_private_2026, major_code="503", major_name="电子信息工程"
        )

        ScoreSegment.objects.create(
            year=2026, province="贵州", track="physics", score=581, segment_count=200, cumulative_count=14500
        )
        ScoreSegment.objects.create(
            year=2026, province="贵州", track="physics", score=580, segment_count=500, cumulative_count=15000
        )

        # 稳一稳 (95%..115% of 15000 = 14250..17250)
        AdmissionResult.objects.create(
            year=2026,
            batch=self.batch_2026,
            college=self.public_college,
            unit=self.unit_2026,
            unit_major=self.major_2026,
            min_score=580,
            min_rank=15200,
            plan_count=10,
            admitted_count=10,
            notes="投档；招考类型：一般统考生；序号：1",
            source_document=self.doc,
        )
        # 2025 对照
        AdmissionResult.objects.create(
            year=2025,
            batch=self.batch_2025,
            college=self.public_college,
            unit=self.unit_2025,
            unit_major=self.major_2025,
            min_score=572,
            min_rank=16000,
            notes="投档；招考类型：一般统考生；序号：1",
        )
        # 冲一冲 (70%..95% = 10500..14250)，国家专项
        AdmissionResult.objects.create(
            year=2026,
            batch=self.batch_2026,
            college=self.public_college,
            unit=self.unit_2026,
            unit_major=self.major_special_2026,
            min_score=595,
            min_rank=12000,
            notes="投档；招考类型：国家专项计划；序号：2",
        )
        # 保一保 (17251..22500)，民办
        AdmissionResult.objects.create(
            year=2026,
            batch=self.batch_2026,
            college=self.private_college,
            unit=self.unit_private_2026,
            unit_major=self.major_private_2026,
            min_score=555,
            min_rank=19500,
            notes="投档；招考类型：一般统考生；序号：3",
        )

        EnrollmentPlan.objects.create(
            year=2026,
            batch=self.batch_2026,
            unit=self.unit_2026,
            unit_major=self.major_2026,
            plan_count=10,
        )
        charter = CharterCoverage.objects.create(
            source=self.source,
            year=2026,
            school_name=self.public_college.name,
            school_id="1001",
            status=CharterCoverage.Status.FETCHED,
            source_document=self.doc,
        )
        CharterFact.objects.create(
            charter=charter,
            college=self.public_college,
            source_document=self.doc,
            fact_type=CharterFact.FactType.BODY_LIMIT,
            keyword="色盲",
            snippet="色盲考生限报医学、美术类专业",
        )
        Major.objects.create(
            code="080901",
            name="计算机科学与技术",
            education_level=Major.EducationLevel.UNDERGRADUATE,
            discipline="工学",
            category="计算机类",
        )

    def test_public_pages_accessible_without_login_and_hide_ops_jargon(self):
        public_urls = [
            reverse("home"),
            reverse("admission_result_list"),
            reverse("score_segment_list"),
            reverse("college_list"),
            reverse("college_detail", args=[self.public_college.id]),
            reverse("enrollment_plan_list"),
            reverse("charter_fact_list"),
            reverse("major_catalog_list"),
        ]
        for url in public_urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, f"Expected 200 for {url}")
            self.assertContains(response, "viewport-fit=cover")
            self.assertContains(response, 'name="format-detection" content="telephone=no"')
            self.assertContains(response, 'class="mobile-tabbar"')
            self.assertNotContains(response, 'class="nav-right"')
            for label in (
                "按分查校",
                "历年投档",
                "一分一段",
                "找大学",
                "章程避坑",
                "招生计划",
                "AI / MCP",
            ):
                self.assertContains(response, label)
            self.assertContains(response, 'class="footer-icon-link"')
            self.assertContains(
                response,
                'href="https://github.com/folgercn/guizhou-gaokao-data" target="_blank" rel="noopener noreferrer"',
            )
            self.assertContains(response, 'aria-label="访问 GitHub 开源仓库"')
            self.assertContains(response, 'href="mailto:folgercn@qq.com"')
            self.assertContains(response, "folgercn@qq.com")
            if url != reverse("home"):
                self.assertContains(response, 'class="mobile-card-list"')
            self.assertNotContains(response, "OCR复核")
            self.assertNotContains(response, "污染单元")
            self.assertNotContains(response, "证据字段覆盖")

    def test_ops_pages_still_require_login(self):
        ops_urls = [
            reverse("dashboard"),
            reverse("data_todo"),
            reverse("crawl_logs"),
            reverse("source_list"),
        ]
        for url in ops_urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, f"Expected 302 redirect for {url}")
            self.assertIn("/accounts/login/", response["Location"])

    def test_home_score_query_matches_tiers_filters_and_prev_year_comparison(self):
        response = self.client.get(
            reverse("home"),
            {"track": "physics", "score": "580", "batch": "本科批"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="mobile-card-list"')
        # Ensure batch dropdown has no duplicate options from AdmissionResult Meta.ordering
        self.assertEqual(response.content.decode("utf-8").count('<option value="本科批"'), 1)
        self.assertContains(response, "15000")
        self.assertContains(response, "14501–15000")
        self.assertContains(response, "贵州测试大学")
        self.assertContains(response, "计算机科学与技术")
        self.assertContains(response, "572 分 / 第 16000 名")
        self.assertContains(response, "涨 800 位")
        self.assertContains(response, "民办测试学院")
        # Default enroll_type=general excludes 国家专项计划
        self.assertNotContains(response, "软件工程")

        public_only = self.client.get(
            reverse("home"),
            {"track": "physics", "score": "580", "batch": "本科批", "ownership": "public", "tag": "211"},
        )
        self.assertEqual(public_only.status_code, 200)
        self.assertContains(public_only, "贵州测试大学")
        self.assertNotContains(public_only, "民办测试学院")

        all_enroll = self.client.get(
            reverse("home"),
            {"track": "physics", "score": "580", "batch": "本科批", "enroll_type": "all", "tier": "chong"},
        )
        self.assertEqual(all_enroll.status_code, 200)
        self.assertContains(all_enroll, "软件工程")
        self.assertNotContains(all_enroll, "民办测试学院")

    def test_home_rank_query_resolves_approx_score(self):
        response = self.client.get(
            reverse("home"),
            {"track": "physics", "rank": "15000"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "15000 名")
        self.assertContains(response, "约对应 580 分")
        self.assertContains(response, "贵州测试大学")

    def test_public_pages_exclude_rejected_colleges_and_clean_noisy_batches_and_ordering(self):
        # 1. Rejected / blank colleges excluded from /colleges/ and /
        College.objects.create(name="", verification_status=VerificationStatus.REJECTED)
        College.objects.create(name="0元/年；办学地点：滨海校区]", verification_status=VerificationStatus.REJECTED)

        colleges_resp = self.client.get(reverse("college_list"))
        self.assertEqual(colleges_resp.status_code, 200)
        self.assertNotContains(colleges_resp, "0元/年；办学地点：滨海校区]")
        # Flagship (211/双一流) comes before regular private college
        html = colleges_resp.content.decode("utf-8")
        self.assertLess(html.index("贵州测试大学"), html.index("民办测试学院"))

        # 2. AdmissionResult orders NULL min_rank AFTER real ranked rows
        AdmissionResult.objects.create(
            year=2026,
            batch=self.batch_2026,
            college=self.private_college,
            unit=self.unit_private_2026,
            unit_major=self.major_private_2026,
            min_score=None,
            min_rank=None,
            plan_count=2,
            admitted_count=0,
            notes="无投档",
        )
        ar_resp = self.client.get(reverse("admission_result_list"), {"year": "2026"})
        self.assertEqual(ar_resp.status_code, 200)
        ar_html = ar_resp.content.decode("utf-8")
        self.assertLess(ar_html.index("15200"), ar_html.index("无投档"))

        # 3. EnrollmentPlan normalizes dirty OCR batch_name and hides ocr_suspect rows from anonymous users
        dirty_batch = AdmissionBatch.objects.create(
            year=2026,
            province="贵州",
            category="普通类",
            track="history",
            batch_name="[师范类；包含思想政治教育、马克本科提前批A段",
        )
        dirty_unit = AdmissionUnit.objects.create(
            batch=dirty_batch, college=self.public_college, group_code="0777"
        )
        ok_major = AdmissionUnitMajor.objects.create(
            unit=dirty_unit,
            major_code="101",
            major_name="汉语言文学",
            quality_status=AdmissionUnitMajor.QualityStatus.OK,
        )
        suspect_major = AdmissionUnitMajor.objects.create(
            unit=dirty_unit,
            major_code="102",
            major_name="坏OCR噪声专业",
            quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT,
        )
        EnrollmentPlan.objects.create(
            year=2026, batch=dirty_batch, unit=dirty_unit, unit_major=ok_major, plan_count=3
        )
        EnrollmentPlan.objects.create(
            year=2026, batch=dirty_batch, unit=dirty_unit, unit_major=suspect_major, plan_count=1
        )
        ep_resp = self.client.get(reverse("enrollment_plan_list"), {"year": "2026"})
        self.assertEqual(ep_resp.status_code, 200)
        self.assertNotContains(ep_resp, "[师范类；包含思想政治教育、马克本科提前批A段")
        self.assertContains(ep_resp, "本科提前批A段")
        self.assertNotContains(ep_resp, "坏OCR噪声专业")

        # 4. Major catalog puts undergraduate before secondary_vocational
        Major.objects.create(
            code="100101",
            name="中职测试专业",
            education_level=Major.EducationLevel.SECONDARY_VOCATIONAL,
            discipline="农林牧渔",
        )
        majors_resp = self.client.get(reverse("major_catalog_list"))
        self.assertEqual(majors_resp.status_code, 200)
        m_html = majors_resp.content.decode("utf-8")
        self.assertLess(m_html.index("计算机科学与技术"), m_html.index("中职测试专业"))

    def test_mobile_main_nav_wraps_without_horizontal_clipping(self):
        css = (Path(settings.BASE_DIR) / "static" / "css" / "app.css").read_text(encoding="utf-8")
        media_match = re.search(
            r"@media\s*\(max-width:\s*800px\)\s*\{(.*?)\n\}",
            css,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(media_match)
        mobile_block = media_match.group(1)
        nav_match = re.search(r"\.main-nav\s*\{([^}]*)\}", mobile_block, flags=re.DOTALL)
        self.assertIsNotNone(nav_match)
        nav_rules = nav_match.group(1)
        self.assertIn("flex-wrap: wrap;", nav_rules)
        self.assertNotIn("flex-wrap: nowrap;", nav_rules)
        self.assertNotIn("overflow-x: auto;", nav_rules)

    @override_settings(BAIDU_TONGJI_SITE_ID="")
    def test_baidu_tongji_disabled_when_site_id_empty_and_sets_referrer_policy(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertNotContains(response, "hm.baidu.com/hm.js")

    @override_settings(BAIDU_TONGJI_SITE_ID="0123456789abcdef0123456789abcdef")
    def test_baidu_tongji_injected_on_public_pages_only(self):
        expected_src = "https://hm.baidu.com/hm.js?0123456789abcdef0123456789abcdef"
        public_urls = [
            reverse("home"),
            reverse("admission_result_list"),
            reverse("college_list"),
            reverse("mcp_guide"),
        ]
        for url in public_urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, f"Expected 200 for {url}")
            html = response.content.decode("utf-8")
            head_match = re.search(r"<head>(.*?)</head>", html, flags=re.DOTALL)
            self.assertIsNotNone(head_match, f"Missing <head> in {url}")
            head_html = head_match.group(1)
            self.assertIn(expected_src, head_html)
            self.assertIn("hm.async = true;", head_html)

        user = get_user_model().objects.create_user(username="ops-analytics", password="secret")
        self.client.force_login(user)
        for url in (reverse("dashboard"), reverse("data_todo")):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, f"Expected 200 for {url}")
            self.assertNotContains(response, "hm.baidu.com/hm.js")

    @override_settings(BAIDU_TONGJI_SITE_ID='";alert(1)//')
    def test_baidu_tongji_rejects_invalid_site_id(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "hm.baidu.com/hm.js")
        self.assertNotContains(response, "alert(1)")


class DisclaimerViewsTest(TestCase):
    def test_disclaimer_page_renders_all_clauses_without_blocking_modal(self):
        from admissions.view_parts.disclaimer import DISCLAIMER_VERSION

        response = self.client.get(reverse("disclaimer"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")

        self.assertIn(f"版本 {DISCLAIMER_VERSION}", html)
        self.assertIn("免责声明与使用须知", html)
        self.assertNotIn('id="disclaimerOverlay"', html)
        self.assertNotIn('id="disclaimerExitScreen"', html)
        self.assertNotIn("每次新打开浏览器均需阅读并同意后方可进入", html)
        self.assertNotIn("hl-pill", html)

        expected_snippets = [
            "非官方属性声明",
            "历史数据局限性",
            "无咨询指导 · 无录取保证",
            "强制官方核验义务",
            "隐私保护提醒",
            "独立决策与责任豁免",
            "https://zsksy.guizhou.gov.cn/",
            "https://gaokao.chsi.com.cn/",
        ]
        for snippet in expected_snippets:
            self.assertIn(snippet, html)

    def test_public_pages_mount_disclaimer_modal_and_footer_link(self):
        from admissions.view_parts.disclaimer import DISCLAIMER_VERSION

        for url_name in ("home", "admission_result_list", "mcp_guide", "login"):
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200, url_name)
            html = response.content.decode("utf-8")
            self.assertIn('id="disclaimerOverlay"', html, url_name)
            self.assertIn(f'data-disclaimer-version="{DISCLAIMER_VERSION}"', html, url_name)
            self.assertIn('id="disclaimerExitScreen"', html, url_name)
            self.assertIn('role="dialog"', html, url_name)
            self.assertIn('aria-labelledby="disclaimerExitTitle"', html, url_name)
            self.assertIn("disclaimer.js?v=", html, url_name)
            self.assertIn("app.css?v=", html, url_name)
            self.assertIn("gzgk_disclaimer_accepted_v", html, url_name)
            self.assertIn("<noscript>", html, url_name)
            self.assertIn(f'href="{reverse("disclaimer")}"', html, url_name)
            self.assertIn("不同意并退出", html, url_name)
            self.assertIn("同意并继续访问", html, url_name)
            self.assertNotIn("每次新打开浏览器均需阅读并同意后方可进入", html, url_name)
            self.assertNotIn("hl-pill", html, url_name)

    def test_disclaimer_version_context_processor_keeps_single_source_of_truth(self):
        from unittest.mock import patch

        with patch("admissions.context_processors.DISCLAIMER_VERSION", "2099-99"):
            for url_name in ("home", "disclaimer"):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200, url_name)
                html = response.content.decode("utf-8")
                self.assertIn("版本 2099-99", html, url_name)
                if url_name == "home":
                    self.assertIn('data-disclaimer-version="2099-99"', html)
                    self.assertIn('=== "2099\\u002D99"', html)

    def test_disclaimer_assets_visual_constraints_and_behavior(self):
        js = (Path(settings.BASE_DIR) / "static" / "js" / "disclaimer.js").read_text(encoding="utf-8")
        css = (Path(settings.BASE_DIR) / "static" / "css" / "app.css").read_text(encoding="utf-8")

        self.assertIn("sessionStorage", js)
        self.assertIn("gzgk_disclaimer_accepted_v", js)
        self.assertIn("Escape", js)
        self.assertIn("Tab", js)
        self.assertIn("pageshow", js)
        self.assertIn("preventDefault", js)
        self.assertIn("inert", js)
        self.assertIn("aria-hidden", js)

        self.assertIn("html.disclaimer-accepted .disclaimer-overlay", css)
        self.assertIn("html.disclaimer-pending", css)
        self.assertIn(".disclaimer-overlay", css)
        self.assertIn(".disclaimer-exit-screen", css)
        self.assertIn(".disclaimer-item-num", css)
        self.assertIn(".disclaimer-hl-red", css)
        self.assertNotIn("hl-pill", css)

        # 确保弹窗头部、引导语、编号与底部勾选框均未使用红色背景
        for selector in (
            r"\.disclaimer-header,\s*\.disclaimer-page-header\s*\{[^}]*\}",
            r"\.disclaimer-lead\s*\{[^}]*\}",
            r"\.disclaimer-item-num\s*\{[^}]*\}",
            r"\.disclaimer-consent-label\s*\{[^}]*\}",
        ):
            match = re.search(selector, css, flags=re.DOTALL)
            self.assertIsNotNone(match, selector)
            block = match.group(0)
            self.assertNotIn("#dc2626", block, selector)
            self.assertNotIn("#b91c1c", block, selector)
            self.assertNotIn("#fef2f2", block, selector)
            self.assertNotIn("#fee2e2", block, selector)
