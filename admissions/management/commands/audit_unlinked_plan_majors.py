from django.core.management.base import BaseCommand

from admissions.services.unlinked_major_audit import audit_unlinked_plan_majors


class Command(BaseCommand):
    help = "审计未关联国家专业目录的招生专业"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--limit", type=int, default=30)

    def handle(self, *args, **options):
        report = audit_unlinked_plan_majors(year=options["year"], limit=options["limit"])
        self.stdout.write(f"{report['year']} 未关联专业：{report['total']}")
        self.stdout.write("原因分布:")
        for reason, count in report["by_reason"].items():
            example = report["examples"].get(reason, {})
            self.stdout.write(f"- {reason}: {count}，例：{example.get('major_name', '')} / {example.get('college', '')}")
        self.stdout.write("高频专业名:")
        for name, count in report["top_names"]:
            self.stdout.write(f"- {name}: {count}")
