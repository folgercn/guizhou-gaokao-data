from django.core.management.base import BaseCommand

from admissions.services.ocr_noise_audit import audit_ocr_noise


class Command(BaseCommand):
    help = "审计招生计划 OCR 噪声"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--limit", type=int, default=30)

    def handle(self, *args, **options):
        report = audit_ocr_noise(year=options["year"], limit=options["limit"])
        self.stdout.write(f"{report['year']} OCR 噪声专业：{report['noisy_major_count']} / {report['major_count']}")
        self.stdout.write("原因分布:")
        for reason, count in report["major_reasons"].items():
            self.stdout.write(f"- {reason}: {count}")
        self.stdout.write("专业样例:")
        for row in report["major_examples"]:
            self.stdout.write(f"- {row['id']} {row['college']} {row['major_name'][:80]} [{','.join(row['reasons'])}]")
        if report["batch_examples"]:
            self.stdout.write("批次样例:")
            for row in report["batch_examples"]:
                self.stdout.write(f"- {row['id']} {row['track']} {row['batch_name'][:80]} [{','.join(row['reasons'])}]")
