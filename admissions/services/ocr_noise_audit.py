import re
from collections import Counter

from admissions.models import AdmissionBatch, AdmissionUnitMajor

VALID_MAJOR_ACRONYMS = {
    "ACA",
    "ACCA",
    "BIM",
    "CDA",
    "CFA",
    "CIMA",
    "ESG",
    "IEEE",
    "NIIT",
}


def audit_ocr_noise(year=2026, limit=30):
    major_rows = []
    major_reasons = Counter()
    for row in AdmissionUnitMajor.objects.filter(unit__batch__year=year).select_related("unit__batch", "unit__college").order_by("id"):
        reasons = ocr_noise_reasons(row.major_name)
        if not reasons:
            continue
        major_reasons.update(reasons)
        if len(major_rows) < limit:
            major_rows.append(_major_example(row, reasons))

    batch_rows = []
    for batch in AdmissionBatch.objects.filter(year=year).order_by("track", "batch_name"):
        reasons = ocr_noise_reasons(batch.batch_name)
        if not reasons:
            continue
        batch_rows.append({"id": batch.id, "track": batch.track, "batch_name": batch.batch_name, "reasons": reasons})

    return {
        "year": year,
        "major_count": AdmissionUnitMajor.objects.filter(unit__batch__year=year).count(),
        "noisy_major_count": sum(1 for _ in _noisy_major_ids(year)),
        "major_reasons": dict(major_reasons.most_common()),
        "major_examples": major_rows,
        "batch_examples": batch_rows[:limit],
    }


def ocr_noise_reasons(text):
    value = str(text or "").strip()
    reasons = []
    if not value:
        return ["empty"]
    if re.search(r"[A-Za-z]{3,}", _strip_valid_major_acronyms(value)):
        reasons.append("latin_run")
    if re.search(r"\d{6,}", value):
        reasons.append("long_digit_run")
    if any(char in value for char in ["�", "€", "™"]):
        reasons.append("mojibake")
    if len(value) > 80:
        reasons.append("too_long")
    if value.count("[") != value.count("]") or value.count("（") != value.count("）"):
        reasons.append("unbalanced_bracket")
    if _looks_like_field_leak(value) or _looks_like_campus_field_leak(value):
        reasons.append("field_leak")
    return reasons


def _looks_like_campus_field_leak(value):
    text = str(value or "")
    if "校区" not in text:
        return False
    if re.search(r"[（(][^（）()]{1,20}校区[）)]$", text) and len(text) <= 40:
        return False
    return bool(re.search(r"(年校区|校区\]|校区.*校区|[:：;；，,].*校区|校区.*[:：;；，,])", text)) or len(text) > 40


def _looks_like_field_leak(value):
    text = str(value or "")
    if re.search(r"(学地点|办学地点|办学地|学点|学费|限不限|不限限|限限|色盲|色弱|不予录取|不招色|考生慎报)", text):
        return True
    if re.search(r"(代码|再选科目|语种|学费)", text) and re.search(r"(专业|院|校区|不限|\d)", text):
        return True
    if re.search(r"(职业技术学院|职业学院)", text) and len(text) > 12:
        return True
    if re.search(r"(高职[（(]专科[）)]|本科批|专科批)", text):
        return True
    return False


def _strip_valid_major_acronyms(value):
    cleaned = str(value or "")
    for acronym in sorted(VALID_MAJOR_ACRONYMS, key=len, reverse=True):
        cleaned = re.sub(re.escape(acronym), "", cleaned, flags=re.IGNORECASE)
    return cleaned


def _noisy_major_ids(year):
    for row in AdmissionUnitMajor.objects.filter(unit__batch__year=year).only("id", "major_name"):
        if ocr_noise_reasons(row.major_name):
            yield row.id


def _major_example(row, reasons):
    return {
        "id": row.id,
        "major_name": row.major_name,
        "college": row.unit.college.name,
        "batch": row.unit.batch.batch_name,
        "track": row.unit.batch.track,
        "reasons": reasons,
    }
