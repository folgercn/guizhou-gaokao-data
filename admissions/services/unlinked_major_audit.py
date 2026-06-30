import re
from collections import Counter

from admissions.models import AdmissionUnitMajor
from admissions.services.ocr_noise_audit import ocr_noise_reasons


def audit_unlinked_plan_majors(year=2026, limit=30, reason="", quality_status="", review_status=""):
    rows = (
        AdmissionUnitMajor.objects.filter(unit__batch__year=year, major__isnull=True, major_category__isnull=True)
        .select_related("unit__batch", "unit__college")
        .order_by("major_name")
    )
    if quality_status:
        rows = rows.filter(quality_status=quality_status)
    if review_status:
        rows = rows.filter(review_status=review_status)
    by_reason = Counter()
    top_names = Counter()
    examples = {}
    details = []
    for row in rows:
        row_reason = classify_unlinked_major(row)
        if reason and row_reason != reason:
            continue
        by_reason[row_reason] += 1
        top_names[row.major_name] += 1
        if len(details) < limit:
            details.append(_detail(row, row_reason))
        examples.setdefault(
            row_reason,
            _detail(row, row_reason),
        )
    return {
        "year": year,
        "quality_status": quality_status,
        "review_status": review_status,
        "total": sum(by_reason.values()),
        "by_reason": dict(by_reason.most_common()),
        "top_names": top_names.most_common(limit),
        "examples": examples,
        "details": details,
    }


def classify_unlinked_major(row):
    if row.special_type:
        return row.special_type
    return classify_unlinked_major_name(row.major_name)


def classify_unlinked_major_name(name):
    text = str(name or "").strip()
    if not text:
        return "empty"
    if "预科" in text:
        return "preparatory"
    if re.search(r"(军官|指挥|公安|警务|侦查|治安|边防|作战|军事|舰艇|潜艇|火箭军|国防)", text):
        return "military_police"
    if re.search(r"(音乐|绘画|动画|美术|艺术设计|视觉传达设计|环境设计|产品设计|服装与服饰设计|数字媒体艺术|舞蹈|表演|戏剧|编导|播音)", text):
        return "art"
    if ocr_noise_reasons(text):
        return "ocr_noise"
    if re.search(r"(试验班|实验班|拔尖|卓越)", text):
        return "experimental_class"
    if re.search(r"(类|大类)(（.+）)?$", text):
        return "major_category"
    if re.search(r"(生物|化学|物理|历史|地理|政治|思想政治|不限)$", text):
        return "subject_suffix"
    return "manual_review"


def _detail(row, reason):
    return {
        "id": row.id,
        "reason": reason,
        "major_code": row.major_code,
        "major_name": row.major_name,
        "quality_status": row.quality_status,
        "special_type": row.special_type,
        "college": row.unit.college.name,
        "group_code": row.unit.group_code,
        "batch": row.unit.batch.batch_name,
        "track": row.unit.batch.track,
        "study_years": row.study_years,
    }
