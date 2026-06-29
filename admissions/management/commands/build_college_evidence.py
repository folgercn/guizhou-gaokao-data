from django.core.management.base import BaseCommand

from admissions.services.college_verification import build_charter_evidence


class Command(BaseCommand):
    help = "从已采招生章程覆盖表生成院校核验证据"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="仅处理前 N 条，用于小范围测试")

    def handle(self, *args, **options):
        result = build_charter_evidence(limit=options.get("limit"))
        self.stdout.write(self.style.SUCCESS(f"院校核验证据生成完成：新增 {result['created']}，更新 {result['updated']}"))
