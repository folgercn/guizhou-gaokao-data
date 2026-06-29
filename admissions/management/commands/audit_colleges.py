from django.core.management.base import BaseCommand

from admissions.services.college_audit import audit_college_verification


class Command(BaseCommand):
    help = "根据院校核验证据自动更新核验状态"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="仅处理前 N 所，用于小范围测试")

    def handle(self, *args, **options):
        result = audit_college_verification(limit=options.get("limit"))
        self.stdout.write(
            self.style.SUCCESS(
                f"院校核验审计完成：已核验 {result['verified']}，需复核 {result['needs_review']}，待核验 {result['pending']}"
            )
        )
