import re
import subprocess
from dataclasses import dataclass

from admissions.models import AdmissionBatch, AdmissionResult, AdmissionUnit, AdmissionUnitMajor, College, ExamTrack, SourceDocument
from admissions.services.college_integrity import invalid_college_name_reason
from admissions.services.document_utils import document_storage_path


RESULT_RE_4 = re.compile(
    r"^\s*\d+\s+(?P<college_code>\d{4})\s+(?P<college_name>.+?)\s+"
    r"(?P<major_code>\d{3})\s+(?P<major_name>.*?)\s+"
    r"(?P<count_a>\d+)\s+(?P<count_b>\d+)\s+(?P<min_score>\d+)\s+(?P<min_rank>\d+)\s*$"
)
RESULT_RE_3 = re.compile(
    r"^\s*\d+\s+(?P<college_code>\d{4})\s+(?P<college_name>.+?)\s+"
    r"(?P<major_code>\d{3})\s+(?P<major_name>.*?)\s+"
    r"(?P<count_a>\d+)\s+(?P<min_score>\d+)\s+(?P<min_rank>\d+)\s*$"
)
RESULT_RE_2 = re.compile(
    r"^\s*\d+\s+(?P<college_code>\d{4})\s+(?P<college_name>.+?)\s+"
    r"(?P<major_code>\d{3})\s+(?P<major_name>.*?)\s+"
    r"(?P<count_a>\d+)\s+(?P<count_b>\d+)\s*$"
)
RESULT_RE_1 = re.compile(
    r"^\s*\d+\s+(?P<college_code>\d{4})\s+(?P<college_name>.+?)\s+"
    r"(?P<major_code>\d{3})\s+(?P<major_name>.*?)\s+"
    r"(?P<count_a>\d+)\s*$"
)


@dataclass
class ParsedAdmissionResult:
    batch_name: str
    track: str
    result_kind: str
    college_code: str
    college_name: str
    major_code: str
    major_name: str
    plan_count: int | None
    admitted_count: int | None
    min_score: int | None
    min_rank: int | None
    lowest_volunteer: int | None = None
    exam_type: str = ""


def parse_admission_result_document(document_id, dry_run=False, force=False, progress=None):
    document = SourceDocument.objects.select_related("source").get(id=document_id)
    existing = document.metadata.get("admission_result_parse", {})
    if existing.get("status") == "success" and not dry_run and not force:
        return {"parsed": 0, "created": 0, "updated": 0, "skipped": True}
    rows = extract_admission_result_rows(document)
    if dry_run:
        return {"parsed": len(rows), "created": 0, "updated": 0, "rows": rows}
    if force:
        AdmissionResult.objects.filter(source_document=document).delete()
    result = save_admission_result_rows(rows, document, progress=progress)
    result["parsed"] = len(rows)
    _mark_parsed(document, len(rows), rows[0].track if rows else "")
    return result


def extract_admission_result_rows(document):
    path = document_storage_path(document)
    if not path or not path.exists():
        raise FileNotFoundError("本地投档/录取 PDF 不存在")
    text = subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True, timeout=300)
    context = _document_context(document.title)
    return parse_result_lines(text.splitlines(), context)


def parse_result_lines(lines, context):
    rows = []
    pending_fragments = []
    previous = None
    for raw_line in lines:
        line = raw_line.rstrip()
        match = _match_result_line(line)
        if match:
            data = match.groupdict()
            inline_major, inline_exam_type = _split_major_and_exam_type(data["major_name"])
            if pending_fragments and inline_major and previous:
                previous.major_name += "".join(pending_fragments)
                pending_fragments = []
            prefix = ""
            if pending_fragments and not inline_major:
                prefix = "".join(pending_fragments)
                pending_fragments = []
            row = _row_from_match(data, context, prefix + inline_major)
            row.exam_type = inline_exam_type
            rows.append(row)
            previous = row
            continue
        fragment = _candidate_fragment(line)
        if not fragment:
            continue
        if previous and _has_open_group(previous.major_name):
            previous.major_name += fragment
        else:
            pending_fragments.append(fragment)
    if pending_fragments and previous:
        previous.major_name += "".join(pending_fragments)
    return rows


def save_admission_result_rows(rows, document, progress=None):
    created = 0
    updated = 0
    skipped = 0
    total = len(rows)
    for index, row in enumerate(rows, start=1):
        if invalid_college_name_reason(row.college_name):
            skipped += 1
            if progress and (index == 1 or index % 1000 == 0 or index == total):
                progress(index, total, created, updated)
            continue
        college, _ = College.objects.get_or_create(name=row.college_name)
        batch, _ = AdmissionBatch.objects.get_or_create(
            year=2025,
            province="贵州",
            category="普通类",
            track=row.track,
            batch_name=row.batch_name,
            defaults={"volunteer_unit_type": "院校/专业代码", "source_url": document.url},
        )
        unit, _ = AdmissionUnit.objects.update_or_create(
            batch=batch,
            college=college,
            group_code=row.college_code,
            defaults={"group_name": row.college_name, "source_document": document, "notes": "投档/录取结果中的4位院校代码，未覆盖院校国标代码。"},
        )
        unit_major, _ = AdmissionUnitMajor.objects.update_or_create(
            unit=unit,
            major_code=row.major_code,
            major_name=row.major_name,
            defaults={"source_document": document},
        )
        admission_result = AdmissionResult.objects.filter(year=2025, batch=batch, college=college, unit=unit, unit_major=unit_major, source_document=document).first()
        defaults = {
            "min_score": row.min_score,
            "min_rank": row.min_rank,
            "plan_count": row.plan_count,
            "admitted_count": row.admitted_count,
            "notes": _result_notes(row),
        }
        if admission_result:
            for field, value in defaults.items():
                setattr(admission_result, field, value)
            admission_result.save(update_fields=[*defaults.keys(), "updated_at"])
            updated += 1
        else:
            AdmissionResult.objects.create(year=2025, batch=batch, college=college, unit=unit, unit_major=unit_major, source_document=document, **defaults)
            created += 1
        if progress and (index == 1 or index % 1000 == 0 or index == total):
            progress(index, total, created, updated)
    return {"created": created, "updated": updated, "skipped": skipped}


def _row_from_match(data, context, major_name):
    count_a = int(data["count_a"])
    count_b = int(data["count_b"]) if data.get("count_b") else None
    result_kind = context["result_kind"]
    is_zero投档_row = result_kind == "投档" and count_b is None and not data.get("min_score")
    admitted_count = 0 if is_zero投档_row else count_a
    return ParsedAdmissionResult(
        batch_name=context["batch_name"],
        track=context["track"],
        result_kind=result_kind,
        college_code=data["college_code"],
        college_name=data["college_name"].strip(),
        major_code=data["major_code"],
        major_name=major_name,
        plan_count=count_a if result_kind == "投档" and (count_b is not None or is_zero投档_row) else None,
        admitted_count=count_b if result_kind == "投档" and count_b is not None else admitted_count,
        lowest_volunteer=count_b if result_kind == "录取" else None,
        min_score=int(data["min_score"]) if data.get("min_score") else None,
        min_rank=int(data["min_rank"]) if data.get("min_rank") else None,
    )


def _document_context(title):
    track = ExamTrack.HISTORY if "历史" in title else ExamTrack.PHYSICS
    result_kind = "投档" if "投档" in title else "录取"
    batch_name = re.sub(r"^贵州省2025年高考", "", title)
    batch_name = re.sub(r"（首选科目[物理历史]+）$", "", batch_name)
    batch_name = batch_name.replace("投档情况", "").replace("录取情况", "")
    batch_name = batch_name.replace("普通类", "", 1) if batch_name.startswith("普通类") else batch_name
    return {"track": track, "result_kind": result_kind, "batch_name": batch_name}


def _candidate_fragment(line):
    text = line.strip()
    if not text or _is_noise_line(text):
        return ""
    if _match_result_line(line):
        return ""
    return _clean_fragment(text)


def _clean_fragment(text):
    return re.sub(r"\s+", "", text)


def _split_major_and_exam_type(text):
    compact = _clean_fragment(text)
    for exam_type in (
        "一般统考生",
        "国家公费师范生(国家专项计划)",
        "国家公费师范生",
        "国家免费医学生",
        "优师专项",
        "国家专项计划",
        "地方专项计划",
        "民族班",
        "少数民族预科",
        "预科",
    ):
        if compact.endswith(exam_type):
            return compact[: -len(exam_type)], exam_type
    return compact, ""


def _is_noise_line(text):
    return (
        text.startswith("贵州省2025年")
        or text.startswith("（首选科目")
        or text.startswith("序号")
        or text.startswith("院校")
        or text.startswith("代码")
        or text.startswith("第")
        or "院校名称" in text
        or "专业名称" in text
        or "最低分" in text
        or "低位次" in text
    )


def _match_result_line(line):
    return RESULT_RE_4.match(line) or RESULT_RE_3.match(line) or RESULT_RE_2.match(line) or RESULT_RE_1.match(line)


def _result_notes(row):
    notes = [row.result_kind]
    if row.exam_type:
        notes.append(f"招考类型：{row.exam_type}")
    if row.lowest_volunteer is not None:
        notes.append(f"录取最低志愿：{row.lowest_volunteer}")
    return "；".join(notes)


def _has_open_group(text):
    return text.count("(") > text.count(")") or text.count("（") > text.count("）")


def _mark_parsed(document, parsed_rows, track):
    metadata = dict(document.metadata)
    metadata["admission_result_parse"] = {
        "status": "success",
        "parser": "pdftotext_layout_v1",
        "track": track,
        "parsed_rows": parsed_rows,
    }
    document.metadata = metadata
    document.status = SourceDocument.Status.PARSED
    document.save(update_fields=["metadata", "status", "updated_at"])
