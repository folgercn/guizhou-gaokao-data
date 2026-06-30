from django.core.management.base import BaseCommand

from admissions.services.plan_reconciliation import deduplicate_enrollment_plans, merge_split_admission_units
from admissions.services.ppocr_sync import sync_ppocr_to_main


class Command(BaseCommand):
    help = "将 PP-OCR 招生计划暂存行安全同步到主表，默认 dry-run"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, default=3183)
        parser.add_argument("--parser-version", default="ppocr_v5_bbox_v1")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--include-conflicts", action="store_true", help="允许覆盖主表冲突字段")
        parser.add_argument("--text-conflicts-only", action="store_true", help="只覆盖纯专业名称冲突，不覆盖计划数/学费等数值字段")
        parser.add_argument("--skip-new", action="store_true", help="不新增主表缺失专业")
        parser.add_argument("--skip-null-fill", action="store_true", help="不回填主表空字段")
        parser.add_argument("--ignore-batch-name", action="store_true", help="匹配暂存和主表时忽略批次名，避免备注污染批次导致无法同步")
        parser.add_argument("--repair-units", action="store_true", help="同步后合并同文档同院校代码的分裂 Unit")
        parser.add_argument("--dedupe-plans", action="store_true", help="同步后清理重复 EnrollmentPlan")

    def handle(self, *args, **options):
        result = sync_ppocr_to_main(
            document_id=options["document_id"],
            parser_version=options["parser_version"],
            apply=options["apply"],
            include_conflicts=options["include_conflicts"],
            include_new=not options["skip_new"],
            include_null_fill=not options["skip_null_fill"],
            text_conflicts_only=options["text_conflicts_only"],
            match_batch_name=not options["ignore_batch_name"],
        )
        self.stdout.write(f"文档 {result['document_id']} parser={result['parser_version']} apply={result['apply']}")
        self.stdout.write(f"新增候选: {result['new_candidates']}")
        self.stdout.write(f"空缺回填候选: {result['null_fill_candidates']}")
        self.stdout.write(f"冲突清洗候选: {result['conflict_candidates']}")
        self.stdout.write(f"跳过已复核暂存: {result['skipped_reviewed']}")
        self.stdout.write(f"跳过体育/艺术: {result['skipped_sports_art']}")
        self.stdout.write(f"实际新增专业: {result['created']}，实际更新专业: {result['updated']}")
        self.stdout.write(f"计划新增: {result['plans_created']}，计划更新: {result['plans_updated']}")
        if options["repair_units"]:
            repair = merge_split_admission_units(
                document_id=options["document_id"],
                parser_version=options["parser_version"],
                apply=options["apply"],
            )
            self.stdout.write(f"Unit 合并: groups={repair['groups']} merged={repair['merged_units']} moved={repair['moved_majors']} deleted_majors={repair['deleted_majors']}")
        if options["dedupe_plans"]:
            dedupe = deduplicate_enrollment_plans(document_id=options["document_id"], apply=options["apply"])
            self.stdout.write(f"计划去重: groups={dedupe['groups']} deleted={dedupe['deleted']} updated={dedupe['updated']}")
        for key, rows in result["examples"].items():
            self.stdout.write(f"{key} 样例:")
            for row in rows[:10]:
                self.stdout.write(f"- P{row['page_no']} {row['college_code']} {row['college_name']} {row['major_code']} {row['major_name']} fields={row['fields']}")
