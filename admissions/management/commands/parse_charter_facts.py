from django.core.management.base import BaseCommand

from admissions.services.charter_facts import parse_all_charter_facts


class Command(BaseCommand):
    help = "从已保存招生章程原文抽取结构化事实/风险片段"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, help="仅处理前 N 份章程，用于小范围测试")
        parser.add_argument("--force", action="store_true", help="重新解析已存在结构化事实的章程")
        parser.add_argument("--progress-every", type=int, default=20, help="每处理 N 份章程输出一次进度")

    def handle(self, *args, **options):
        def progress(processed, total, created, updated, speed, eta_seconds):
            eta_minutes = eta_seconds / 60
            self.stdout.write(
                f"解析中: {processed}/{total}，新增 {created}，更新 {updated}，速度 {speed:.2f} 份/秒，预计剩余 {eta_minutes:.1f} 分钟"
            )
            self.stdout.flush()

        result = parse_all_charter_facts(
            limit=options.get("limit"),
            force=options["force"],
            progress=progress,
            progress_every=options["progress_every"],
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"章程结构化解析完成：待处理 {result['total']}，处理 {result['processed']} 份，新增 {result['created']}，更新 {result['updated']}"
            )
        )
        self.stdout.flush()
