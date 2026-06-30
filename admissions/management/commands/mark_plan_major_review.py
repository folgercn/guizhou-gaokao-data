from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from admissions.models import AdmissionUnitMajor
from admissions.services.plan_major_review import bulk_update_plan_major_review


class Command(BaseCommand):
    help = "批量标记招生计划专业复核状态，默认只预览"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--track", choices=["", "physics", "history"], default="")
        parser.add_argument("--quality-status", choices=[value for value, _label in AdmissionUnitMajor.QualityStatus.choices], default="")
        parser.add_argument("--special-type", choices=[value for value, _label in AdmissionUnitMajor.SpecialType.choices], default="")
        parser.add_argument("--current-review-status", choices=[value for value, _label in AdmissionUnitMajor.ReviewStatus.choices], default="")
        parser.add_argument("--status", choices=[value for value, _label in AdmissionUnitMajor.ReviewStatus.choices], default=AdmissionUnitMajor.ReviewStatus.CONFIRMED)
        parser.add_argument("--note", default="")
        parser.add_argument("--username", default="", help="记录为指定复核人；为空则不写复核人")
        parser.add_argument("--issues-only", action="store_true", help="只处理质量状态非正常的专业")
        parser.add_argument("--limit", type=int, help="最多处理多少条")
        parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")

    def handle(self, *args, **options):
        user = self._user(options["username"])
        result = bulk_update_plan_major_review(
            year=options["year"],
            review_status=options["status"],
            review_note=options["note"],
            user=user,
            track=options["track"],
            quality_status=options["quality_status"],
            special_type=options["special_type"],
            current_review_status=options["current_review_status"],
            issues_only=options["issues_only"],
            limit=options.get("limit"),
            dry_run=not options["apply"],
        )
        quality_labels = dict(AdmissionUnitMajor.QualityStatus.choices)
        review_labels = dict(AdmissionUnitMajor.ReviewStatus.choices)
        action = "预览" if result["dry_run"] else "写入"
        self.stdout.write(f"批量复核{action}: 匹配 {result['matched']}，更新 {result['updated']}，目标状态 {review_labels.get(result['target_status'], result['target_status'])}")
        self.stdout.write("样例:")
        for row in result["examples"]:
            self.stdout.write(
                "- "
                f"#{row['id']} {row['college']} {row['track']} {row['batch']} "
                f"专业{row['major_code']} "
                f"[{quality_labels.get(row['quality_status'], row['quality_status'])}/{review_labels.get(row['review_status'], row['review_status'])}] "
                f"{row['major_name']}"
            )

    def _user(self, username):
        if not username:
            return None
        return get_user_model().objects.filter(username=username).first()
