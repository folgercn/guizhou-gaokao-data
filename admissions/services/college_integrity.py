import re

from django.db.models import Count

from admissions.models import College, CollegeVerificationEvidence, VerificationStatus
from admissions.services.college_name import suspicious_college_name_reasons


INVALID_NAME_PATTERNS = [
    (re.compile(r"^\s*$"), "空院校名"),
    (re.compile(r"^[+0-9]"), "费用或数字片段"),
    (re.compile(r"(元/年|元人民币|澳元|学年|办学地点|收费|只在第)"), "费用/办学地点片段"),
]


def audit_invalid_colleges(limit=None, include_rejected=False):
    rows = []
    colleges = College.objects.annotate(unit_count=Count("admission_units", distinct=True)).order_by("name")
    if not include_rejected:
        colleges = colleges.exclude(verification_status=VerificationStatus.REJECTED)
    for college in colleges:
        reason = invalid_college_reason(college)
        if not reason:
            continue
        rows.append(
            {
                "college": college,
                "reason": reason,
                "unit_count": college.unit_count,
                "evidence_count": college.verification_evidence.count(),
            }
        )
        if limit and len(rows) >= limit:
            break
    return rows


def mark_invalid_colleges(limit=None, only_unused=False):
    rows = audit_invalid_colleges(limit=limit)
    if only_unused:
        rows = [item for item in rows if item["unit_count"] == 0]
    ids = [item["college"].id for item in rows]
    if ids:
        College.objects.filter(id__in=ids).update(verification_status=VerificationStatus.REJECTED)
    return {"marked": len(ids), "rows": rows}


def invalid_college_reason(college):
    if _has_trusted_evidence(college):
        return ""
    return invalid_college_name_reason(college.name)


def invalid_college_name_reason(name):
    name = name or ""
    for pattern, reason in INVALID_NAME_PATTERNS:
        if pattern.search(name):
            return reason
    suspicious_reasons = suspicious_college_name_reasons(name)
    if suspicious_reasons:
        return "；".join(suspicious_reasons)
    return ""


def _has_trusted_evidence(college):
    return CollegeVerificationEvidence.objects.filter(college=college).exists()
