import csv
import io
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from admissions.models import AdmissionBatch, AdmissionUnit, AdmissionUnitMajor, College, EnrollmentPlan, ExamTrack, SourceDocument
from admissions.services.college_integrity import invalid_college_name_reason
from admissions.services.document_utils import document_storage_path


SUBJECTS = "不限|化学|思想政治|生物|地理"
LANGUAGES = "不限|英语|英俄|英德|英日|英法|英西|日语|俄语|法语|德语"
MAJOR_RE = re.compile(rf"^(?P<code>\d{{3}})(?P<name>.+?)(?P<subject>{SUBJECTS})(?P<plan>\d*)(?P<language>{LANGUAGES})(?P<years>\d)(?P<tuition>免费|待定|\d+)$")
COLLEGE_RE = re.compile(r"^(?P<code>\d{4})(?P<name>.+?)(?P<plan>\d*)$")


@dataclass
class ParsedPlanMajor:
    batch_name: str
    college_code: str
    college_name: str
    major_code: str
    major_name: str
    subject_requirement: str
    plan_count: int | None
    language_limit: str
    study_years: str
    tuition: int | None
    notes: list[str] = field(default_factory=list)


def parse_admission_plan_document(document_id, page_from=None, page_to=None, dry_run=False, limit_pages=None, progress=None, force=False):
    document = SourceDocument.objects.select_related("source").get(id=document_id)
    existing = document.metadata.get("admission_plan_parse", {})
    if existing.get("status") == "success" and not dry_run and not force:
        return {"parsed": 0, "created": 0, "updated": 0, "skipped": True}
    pdf_path = document_storage_path(document)
    if not pdf_path or not pdf_path.exists():
        raise FileNotFoundError("本地 PDF 不存在")
    track = _track_from_title(document.title)
    pages = document.metadata.get("admission_plan_text", {}).get("pages") or page_to or page_from
    start = page_from or 1
    end = page_to or pages
    if limit_pages:
        end = min(end, start + limit_pages - 1)

    use_ocr = document.metadata.get("admission_plan_text", {}).get("status") == "low_quality"
    column_lines = []
    for page in range(start, end + 1):
        column_lines.extend(page_ocr_column_lines(pdf_path, page) if use_ocr else page_column_lines(pdf_path, page))
        if progress and (page == start or page % 10 == 0 or page == end):
            progress("pages", page - start + 1, end - start + 1, 0, 0)
    rows = parse_plan_lines(column_lines)
    if dry_run:
        return {"parsed": len(rows), "created": 0, "updated": 0, "rows": rows}
    result = save_plan_rows(rows, document, track, progress=progress, create_missing_colleges=not use_ocr)
    result["parsed"] = len(rows)
    _mark_parsed(document, len(rows), track, "tesseract_tsv_v1" if use_ocr else "pdftotext_tsv_v1")
    return result


def page_column_lines(pdf_path, page):
    output = subprocess.check_output(["pdftotext", "-f", str(page), "-l", str(page), "-tsv", str(pdf_path), "-"], text=True, timeout=60)
    reader = csv.DictReader(io.StringIO(output), delimiter="\t")
    words = []
    for row in reader:
        if row.get("level") != "5" or not row.get("text") or row["text"].startswith("###"):
            continue
        words.append({"left": float(row["left"]), "top": float(row["top"]), "text": row["text"]})
    return _column_lines(words, 306)


def page_ocr_column_lines(pdf_path, page):
    with tempfile.TemporaryDirectory(prefix="admission-plan-ocr-") as tmpdir:
        image_prefix = Path(tmpdir) / "page"
        image_path = image_prefix.with_suffix(".png")
        subprocess.check_call(
            ["pdftoppm", "-singlefile", "-f", str(page), "-l", str(page), "-r", "200", "-png", str(pdf_path), str(image_prefix)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
        )
        output = subprocess.check_output(["tesseract", str(image_path), "stdout", "-l", "chi_sim+eng", "--psm", "6", "tsv"], text=True, timeout=120)
    return ocr_tsv_column_lines(output)


def ocr_tsv_column_lines(output):
    reader = csv.DictReader(io.StringIO(output), delimiter="\t")
    words = []
    page_width = 1700
    for row in reader:
        if row.get("level") == "1" and row.get("width"):
            page_width = int(float(row["width"]))
        if row.get("level") != "5" or not row.get("text") or row["text"].startswith("###"):
            continue
        text = row["text"].strip()
        if not text:
            continue
        words.append({"left": float(row["left"]), "top": float(row["top"]), "text": text})
    return _column_lines(words, page_width / 2, top_min=140, top_max=2160, line_tolerance=12)


def parse_plan_lines(column_lines):
    parsed = []
    batch_name = "普通类"
    current_college = None
    current_major = None
    for text in column_lines:
        text = _clean_line(text)
        if _skip_line(text):
            continue
        if "批" in text and ("本科" in text or "高职" in text or "专科" in text):
            batch_name = text
            current_major = None
            continue
        college_match = COLLEGE_RE.match(text)
        if college_match:
            candidate = college_match.groupdict()
            current_college = None if invalid_college_name_reason(_base_college_name(candidate["name"])) else candidate
            current_major = None
            continue
        major_match = MAJOR_RE.match(text)
        if major_match and current_college:
            data = major_match.groupdict()
            current_major = ParsedPlanMajor(
                batch_name=batch_name,
                college_code=current_college["code"],
                college_name=current_college["name"],
                major_code=data["code"],
                major_name=data["name"],
                subject_requirement=data["subject"],
                plan_count=int(data["plan"]) if data["plan"] else None,
                language_limit=data["language"],
                study_years=data["years"],
                tuition=int(data["tuition"]) if data["tuition"].isdigit() else None,
            )
            parsed.append(current_major)
            continue
        if current_major and (text.startswith("[") or _note_is_open(current_major)):
            current_major.notes.append(text)
        elif current_college and current_major is None and not re.match(r"^\d{3,4}", text):
            current_college["name"] += text
        elif current_major and not re.match(r"^\d{3,4}", text):
            current_major.major_name += text
    return parsed


def save_plan_rows(rows, document, track, progress=None, create_missing_colleges=True):
    created = 0
    updated = 0
    skipped = 0
    total = len(rows)
    for index, row in enumerate(rows, start=1):
        college = _college_for_plan(row.college_name, create_missing_colleges)
        if not college:
            skipped += 1
            if progress and (index == 1 or index % 500 == 0 or index == total):
                progress("save", index, total, created, updated)
            continue
        batch, _ = AdmissionBatch.objects.get_or_create(
            year=2026,
            province="贵州",
            category="普通类",
            track=track,
            batch_name=row.batch_name,
            defaults={"volunteer_unit_type": "院校/专业代码", "source_url": document.url},
        )
        unit, _ = AdmissionUnit.objects.update_or_create(
            batch=batch,
            college=college,
            group_code=row.college_code,
            defaults={"group_name": row.college_name, "source_document": document, "notes": "招生专业目录中的4位院校代码，未覆盖院校国标代码。"},
        )
        unit_major, was_created = AdmissionUnitMajor.objects.update_or_create(
            unit=unit,
            major_code=row.major_code,
            major_name=row.major_name,
            defaults={
                "plan_count": row.plan_count,
                "tuition": row.tuition,
                "study_years": row.study_years,
                "subject_requirement": row.subject_requirement,
                "language_limit": row.language_limit,
                "body_limit": _joined_notes(row.notes),
                "source_document": document,
                "is_sino_foreign": "中外合作" in row.major_name or "合作办学" in _joined_notes(row.notes),
            },
        )
        plan = EnrollmentPlan.objects.filter(year=2026, batch=batch, unit=unit, unit_major=unit_major).first()
        if not plan:
            EnrollmentPlan.objects.create(year=2026, batch=batch, unit=unit, unit_major=unit_major, plan_count=row.plan_count or 0, source_document=document)
        else:
            plan.plan_count = row.plan_count or 0
            plan.source_document = document
            plan.save(update_fields=["plan_count", "source_document", "updated_at"])
        if was_created:
            created += 1
        else:
            updated += 1
        if progress and (index == 1 or index % 500 == 0 or index == total):
            progress("save", index, total, created, updated)
    return {"created": created, "updated": updated, "skipped": skipped}


def _column_lines(words, split_x, top_min=55, top_max=770, line_tolerance=3):
    lines = []
    for left, right in ((0, split_x), (split_x, 9999)):
        side_words = [word for word in words if left <= word["left"] < right and top_min < word["top"] < top_max]
        grouped = []
        for word in sorted(side_words, key=lambda item: (item["top"], item["left"])):
            for line in grouped:
                if abs(line["top"] - word["top"]) < line_tolerance:
                    line["words"].append(word)
                    line["top"] = (line["top"] + word["top"]) / 2
                    break
            else:
                grouped.append({"top": word["top"], "words": [word]})
        lines.extend("".join(word["text"] for word in sorted(line["words"], key=lambda item: item["left"])) for line in grouped)
    return lines


def _clean_line(text):
    return re.sub(r"\s+", "", text).strip()


def _skip_line(text):
    return (
        not text
        or text.startswith("代码院校")
        or text in {"制元/年", "普通类", "其他院校", "军队院校", "公安类"}
        or "本本本" in text
        or re.match(r"^\d+/\d+$", text)
    )


def _track_from_title(title):
    return ExamTrack.HISTORY if "历史" in title else ExamTrack.PHYSICS


def _base_college_name(label):
    return re.split(r"[（(〈<]", label, maxsplit=1)[0].strip(" ：:，,。._")


def _college_for_plan(label, create_missing):
    base_name = _base_college_name(label)
    if invalid_college_name_reason(base_name):
        return None
    college = College.objects.filter(name=base_name).order_by("-code").first()
    if college:
        return college
    if not create_missing:
        return None
    college, _ = College.objects.get_or_create(name=base_name, defaults={"province": _province_from_college_label(label)})
    return college


def _province_from_college_label(label):
    match = re.search(r"[（(]([^（）()]+)", label)
    return match.group(1)[:2] if match else ""


def _joined_notes(notes):
    return "\n".join(notes)


def _note_is_open(row):
    return bool(row.notes and not row.notes[-1].endswith("]"))


def _mark_parsed(document, parsed_rows, track, parser):
    metadata = dict(document.metadata)
    metadata["admission_plan_parse"] = {
        "status": "success",
        "parser": parser,
        "track": track,
        "parsed_rows": parsed_rows,
    }
    document.metadata = metadata
    document.save(update_fields=["metadata", "updated_at"])
