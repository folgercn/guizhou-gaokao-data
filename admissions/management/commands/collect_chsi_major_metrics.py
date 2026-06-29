from django.core.management.base import BaseCommand

from admissions.services.chsi_major_metrics import collect_chsi_major_metrics


class Command(BaseCommand):
    help = "采集阳光高考院校专业满意度和专业推荐指标"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="最多采集多少所")
        parser.add_argument("--force", action="store_true", help="重新解析并覆盖已有指标")
        parser.add_argument("--delay", type=float, default=0.2, help="每所院校采集后的等待秒数")

    def handle(self, *args, **options):
        def progress(index, total, collected, skipped, no_data, failed, metrics, speed, eta):
            self.stdout.write(
                f"采集中: {index}/{total}，已采院校 {collected}，跳过 {skipped}，无数据 {no_data}，失败 {failed}，"
                f"已入库指标 {metrics}，速度 {speed:.2f} 所/秒，预计剩余 {eta / 60:.1f} 分钟"
            )
            self.stdout.flush()

        result = collect_chsi_major_metrics(
            limit=options.get("limit"),
            force=options["force"],
            delay=options["delay"],
            progress=progress,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"专业评价采集完成：总计 {result['total']}，已采院校 {result['collected']}，"
                f"跳过 {result['skipped']}，无数据 {result['no_data']}，失败 {result['failed']}，入库指标 {result['metrics']}"
            )
        )
