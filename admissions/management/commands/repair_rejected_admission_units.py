from django.core.management.base import BaseCommand

from admissions.services.admission_integrity import repair_rejected_admission_units


class Command(BaseCommand):
    help = "将唯一候选且无专业冲突的污染招生单元迁移到正确院校"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, help="按年份过滤")
        parser.add_argument("--track", choices=["history", "physics"], help="按首选科目过滤")
        parser.add_argument("--limit", type=int, help="最多处理 N 条")
        parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")

    def handle(self, *args, **options):
        result = repair_rejected_admission_units(
            year=options.get("year"),
            track=options.get("track") or "",
            dry_run=not options["apply"],
            limit=options.get("limit"),
        )
        mode = "写入" if options["apply"] else "预览"
        self.stdout.write(f"{mode}污染招生单元修复：检查 {result['checked']}，修复 {result['repaired']}，跳过 {result['skipped']}")
        for item in result["items"]:
            target = item["target_college"] or "-"
            reason = item["reason"] or "-"
            self.stdout.write(
                f"- 单元#{item['unit_id']} {item['track']} {item['batch']} {item['group_code']} "
                f"=> {target}；专业 {item['major_count']}；{item['action']}；原因 {reason}"
            )
