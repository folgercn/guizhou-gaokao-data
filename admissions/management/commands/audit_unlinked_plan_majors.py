from django.core.management.base import BaseCommand

from admissions.services.unlinked_major_audit import audit_unlinked_plan_majors


class Command(BaseCommand):
    help = "审计未关联国家专业目录的招生专业"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--limit", type=int, default=30)
        parser.add_argument(
            "--reason",
            choices=["art", "empty", "experimental_class", "major_category", "manual_review", "military_police", "ocr_noise", "preparatory", "subject_suffix"],
            default="",
            help="只显示指定未关联原因",
        )

    def handle(self, *args, **options):
        report = audit_unlinked_plan_majors(year=options["year"], limit=options["limit"], reason=options["reason"])
        self.stdout.write(f"{report['year']} 未关联专业：{report['total']}，原因过滤：{options['reason'] or '全部'}")
        self.stdout.write("原因分布:")
        for reason, count in report["by_reason"].items():
            example = report["examples"].get(reason, {})
            self.stdout.write(f"- {reason}: {count}，例：{example.get('major_name', '')} / {example.get('college', '')}")
        self.stdout.write("高频专业名:")
        for name, count in report["top_names"]:
            self.stdout.write(f"- {name}: {count}")
        self.stdout.write("明细:")
        for row in report["details"]:
            self.stdout.write(
                "- "
                f"#{row['id']} {row['college']} {row['track']} {row['batch']} "
                f"组{row['group_code']} 专业{row['major_code']} "
                f"[{row['reason']}] {row['major_name']}"
            )
