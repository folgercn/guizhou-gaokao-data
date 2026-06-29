from django.core.management.base import BaseCommand

from admissions.services.admission_integrity import (
    repair_rejected_admission_unit_to_college,
    repair_rejected_admission_units,
    repair_rejected_admission_units_from_same_code,
    repair_rejected_admission_units_from_weak_candidates,
)


class Command(BaseCommand):
    help = "将唯一候选且无专业冲突的污染招生单元迁移到正确院校"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, help="按年份过滤")
        parser.add_argument("--track", choices=["history", "physics"], help="按首选科目过滤")
        parser.add_argument("--limit", type=int, help="最多处理 N 条")
        parser.add_argument("--unit-id", type=int, help="手动指定要修复的污染招生单元 ID")
        parser.add_argument("--target-college-id", type=int, help="手动指定目标院校 ID")
        parser.add_argument("--from-unique-weak-candidate", action="store_true", help="按唯一弱候选院校预览/修复")
        parser.add_argument("--from-same-code-candidate", action="store_true", help="按同年份同代码唯一院校预览/修复")
        parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")

    def handle(self, *args, **options):
        if options.get("unit_id") or options.get("target_college_id"):
            if not options.get("unit_id") or not options.get("target_college_id"):
                self.stderr.write("--unit-id 和 --target-college-id 必须同时提供")
                return
            item = repair_rejected_admission_unit_to_college(
                options["unit_id"],
                options["target_college_id"],
                dry_run=not options["apply"],
            )
            mode = "写入" if options["apply"] else "预览"
            target = item["target_college"] or "-"
            reason = item["reason"] or "-"
            self.stdout.write(
                f"{mode}手动修复：单元#{item['unit_id']} {item['track']} {item['batch']} {item['group_code']} "
                f"=> {target}；专业 {item['major_count']}；{item['action']}；原因 {reason}"
            )
            return
        if options["from_unique_weak_candidate"] and options["from_same_code_candidate"]:
            self.stderr.write("--from-unique-weak-candidate 和 --from-same-code-candidate 只能选一个")
            return
        if options["from_unique_weak_candidate"]:
            result = repair_rejected_admission_units_from_weak_candidates(
                year=options.get("year"),
                track=options.get("track") or "",
                dry_run=not options["apply"],
                limit=options.get("limit"),
            )
        elif options["from_same_code_candidate"]:
            result = repair_rejected_admission_units_from_same_code(
                year=options.get("year"),
                track=options.get("track") or "",
                dry_run=not options["apply"],
                limit=options.get("limit"),
            )
        else:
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
