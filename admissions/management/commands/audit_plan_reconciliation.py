from django.core.management.base import BaseCommand

from admissions.services.plan_reconciliation import build_plan_reconciliation


class Command(BaseCommand):
    help = "对账 PP-OCR 招生计划暂存表与主表，默认只输出审计结果"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, default=3183)
        parser.add_argument("--parser-version", default="ppocr_v5_bbox_v1")
        parser.add_argument("--include-sports-art", action="store_true")
        parser.add_argument("--limit", type=int, default=10)

    def handle(self, *args, **options):
        report = build_plan_reconciliation(
            document_id=options["document_id"],
            parser_version=options["parser_version"],
            include_sports_art=options["include_sports_art"],
            limit=options["limit"],
        )
        self.stdout.write(f"文档 {report['document_id']} parser={report['parser_version']}")
        if not report["has_staging_base"]:
            self.stdout.write("暂存基线: 无。该文档不能按 PP-OCR 暂存表判断主表缺失/幽灵。")
        self.stdout.write(f"暂存行: {report['staged_rows']}，暂存键: {report['staged_keys']}，重复暂存键: {report['duplicate_staged_keys']}")
        self.stdout.write(f"主表专业: {report['main_majors']}，匹配: {report['matched']}")
        self.stdout.write(f"主表缺失: {report['missing_in_main']}，幽灵专业: {report['ghost_majors']}")
        self.stdout.write(f"暂存计划数: {report['staged_plan_total']}，主表计划数: {report['main_plan_total']}，差额: {report['plan_total_delta']}")
        self.stdout.write(f"计划表计划数: {report['enrollment_plan_total']}，计划表-专业表差额: {report['enrollment_plan_delta']}")
        self.stdout.write(f"重复计划组: {report['duplicate_plan_groups']}，多余计划行: {report['duplicate_plan_rows']}")
        self.stdout.write(f"分裂 Unit 组: {report['split_unit_groups']}")
        for key, rows in report["examples"].items():
            self.stdout.write(f"{key} 样例:")
            for row in rows:
                self.stdout.write(f"- {row}")
