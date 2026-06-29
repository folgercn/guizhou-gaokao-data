import re
from collections import defaultdict

from admissions.models import College, CollegeVerificationEvidence, VerificationStatus


IGNORED_CONFLICT_FIELDS = {"code", "school_identifier"}


def audit_college_verification(limit=None):
    colleges = College.objects.order_by("name")
    if limit:
        colleges = colleges[:limit]
    verified = 0
    needs_review = 0
    pending = 0
    for college in colleges:
        conflicts = normalized_evidence_conflicts(college)
        source_count = (
            college.verification_evidence.values_list("source_kind", flat=True).distinct().count()
        )
        if conflicts:
            college.verification_status = VerificationStatus.NEEDS_REVIEW
            needs_review += 1
        elif source_count >= 2:
            college.verification_status = VerificationStatus.VERIFIED
            verified += 1
        else:
            college.verification_status = VerificationStatus.PENDING
            pending += 1
        college.save(update_fields=["verification_status"])
    return {"verified": verified, "needs_review": needs_review, "pending": pending}


def college_conflict_ids():
    ids = []
    for college in College.objects.prefetch_related("verification_evidence").order_by("id"):
        if normalized_evidence_conflicts(college):
            ids.append(college.id)
    return ids


def normalized_evidence_conflicts(college):
    values_by_field = defaultdict(set)
    raw_values_by_field = defaultdict(set)
    for item in college.verification_evidence.all():
        if not item.field_value or item.field_name in IGNORED_CONFLICT_FIELDS:
            continue
        values_by_field[item.field_name].add(normalize_evidence_value(item.field_name, item.field_value))
        raw_values_by_field[item.field_name].add(item.field_value)
    return [
        {"field": CollegeVerificationEvidence.FieldName(field).label, "values": sorted(raw_values_by_field[field])}
        for field, values in values_by_field.items()
        if len(values) > 1
    ]


def normalize_evidence_value(field_name, value):
    value = re.sub(r"\s+", "", value or "")
    if field_name == CollegeVerificationEvidence.FieldName.EDUCATION_LEVEL:
        return "专科" if value in {"高职(专科)", "高职专科", "专科"} else value
    if field_name == CollegeVerificationEvidence.FieldName.AUTHORITY:
        value = value.replace("教育委员会", "教委")
        for suffix in ["教育厅", "教委", "教育局"]:
            if value.endswith(suffix):
                return value[: -len(suffix)]
    return value
