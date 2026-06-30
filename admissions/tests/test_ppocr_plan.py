from django.test import TestCase

from admissions.models import AdmissionBatch, AdmissionPlanOcrRow, AdmissionUnit, AdmissionUnitMajor, College, Source, SourceDocument
from admissions.services.ppocr_plan import compare_staged_ppocr_with_existing, fill_cross_page_college_context, issue_pages_for_small_sample, lines_from_ppocr_payload, parse_ppocr_plan_rows, stage_ppocr_plan_rows


def _ppocr_payload():
    texts = [
        "|贵州省2026年普通高校招生专业目录(历史类）",
        "代码",
        "院校·专业",
        "再选科目计划语种",
        "学制",
        "本科提前批B段",
        "0183",
        "北京语言大学（北京）2",
        "501",
        "外国语言文学类",
        "不限",
        "1",
        "英语",
        "4",
        "5000",
        "[单科成绩要求：外语口试",
        "不低于60分]",
        "0199",
        "示例大学（贵州贵阳）1",
        "101",
        "法学",
        "不限",
        "1",
        "不限",
        "4",
        "5000",
    ]
    scores = [
        0.9734,
        0.9999,
        0.9850,
        0.9992,
        0.9988,
        0.9910,
        0.9990,
        0.9820,
        0.9980,
        0.9910,
        0.9950,
        0.9970,
        0.9960,
        0.9960,
        0.9950,
        0.9700,
        0.9650,
        0.9990,
        0.9800,
        0.9990,
        0.9920,
        0.9960,
        0.9970,
        0.9960,
        0.9960,
        0.9950,
    ]
    boxes = [
        [113, 104, 646, 131],
        [123, 150, 175, 182],
        [266, 152, 378, 180],
        [433, 152, 634, 179],
        [638, 150, 673, 205],
        [120, 210, 360, 238],
        [124, 250, 178, 278],
        [182, 250, 480, 278],
        [126, 292, 170, 320],
        [178, 292, 350, 320],
        [452, 292, 506, 320],
        [548, 292, 566, 320],
        [586, 292, 642, 320],
        [646, 292, 668, 320],
        [682, 292, 736, 320],
        [182, 325, 520, 352],
        [182, 356, 360, 383],
        [800, 250, 852, 278],
        [858, 250, 1160, 278],
        [802, 292, 846, 320],
        [854, 292, 914, 320],
        [1120, 292, 1174, 320],
        [1216, 292, 1236, 320],
        [1254, 292, 1310, 320],
        [1314, 292, 1336, 320],
        [1352, 292, 1406, 320],
    ]
    return [{"res": {"rec_texts": texts, "rec_scores": scores, "rec_boxes": boxes}}]


class PpocrPlanParserTests(TestCase):
    def test_ppocr_v5_payload_groups_two_columns_and_preserves_evidence(self):
        lines = lines_from_ppocr_payload(_ppocr_payload(), page_no=20)

        self.assertEqual(
            [line.text for line in lines],
            [
                "本科提前批B段",
                "0183北京语言大学（北京）2",
                "501外国语言文学类不限1英语45000",
                "[单科成绩要求：外语口试",
                "不低于60分]",
                "0199示例大学（贵州贵阳）1",
                "101法学不限1不限45000",
            ],
        )
        self.assertEqual(lines[2].page_no, 20)
        self.assertEqual(lines[2].bbox, [126, 292, 736, 320])
        self.assertAlmostEqual(lines[2].score, 0.9910)

    def test_ppocr_v5_rows_parse_sticky_fields_and_attach_notes(self):
        rows = parse_ppocr_plan_rows(_ppocr_payload(), page_no=20, year=2026, track="history")
        majors = [row for row in rows if row.row_type == AdmissionPlanOcrRow.RowType.MAJOR]

        self.assertEqual(len(majors), 2)
        first = majors[0]
        self.assertEqual(first.batch_name, "本科提前批B段")
        self.assertEqual(first.college_code, "0183")
        self.assertEqual(first.college_name, "北京语言大学（北京）")
        self.assertEqual(first.major_code, "501")
        self.assertEqual(first.major_name, "外国语言文学类")
        self.assertEqual(first.subject_requirement, "不限")
        self.assertEqual(first.plan_count, 1)
        self.assertEqual(first.language_limit, "英语")
        self.assertEqual(first.study_years, "4")
        self.assertEqual(first.tuition, 5000)
        self.assertIn("外语口试", first.notes)
        self.assertIn("不低于60分", first.notes)
        self.assertEqual(first.source_bbox, [126, 292, 736, 383])
        self.assertEqual(first.review_status, AdmissionPlanOcrRow.ReviewStatus.OK)

    def test_ppocr_v5_rows_parse_continuation_page_without_college_header(self):
        payload = [
            {
                "res": {
                    "rec_texts": ["贵州省2026年普通高校招生专业目录(历史类）", "101", "英语(英语教育)", "不限", "1", "英语", "4", "5000", "[单科成绩要求：外语不低于90分]"],
                    "rec_scores": [0.99, 0.99, 0.98, 0.99, 0.99, 0.99, 0.99, 0.99, 0.96],
                    "rec_boxes": [
                        [100, 50, 1400, 80],
                        [100, 100, 140, 130],
                        [150, 100, 300, 130],
                        [450, 100, 500, 130],
                        [540, 100, 560, 130],
                        [585, 100, 640, 130],
                        [645, 100, 670, 130],
                        [680, 100, 740, 130],
                        [150, 135, 520, 165],
                    ],
                }
            }
        ]

        rows = parse_ppocr_plan_rows(payload, page_no=20, year=2026, track="history")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].row_type, AdmissionPlanOcrRow.RowType.MAJOR)
        self.assertEqual(rows[0].college_code, "")
        self.assertEqual(rows[0].major_code, "101")
        self.assertEqual(rows[0].major_name, "英语(英语教育)")
        self.assertEqual(rows[0].plan_count, 1)
        self.assertIn("外语不低于90分", rows[0].notes)

    def test_ppocr_v5_rows_clean_noise_and_merge_wrapped_major_name(self):
        payload = [
            {
                "res": {
                    "rec_texts": [
                        "贵州省2026年普通高校招生专业目录(历史类）",
                        "普通类101文化产业管理不限1不限44600杰森",
                        "102",
                        "会展经济与管理（国际会",
                        "不限",
                        "1",
                        "不限",
                        "4",
                        "4200",
                        "展活动策划与运营）",
                        "B[办学地点：文采校区]",
                    ],
                    "rec_scores": [0.99, 0.91, 0.99, 0.98, 0.99, 0.99, 0.99, 0.99, 0.99, 0.97, 0.92],
                    "rec_boxes": [
                        [100, 50, 1400, 80],
                        [100, 100, 740, 130],
                        [100, 150, 140, 180],
                        [150, 150, 360, 180],
                        [450, 150, 500, 180],
                        [540, 150, 560, 180],
                        [580, 150, 630, 180],
                        [640, 150, 660, 180],
                        [680, 150, 740, 180],
                        [150, 185, 360, 215],
                        [150, 220, 420, 250],
                    ],
                }
            }
        ]

        rows = parse_ppocr_plan_rows(payload, page_no=23, year=2026, track="history")
        majors = [row for row in rows if row.row_type == AdmissionPlanOcrRow.RowType.MAJOR]

        self.assertEqual(len(majors), 2)
        self.assertEqual(majors[0].major_code, "101")
        self.assertEqual(majors[0].major_name, "文化产业管理")
        self.assertEqual(majors[0].tuition, 4600)
        self.assertEqual(majors[1].major_name, "会展经济与管理（国际会展活动策划与运营）")
        self.assertIn("办学地点", majors[1].notes)

    def test_ppocr_v5_rows_normalize_year_and_tail_noise(self):
        payload = [
            {
                "res": {
                    "rec_texts": [
                        "贵州省2026年普通高校招生专业目录(历史类）",
                        "109侦查学（狱内侦查方向）思想政治不限A5060",
                        "104思想政治教育思想政治不限艮4免费",
                        "102养老服务管理不限3不限425000C",
                    ],
                    "rec_scores": [0.99, 0.91, 0.92, 0.93],
                    "rec_boxes": [
                        [100, 50, 1400, 80],
                        [100, 100, 740, 130],
                        [100, 150, 740, 180],
                        [100, 200, 740, 230],
                    ],
                }
            }
        ]

        rows = parse_ppocr_plan_rows(payload, page_no=25, year=2026, track="history")
        majors = [row for row in rows if row.row_type == AdmissionPlanOcrRow.RowType.MAJOR]

        self.assertEqual(len(majors), 3)
        self.assertEqual(majors[0].study_years, "4")
        self.assertEqual(majors[0].tuition, 5060)
        self.assertEqual(majors[1].tuition, None)
        self.assertEqual(majors[2].plan_count, 3)
        self.assertEqual(majors[2].tuition, 25000)

    def test_stage_ppocr_rows_is_idempotent_and_keeps_reviewed_rows(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf")
        rows = parse_ppocr_plan_rows(_ppocr_payload(), page_no=20, year=2026, track="history")

        first = stage_ppocr_plan_rows(document, rows)
        self.assertEqual(first["created"], len(rows))
        self.assertEqual(AdmissionPlanOcrRow.objects.filter(source_document=document).count(), len(rows))

        staged = AdmissionPlanOcrRow.objects.get(source_document=document, row_type=AdmissionPlanOcrRow.RowType.MAJOR, major_code="501")
        staged.review_status = AdmissionPlanOcrRow.ReviewStatus.MANUAL_REVIEW
        staged.issue_reason = "人工标记"
        staged.reviewed = True
        staged.save(update_fields=["review_status", "issue_reason", "reviewed", "updated_at"])
        stale = AdmissionPlanOcrRow.objects.create(
            source_document=document,
            parser_version="ppocr_v5_bbox_v1",
            page_no=20,
            row_order=999,
            row_type=AdmissionPlanOcrRow.RowType.UNKNOWN,
            raw_line_text="旧解析残留",
        )

        rows[2].major_name = "外国语言文学类（已重识别）"
        second = stage_ppocr_plan_rows(document, rows)

        staged.refresh_from_db()
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["skipped_reviewed"], 1)
        self.assertEqual(second["deleted_stale"], 1)
        self.assertEqual(staged.major_name, "外国语言文学类")
        self.assertEqual(staged.issue_reason, "人工标记")
        self.assertFalse(AdmissionPlanOcrRow.objects.filter(id=stale.id).exists())

    def test_issue_pages_for_small_sample_prefers_problem_pages(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(
            source=source,
            title="历史类招生计划",
            url="https://example.test/history.pdf",
            metadata={"admission_plan_issues": {"major_pages": {}}},
        )
        college = College.objects.create(name="测试大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科批")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0183")
        rows = [
            AdmissionUnitMajor(unit=unit, major_code="101", major_name="字段缺失", quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT, source_document=document),
            AdmissionUnitMajor(unit=unit, major_code="102", major_name="未关联", quality_status=AdmissionUnitMajor.QualityStatus.UNLINKED, plan_count=1, subject_requirement="不限", tuition=5000, source_document=document),
            AdmissionUnitMajor(unit=unit, major_code="103", major_name="人工复核", quality_status=AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW, source_document=document),
            AdmissionUnitMajor(unit=unit, major_code="104", major_name="正常", quality_status=AdmissionUnitMajor.QualityStatus.OK, source_document=document),
        ]
        AdmissionUnitMajor.objects.bulk_create(rows)
        document.metadata = {
            "admission_plan_issues": {
                "major_pages": {
                    str(AdmissionUnitMajor.objects.get(major_code="101").id): 20,
                    str(AdmissionUnitMajor.objects.get(major_code="102").id): 20,
                    str(AdmissionUnitMajor.objects.get(major_code="103").id): 21,
                    str(AdmissionUnitMajor.objects.get(major_code="104").id): 22,
                }
            }
        }
        document.save(update_fields=["metadata", "updated_at"])

        pages = issue_pages_for_small_sample(document, limit=2)

        self.assertEqual([item["page_no"] for item in pages], [20, 21])
        self.assertEqual(pages[0]["issues"], 2)
        self.assertEqual(pages[0]["ocr_suspect"], 1)
        self.assertEqual(pages[0]["unlinked"], 1)
        self.assertEqual(pages[0]["missing_fields"], 1)

    def test_compare_staged_ppocr_with_existing_reports_new_and_changed_rows(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf")
        college = College.objects.create(name="北京语言大学")
        batch = AdmissionBatch.objects.create(year=2026, province="贵州", category="普通类", track="history", batch_name="本科提前批B段")
        unit = AdmissionUnit.objects.create(batch=batch, college=college, group_code="0183")
        AdmissionUnitMajor.objects.create(
            unit=unit,
            major_code="501",
            major_name="外国语言文学类旧名",
            subject_requirement="不限",
            plan_count=1,
            language_limit="英语",
            study_years="4",
            tuition=46000,
            source_document=document,
            review_status=AdmissionUnitMajor.ReviewStatus.CONFIRMED,
        )
        rows = parse_ppocr_plan_rows(_ppocr_payload(), page_no=20, year=2026, track="history")
        stage_ppocr_plan_rows(document, rows)

        report = compare_staged_ppocr_with_existing(document, page_no=20)

        self.assertEqual(report["parser_version"], "ppocr_v5_bbox_v1")
        self.assertEqual(report["staged"], 2)
        self.assertEqual(report["matched"], 1)
        self.assertEqual(report["new_rows"], 1)
        self.assertEqual(report["changed"], 1)
        self.assertEqual(report["field_diffs"], {"major_name": 1, "tuition": 1})
        self.assertEqual(report["examples"][0]["type"], "changed")
        self.assertEqual(report["examples"][1]["type"], "new")

    def test_fill_cross_page_college_context_uses_previous_staged_college(self):
        source = Source.objects.create(title="贵州招生目录", source_type=Source.SourceType.ADMISSION_PLAN, url="https://example.test/plan")
        document = SourceDocument.objects.create(source=source, title="历史类招生计划", url="https://example.test/history.pdf")
        AdmissionPlanOcrRow.objects.create(
            source_document=document,
            parser_version="ppocr_v5_bbox_v1",
            page_no=19,
            row_order=80,
            row_type=AdmissionPlanOcrRow.RowType.COLLEGE,
            raw_line_text="0128北京第二外国语学院（北京）20",
            college_code="0128",
            college_name="北京第二外国语学院（北京）",
        )
        first = AdmissionPlanOcrRow.objects.create(
            source_document=document,
            parser_version="ppocr_v5_bbox_v1",
            page_no=20,
            row_order=0,
            row_type=AdmissionPlanOcrRow.RowType.MAJOR,
            raw_line_text="101英语不限1英语45000",
            major_code="101",
            major_name="英语",
        )
        reviewed = AdmissionPlanOcrRow.objects.create(
            source_document=document,
            parser_version="ppocr_v5_bbox_v1",
            page_no=20,
            row_order=1,
            row_type=AdmissionPlanOcrRow.RowType.MAJOR,
            raw_line_text="102德语不限1不限45000",
            major_code="102",
            major_name="德语",
            reviewed=True,
        )
        later_college = AdmissionPlanOcrRow.objects.create(
            source_document=document,
            parser_version="ppocr_v5_bbox_v1",
            page_no=20,
            row_order=2,
            row_type=AdmissionPlanOcrRow.RowType.COLLEGE,
            raw_line_text="0131北京航空航天大学（北京）7",
            college_code="0131",
            college_name="北京航空航天大学（北京）",
        )
        later_major = AdmissionPlanOcrRow.objects.create(
            source_document=document,
            parser_version="ppocr_v5_bbox_v1",
            page_no=20,
            row_order=3,
            row_type=AdmissionPlanOcrRow.RowType.MAJOR,
            raw_line_text="101社会科学试验班不限7不限5000",
            major_code="101",
            major_name="社会科学试验班",
        )

        result = fill_cross_page_college_context(document, [20])

        first.refresh_from_db()
        reviewed.refresh_from_db()
        later_major.refresh_from_db()
        self.assertEqual(result, {"updated": 2, "missing_context": 0, "pages": [20]})
        self.assertEqual(first.college_code, "0128")
        self.assertEqual(first.college_name, "北京第二外国语学院（北京）")
        self.assertEqual(reviewed.college_code, "")
        self.assertEqual(later_major.college_code, later_college.college_code)
