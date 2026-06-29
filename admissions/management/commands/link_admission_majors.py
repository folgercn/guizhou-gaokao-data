from django.core.management.base import BaseCommand

from admissions.services.major_linker import link_admission_majors_to_catalog


class Command(BaseCommand):
    help = "将招生专业目录中的专业关联到国家专业目录"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="最多处理多少条")
        parser.add_argument("--force", action="store_true", help="重新关联已有专业目录引用的记录")
        parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")

    def handle(self, *args, **options):
        def progress(index, total, linked, skipped, cleared):
            self.stdout.write(f"关联中: {index}/{total}，已关联 {linked}，跳过 {skipped}，清理 {cleared}")
            self.stdout.flush()

        result = link_admission_majors_to_catalog(
            limit=options.get("limit"),
            force=options["force"],
            dry_run=not options["apply"],
            progress=progress,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"招生专业关联{'写入' if options['apply'] else '预览'}完成：总计 {result['total']}，单专业 {result['linked']}，跳过 {result['skipped']}"
                f"，专业类 {result['category_linked']}，清理 {result['cleared']}"
            )
        )
