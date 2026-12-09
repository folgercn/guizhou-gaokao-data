from django.core.management.base import BaseCommand

from admissions.services.admission_result_audit import audit_admission_results


class Command(BaseCommand):
    help = "复核指定年份投档/录取结果：PDF 序号一致性、字段与单调性、一分一段位次校验及 Excel 交叉对账"

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, required=True, help="要复核的年份（如 2025、2026）")
        parser.add_argument("--excel", type=str, default="", help="可选：用于交叉对账的本地汇总 Excel 路径")
        parser.add_argument("--limit", type=int, default=15, help="每类问题最多展示多少条样例")

    def handle(self, *args, **options):
        year = options["year"]
        limit = options["limit"]
        report = audit_admission_results(year=year, excel_path=options.get("excel") or None)

        self.stdout.write(f"=== {year} 年投档/录取结果复核报告 ===")
        self.stdout.write(f"1. PDF 原件 vs 数据库行数核验 ({len(report.document_checks)} 份):")
        if not report.document_checks:
            self.stdout.write(self.style.WARNING(f"  [WARN] 未找到 {year} 年的录取/投档源文档！"))
        for doc in report.document_checks:
            flag = "OK" if doc["ok"] else "FAIL"
            skipped_note = f" skipped={doc['skipped_rows']}" if doc.get("skipped_rows") else ""
            self.stdout.write(
                f"  [{flag}] Doc {doc['document_id']} | parser={doc['parser']} | "
                f"parsed={doc['parsed_rows']} max_seq={doc['max_seq']} db={doc['db_count']}{skipped_note} "
                f"missing={doc['missing_count']} | {doc['title']}"
            )
            for ex in doc.get("skipped_examples") or []:
                self.stdout.write(f"      [跳过记录] seq={ex.get('seq')} {ex.get('college_code')} {ex.get('college_name')} ({ex.get('reason')})")

        self.stdout.write(f"2. 字段合法性检查: 发现 {len(report.field_issues)} 条问题")
        for issue in report.field_issues[:limit]:
            self.stdout.write(f"  - [{issue.category}] {issue.detail}")

        self.stdout.write(f"3. 同批次分数-位次单调性检查: 发现 {len(report.monotonicity_issues)} 条提示")
        for issue in report.monotonicity_issues[:limit]:
            self.stdout.write(f"  - [{issue.category}] {issue.detail}")

        self.stdout.write(
            f"4. 官方一分一段位次校验: 已校验 {report.segment_checked_count} 条"
            f"（含高分合并档 {report.segment_merged_top_count} 条），异常 {len(report.segment_issues)} 条"
        )
        for issue in report.segment_issues[:limit]:
            self.stdout.write(f"  - [{issue.category}] {issue.detail}")

        recon = report.excel_reconciliation
        if recon:
            self.stdout.write("5. 本地 Excel 全量交叉对账:")
            self.stdout.write(
                f"  Excel 行数={recon['excel_total']} (唯一键={recon['excel_unique_keys']}, 重复键={recon['excel_duplicate_keys']}), "
                f"DB 总行数={recon['db_row_total']} (唯一键={recon['db_total']}, 重复键={recon['db_duplicate_keys']})"
            )
            self.stdout.write(
                f"  完全一致={recon['exact_matches']}, 仅名称文本差异={len(recon['name_diffs'])}, "
                f"数值差异={len(recon['value_mismatches'])}, 同键数量差异={len(recon['count_mismatches'])}, "
                f"仅Excel有={len(recon['only_in_excel'])}, 仅官方PDF有={recon['only_in_pdf_count']}"
            )
            if recon["only_in_pdf_by_batch"]:
                self.stdout.write(f"  仅官方PDF有(按批次): {recon['only_in_pdf_by_batch']}")
            for cm in recon["count_mismatches"][:limit]:
                self.stdout.write(f"  - [同键行数差异] {cm['key']}: PDF={cm['pdf_count']} vs Excel={cm['excel_count']}")
            for diff in recon["value_mismatches"][:limit]:
                self.stdout.write(f"  - [数值差异] {diff['key']}: PDF={diff['pdf']} vs Excel={diff['excel']}")
            for diff in recon["name_diffs"][:limit]:
                self.stdout.write(
                    f"  - [名称差异] {diff['key']}: PDF=({diff['pdf']['college_name']} / {diff['pdf']['major_name']}) "
                    f"vs Excel=({diff['excel']['college_name']} / {diff['excel']['major_name']})"
                )
            for item in recon["only_in_excel"][:limit]:
                self.stdout.write(f"  - [仅Excel有] {item}")

        if report.has_blocking_errors:
            self.stdout.write(self.style.ERROR("复核结论：存在需要订正的问题！"))
        else:
            self.stdout.write(self.style.SUCCESS("复核结论：全部校验通过，无阻塞性解析错误。"))
