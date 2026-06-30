from django.core.management.base import BaseCommand

from admissions.services.plan_reconciliation import deduplicate_enrollment_plans


class Command(BaseCommand):
    help = "按招生专业清理重复 EnrollmentPlan，默认 dry-run"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, default=3183)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        result = deduplicate_enrollment_plans(document_id=options["document_id"], apply=options["apply"])
        mode = "写入" if result["apply"] else "预览"
        self.stdout.write(f"招生计划去重{mode}: groups={result['groups']} deleted={result['deleted']} updated={result['updated']}")
