import re
from pathlib import Path

from django.conf import settings
from django.db.models import Count
from django.utils import timezone

from admissions.models import AdmissionUnitMajor
from admissions.services.ocr_noise_audit import ocr_noise_reasons


OCR_REASON_LABELS = {
    "empty": "空名称",
    "field_leak": "字段串入",
    "latin_fragment": "短英文碎片",
    "latin_run": "连续英文噪声",
    "long_digit_run": "长数字串",
    "mojibake": "乱码",
    "too_long": "过长",
    "unbalanced_bracket": "括号不完整",
}


def attach_plan_major_review_info(rows):
    for row in rows:
        row.review_info = plan_major_review_info(row)


def plan_major_review_info(row):
    document = row.source_document or row.unit.source_document
    reasons = ocr_noise_reasons(row.major_name)
    return {
        "catalog_status": _catalog_status(row),
        "ocr_reasons": [{"value": reason, "label": OCR_REASON_LABELS.get(reason, reason)} for reason in reasons],
        "source_document": document,
        "source_context": _source_context(document, row),
    }


def update_plan_major_review(row, user, review_status, review_note):
    valid_statuses = {value for value, _label in AdmissionUnitMajor.ReviewStatus.choices}
    status = review_status if review_status in valid_statuses else AdmissionUnitMajor.ReviewStatus.PENDING
    note = str(review_note or "").strip()
    row.review_status = status
    row.review_note = note
    if status == AdmissionUnitMajor.ReviewStatus.PENDING:
        row.reviewed_by = None
        row.reviewed_at = None
    else:
        row.reviewed_by = user if getattr(user, "is_authenticated", False) else None
        row.reviewed_at = timezone.now()
    row.save(update_fields=["review_status", "review_note", "reviewed_by", "reviewed_at", "updated_at"])
    return row


def bulk_update_plan_major_review(
    year=2026,
    review_status=AdmissionUnitMajor.ReviewStatus.CONFIRMED,
    review_note="",
    user=None,
    track="",
    quality_status="",
    special_type="",
    current_review_status="",
    issues_only=False,
    limit=None,
    dry_run=True,
):
    status = _valid_review_status(review_status)
    rows = AdmissionUnitMajor.objects.filter(unit__batch__year=year).select_related("unit__batch", "unit__college")
    if track:
        rows = rows.filter(unit__batch__track=track)
    if quality_status:
        rows = rows.filter(quality_status=quality_status)
    if special_type:
        rows = rows.filter(special_type=special_type)
    if current_review_status:
        rows = rows.filter(review_status=current_review_status)
    if issues_only:
        rows = rows.exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK)
    rows = rows.order_by("unit__batch__track", "unit__college__name", "major_code")
    if limit:
        ids = list(rows.values_list("id", flat=True)[:limit])
        rows = AdmissionUnitMajor.objects.filter(id__in=ids).select_related("unit__batch", "unit__college").order_by("unit__batch__track", "unit__college__name", "major_code")
    total = rows.count()
    examples = _review_update_examples(rows, limit=10)
    if not dry_run and total:
        values = {
            "review_status": status,
            "review_note": str(review_note or "").strip(),
            "reviewed_by": None if status == AdmissionUnitMajor.ReviewStatus.PENDING else user,
            "reviewed_at": None if status == AdmissionUnitMajor.ReviewStatus.PENDING else timezone.now(),
            "updated_at": timezone.now(),
        }
        rows.update(**values)
    return {
        "year": year,
        "track": track,
        "quality_status": quality_status,
        "special_type": special_type,
        "current_review_status": current_review_status,
        "issues_only": issues_only,
        "target_status": status,
        "dry_run": dry_run,
        "matched": total,
        "updated": 0 if dry_run else total,
        "examples": examples,
    }


def audit_plan_major_review(year=2026, track="", limit=10, issues_only=False):
    rows = AdmissionUnitMajor.objects.filter(unit__batch__year=year).select_related("unit__batch", "unit__college", "reviewed_by")
    if track:
        rows = rows.filter(unit__batch__track=track)
    if issues_only:
        rows = rows.exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK)
    pending = rows.filter(review_status=AdmissionUnitMajor.ReviewStatus.PENDING)
    reviewed = rows.exclude(review_status=AdmissionUnitMajor.ReviewStatus.PENDING)
    return {
        "year": year,
        "track": track,
        "issues_only": issues_only,
        "total": rows.count(),
        "pending": pending.count(),
        "reviewed": reviewed.count(),
        "by_status": _count_values(rows, "review_status"),
        "pending_by_quality": _count_values(pending, "quality_status"),
        "reviewers": _reviewer_counts(reviewed),
        "pending_examples": _review_examples(pending, limit),
    }


def _valid_review_status(value):
    valid_statuses = {choice for choice, _label in AdmissionUnitMajor.ReviewStatus.choices}
    return value if value in valid_statuses else AdmissionUnitMajor.ReviewStatus.PENDING


def _catalog_status(row):
    if row.major_id:
        return f"已关联专业：{row.major.name}"
    if row.major_category_id:
        return f"已关联专业类：{row.major_category.name}"
    return "未关联目录"


def _count_values(queryset, field):
    return list(queryset.values(field).order_by(field).annotate(total=Count("id")))


def _reviewer_counts(queryset):
    return list(
        queryset.values("reviewed_by__username")
        .order_by("reviewed_by__username")
        .annotate(total=Count("id"))
    )


def _review_examples(queryset, limit):
    examples = []
    for row in queryset.exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK).order_by("quality_status", "unit__batch__track", "unit__college__name", "major_code")[:limit]:
        examples.append(
            {
                "id": row.id,
                "college": row.unit.college.name,
                "track": row.unit.batch.track,
                "batch": row.unit.batch.batch_name,
                "major_code": row.major_code,
                "major_name": row.major_name,
                "quality_status": row.quality_status,
            }
        )
    return examples


def _review_update_examples(queryset, limit):
    examples = []
    for row in queryset[:limit]:
        examples.append(
            {
                "id": row.id,
                "college": row.unit.college.name,
                "track": row.unit.batch.track,
                "batch": row.unit.batch.batch_name,
                "major_code": row.major_code,
                "major_name": row.major_name,
                "quality_status": row.quality_status,
                "review_status": row.review_status,
            }
        )
    return examples


def _source_context(document, row, radius=1):
    if not document:
        return ""
    lines = _document_extracted_lines(document)
    if not lines:
        return ""
    match_index = _matching_line_index(lines, row)
    if match_index is None:
        return ""
    return _context_lines(lines, match_index, radius)


def _matching_line_index(lines, row):
    major_term = _major_search_term(row.major_name)
    code = str(row.major_code or "").strip()
    group_code = str(row.unit.group_code or "").strip()
    for index, line in enumerate(lines):
        compact = _compact(line)
        if code and code in compact and major_term and major_term in compact:
            return index
    for index, line in enumerate(lines):
        compact = _compact(line)
        if code and code in compact:
            return index
    for index, line in enumerate(lines):
        compact = _compact(line)
        if group_code and group_code in compact:
            return index
    return None


def _context_lines(lines, index, radius):
    start = max(index - radius, 0)
    end = min(index + radius + 1, len(lines))
    parts = []
    for line_no in range(start, end):
        compact = _compact(lines[line_no])
        if compact:
            parts.append(f"L{line_no + 1}: {compact}")
    return "\n".join(parts)[:900]


def _document_extracted_lines(document):
    text_path = document.metadata.get("admission_plan_text", {}).get("text_path", "")
    path = _safe_data_path(text_path)
    if not path or not path.exists():
        return []
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def _safe_data_path(storage_path):
    if not storage_path:
        return None
    base = Path(settings.DATA_DIR).resolve()
    path = (base / storage_path).resolve()
    if base not in path.parents and path != base:
        return None
    return path


def _major_search_term(name):
    text = re.split(r"[（(\\[]", name or "", maxsplit=1)[0]
    text = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", text)
    return text[:10]


def _compact(text):
    return re.sub(r"\s+", "", text or "")
