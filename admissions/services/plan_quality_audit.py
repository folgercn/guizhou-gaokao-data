from django.db.models import Count

from admissions.models import AdmissionUnitMajor
from admissions.services.ocr_noise_audit import audit_ocr_noise
from admissions.services.unlinked_major_audit import audit_unlinked_plan_majors


def audit_plan_major_quality(year=2026, limit=10):
    rows = AdmissionUnitMajor.objects.filter(unit__batch__year=year)
    return {
        "year": year,
        "total": rows.count(),
        "quality": _count_values(rows, "quality_status"),
        "special_types": _count_values(rows.exclude(special_type=""), "special_type"),
        "unlinked": audit_unlinked_plan_majors(year=year, limit=limit),
        "ocr": audit_ocr_noise(year=year, limit=limit),
        "examples": _quality_examples(rows, limit),
    }


def _count_values(queryset, field):
    return list(queryset.values(field).order_by(field).annotate(total=Count("id")))


def _quality_examples(rows, limit):
    examples = {}
    for row in rows.exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK).select_related("unit__college", "unit__batch").order_by("quality_status", "id"):
        examples.setdefault(
            row.quality_status,
            {
                "id": row.id,
                "college": row.unit.college.name,
                "batch": row.unit.batch.batch_name,
                "major_name": row.major_name,
            },
        )
        if len(examples) >= limit:
            break
    return examples
