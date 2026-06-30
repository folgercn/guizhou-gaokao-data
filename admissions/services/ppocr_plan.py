import re
from dataclasses import dataclass, field
from decimal import Decimal

from admissions.models import AdmissionPlanOcrRow, AdmissionUnitMajor, ExamTrack


PARSER_VERSION = "ppocr_v5_bbox_v1"
SUBJECTS = "不限|化学|思想政治|生物|地理"
LANGUAGES = "不限|英语|英俄|英德|英日|英法|英西|日语|俄语|法语|德语"
COLLEGE_RE = re.compile(r"^(?P<code>\d{4})(?P<name>.+?)(?P<plan>\d*)$")
MAJOR_RE = re.compile(rf"^(?P<code>\d{{3}})(?P<name>.+?)(?P<subject>{SUBJECTS})(?P<plan>\d*)(?P<language>{LANGUAGES})(?P<years>\d)(?P<tuition>免费|待定|\d+)$")


@dataclass(frozen=True)
class OcrToken:
    text: str
    score: float
    bbox: list[int]
    page_no: int


@dataclass(frozen=True)
class OcrLine:
    text: str
    score: float
    bbox: list[int]
    page_no: int
    tokens: list[OcrToken] = field(default_factory=list)


@dataclass
class ParsedOcrPlanRow:
    row_order: int
    row_type: str
    raw_line_text: str
    source_bbox: list[int]
    confidence: float
    page_no: int
    year: int
    track: str
    batch_name: str = ""
    college_code: str = ""
    college_name: str = ""
    major_code: str = ""
    major_name: str = ""
    subject_requirement: str = ""
    plan_count: int | None = None
    language_limit: str = ""
    study_years: str = ""
    tuition: int | None = None
    notes: str = ""
    tags: list[str] = field(default_factory=list)
    review_status: str = AdmissionPlanOcrRow.ReviewStatus.OK
    issue_reason: str = ""


def lines_from_ppocr_payload(payload, page_no=1, split_x=None, line_tolerance=14):
    tokens = tokens_from_ppocr_payload(payload, page_no=page_no)
    if not tokens:
        return []
    if split_x is None:
        split_x = _auto_split_x(tokens)
    lines = []
    for left, right in ((0, split_x), (split_x, float("inf"))):
        column_tokens = [token for token in tokens if left <= _center_x(token.bbox) < right]
        lines.extend(_group_column_lines(column_tokens, line_tolerance))
    return [_line for _line in lines if not _skip_line(_line.text)]


def tokens_from_ppocr_payload(payload, page_no=1):
    result = _ppocr_result(payload)
    texts = result.get("rec_texts") or []
    scores = result.get("rec_scores") or []
    boxes = result.get("rec_boxes") or result.get("rec_polys") or result.get("dt_polys") or []
    tokens = []
    for index, text in enumerate(texts):
        value = str(text or "").strip()
        if not value:
            continue
        score = float(scores[index]) if index < len(scores) else 0
        box = _normalize_bbox(boxes[index]) if index < len(boxes) else [0, 0, 0, 0]
        tokens.append(OcrToken(text=value, score=score, bbox=box, page_no=page_no))
    return tokens


def parse_ppocr_plan_rows(payload, page_no=1, year=2026, track=ExamTrack.HISTORY):
    rows = []
    batch_name = "普通类"
    current_college = {"code": "", "name": ""}
    current_major = None
    for line in lines_from_ppocr_payload(payload, page_no=page_no):
        text = _normalize_parse_text(_clean_line(line.text))
        if _is_batch_line(text):
            batch_name = text
            current_major = None
            rows.append(_row(line, len(rows), AdmissionPlanOcrRow.RowType.BATCH, year, track, batch_name=batch_name))
            continue
        college_match = COLLEGE_RE.match(text)
        if college_match:
            current_college = college_match.groupdict()
            current_major = None
            rows.append(
                _row(
                    line,
                    len(rows),
                    AdmissionPlanOcrRow.RowType.COLLEGE,
                    year,
                    track,
                    batch_name=batch_name,
                    college_code=current_college["code"],
                    college_name=current_college["name"],
                )
            )
            continue
        major_match = MAJOR_RE.match(text)
        if major_match:
            data = major_match.groupdict()
            current_major = _row(
                line,
                len(rows),
                AdmissionPlanOcrRow.RowType.MAJOR,
                year,
                track,
                batch_name=batch_name,
                college_code=current_college.get("code", ""),
                college_name=current_college.get("name", ""),
                major_code=data["code"],
                major_name=data["name"],
                subject_requirement=data["subject"],
                plan_count=int(data["plan"]) if data["plan"] else None,
                language_limit=data["language"],
                study_years=data["years"],
                tuition=int(data["tuition"]) if data["tuition"].isdigit() else None,
                tags=_tags_for(data["name"], text),
            )
            rows.append(current_major)
            continue
        if current_major and _is_note_line(text, current_major.notes):
            current_major.notes = "\n".join(item for item in [current_major.notes, text] if item)
            current_major.source_bbox = _union_bbox([current_major.source_bbox, line.bbox])
            current_major.confidence = min(current_major.confidence, line.score)
            if line.score < 0.90:
                current_major.review_status = AdmissionPlanOcrRow.ReviewStatus.OCR_SUSPECT
                current_major.issue_reason = "low_ocr_score"
            continue
        if current_major and _major_name_is_open(current_major.major_name) and not re.match(r"^\d{3,4}", text):
            current_major.major_name += text
            current_major.source_bbox = _union_bbox([current_major.source_bbox, line.bbox])
            current_major.confidence = min(current_major.confidence, line.score)
            continue
        rows.append(_row(line, len(rows), AdmissionPlanOcrRow.RowType.UNKNOWN, year, track, batch_name=batch_name, review_status=AdmissionPlanOcrRow.ReviewStatus.MANUAL_REVIEW, issue_reason="unparsed_line"))
    return rows


def stage_ppocr_plan_rows(document, rows, overwrite_reviewed=False):
    created = 0
    updated = 0
    skipped_reviewed = 0
    active_keys = set()
    for row in rows:
        active_keys.add((row.page_no, row.row_order))
        obj, was_created = AdmissionPlanOcrRow.objects.get_or_create(
            source_document=document,
            parser_version=PARSER_VERSION,
            page_no=row.page_no,
            row_order=row.row_order,
            defaults=_row_defaults(row),
        )
        if was_created:
            created += 1
            continue
        if obj.reviewed and not overwrite_reviewed:
            skipped_reviewed += 1
            continue
        for key, value in _row_defaults(row).items():
            setattr(obj, key, value)
        obj.save()
        updated += 1
    deleted_stale = _delete_stale_unreviewed_rows(document, active_keys, overwrite_reviewed)
    return {"created": created, "updated": updated, "skipped_reviewed": skipped_reviewed, "deleted_stale": deleted_stale}


def issue_pages_for_small_sample(document, limit=10):
    rows = (
        AdmissionUnitMajor.objects.filter(source_document=document, review_status=AdmissionUnitMajor.ReviewStatus.PENDING)
        .exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK)
        .order_by("unit__batch__batch_name", "unit__college__name", "major_code")
    )
    page_scores = {}
    for row in rows:
        page_no = _source_page_from_major(row)
        if not page_no:
            continue
        score = page_scores.setdefault(page_no, {"page_no": page_no, "issues": 0, "ocr_suspect": 0, "unlinked": 0, "manual_review": 0, "missing_fields": 0})
        score["issues"] += 1
        if row.quality_status == AdmissionUnitMajor.QualityStatus.OCR_SUSPECT:
            score["ocr_suspect"] += 1
        elif row.quality_status == AdmissionUnitMajor.QualityStatus.UNLINKED:
            score["unlinked"] += 1
        elif row.quality_status == AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW:
            score["manual_review"] += 1
        if not row.plan_count or not row.subject_requirement or not row.tuition:
            score["missing_fields"] += 1
    return sorted(page_scores.values(), key=lambda item: (-item["issues"], item["page_no"]))[:limit]


def compare_staged_ppocr_with_existing(document, page_no=None):
    staged = AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version=PARSER_VERSION, row_type=AdmissionPlanOcrRow.RowType.MAJOR)
    if page_no:
        staged = staged.filter(page_no=page_no)
    existing = _existing_major_map(document)
    matched = 0
    new_rows = 0
    changed = 0
    field_diffs = {}
    examples = []
    for row in staged.order_by("page_no", "row_order"):
        key = (row.college_code, row.major_code)
        old = existing.get(key)
        if not old:
            new_rows += 1
            examples.append({"type": "new", "page_no": row.page_no, "college_code": row.college_code, "major_code": row.major_code, "major_name": row.major_name})
            continue
        matched += 1
        diffs = _field_diffs(row, old)
        if diffs:
            changed += 1
            for field in diffs:
                field_diffs[field] = field_diffs.get(field, 0) + 1
            examples.append({"type": "changed", "page_no": row.page_no, "college_code": row.college_code, "major_code": row.major_code, "diffs": diffs})
    return {
        "parser_version": PARSER_VERSION,
        "staged": staged.count(),
        "matched": matched,
        "new_rows": new_rows,
        "changed": changed,
        "field_diffs": field_diffs,
        "examples": examples[:10],
    }


def fill_cross_page_college_context(document, pages, overwrite_reviewed=False):
    pages = sorted({int(page) for page in pages})
    if not pages:
        return {"updated": 0, "missing_context": 0, "pages": []}
    current = _last_college_before_page(document, pages[0])
    updated = 0
    missing_context = 0
    rows = AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version=PARSER_VERSION, page_no__in=pages).order_by("page_no", "row_order", "id")
    for row in rows:
        if row.row_type == AdmissionPlanOcrRow.RowType.COLLEGE and row.college_code:
            current = {"code": row.college_code, "name": row.college_name}
            continue
        if row.row_type != AdmissionPlanOcrRow.RowType.MAJOR or row.college_code:
            continue
        if not current:
            missing_context += 1
            continue
        if row.reviewed and not overwrite_reviewed:
            continue
        row.college_code = current["code"]
        row.college_name = current["name"]
        row.save(update_fields=["college_code", "college_name", "updated_at"])
        updated += 1
    return {"updated": updated, "missing_context": missing_context, "pages": pages}


def _ppocr_result(payload):
    if isinstance(payload, list):
        first = payload[0] if payload else {}
        return first.get("res", first)
    return payload.get("res", payload)


def _normalize_bbox(value):
    if len(value) == 4 and all(isinstance(item, (int, float)) for item in value):
        return [int(value[0]), int(value[1]), int(value[2]), int(value[3])]
    xs = [int(point[0]) for point in value]
    ys = [int(point[1]) for point in value]
    return [min(xs), min(ys), max(xs), max(ys)]


def _auto_split_x(tokens):
    min_x = min(token.bbox[0] for token in tokens)
    max_x = max(token.bbox[2] for token in tokens)
    return (min_x + max_x) / 2


def _group_column_lines(tokens, line_tolerance):
    grouped = []
    for token in sorted(tokens, key=lambda item: (_center_y(item.bbox), item.bbox[0])):
        for group in grouped:
            if abs(group["center_y"] - _center_y(token.bbox)) <= line_tolerance:
                group["tokens"].append(token)
                group["center_y"] = sum(_center_y(item.bbox) for item in group["tokens"]) / len(group["tokens"])
                break
        else:
            grouped.append({"center_y": _center_y(token.bbox), "tokens": [token]})
    lines = []
    for group in grouped:
        tokens = sorted(group["tokens"], key=lambda item: item.bbox[0])
        text = "".join(token.text for token in tokens)
        lines.append(OcrLine(text=text, score=min(token.score for token in tokens), bbox=_union_bbox([token.bbox for token in tokens]), page_no=tokens[0].page_no, tokens=tokens))
    return lines


def _row(line, row_order, row_type, year, track, **kwargs):
    review_status = kwargs.pop("review_status", AdmissionPlanOcrRow.ReviewStatus.OK)
    issue_reason = kwargs.pop("issue_reason", "")
    if line.score < 0.90:
        review_status = AdmissionPlanOcrRow.ReviewStatus.OCR_SUSPECT
        issue_reason = issue_reason or "low_ocr_score"
    return ParsedOcrPlanRow(
        row_order=row_order,
        row_type=row_type,
        raw_line_text=line.text,
        source_bbox=line.bbox,
        confidence=line.score,
        page_no=line.page_no,
        year=year,
        track=track,
        review_status=review_status,
        issue_reason=issue_reason,
        **kwargs,
    )


def _row_defaults(row):
    return {
        "row_type": row.row_type,
        "raw_line_text": row.raw_line_text,
        "source_bbox": row.source_bbox,
        "confidence": Decimal(str(round(row.confidence, 4))),
        "year": row.year,
        "track": row.track,
        "batch_name": row.batch_name,
        "college_code": row.college_code,
        "college_name": row.college_name,
        "major_code": row.major_code,
        "major_name": row.major_name,
        "subject_requirement": row.subject_requirement,
        "plan_count": row.plan_count,
        "language_limit": row.language_limit,
        "study_years": row.study_years,
        "tuition": row.tuition,
        "notes": row.notes,
        "tags": row.tags,
        "review_status": row.review_status,
        "issue_reason": row.issue_reason,
    }


def _delete_stale_unreviewed_rows(document, active_keys, overwrite_reviewed):
    if not active_keys:
        return 0
    pages = {page_no for page_no, _row_order in active_keys}
    stale = AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version=PARSER_VERSION, page_no__in=pages)
    stale_ids = [row.id for row in stale if (row.page_no, row.row_order) not in active_keys and (overwrite_reviewed or not row.reviewed)]
    if not stale_ids:
        return 0
    deleted, _ = AdmissionPlanOcrRow.objects.filter(id__in=stale_ids).delete()
    return deleted


def _source_page_from_major(row):
    metadata = row.source_document.metadata if row.source_document_id else {}
    pages = metadata.get("admission_plan_issues", {}).get("major_pages", {})
    value = pages.get(str(row.id)) or pages.get(row.major_code)
    if value:
        return int(value)
    bbox = getattr(row, "source_bbox", None)
    if isinstance(bbox, dict) and bbox.get("page_no"):
        return int(bbox["page_no"])
    return None


def _existing_major_map(document):
    rows = AdmissionUnitMajor.objects.filter(source_document=document).select_related("unit__college", "unit__batch")
    return {(row.unit.group_code, row.major_code): row for row in rows}


def _last_college_before_page(document, page_no):
    row = (
        AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version=PARSER_VERSION, row_type=AdmissionPlanOcrRow.RowType.COLLEGE, page_no__lt=page_no)
        .exclude(college_code="")
        .order_by("-page_no", "-row_order", "-id")
        .first()
    )
    if not row:
        return None
    return {"code": row.college_code, "name": row.college_name}


def _field_diffs(staged, old):
    checks = {
        "major_name": (staged.major_name, old.major_name),
        "subject_requirement": (staged.subject_requirement, old.subject_requirement),
        "plan_count": (staged.plan_count, old.plan_count),
        "language_limit": (staged.language_limit, old.language_limit),
        "study_years": (staged.study_years, old.study_years),
        "tuition": (staged.tuition, old.tuition),
    }
    return {
        field: {"old": old_value, "new": new_value}
        for field, (new_value, old_value) in checks.items()
        if (new_value or None) != (old_value or None)
    }


def _clean_line(text):
    return re.sub(r"\s+", "", text).strip("|")


def _normalize_parse_text(text):
    text = re.sub(r"^[A-Z杰霜森]+(?=\[)", "", text)
    text = re.sub(r"^普通类(?=\d{3})", "", text)
    text = re.sub(r"^[^\d\[]+(?=\d{3}.+(" + SUBJECTS + r"))", "", text)
    text = re.sub(r"(普通类|杰森|[A-Z森杰])$", "", text)
    text = re.sub(rf"({LANGUAGES})([A艮])(?=(免费|\d+)$)", r"\g<1>4", text)
    text = re.sub(rf"({LANGUAGES})艮4(?=免费$)", r"\g<1>4", text)
    return text


def _skip_line(text):
    cleaned = _clean_line(text)
    if not cleaned:
        return True
    if "贵州省2026年普通高校招生专业目录" in cleaned:
        return True
    if cleaned.startswith("代码院校") and "再选科目" in cleaned:
        return True
    return cleaned in {"代码", "院校·专业", "再选科目计划语种", "学制", "学费", "专业", "科目", "元/年"}


def _is_batch_line(text):
    return "批" in text and ("本科" in text or "高职" in text or "专科" in text)


def _is_note_line(text, existing_notes):
    return text.startswith("[") or bool(existing_notes and not existing_notes.endswith("]"))


def _major_name_is_open(value):
    return value.count("（") + value.count("(") + value.count("《") > value.count("）") + value.count(")") + value.count("》")


def _tags_for(major_name, raw_text):
    tags = []
    for label, marker in (("预科", "preparatory"), ("民族班", "ethnic_class"), ("中外合作", "sino_foreign"), ("专项", "special_plan")):
        if label in major_name or label in raw_text:
            tags.append(marker)
    return tags


def _center_x(bbox):
    return (bbox[0] + bbox[2]) / 2


def _center_y(bbox):
    return (bbox[1] + bbox[3]) / 2


def _union_bbox(boxes):
    return [min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)]
