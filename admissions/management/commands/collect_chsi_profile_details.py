from django.core.management.base import BaseCommand

from admissions.services.chsi_profile_detail import collect_chsi_profile_details


class Command(BaseCommand):
    help = "采集阳光高考院校详情页的学校简介、官网和招生网址"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="最多采集多少所")
        parser.add_argument("--force", action="store_true", help="重新采集已有简介的院校")
        parser.add_argument("--delay", type=float, default=0.2, help="每所院校采集后的等待秒数")

    def handle(self, *args, **options):
        def progress(index, total, collected, skipped, failed, speed, eta):
            self.stdout.write(
                f"采集中: {index}/{total}，新增/更新简介 {collected}，跳过 {skipped}，失败 {failed}，速度 {speed:.2f} 所/秒，预计剩余 {eta / 60:.1f} 分钟"
            )
            self.stdout.flush()

        result = collect_chsi_profile_details(
            limit=options.get("limit"),
            force=options["force"],
            delay=options["delay"],
            progress=progress,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"院校简介采集完成：总计 {result['total']}，新增/更新 {result['collected']}，跳过 {result['skipped']}，失败 {result['failed']}"
            )
        )
