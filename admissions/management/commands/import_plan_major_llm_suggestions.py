from django.core.management.base import BaseCommand

from admissions.services.plan_llm_suggestions import import_plan_major_llm_suggestions


class Command(BaseCommand):
    help = "导入 LLM 输出的招生专业清理建议，默认 dry-run"

    def add_arguments(self, parser):
        parser.add_argument("--input", required=True)
        parser.add_argument("--document-id", type=int)
        parser.add_argument("--min-confidence", type=float, default=0.9)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        result = import_plan_major_llm_suggestions(
            options["input"],
            document_id=options.get("document_id"),
            min_confidence=options["min_confidence"],
            apply=options["apply"],
        )
        mode = "写入" if result["apply"] else "预览"
        self.stdout.write(f"LLM 建议导入{mode}: total={result['total']} eligible={result['eligible']} skipped={result['skipped']} updated={result['updated']}")
        self.stdout.write(f"actions={result['actions']}")
        self.stdout.write(f"field_updates={result['field_updates']}")
        self.stdout.write(f"skip_reasons={result['skip_reasons']}")
        self.stdout.write("examples:")
        for item in result["examples"]:
            self.stdout.write(f"- {item}")
