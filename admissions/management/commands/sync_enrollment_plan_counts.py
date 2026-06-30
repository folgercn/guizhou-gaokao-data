from django.core.management.base import BaseCommand

from admissions.services.plan_reconciliation import sync_enrollment_plan_counts


class Command(BaseCommand):
    help = "将 EnrollmentPlan.plan_count 同步为对应 AdmissionUnitMajor.plan_count，默认 dry-run"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, default=3183)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        result = sync_enrollment_plan_counts(document_id=options["document_id"], apply=options["apply"])
        mode = "写入" if result["apply"] else "预览"
        self.stdout.write(f"计划数同步{mode}: mismatches={result['mismatches']} updated={result['updated']}")
