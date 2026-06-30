from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from admissions.models import AdmissionBatch, AdmissionUnit, AdmissionUnitMajor, CharterCoverage, CharterFact, College, CollegeMajorMetric, CollegeRank, CollegeVerificationEvidence, Source, SourceDocument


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
        self.assertContains(dashboard, "数据缺口")
        self.assertContains(dashboard, "缺章程")
        self.assertContains(dashboard, "缺录取")
        self.assertContains(dashboard, "招生计划")
        self.assertContains(dashboard, "专业目录")
        self.assertContains(dashboard, "录取结果")
        self.assertContains(dashboard, "一分一段")
        self.assertContains(dashboard, "章程事实")
        self.assertContains(dashboard, "调剂事实")
        self.assertContains(dashboard, "转专业")
        self.assertContains(dashboard, "中外合作")
        self.assertContains(dashboard, "OCR疑似")
        self.assertContains(dashboard, "未关联目录")
        self.assertContains(dashboard, "人工复核")
        self.assertContains(dashboard, "待复核")
        self.assertContains(dashboard, "待复核问题")
        self.assertContains(dashboard, "已确认")
        self.assertContains(dashboard, "已修正")
        self.assertContains(dashboard, "已忽略")
        self.assertContains(dashboard, "review_status=pending")
        self.assertContains(dashboard, "issue_only=1")
        self.assertContains(dashboard, "院校已核验")
        self.assertContains(dashboard, "院校需复核")
        self.assertContains(dashboard, "院校待核验")
        self.assertContains(dashboard, "院校核验问题")
        self.assertContains(dashboard, "院校已废弃")
        self.assertContains(dashboard, "污染专业组")
        self.assertContains(dashboard, "2026污染专业组")
        self.assertContains(dashboard, "status=no_info")
        self.assertContains(dashboard, "status=failed")
        self.assertEqual(logs.status_code, 200)
        self.assertContains(logs, "采集日志")

    def test_plan_major_quality_page_renders_for_logged_in_user(self):
        user = get_user_model().objects.create_user(username="planner", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="招生计划", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        text_path = settings.DATA_DIR / "extracted" / "tests" / "view_plan_context.txt"
        text_path.parent.mkdir(parents=True, exist_ok=True)
        text_path.write_text(
            "0001候选大学101法学不限1不限45000\n"
            "0001测试大学102少数民族预科不限1不限45000\n",
            encoding="utf-8",
        )
        document = SourceDocument.objects.create(
            source=source,
            title="2026计划",
            url="https://example.test/plan.pdf",
            metadata={"admission_plan_text": {"text_path": "extracted/tests/view_plan_context.txt"}},
        )
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        physics_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        physics_unit = AdmissionUnit.objects.create(batch=physics_batch, college=college, group_code="0002")
        major_row = AdmissionUnitMajor.objects.create(
            unit=unit,
            major_code="102",
            major_name="少数民族预科",
            special_type=AdmissionUnitMajor.SpecialType.PREPARATORY,
            quality_status=AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW,
            source_document=document,
        )
        AdmissionUnitMajor.objects.create(
            unit=physics_unit,
            major_code="201",
            major_name="物理测试专业",
            quality_status=AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW,
            source_document=document,
        )
        ok_row = AdmissionUnitMajor.objects.create(
            unit=unit,
            major_code="103",
            major_name="正常专业",
            quality_status=AdmissionUnitMajor.QualityStatus.OK,
            source_document=document,
        )

        response = self.client.get(reverse("plan_major_list"), {"quality_status": "manual_review", "track": "history"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "招生计划质量")
        self.assertContains(response, "普通类-首选历史")
        self.assertContains(response, "少数民族预科")
        self.assertNotContains(response, "物理测试专业")
        self.assertContains(response, "需人工复核")
        self.assertContains(response, "预科")
        self.assertContains(response, "问题原因")
        self.assertContains(response, "复核线索")
        self.assertContains(response, "原文片段")
        self.assertContains(response, "未关联目录")
        self.assertContains(response, "L2:")
        self.assertContains(response, "测试大学102少数民族预科")
        self.assertContains(response, "原文")
        self.assertContains(response, reverse("plan_major_detail", args=[major_row.id]))

        detail_response = self.client.get(reverse("plan_major_detail", args=[major_row.id]))

        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, "计划专业复核")
        self.assertContains(detail_response, "少数民族预科")
        self.assertContains(detail_response, "专业组")
        self.assertContains(detail_response, "0001")
        self.assertContains(detail_response, "复核状态")
        self.assertContains(detail_response, "复核记录")
        self.assertContains(detail_response, "未关联目录")
        self.assertContains(detail_response, "原文定位")
        self.assertContains(detail_response, "L2:")
        self.assertContains(detail_response, "打开原文")

        post_response = self.client.post(
            reverse("plan_major_detail", args=[major_row.id]),
            {"review_status": AdmissionUnitMajor.ReviewStatus.CONFIRMED, "review_note": "已对照原文"},
        )

        self.assertEqual(post_response.status_code, 302)
        major_row.refresh_from_db()
        self.assertEqual(major_row.review_status, AdmissionUnitMajor.ReviewStatus.CONFIRMED)
        self.assertEqual(major_row.review_note, "已对照原文")
        self.assertEqual(major_row.reviewed_by, user)
        self.assertIsNotNone(major_row.reviewed_at)

        confirmed_response = self.client.get(reverse("plan_major_list"), {"review_status": "confirmed", "track": "history"})

        self.assertEqual(confirmed_response.status_code, 200)
        self.assertContains(confirmed_response, "已确认")
        self.assertContains(confirmed_response, "少数民族预科")
        self.assertNotContains(confirmed_response, "物理测试专业")

        issue_only_response = self.client.get(reverse("plan_major_list"), {"issue_only": "1", "track": "history"})

        self.assertEqual(issue_only_response.status_code, 200)
        self.assertContains(issue_only_response, "只看质量问题")
        self.assertContains(issue_only_response, "少数民族预科")
        self.assertNotContains(issue_only_response, ok_row.major_name)

        reason_response = self.client.get(reverse("plan_major_list"), {"issue_reason": "preparatory", "track": "history"})

        self.assertEqual(reason_response.status_code, 200)
        self.assertContains(reason_response, "少数民族预科")
        self.assertContains(reason_response, "预科")
        self.assertNotContains(reason_response, "物理测试专业")

    def test_plan_major_pagination_preserves_filters(self):
        user = get_user_model().objects.create_user(username="pager", password="secret")
        self.client.force_login(user)
        college = College.objects.create(name="分页测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        rows = [
            AdmissionUnitMajor(
                unit=unit,
                major_code=f"{index:03d}",
                major_name=f"测试专业{index:03d}",
                quality_status=AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW,
            )
            for index in range(51)
        ]
        AdmissionUnitMajor.objects.bulk_create(rows)

        response = self.client.get(
            reverse("plan_major_list"),
            {
                "q": "测试",
                "quality_status": AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW,
                "review_status": AdmissionUnitMajor.ReviewStatus.PENDING,
                "track": "history",
                "issue_only": "1",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "page=2")
        self.assertContains(response, "q=%E6%B5%8B%E8%AF%95")
        self.assertContains(response, "quality_status=manual_review")
        self.assertContains(response, "review_status=pending")
        self.assertContains(response, "track=history")
        self.assertContains(response, "issue_only=1")

    def test_rejected_admission_unit_page_renders_polluted_units(self):
        user = get_user_model().objects.create_user(username="pollution", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="招生计划", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        text_path = settings.DATA_DIR / "extracted" / "tests" / "rejected_unit_context.txt"
        text_path.parent.mkdir(parents=True, exist_ok=True)
        text_path.write_text("0001候选大学101法学不限1不限45000\n0003弱候选大学（贵州贵阳）\n", encoding="utf-8")
        document = SourceDocument.objects.create(
            source=source,
            title="2026计划",
            url="https://example.test/plan.pdf",
            metadata={"admission_plan_text": {"text_path": "extracted/tests/rejected_unit_context.txt"}},
        )
        college = College.objects.create(name="", verification_status="rejected")
        candidate = College.objects.create(name="候选大学")
        same_code_candidate = College.objects.create(name="跨科同代码大学")
        College.objects.create(name="弱候选大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        physics_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001", source_document=document)
        AdmissionUnit.objects.create(batch=batch, college=candidate, group_code="0001", source_document=document)
        AdmissionUnit.objects.create(batch=physics_batch, college=same_code_candidate, group_code="0001", source_document=document)
        physics_unit = AdmissionUnit.objects.create(batch=physics_batch, college=college, group_code="0002", source_document=document)
        AdmissionUnitMajor.objects.create(unit=unit, major_code="101", major_name="法学")
        AdmissionUnitMajor.objects.create(unit=physics_unit, major_code="501", major_name="物理专业")

        response = self.client.get(reverse("rejected_admission_unit_list"), {"year": "2026", "track": "history"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "污染招生单元")
        self.assertContains(response, "有候选 1")
        self.assertContains(response, "0001")
        self.assertContains(response, "候选大学")
        self.assertContains(response, "同代码院校")
        self.assertContains(response, "跨科同代码大学")
        self.assertContains(response, "弱候选大学")
        self.assertContains(response, "可自动修复")
        self.assertContains(response, "法学")
        self.assertContains(response, "原文片段")
        self.assertContains(response, "原文")
        self.assertNotContains(response, "物理专业")

        manual_response = self.client.get(reverse("rejected_admission_unit_list"), {"year": "2026", "track": "history", "triage": "safe"})

        self.assertEqual(manual_response.status_code, 200)
        self.assertContains(manual_response, "可自动修复")
        self.assertContains(manual_response, "候选大学")

    def test_college_list_filters_by_evidence_source_count(self):
        user = get_user_model().objects.create_user(username="college", password="secret")
        self.client.force_login(user)
        no_evidence = College.objects.create(name="无证据大学", verification_status="pending")
        with_evidence = College.objects.create(name="单证据大学", verification_status="pending")
        CollegeVerificationEvidence.objects.create(college=with_evidence, field_name="name", field_value="单证据大学", source_kind="moe_list")

        response = self.client.get(reverse("college_list"), {"status": "pending", "evidence": "none"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "无来源")
        self.assertContains(response, no_evidence.name)
        self.assertNotContains(response, with_evidence.name)

    def test_college_list_shows_name_candidates(self):
        user = get_user_model().objects.create_user(username="college-candidate", password="secret")
        self.client.force_login(user)
        College.objects.create(name="中国地质大学", verification_status="pending")
        candidate = College.objects.create(name="中国地质大学(北京)", verification_status="verified")

        response = self.client.get(reverse("college_list"), {"q": "中国地质大学"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "候选")
        self.assertContains(response, candidate.name)

    def test_college_detail_shows_plan_usage_and_name_candidates(self):
        user = get_user_model().objects.create_user(username="college-detail", password="secret")
        self.client.force_login(user)
        college = College.objects.create(name="中国地质大学", verification_status="pending")
        candidate = College.objects.create(name="中国地质大学(北京)", verification_status="verified")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        AdmissionUnit.objects.create(batch=batch, college=college, group_code="0001")
        CollegeRank.objects.create(college=college, year=2026, ranking_name="软科中国大学排名", rank_text="50")
        CollegeMajorMetric.objects.create(
            college=college,
            metric_type=CollegeMajorMetric.MetricType.RECOMMEND_SCORE,
            major_name="地质学",
            score=4.8,
            vote_count=120,
        )

        response = self.client.get(reverse("college_detail", args=[college.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "招生计划使用")
        self.assertContains(response, "2026")
        self.assertContains(response, "physics")
        self.assertContains(response, candidate.name)
        self.assertContains(response, "院校排名")
        self.assertContains(response, "软科中国大学排名")
        self.assertContains(response, "专业评价指标")
        self.assertContains(response, "地质学")

    def test_document_and_charter_pages_render_for_logged_in_user(self):
        user = get_user_model().objects.create_user(username="father", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        document = SourceDocument.objects.create(
            source=source,
            title="测试大学招生章程",
            url="https://example.test/doc",
            content_type="text/html",
            metadata={"school_name": "测试大学", "text_chars": 20},
        )
        charter = CharterCoverage.objects.create(
            source=source,
            year=2026,
            school_name="测试大学",
            school_id="1",
            status=CharterCoverage.Status.FETCHED,
            source_document=document,
        )
        college = College.objects.create(name="测试大学")
        CharterFact.objects.create(
            charter=charter,
            college=college,
            source_document=document,
            fact_type=CharterFact.FactType.ADJUSTMENT,
            keyword="服从调剂",
            snippet="服从调剂的考生可调剂录取",
        )

        sources = self.client.get(reverse("source_list"), {"q": "阳光高考"})
        colleges = self.client.get(reverse("college_list"), {"q": "测试大学"})
        documents = self.client.get(reverse("document_list"), {"q": "测试大学"})
        detail = self.client.get(reverse("document_detail", args=[document.id]))
        raw = self.client.get(reverse("document_raw", args=[document.id]))
        charters = self.client.get(reverse("charter_list"), {"q": "测试大学"})

        self.assertContains(sources, "阳光高考招生章程")
        self.assertContains(colleges, "测试大学")
        self.assertContains(documents, "测试大学招生章程")
        self.assertContains(detail, "结构化摘要")
        self.assertContains(detail, "服从调剂")
        self.assertContains(detail, "charter-facts/?fact_type=adjustment")
        self.assertContains(detail, "charter-facts/?q=%E6%9C%8D%E4%BB%8E%E8%B0%83%E5%89%82")
        self.assertContains(detail, "本地原文文件不存在")
        self.assertEqual(raw.status_code, 404)
        self.assertContains(charters, "查看原文")

    def test_document_raw_serves_saved_file(self):
        user = get_user_model().objects.create_user(username="reader", password="secret")
        self.client.force_login(user)
        source = Source.objects.create(title="阳光高考招生章程", source_type=Source.SourceType.CHARTER, url="https://example.test")
        path = settings.DATA_DIR / "raw" / "tests" / "view.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("<html><body>完整章程</body></html>", encoding="utf-8")
        document = SourceDocument.objects.create(
            source=source,
            title="测试原文",
            url="https://example.test/raw",
            content_type="text/html",
            storage_path="raw/tests/view.html",
        )

        response = self.client.get(reverse("document_raw", args=[document.id]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")

    def test_college_detail_shows_verification_evidence_and_conflicts(self):
        user = get_user_model().objects.create_user(username="verifier", password="secret")
        self.client.force_login(user)
        college = College.objects.create(name="测试大学", province="贵州", authority="贵州省教育厅")
        CollegeVerificationEvidence.objects.create(
            college=college,
            field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
            field_value="贵州省教育厅",
            source_kind=CollegeVerificationEvidence.SourceKind.CHSI_CHARTER,
            source_title="招生章程",
        )
        CollegeVerificationEvidence.objects.create(
            college=college,
            field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
            field_value="教育部",
            source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
            source_title="教育部名单",
        )

        response = self.client.get(reverse("college_detail", args=[college.id]))

        self.assertContains(response, "证据字段覆盖")
        self.assertContains(response, "证据来源对照")
        self.assertContains(response, "原始核验证据")
        self.assertContains(response, "冲突提示")
        self.assertContains(response, "主管部门")
        self.assertContains(response, "冲突")
        self.assertContains(response, "贵州省教育厅")

        filtered = self.client.get(
            reverse("college_detail", args=[college.id]),
            {"evidence_field": CollegeVerificationEvidence.FieldName.AUTHORITY},
        )

        self.assertContains(filtered, "教育部名单")
        self.assertContains(filtered, "招生章程")

    def test_college_list_filters_verification_fields(self):
        user = get_user_model().objects.create_user(username="college-filter", password="secret")
        self.client.force_login(user)
        public_college = College.objects.create(
            name="公办测试大学",
            province="贵州",
            ownership=College.Ownership.PUBLIC,
            verification_status="needs_review",
        )
        College.objects.create(
            name="民办测试学院",
            province="贵州",
            ownership=College.Ownership.PRIVATE,
            verification_status="verified",
        )
        CollegeVerificationEvidence.objects.create(
            college=public_college,
            field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
            field_value="贵州省教育厅",
            source_kind=CollegeVerificationEvidence.SourceKind.CHSI_CHARTER,
        )
        CollegeVerificationEvidence.objects.create(
            college=public_college,
            field_name=CollegeVerificationEvidence.FieldName.AUTHORITY,
            field_value="教育部",
            source_kind=CollegeVerificationEvidence.SourceKind.MOE_LIST,
        )

        response = self.client.get(
            reverse("college_list"),
            {"ownership": "public", "status": "needs_review", "has_conflict": "1"},
        )

        self.assertContains(response, "公办测试大学")
        self.assertContains(response, "需复核")
        self.assertContains(response, "2 条证据")
        self.assertNotContains(response, "民办测试学院")

        field_response = self.client.get(reverse("college_list"), {"evidence_field": CollegeVerificationEvidence.FieldName.AUTHORITY})

        self.assertContains(field_response, "主管部门")
        self.assertContains(field_response, "公办测试大学")
        self.assertNotContains(field_response, "民办测试学院")
