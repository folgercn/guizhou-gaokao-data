from django.core.management.base import BaseCommand

from admissions.services.admission_integrity import purge_rejected_plan_unit, purge_rejected_plan_units


class Command(BaseCommand):
    help = "清理已废弃院校下无录取结果引用的招生计划污染单元"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, required=True, help="招生计划年份")
        parser.add_argument("--track", choices=["history", "physics"], default="", help="按首选科目过滤")
        parser.add_argument("--limit", type=int, help="最多处理 N 条")
        parser.add_argument("--unit-id", type=int, help="只处理指定招生单元")
        parser.add_argument("--apply", action="store_true", help="真正删除，默认只预览")

    def handle(self, *args, **options):
        dry_run = not options["apply"]
        if options["unit_id"]:
            result = {"checked": 1, "purged": 0, "skipped": 0, "items": []}
            item = purge_rejected_plan_unit(options["unit_id"], dry_run=dry_run)
            result[item["action"]] += 1
            result["items"].append(item)
        else:
            result = purge_rejected_plan_units(
                year=options["year"],
                track=options["track"],
                dry_run=dry_run,
                limit=options["limit"],
            )
        self.stdout.write(
            f"污染计划单元清理{'预览' if dry_run else '执行'}："
            f"检查 {result['checked']}，可清理/已清理 {result['purged']}，跳过 {result['skipped']}"
        )
        for item in result["items"]:
            reason = f"；原因 {item['reason']}" if item["reason"] else ""
            self.stdout.write(
                f"- {item['action']} 单元#{item['unit_id']} {item['year']} {item['track']} "
                f"{item['batch']} {item['group_code']} {item['college'] or '<空>'}；"
                f"专业 {item['major_count']}；计划 {item['plan_count']}{reason}"
            )
        if dry_run:
            self.stdout.write("预览未写库；确认无误后追加 --apply。")
