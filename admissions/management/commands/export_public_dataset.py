from django.core.management.base import BaseCommand

from admissions.services.public_dataset_exporter import export_public_dataset, write_verification_report


class Command(BaseCommand):
    help = "导出公开数据集（Excel 汇总表 + 标准 SQL + 可选章程事实包 + 脱敏网站业务库快照 + 清单与复核报告）"

    def add_arguments(self, parser):
        parser.add_argument("--output-dir", type=str, default="", help="导出根目录，默认为项目下的 datasets/")
        parser.add_argument("--skip-site-db", action="store_true", help="跳过导出整站脱敏数据库快照")
        parser.add_argument("--skip-report", action="store_true", help="跳过刷新 docs/verification-report.md")

    def handle(self, *args, **options):
        result = export_public_dataset(
            output_dir=options.get("output_dir") or None,
            include_site_db=not options["skip_site_db"],
        )
        for item in result["files"]:
            self.stdout.write(
                f"已生成 {item['rel_path']} ({item['rows']:,} 条, {item['size_human']})"
            )
        self.stdout.write(f"已生成清单：{result['manifest']}")
        if not options["skip_report"]:
            report_path = write_verification_report()
            self.stdout.write(f"已刷新核验报告：{report_path}")
        self.stdout.write(self.style.SUCCESS("公开数据集导出完成！"))
