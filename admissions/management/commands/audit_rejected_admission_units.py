from django.core.management.base import BaseCommand

from admissions.services.admission_integrity import rejected_college_admission_units


class Command(BaseCommand):
    help = "列出关联到已废弃院校的招生单元"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50, help="最多显示 N 条，0 表示不限制")

    def handle(self, *args, **options):
        result = rejected_college_admission_units(limit=options["limit"])
        rows = result["rows"]
        self.stdout.write(f"已废弃院校关联招生单元：总数 {result['total']}，显示 {len(rows)}")
        for item in rows:
            unit = item["unit"]
            majors = "；".join(f"{code}{name}" for code, name in item["major_examples"]) or "-"
            source_title = unit.source_document.title if unit.source_document else "-"
            self.stdout.write(
                f"- 单元#{unit.id} 院校#{unit.college_id} {unit.college.name or '<空>'} "
                f"{unit.batch.get_track_display()} {unit.batch.batch_name} {unit.group_code}；"
                f"专业 {item['major_count']}；来源 {source_title}；样例 {majors}"
            )
