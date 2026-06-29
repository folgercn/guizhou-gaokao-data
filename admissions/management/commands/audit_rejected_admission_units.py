from django.core.management.base import BaseCommand

from admissions.services.admission_integrity import rejected_college_admission_units


class Command(BaseCommand):
    help = "列出关联到已废弃院校的招生单元"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50, help="最多显示 N 条，0 表示不限制")
        parser.add_argument("--year", type=int, help="按年份过滤")
        parser.add_argument("--track", choices=["history", "physics"], help="按首选科目过滤")
        parser.add_argument("--triage", choices=["safe", "manual", "risk"], default="", help="按处理建议过滤")
        parser.add_argument("--weak-candidate-count", type=int, help="只显示可链接弱候选数量等于 N 的单元")

    def handle(self, *args, **options):
        result = rejected_college_admission_units(
            limit=options["limit"],
            year=options.get("year"),
            track=options.get("track") or "",
            triage_level=options["triage"],
            weak_candidate_count=options["weak_candidate_count"],
        )
        rows = result["rows"]
        self.stdout.write(
            f"已废弃院校关联招生单元：总数 {result['total']}，显示 {len(rows)}，"
            f"有候选 {result['with_candidates']}，无候选 {result['without_candidates']}，"
            f"建议过滤 {options['triage'] or '全部'}，"
            f"弱候选数过滤 {options['weak_candidate_count'] if options['weak_candidate_count'] is not None else '全部'}"
        )
        for item in rows:
            unit = item["unit"]
            majors = "；".join(f"{code}{name}" for code, name in item["major_examples"]) or "-"
            candidates = " / ".join(candidate.college.name for candidate in item["repair_candidates"]) or "-"
            same_code_candidates = " / ".join(college.name for college in item["same_code_candidates"]) or "-"
            weak_candidates = " / ".join(_weak_candidate_label(row) for row in item["weak_candidates"]) or "-"
            triage = item["triage"]
            source_title = unit.source_document.title if unit.source_document else "-"
            self.stdout.write(
                f"- 单元#{unit.id} 院校#{unit.college_id} {unit.college.name or '<空>'} "
                f"{unit.batch.get_track_display()} {unit.batch.batch_name} {unit.group_code}；"
                f"专业 {item['major_count']}；候选 {candidates}；同代码 {same_code_candidates}；弱候选 {weak_candidates}；"
                f"建议 {triage['label']}；来源 {source_title}；样例 {majors}"
            )
            self.stdout.write(f"  处理说明：{triage['detail']}")
            if item["source_context"]:
                self.stdout.write(f"  原文片段：{item['source_context'][:180]}")


def _weak_candidate_label(row):
    return f"{row['name']}#{row['college'].id}" if row["college"] else row["name"]
