from django.core.management.base import BaseCommand

from admissions.models import AdmissionUnitMajor
from admissions.services.plan_quality_audit import audit_plan_major_quality


class Command(BaseCommand):
    help = "汇总招生计划专业质量、特殊类型、未关联和 OCR 问题"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--limit", type=int, default=10)

    def handle(self, *args, **options):
        report = audit_plan_major_quality(year=options["year"], limit=options["limit"])
        quality_labels = dict(AdmissionUnitMajor.QualityStatus.choices)
        special_labels = dict(AdmissionUnitMajor.SpecialType.choices)

        self.stdout.write(f"{report['year']} 招生计划质量：{report['total']}")
        self.stdout.write("质量状态:")
        for row in report["quality"]:
            self.stdout.write(f"- {quality_labels.get(row['quality_status'], row['quality_status'])}: {row['total']}")
        self.stdout.write("特殊类型:")
        for row in report["special_types"]:
            self.stdout.write(f"- {special_labels.get(row['special_type'], row['special_type'])}: {row['total']}")
        self.stdout.write("未关联原因:")
        for reason, count in report["unlinked"]["by_reason"].items():
            self.stdout.write(f"- {reason}: {count}")
        self.stdout.write("OCR 原因:")
        for reason, count in report["ocr"]["major_reasons"].items():
            self.stdout.write(f"- {reason}: {count}")
        self.stdout.write("问题样例:")
        for status, row in report["examples"].items():
            self.stdout.write(f"- {quality_labels.get(status, status)}: {row['college']} {row['major_name'][:80]}")
