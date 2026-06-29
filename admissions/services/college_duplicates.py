import re

from django.db import transaction
from django.db.models import Count

from admissions.models import College, CollegeVerificationEvidence, VerificationStatus


def audit_duplicate_colleges_by_normalized_name():
    groups = {}
    for college in College.objects.annotate(unit_count=Count("admission_units", distinct=True)).order_by("name"):
        groups.setdefault(normalize_college_name_key(college.name), []).append(college)
    rows = []
    for _key, colleges in groups.items():
        if len(colleges) < 2:
            continue
        canonical = _canonical_college(colleges)
        duplicates = [college for college in colleges if college != canonical] if canonical else []
        rows.append(
            {
                "canonical": canonical,
                "duplicates": duplicates,
                "duplicate_labels": [_college_label(college) for college in duplicates],
                "colleges": colleges,
                "actionable": bool(canonical and duplicates and all(row.unit_count == 0 for row in duplicates)),
            }
        )
    return rows


def merge_duplicate_colleges_by_normalized_name(dry_run=True):
    result = {"checked": 0, "merged": 0, "skipped": 0, "items": []}
    for row in audit_duplicate_colleges_by_normalized_name():
        result["checked"] += 1
        if not row["actionable"]:
            result["skipped"] += 1
            result["items"].append({"action": "skipped", **row})
            continue
        result["merged"] += len(row["duplicates"])
        result["items"].append({"action": "merged", **row})
        if not dry_run:
            _merge_duplicate_row(row)
    return result


def normalize_college_name_key(name):
    text = re.sub(r"\s+", "", name or "")
    return text.replace("（", "(").replace("）", ")")


def _canonical_college(colleges):
    verified = [college for college in colleges if college.verification_status == VerificationStatus.VERIFIED]
    if len(verified) == 1:
        return verified[0]
    return None


def _college_label(college):
    return f"#{college.id} {college.name}"


@transaction.atomic
def _merge_duplicate_row(row):
    canonical = row["canonical"]
    for duplicate in row["duplicates"]:
        CollegeVerificationEvidence.objects.filter(college=duplicate).update(college=canonical)
        duplicate.delete()
