from django.core.management.base import BaseCommand

from admissions.models import AdmissionUnitMajor, CharterCoverage, VerificationStatus
from admissions.services.data_todo import build_data_todo_summary


class Command(BaseCommand):
    help = "汇总当前数据待办和对应处理入口"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--result-year", type=int, default=2025)

    def handle(self, *args, **options):
        year = options["year"]
        result_year = options["result_year"]
        summary = build_data_todo_summary(year=year, result_year=result_year)
        self.stdout.write(f"{year} 数据待办（录取结果参考 {result_year}）")
        self.stdout.write(f"待处理合计: {summary['total_open']}")
        self.stdout.write(f"- 缺章程: {summary['completeness']['missing_charter']}  /completeness/?year={year}&result_year={result_year}&gap=missing_charter")
        self.stdout.write(f"- 缺录取结果: {summary['completeness']['missing_results']}  /completeness/?year={year}&result_year={result_year}&gap=missing_results")
        self.stdout.write(
            "- OCR 疑似待复核: "
            f"{summary['plan_pending'].get(AdmissionUnitMajor.QualityStatus.OCR_SUSPECT, 0)}  "
            f"/plan-majors/?year={year}&quality_status=ocr_suspect&review_status=pending"
        )
        self.stdout.write(
            "- 未关联目录待复核: "
            f"{summary['plan_pending'].get(AdmissionUnitMajor.QualityStatus.UNLINKED, 0)}  "
            f"/plan-majors/?year={year}&quality_status=unlinked&review_status=pending"
        )
        self.stdout.write(
            "- 人工标记待复核: "
            f"{summary['plan_pending'].get(AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW, 0)}  "
            f"/plan-majors/?year={year}&quality_status=manual_review&review_status=pending"
        )
        self.stdout.write(
            "- 院校证据源不足: "
            f"{summary['college_issues']['by_status'].get(VerificationStatus.PENDING, 0)}  "
            "/colleges/verification-issues/?status=pending"
        )
        self.stdout.write(
            "- 院校字段冲突: "
            f"{summary['college_issues']['by_status'].get(VerificationStatus.NEEDS_REVIEW, 0)}  "
            "/colleges/verification-issues/?status=needs_review"
        )
        self.stdout.write(f"- 暂无章程院校: {summary['unresolved_no_info_charters']}  /charters/?status=no_info")
        self.stdout.write(
            f"- 分校区引用主校章程: {summary['referenced_no_info_charters']}  "
            "/charters/?status=no_info&q=引用主校章程"
        )
