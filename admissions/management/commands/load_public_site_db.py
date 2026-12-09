import gzip
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from admissions.services.public_dataset_exporter import EXCLUDED_SITE_TABLES, PUBLIC_SITE_TABLES


class Command(BaseCommand):
    help = "从公开脱敏快照 datasets/site_db/guizhou_gaokao_site_public.sql.gz 一键恢复完整网站业务数据"

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            type=str,
            default="",
            help="指定 .sql.gz 或 .sql 快照路径，默认 datasets/site_db/guizhou_gaokao_site_public.sql.gz",
        )
        parser.add_argument("--force", action="store_true", help="强制清空现有 admissions_* 业务表后导入")

    def handle(self, *args, **options):
        snapshot = (
            Path(options["path"])
            if options.get("path")
            else Path(settings.BASE_DIR) / "datasets" / "site_db" / "guizhou_gaokao_site_public.sql.gz"
        )
        if not snapshot.exists():
            raise CommandError(f"快照文件不存在：{snapshot}")

        with connection.cursor() as cursor:
            existing_tables = {
                row[0]
                for row in cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'admissions_%'"
                ).fetchall()
            }
            if not existing_tables:
                raise CommandError("未检测到数据库表结构，请先运行 `python manage.py migrate`。")

            has_data = any(
                cursor.execute(f'SELECT EXISTS(SELECT 1 FROM "{t}")').fetchone()[0]
                for t in PUBLIC_SITE_TABLES
                if t in existing_tables and t not in EXCLUDED_SITE_TABLES
            )
            if has_data and not options["force"]:
                raise CommandError("当前数据库已有网站数据；如需覆盖恢复请附加 `--force` 参数。")

        raw_sql = self._read_sql(snapshot)
        self.stdout.write(f"正在从 {snapshot} 导入公开网站数据...")

        with connection.cursor() as cursor:
            raw_conn = cursor.db.connection
            in_django_tx = raw_conn.in_transaction
            if in_django_tx:
                # 在事务（如 TestCase）内时，禁止 executescript 隐式 COMMIT 破坏外层测试事务
                statements = self._split_sql_statements(raw_sql)
                if options["force"]:
                    for table in reversed(PUBLIC_SITE_TABLES):
                        if table in existing_tables and table not in EXCLUDED_SITE_TABLES:
                            cursor.execute(f'DELETE FROM "{table}";')
                for stmt in statements:
                    upper = stmt.strip().upper()
                    if upper.startswith(("PRAGMA ", "BEGIN", "COMMIT")):
                        continue
                    cursor.execute(stmt)
            else:
                cursor.execute("PRAGMA foreign_keys = OFF;")
                if options["force"]:
                    for table in reversed(PUBLIC_SITE_TABLES):
                        if table in existing_tables and table not in EXCLUDED_SITE_TABLES:
                            cursor.execute(f'DELETE FROM "{table}";')
                raw_conn.executescript(raw_sql)
                cursor.execute("PRAGMA foreign_keys = ON;")
                fk_errors = cursor.execute("PRAGMA foreign_key_check;").fetchall()
                if fk_errors:
                    raise CommandError(f"导入后外键完整性校验失败（{len(fk_errors)} 条）：{fk_errors[:5]}")

            summary = {}
            for table in (
                "admissions_college",
                "admissions_major",
                "admissions_scoresegment",
                "admissions_admissionresult",
                "admissions_enrollmentplan",
                "admissions_chartercoverage",
                "admissions_charterfact",
            ):
                if table in existing_tables:
                    summary[table] = cursor.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]

        for table, cnt in summary.items():
            self.stdout.write(f"  - {table}: {cnt:,} 条")
        self.stdout.write(self.style.SUCCESS("公开网站数据库恢复完成（外键校验 0 异常）！"))

    def _read_sql(self, path):
        if path.suffix.lower() == ".gz":
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                return fh.read()
        return path.read_text(encoding="utf-8")

    def _split_sql_statements(self, sql_text):
        """Split SQL text into single statements safely respecting single-quoted literals and comments."""
        statements = []
        buf = []
        in_str = False
        i = 0
        n = len(sql_text)
        while i < n:
            ch = sql_text[i]
            if not in_str and ch == "-" and i + 1 < n and sql_text[i + 1] == "-":
                nl = sql_text.find("\n", i)
                if nl == -1:
                    break
                i = nl + 1
                continue
            buf.append(ch)
            if ch == "'":
                if in_str and i + 1 < n and sql_text[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                in_str = not in_str
            elif ch == ";" and not in_str:
                stmt = "".join(buf).strip()
                if stmt:
                    statements.append(stmt)
                buf = []
            i += 1
        tail = "".join(buf).strip()
        if tail:
            statements.append(tail)
        return statements
