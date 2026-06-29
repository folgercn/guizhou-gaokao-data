from django.core.management.base import BaseCommand

from admissions.models import VerificationStatus
from admissions.services.college_audit import audit_college_verification, college_verification_issue_summary, college_verification_issues


class Command(BaseCommand):
    help = "根据院校核验证据自动更新核验状态"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="仅处理前 N 所，用于小范围测试")
        parser.add_argument("--show-issues", action="store_true", help="显示需复核/待核验院校明细")
        parser.add_argument("--issue-limit", type=int, default=50, help="问题明细最多显示 N 条")
        parser.add_argument("--priority", action="store_true", help="问题明细优先显示 2026 招生计划正在使用的院校")

    def handle(self, *args, **options):
        result = audit_college_verification(limit=options.get("limit"))
        self.stdout.write(
            self.style.SUCCESS(
                f"院校核验审计完成：本次处理 {result['processed']}，"
                f"已核验 {result['verified']}，需复核 {result['needs_review']}，"
                f"待核验 {result['pending']}，已废弃 {result['rejected']}"
            )
        )
        if options["show_issues"]:
            summary = college_verification_issue_summary()
            self.stdout.write("问题汇总:")
            self.stdout.write(f"- 按原因：{_format_counts(summary['by_reason'])}")
            self.stdout.write(f"- 按状态：{_format_counts(summary['by_status'])}")
            self.stdout.write(f"- 按证据源数量：{_format_counts(summary['by_source_count'])}")
            status_labels = dict(VerificationStatus.choices)
            self.stdout.write("问题院校:")
            for item in college_verification_issues(limit=options["issue_limit"], priority=options["priority"]):
                college = item["college"]
                candidates = " / ".join(f"{row.name}#{row.id}" for row in item["name_candidates"]) or "-"
                name_flags = " / ".join(item["name_flags"]) or "-"
                self.stdout.write(
                    f"- {college.name} [{status_labels.get(item['status'], item['status'])}] "
                    f"{item['reason']}；证据源 {item['source_count']}；{item['details']}；"
                    f"招生计划 {item['plan_usage'] or '-'}；候选 {candidates}；名称提示 {name_flags}"
                )


def _format_counts(items):
    return "，".join(f"{key}: {value}" for key, value in items.items()) or "无"
