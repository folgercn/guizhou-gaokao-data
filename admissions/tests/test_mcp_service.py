from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, TransactionTestCase
from starlette.testclient import TestClient

from admissions.mcp_server import create_asgi_app, parse_mcp_tokens
from admissions.models import (
    AdmissionBatch,
    AdmissionResult,
    AdmissionUnit,
    AdmissionUnitMajor,
    CharterCoverage,
    CharterFact,
    College,
    CollegeMajorMetric,
    CollegeRank,
    EnrollmentPlan,
    McpAccessToken,
    ScoreSegment,
    Source,
    SourceDocument,
    VerificationStatus,
)
from admissions.services.mcp_queries import (
    convert_score_and_rank,
    get_college_charter_risks,
    get_college_profile,
    get_dataset_overview,
    query_college_admission,
    query_enrollment_plans,
    recommend_colleges_by_score_or_rank,
    search_majors_admission,
)


EXPECTED_TOOL_NAMES = {
    "get_dataset_overview",
    "convert_score_and_rank",
    "query_college_admission",
    "recommend_colleges_by_score_or_rank",
    "search_majors_admission",
    "get_college_profile",
    "get_college_charter_risks",
    "query_enrollment_plans",
}


class McpDataFixturesMixin:
    @classmethod
    def setUpTestData(cls):
        cls.source = Source.objects.create(
            title="贵州省招生考试院测试源",
            source_type=Source.SourceType.ADMISSION_RESULT,
            url="https://example.test/gz",
        )
        cls.doc = SourceDocument.objects.create(
            source=cls.source,
            title="2026官方投档测试PDF",
            url="https://example.test/2026.pdf",
        )
        cls.charter_doc = SourceDocument.objects.create(
            source=cls.source,
            title="贵州大学2026年招生章程",
            url="https://example.test/charter.html",
        )

        # 院校样本
        cls.gzu = College.objects.create(
            name="贵州大学",
            code="10657",
            province="贵州",
            city="贵阳市",
            ownership=College.Ownership.PUBLIC,
            education_level="本科",
            is_211=True,
            is_double_first_class=True,
            official_site="https://www.gzu.edu.cn",
            admission_site="https://zsw.gzu.edu.cn",
            intro="贵州大学是教育部与贵州省部省合建高校。",
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.scu = College.objects.create(
            name="四川大学",
            code="10610",
            province="四川",
            city="成都市",
            ownership=College.Ownership.PUBLIC,
            education_level="本科",
            is_985=True,
            is_211=True,
            is_double_first_class=True,
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.private_college = College.objects.create(
            name="测试民办科技学院",
            code="19001",
            province="贵州",
            city="贵阳市",
            ownership=College.Ownership.PRIVATE,
            education_level="本科",
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.ambiguous_a = College.objects.create(
            name="华东示例大学",
            code="18001",
            province="上海",
            city="上海市",
            ownership=College.Ownership.PUBLIC,
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.ambiguous_b = College.objects.create(
            name="华东示例理工大学",
            code="18002",
            province="上海",
            city="上海市",
            ownership=College.Ownership.PUBLIC,
            verification_status=VerificationStatus.VERIFIED,
        )
        cls.rejected_college = College.objects.create(
            name="无效脏院校",
            code="99999",
            province="贵州",
            verification_status=VerificationStatus.REJECTED,
        )

        # 批次（含 2025 半角与 2026 全角高职括号差异）
        cls.batch_2026_phy_ug = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批")
        cls.batch_2025_phy_ug = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="physics", batch_name="本科批")
        cls.batch_2026_phy_voc = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="高职（专科）批")
        cls.batch_2025_phy_voc = AdmissionBatch.objects.create(year=2025, province="贵州", category="普通类", track="physics", batch_name="高职(专科)批")
        cls.batch_2026_his_ug = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")

        # 专业组与专业
        cls.gzu_unit_2026 = AdmissionUnit.objects.create(batch=cls.batch_2026_phy_ug, college=cls.gzu, group_code="01", subject_requirement="物理+化学", has_adjustment=True)
        cls.gzu_cs_2026 = AdmissionUnitMajor.objects.create(unit=cls.gzu_unit_2026, major_code="501", major_name="计算机科学与技术", tuition=4200, study_years="4年", campus="西校区", plan_count=20)
        cls.gzu_sf_2026 = AdmissionUnitMajor.objects.create(unit=cls.gzu_unit_2026, major_code="502", major_name="软件工程(中外合作办学)", tuition=35000, study_years="4年", campus="西校区", is_sino_foreign=True, plan_count=10)
        cls.gzu_special_2026 = AdmissionUnitMajor.objects.create(unit=cls.gzu_unit_2026, major_code="503", major_name="电子信息工程", tuition=4200, plan_count=8)

        cls.gzu_unit_2025 = AdmissionUnit.objects.create(batch=cls.batch_2025_phy_ug, college=cls.gzu, group_code="01")
        cls.gzu_cs_2025 = AdmissionUnitMajor.objects.create(unit=cls.gzu_unit_2025, major_code="501", major_name="计算机科学与技术")

        cls.scu_unit_2026 = AdmissionUnit.objects.create(batch=cls.batch_2026_phy_ug, college=cls.scu, group_code="02")
        cls.scu_cs_2026 = AdmissionUnitMajor.objects.create(unit=cls.scu_unit_2026, major_code="601", major_name="计算机科学与技术", tuition=5800, plan_count=6)

        cls.priv_unit_2026 = AdmissionUnit.objects.create(batch=cls.batch_2026_phy_ug, college=cls.private_college, group_code="01")
        cls.priv_cs_2026 = AdmissionUnitMajor.objects.create(unit=cls.priv_unit_2026, major_code="101", major_name="软件工程", tuition=18000, plan_count=30)

        cls.gzu_voc_unit_2026 = AdmissionUnit.objects.create(batch=cls.batch_2026_phy_voc, college=cls.gzu, group_code="Z1")
        cls.gzu_voc_major_2026 = AdmissionUnitMajor.objects.create(unit=cls.gzu_voc_unit_2026, major_code="901", major_name="大数据技术")
        cls.gzu_voc_unit_2025 = AdmissionUnit.objects.create(batch=cls.batch_2025_phy_voc, college=cls.gzu, group_code="Z1")
        cls.gzu_voc_major_2025 = AdmissionUnitMajor.objects.create(unit=cls.gzu_voc_unit_2025, major_code="901", major_name="大数据技术")

        cls.rej_unit_2026 = AdmissionUnit.objects.create(batch=cls.batch_2026_phy_ug, college=cls.rejected_college, group_code="01")
        cls.rej_major_2026 = AdmissionUnitMajor.objects.create(unit=cls.rej_unit_2026, major_code="001", major_name="计算机科学与技术")

        # 投档录取数据
        AdmissionResult.objects.create(
            year=2026, batch=cls.batch_2026_phy_ug, college=cls.scu, unit=cls.scu_unit_2026, unit_major=cls.scu_cs_2026,
            min_score=605, min_rank=8500, plan_count=6, admitted_count=6, notes="投档；招考类型：一般统考生；序号：1",
        )
        AdmissionResult.objects.create(
            year=2026, batch=cls.batch_2026_phy_ug, college=cls.gzu, unit=cls.gzu_unit_2026, unit_major=cls.gzu_cs_2026,
            min_score=582, min_rank=9800, plan_count=20, admitted_count=20, notes="投档；招考类型：一般统考生；序号：2",
        )
        AdmissionResult.objects.create(
            year=2026, batch=cls.batch_2026_phy_ug, college=cls.gzu, unit=cls.gzu_unit_2026, unit_major=cls.gzu_special_2026,
            min_score=578, min_rank=10050, plan_count=8, admitted_count=8, notes="投档；招考类型：国家专项计划；序号：3",
        )
        AdmissionResult.objects.create(
            year=2026, batch=cls.batch_2026_phy_ug, college=cls.gzu, unit=cls.gzu_unit_2026, unit_major=cls.gzu_sf_2026,
            min_score=570, min_rank=10200, plan_count=10, admitted_count=10, notes="投档；招考类型：中外合作办学；序号：4",
        )
        AdmissionResult.objects.create(
            year=2026, batch=cls.batch_2026_phy_ug, college=cls.private_college, unit=cls.priv_unit_2026, unit_major=cls.priv_cs_2026,
            min_score=560, min_rank=11500, plan_count=30, admitted_count=30, notes="投档；招考类型：一般统考生；序号：5",
        )
        AdmissionResult.objects.create(
            year=2025, batch=cls.batch_2025_phy_ug, college=cls.gzu, unit=cls.gzu_unit_2025, unit_major=cls.gzu_cs_2025,
            min_score=575, min_rank=10100, plan_count=18, admitted_count=18, notes="投档；招考类型：一般统考生；序号：10",
        )
        AdmissionResult.objects.create(
            year=2026, batch=cls.batch_2026_phy_voc, college=cls.gzu, unit=cls.gzu_voc_unit_2026, unit_major=cls.gzu_voc_major_2026,
            min_score=430, min_rank=90000, plan_count=5, admitted_count=5, notes="投档；招考类型：一般统考生；序号：1",
        )
        AdmissionResult.objects.create(
            year=2025, batch=cls.batch_2025_phy_voc, college=cls.gzu, unit=cls.gzu_voc_unit_2025, unit_major=cls.gzu_voc_major_2025,
            min_score=420, min_rank=92000, plan_count=5, admitted_count=5, notes="投档；招考类型：一般统考生；序号：1",
        )
        AdmissionResult.objects.create(
            year=2026, batch=cls.batch_2026_phy_ug, college=cls.rejected_college, unit=cls.rej_unit_2026, unit_major=cls.rej_major_2026,
            min_score=580, min_rank=10000, plan_count=1, admitted_count=1, notes="投档；招考类型：一般统考生；序号：99",
        )

        # 招生计划
        EnrollmentPlan.objects.create(
            year=2026, batch=cls.batch_2026_phy_ug, unit=cls.gzu_unit_2026, unit_major=cls.gzu_cs_2026, plan_count=20, notes="正常统招"
        )
        EnrollmentPlan.objects.create(
            year=2026, batch=cls.batch_2026_phy_ug, unit=cls.gzu_unit_2026, unit_major=cls.gzu_sf_2026, plan_count=10, notes="中外合作项目"
        )

        # 一分一段（2026 与 2025）
        for score, seg, cum in [
            (605, 300, 8500),
            (582, 400, 9800),
            (580, 200, 10000),
            (560, 500, 11500),
        ]:
            ScoreSegment.objects.create(year=2026, province="贵州", track="physics", score=score, segment_count=seg, cumulative_count=cum)
        for score, seg, cum in [
            (600, 350, 8600),
            (575, 420, 10100),
            (555, 500, 12000),
        ]:
            ScoreSegment.objects.create(year=2025, province="贵州", track="physics", score=score, segment_count=seg, cumulative_count=cum)

        # 排名、专业满意度、章程条款
        CollegeRank.objects.create(college=cls.gzu, year=2026, ranking_name="软科", rank_text="95", category="主榜")
        CollegeMajorMetric.objects.create(
            college=cls.gzu, metric_type=CollegeMajorMetric.MetricType.SATISFACTION, major_name="计算机科学与技术", score=4.8, vote_count=260, spec_id="1"
        )
        charter = CharterCoverage.objects.create(
            source=cls.source,
            year=2026,
            school_name="贵州大学",
            school_id="10657",
            status=CharterCoverage.Status.FETCHED,
            source_document=cls.charter_doc,
            charter_title="贵州大学2026年招生章程",
        )
        CharterFact.objects.create(
            charter=charter, college=cls.gzu, source_document=cls.charter_doc,
            fact_type=CharterFact.FactType.BODY_LIMIT, keyword="色盲", snippet="色盲考生不得报考化工、材料等专业。", confidence=0.95,
        )
        CharterFact.objects.create(
            charter=charter, college=cls.gzu, source_document=cls.charter_doc,
            fact_type=CharterFact.FactType.TRANSFER_MAJOR, keyword="转专业", snippet="大一第二学期符合条件可申请转专业。", confidence=0.90,
        )


class McpQueryServiceTests(McpDataFixturesMixin, TestCase):
    def test_dataset_overview_returns_summary_without_private_fields(self):
        data = get_dataset_overview()
        self.assertEqual(data["province"], "贵州")
        self.assertEqual(data["admission_result_years"], [2026, 2025])
        self.assertGreaterEqual(data["totals"]["admission_results"], 8)
        self.assertNotIn("users", data["totals"])
        self.assertNotIn("volunteer_plans", data["totals"])

    def test_convert_score_and_rank_supports_exact_inverse_and_boundaries(self):
        res_score = convert_score_and_rank(track="物理", score=580, year=2026)
        self.assertEqual(res_score["rank"], 10000)
        self.assertEqual(res_score["boundary"], "exact")
        self.assertEqual(len(res_score["cross_year_equivalents"]), 2)
        eq_2025 = next(item for item in res_score["cross_year_equivalents"] if item["year"] == 2025)
        self.assertEqual(eq_2025["score"], 575)

        res_rank = convert_score_and_rank(track="physics", rank=9900, year=2026)
        self.assertEqual(res_rank["score"], 580)
        self.assertEqual(res_rank["rank_range_in_score"], [9801, 10000])

        res_above = convert_score_and_rank(track="physics", score=700, year=2026)
        self.assertEqual(res_above["boundary"], "above_max")
        self.assertEqual(res_above["score"], 605)

        res_below = convert_score_and_rank(track="physics", score=100, year=2026)
        self.assertEqual(res_below["boundary"], "below_min")
        self.assertEqual(res_below["score"], 560)

    def test_query_college_admission_short_name_ambiguous_and_batch_brackets(self):
        # 简称匹配 + 跨年
        data = query_college_admission(college_name="贵大", track="物理")
        self.assertTrue(data["found"])
        self.assertEqual(data["college"]["name"], "贵州大学")
        years = {row["year"] for row in data["records"]}
        self.assertEqual(years, {2025, 2026})
        exam_types = {row["exam_type"] for row in data["summary_by_group"]}
        self.assertIn("一般统考生", exam_types)
        self.assertIn("国家专项计划", exam_types)
        # 2025 记录补充了 2026 计划提示
        rec_2025 = next(r for r in data["records"] if r["year"] == 2025 and r["major_name"] == "计算机科学与技术")
        self.assertIn("plan_2026_hint", rec_2025)
        self.assertEqual(rec_2025["plan_2026_hint"]["tuition"], 4200)

        # 全角/半角高职括号兼容
        voc_data = query_college_admission(college_name="贵州大学", batch="高职(专科)批")
        self.assertEqual({r["year"] for r in voc_data["records"]}, {2025, 2026})

        # 多校模糊匹配返回候选
        amb = query_college_admission(college_name="华东示例")
        self.assertFalse(amb["found"])
        self.assertTrue(amb["ambiguous"])
        self.assertEqual(len(amb["matched_colleges"]), 2)

    def test_recommend_colleges_tier_sampling_and_filters(self):
        # 580分 -> 10000位；默认仅一般统考生（排除国家专项、中外合作、已废弃院校）
        rec = recommend_colleges_by_score_or_rank(track="物理", score=580, reference_year=2026, result_year=2026, limit=10)
        self.assertEqual(rec["target"]["target_rank"], 10000)
        colleges = {item["college_name"] for item in rec["recommendations"]}
        self.assertIn("四川大学", colleges)  # 8500 冲
        self.assertIn("贵州大学", colleges)  # 9800 稳
        self.assertIn("测试民办科技学院", colleges)  # 11500 保
        self.assertNotIn("无效脏院校", colleges)
        self.assertTrue(all(item["exam_type"] == "一般统考生" for item in rec["recommendations"]))
        self.assertEqual({item["tier"] for item in rec["recommendations"]}, {"冲", "稳", "保"})

        # 放开全部招考类型时应包含专项，但排除中外合作时应过滤掉中外合作专业
        rec_all = recommend_colleges_by_score_or_rank(
            track="physics", rank=10000, result_year=2026, exam_type="all", exclude_sino_foreign=True, limit=20
        )
        majors = {item["major_name"] for item in rec_all["recommendations"]}
        self.assertIn("电子信息工程", majors)
        self.assertNotIn("软件工程(中外合作办学)", majors)

        # 省份 + 公办 + 211 + 多关键词过滤
        rec_filtered = recommend_colleges_by_score_or_rank(
            track="physics", rank=10000, result_year=2026, provinces="四川,贵州", ownership="公办", only_211=True, major_keyword="计算机,人工智能",
        )
        self.assertEqual({item["college_name"] for item in rec_filtered["recommendations"]}, {"四川大学", "贵州大学"})

    def test_high_rank_tier_ranges_are_mutually_exclusive_and_custom_range_respects_strategy(self):
        # 高分段（r=1000 < 2667）冲/稳/保必须严格互斥，无重叠
        high_batch = self.batch_2026_phy_ug
        top_college = College.objects.create(name="清北测试大学", code="10001", province="北京", ownership=College.Ownership.PUBLIC, verification_status=VerificationStatus.VERIFIED)
        top_unit = AdmissionUnit.objects.create(batch=high_batch, college=top_college, group_code="01")
        for idx, (m_name, rk, sc) in enumerate([
            ("数学与应用数学", 900, 660),
            ("物理学", 950, 658),
            ("化学", 1080, 650),
            ("生物科学", 1081, 649),
        ], start=1):
            maj = AdmissionUnitMajor.objects.create(unit=top_unit, major_code=f"T{idx}", major_name=m_name)
            AdmissionResult.objects.create(
                year=2026, batch=high_batch, college=top_college, unit=top_unit, unit_major=maj,
                min_score=sc, min_rank=rk, plan_count=2, admitted_count=2, notes="投档；招考类型：一般统考生；序号：1",
            )

        rush_res = recommend_colleges_by_score_or_rank(track="physics", rank=1000, strategy="rush", result_year=2026)
        self.assertEqual([r["min_rank"] for r in rush_res["recommendations"]], [900])
        self.assertTrue(all(r["tier"] == "冲" for r in rush_res["recommendations"]))
        self.assertLess(rush_res["target"]["tier_ranges"]["冲"][1], rush_res["target"]["tier_ranges"]["稳"][0])

        safe_res = recommend_colleges_by_score_or_rank(track="physics", rank=1000, strategy="safe", result_year=2026)
        self.assertEqual([r["min_rank"] for r in safe_res["recommendations"]], [1081])
        self.assertTrue(all(r["tier"] == "保" for r in safe_res["recommendations"]))
        self.assertGreater(safe_res["target"]["tier_ranges"]["保"][0], safe_res["target"]["tier_ranges"]["稳"][1])

        # 同时传入自定义区间与 strategy 时应取交集
        inter_res = recommend_colleges_by_score_or_rank(
            track="physics", rank=1000, rank_min=850, rank_max=1150, strategy="stable", result_year=2026
        )
        self.assertEqual([r["min_rank"] for r in inter_res["recommendations"]], [950, 1080])
        self.assertTrue(all(r["tier"] == "稳" for r in inter_res["recommendations"]))

    def test_canonical_batch_does_not_leak_supplementary_and_null_rank_sorted_last(self):
        # 仅在「本科批征集志愿」存在某冷门专业时，查「本科批」必须返回 0 条，不得泄漏征集
        sup_batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="physics", batch_name="本科批征集志愿")
        sup_unit = AdmissionUnit.objects.create(batch=sup_batch, college=self.gzu, group_code="S1")
        sup_maj = AdmissionUnitMajor.objects.create(unit=sup_unit, major_code="S01", major_name="量子冷门测试专业")
        AdmissionResult.objects.create(
            year=2026, batch=sup_batch, college=self.gzu, unit=sup_unit, unit_major=sup_maj,
            min_score=500, min_rank=40000, plan_count=1, admitted_count=1, notes="投档；招考类型：一般统考生；序号：1",
        )
        empty_ug = search_majors_admission(major_keyword="量子冷门测试专业", track="physics", year=2026, batch="本科批")
        self.assertEqual(empty_ug["total_matched"], 0)
        self.assertEqual(empty_ug["records"], [])

        # min_rank=None 的流档记录必须排在非空位次之后
        null_maj = AdmissionUnitMajor.objects.create(unit=self.gzu_unit_2026, major_code="N01", major_name="计算机流档测试")
        AdmissionResult.objects.create(
            year=2026, batch=self.batch_2026_phy_ug, college=self.gzu, unit=self.gzu_unit_2026, unit_major=null_maj,
            min_score=None, min_rank=None, plan_count=2, admitted_count=0, notes="投档；招考类型：一般统考生；序号：88",
        )
        cs_res = search_majors_admission(major_keyword="计算机", track="physics", year=2026, batch="本科批")
        self.assertIsNotNone(cs_res["records"][0]["min_rank"])
        self.assertIsNone(cs_res["records"][-1]["min_rank"])

        gzu_res = query_college_admission(college_name="贵州大学", track="physics", year=2026, batch="本科批", major_keyword="计算机")
        self.assertIsNotNone(gzu_res["records"][0]["min_rank"])
        self.assertIsNone(gzu_res["records"][-1]["min_rank"])

    def test_search_majors_profile_charter_and_plans(self):
        majors = search_majors_admission(major_keyword="计算机,软件", track="物理", year=2026)
        self.assertEqual(majors["records"][0]["college_name"], "四川大学")
        self.assertTrue(all(r["college_name"] != "无效脏院校" for r in majors["records"]))

        profile = get_college_profile("贵大")
        self.assertTrue(profile["found"])
        self.assertEqual(profile["rankings"][0]["ranking_name"], "软科")
        self.assertIn("专业满意度", profile["major_metrics_top10"])

        risks = get_college_charter_risks("贵州大学", fact_type="体检限制")
        self.assertEqual(risks["total_matched"], 1)
        self.assertIn("色盲", risks["facts"][0]["snippet"])

        plans = query_enrollment_plans(college_name="贵大", track="物理", tuition_max=10000, sino_foreign=False)
        self.assertEqual(plans["total_matched"], 1)
        self.assertEqual(plans["records"][0]["major_name"], "计算机科学与技术")

    def test_parse_mcp_tokens(self):
        self.assertEqual(parse_mcp_tokens(""), ())
        self.assertEqual(parse_mcp_tokens(" a , b , a , "), ("a", "b"))

    def test_run_mcp_server_refuses_without_token(self):
        import os

        old = os.environ.pop("GAOKAO_MCP_TOKEN", None)
        try:
            with self.assertRaises(CommandError):
                call_command("run_mcp_server")
        finally:
            if old is not None:
                os.environ["GAOKAO_MCP_TOKEN"] = old


class McpProtocolAndAuthTests(McpDataFixturesMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        # TransactionTestCase 不会自动调用 TestCase.setUpTestData
        type(self).setUpTestData()
    def _headers(self, token: str | None = None, api_key: str | None = None) -> dict[str, str]:
        headers = {
            "Host": "gaokao.d-gz.com",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if api_key is not None:
            headers["X-API-Key"] = api_key
        return headers

    def test_fail_closed_when_tokens_empty(self):
        app = create_asgi_app(tokens=())
        with TestClient(app) as client:
            health = client.get("/healthz", headers={"Host": "127.0.0.1:8001"})
            self.assertEqual(health.status_code, 200)
            resp = client.post(
                "/mcp",
                headers=self._headers(token="anything"),
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            self.assertEqual(resp.status_code, 503)

    def test_auth_rejects_missing_or_wrong_token(self):
        app = create_asgi_app(tokens=("secret-token-1",))
        with TestClient(app) as client:
            no_auth = client.post(
                "/mcp",
                headers=self._headers(),
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            self.assertEqual(no_auth.status_code, 401)
            self.assertEqual(no_auth.headers.get("www-authenticate"), "Bearer")

            bad_auth = client.post(
                "/mcp",
                headers=self._headers(token="wrong-token"),
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            self.assertEqual(bad_auth.status_code, 401)

            # 非 ASCII Token（原始 ASGI 字节头）不得触发 hmac.compare_digest TypeError/500，必须返回 401
            import asyncio

            sent_events = []

            async def _receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def _send(event):
                sent_events.append(event)

            scope = {
                "type": "http",
                "method": "POST",
                "path": "/mcp",
                "raw_path": b"/mcp",
                "headers": [
                    (b"host", b"gaokao.d-gz.com"),
                    (b"authorization", "Bearer 中文密钥".encode("utf-8")),
                ],
            }
            asyncio.run(app(scope, _receive, _send))
            self.assertEqual(sent_events[0]["status"], 401)

    def test_mcp_streamable_http_initialize_list_and_call(self):
        app = create_asgi_app(tokens=("valid-secret", "second-secret"))
        with TestClient(app) as client:
            init_resp = client.post(
                "/mcp",
                headers=self._headers(token="valid-secret"),
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "test-client", "version": "1.0"},
                    },
                },
            )
            self.assertEqual(init_resp.status_code, 200, init_resp.text)
            self.assertEqual(init_resp.json()["result"]["serverInfo"]["name"], "guizhou-gaokao-data")

            # 带尾斜杠 /mcp/ + X-API-Key 鉴权
            list_resp = client.post(
                "/mcp/",
                headers=self._headers(api_key="second-secret"),
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            self.assertEqual(list_resp.status_code, 200, list_resp.text)
            tool_names = {t["name"] for t in list_resp.json()["result"]["tools"]}
            self.assertEqual(tool_names, EXPECTED_TOOL_NAMES)

            call_resp = client.post(
                "/mcp",
                headers=self._headers(token="valid-secret"),
                json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "query_college_admission",
                        "arguments": {"college_name": "贵大", "track": "物理", "year": 2026},
                    },
                },
            )
            self.assertEqual(call_resp.status_code, 200, call_resp.text)
            result = call_resp.json()["result"]
            self.assertFalse(result.get("isError", False), str(result))
            self.assertIn("贵州大学", str(result))

            rec_resp = client.post(
                "/mcp",
                headers=self._headers(token="valid-secret"),
                json={
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "recommend_colleges_by_score_or_rank",
                        "arguments": {"track": "physics", "score": 580, "reference_year": 2026, "result_year": 2026},
                    },
                },
            )
            self.assertEqual(rec_resp.status_code, 200, rec_resp.text)
            rec_payload = rec_resp.json()["result"]
            self.assertFalse(rec_payload.get("isError", False), str(rec_payload))
            self.assertIn("四川大学", str(rec_payload))

    def test_dynamic_db_token_hot_auth_stats_revoke_and_expiry(self):
        from datetime import timedelta

        from django.utils import timezone

        # 未配置静态 env Token，但数据库中启用了动态 Token -> 实时放行并记录统计
        active_obj, raw_active = McpAccessToken.issue_token(label="动态测试用户", email="dyn@example.com")
        expired_obj, raw_expired = McpAccessToken.issue_token(
            label="已过期用户",
            email="exp@example.com",
            expires_at=timezone.now() - timedelta(minutes=5),
        )
        # 确认数据库仅存哈希、不存明文
        self.assertNotEqual(active_obj.token_hash, raw_active)
        self.assertNotIn(raw_active, active_obj.token_prefix)

        app = create_asgi_app(tokens=(), enable_db_tokens=True)
        with TestClient(app) as client:
            # 有效动态 Token 调用成功并累加调用次数
            ok_resp = client.post(
                "/mcp",
                headers=self._headers(token=raw_active),
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )
            self.assertEqual(ok_resp.status_code, 200, ok_resp.text)
            active_obj.refresh_from_db()
            self.assertEqual(active_obj.request_count, 1)
            self.assertIsNotNone(active_obj.last_used_at)

            # 过期动态 Token -> 401
            exp_resp = client.post(
                "/mcp",
                headers=self._headers(token=raw_expired),
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            self.assertEqual(exp_resp.status_code, 401)
            expired_obj.refresh_from_db()
            self.assertEqual(expired_obj.request_count, 0)

            # 停用/吊销后立刻失效；且无任何有效 Token 时 fail-closed 返回 503
            active_obj.is_active = False
            active_obj.save(update_fields=["is_active"])
            revoked_resp = client.post(
                "/mcp",
                headers=self._headers(token=raw_active),
                json={"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
            )
            self.assertEqual(revoked_resp.status_code, 503)

            # 存在其他有效令牌时，被吊销令牌应返回 401
            McpAccessToken.issue_token(label="另一有效用户", email="other@example.com")
            revoked_401 = client.post(
                "/mcp",
                headers=self._headers(token=raw_active),
                json={"jsonrpc": "2.0", "id": 4, "method": "tools/list", "params": {}},
            )
            self.assertEqual(revoked_401.status_code, 401)
