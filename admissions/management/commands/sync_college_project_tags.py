from django.core.management.base import BaseCommand

from admissions.services.college_project_tags import PROJECT_SOURCES, sync_college_project_tags


class Command(BaseCommand):
    help = "同步教育部 985/211 工程学校名单到院校标签字段和核验证据"

    def add_arguments(self, parser):
        parser.add_argument("--project", choices=PROJECT_SOURCES.keys(), action="append", help="只同步指定工程，可重复传入")
        parser.add_argument("--reset", action="store_true", help="同步前清空对应工程旧标识")

    def handle(self, *args, **options):
        results = sync_college_project_tags(projects=options.get("project"), reset=options["reset"])
        for result in results:
            self.stdout.write(
                f"{result.project}: 名单 {result.names}，匹配院校 {result.matched}，未匹配 {len(result.unmatched)}"
            )
            if result.unmatched:
                self.stdout.write("未匹配：" + "、".join(result.unmatched))
