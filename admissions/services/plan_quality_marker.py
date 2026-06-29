from collections import Counter

from admissions.models import AdmissionUnitMajor
from admissions.services.ocr_noise_audit import ocr_noise_reasons


def mark_plan_major_quality(year=2026, dry_run=True, limit=None):
    queryset = AdmissionUnitMajor.objects.select_related("unit__college").filter(unit__batch__year=year).order_by("id")
    if limit:
        queryset = queryset[:limit]
    total = changed = 0
    by_status = Counter()
    examples = []
    for row in queryset:
        total += 1
        status = classify_quality_status(row)
        by_status[status] += 1
        if row.quality_status == status:
            continue
        changed += 1
        examples.append({"id": row.id, "major_name": row.major_name, "from": row.quality_status, "to": status})
        if not dry_run:
            row.quality_status = status
            row.save(update_fields=["quality_status", "updated_at"])
    return {"total": total, "changed": changed, "by_status": dict(by_status.most_common()), "examples": examples[:30]}


def classify_quality_status(row):
    if row.unit.college.verification_status == "rejected":
        return AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW
    if ocr_noise_reasons(row.major_name):
        return AdmissionUnitMajor.QualityStatus.OCR_SUSPECT
    linked = bool(row.major_id or row.major_category_id)
    if linked:
        return AdmissionUnitMajor.QualityStatus.OK
    if row.special_type:
        return AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW
    return AdmissionUnitMajor.QualityStatus.UNLINKED
