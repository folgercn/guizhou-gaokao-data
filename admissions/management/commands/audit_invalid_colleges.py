from django.core.management.base import BaseCommand

from admissions.services.college_integrity import audit_invalid_colleges, mark_invalid_colleges


class Command(BaseCommand):
    help = "审计明显由 OCR/切行产生的无效院校名"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50, help="最多显示 N 条")
        parser.add_argument("--fix", action="store_true", help="将无效院校标记为已废弃")

    def handle(self, *args, **options):
        if options["fix"]:
            result = mark_invalid_colleges(limit=options["limit"])
            rows = result["rows"]
            self.stdout.write(self.style.SUCCESS(f"无效院校已标记：{result['marked']}"))
        else:
            rows = audit_invalid_colleges(limit=options["limit"])
            self.stdout.write(f"疑似无效院校：{len(rows)}")
        for item in rows:
            college = item["college"]
            self.stdout.write(
                f"- #{college.id} {college.name or '<空>'}；原因 {item['reason']}；"
                f"招生单元 {item['unit_count']}；证据 {item['evidence_count']}"
            )
