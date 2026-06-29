from django.core.management.base import BaseCommand

from admissions.models import AdmissionUnitMajor
from admissions.services.plan_major_review import audit_plan_major_review


class Command(BaseCommand):
    help = "汇总招生计划专业复核进度"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--track", choices=["", "physics", "history"], default="")
        parser.add_argument("--limit", type=int, default=10)
        parser.add_argument("--issues-only", action="store_true", help="只统计质量状态非正常的专业")

    def handle(self, *args, **options):
        report = audit_plan_major_review(year=options["year"], track=options["track"], limit=options["limit"], issues_only=options["issues_only"])
        review_labels = dict(AdmissionUnitMajor.ReviewStatus.choices)
        quality_labels = dict(AdmissionUnitMajor.QualityStatus.choices)

        title = f"{report['year']} 招生计划复核进度"
        if report["track"]:
            title = f"{title}（{report['track']}）"
        if report["issues_only"]:
            title = f"{title}（仅质量问题）"
        self.stdout.write(title)
        self.stdout.write(f"总数: {report['total']}")
        self.stdout.write(f"待复核: {report['pending']}")
        self.stdout.write(f"已处理: {report['reviewed']}")
        self.stdout.write("复核状态:")
        for row in report["by_status"]:
            self.stdout.write(f"- {review_labels.get(row['review_status'], row['review_status'])}: {row['total']}")
        self.stdout.write("待复核质量:")
        for row in report["pending_by_quality"]:
            self.stdout.write(f"- {quality_labels.get(row['quality_status'], row['quality_status'])}: {row['total']}")
        self.stdout.write("复核人:")
        for row in report["reviewers"]:
            self.stdout.write(f"- {row['reviewed_by__username'] or '-'}: {row['total']}")
        self.stdout.write("待复核样例:")
        for row in report["pending_examples"]:
            self.stdout.write(
                "- "
                f"#{row['id']} {row['college']} {row['track']} {row['batch']} "
                f"专业{row['major_code']} [{quality_labels.get(row['quality_status'], row['quality_status'])}] {row['major_name']}"
            )
