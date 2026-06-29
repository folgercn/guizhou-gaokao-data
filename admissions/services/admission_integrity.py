from django.db import transaction

from admissions.models import AdmissionResult, AdmissionUnit, AdmissionUnitMajor, EnrollmentPlan, VerificationStatus


def rejected_college_admission_units(limit=50, year=None, track=""):
    rows = []
    queryset = (
        AdmissionUnit.objects.filter(college__verification_status=VerificationStatus.REJECTED)
        .select_related("college", "batch", "source_document")
        .prefetch_related("unit_majors")
        .order_by("college__name", "batch__track", "group_code")
    )
    if year:
        queryset = queryset.filter(batch__year=year)
    if track:
        queryset = queryset.filter(batch__track=track)
    with_candidates = without_candidates = 0
    for unit in queryset:
        if rejected_unit_repair_candidates(unit):
            with_candidates += 1
        else:
            without_candidates += 1
    total = with_candidates + without_candidates
    units = queryset
    if limit:
        units = units[:limit]
    for unit in units:
        majors = list(unit.unit_majors.order_by("major_code").values_list("major_code", "major_name")[:3])
        candidates = rejected_unit_repair_candidates(unit)
        rows.append(
            {
                "unit": unit,
                "major_count": unit.unit_majors.count(),
                "major_examples": majors,
                "repair_candidates": candidates,
            }
        )
    return {"total": total, "displayed": len(rows), "with_candidates": with_candidates, "without_candidates": without_candidates, "rows": rows}


def rejected_unit_repair_candidates(unit, limit=5):
    candidates = (
        AdmissionUnit.objects.filter(
            batch__year=unit.batch.year,
            batch__track=unit.batch.track,
            batch__batch_name=unit.batch.batch_name,
            group_code=unit.group_code,
        )
        .exclude(college__verification_status=VerificationStatus.REJECTED)
        .select_related("college", "batch")
        .order_by("college__name")
    )
    return list(candidates[:limit])


def repair_rejected_admission_units(year=None, track="", dry_run=True, limit=None):
    result = {"checked": 0, "repaired": 0, "skipped": 0, "items": []}
    units = (
        AdmissionUnit.objects.filter(college__verification_status=VerificationStatus.REJECTED)
        .select_related("college", "batch")
        .order_by("batch__year", "batch__track", "group_code")
    )
    if year:
        units = units.filter(batch__year=year)
    if track:
        units = units.filter(batch__track=track)
    if limit:
        units = units[:limit]
    for unit in units:
        item = _repair_one_rejected_unit(unit, dry_run=dry_run)
        result["checked"] += 1
        result[item["action"]] += 1
        result["items"].append(item)
    return result


@transaction.atomic
def _repair_one_rejected_unit(unit, dry_run=True):
    candidates = rejected_unit_repair_candidates(unit, limit=2)
    if len(candidates) != 1:
        return _repair_item(unit, "skipped", reason="candidate_count", candidates=candidates)
    target = candidates[0]
    if _has_unit_major_conflicts(unit, target):
        return _repair_item(unit, "skipped", target=target, reason="unit_major_conflict", candidates=candidates)
    item = _repair_item(unit, "repaired", target=target, candidates=candidates, dry_run=dry_run)
    if dry_run:
        return item
    EnrollmentPlan.objects.filter(unit=unit).update(unit=target)
    AdmissionResult.objects.filter(unit=unit).update(unit=target, college=target.college)
    AdmissionUnitMajor.objects.filter(unit=unit).update(unit=target)
    unit.delete()
    return item


def _has_unit_major_conflicts(source_unit, target_unit):
    target_keys = set(target_unit.unit_majors.values_list("major_code", "major_name"))
    return any(key in target_keys for key in source_unit.unit_majors.values_list("major_code", "major_name"))


def _repair_item(unit, action, target=None, reason="", candidates=None, dry_run=False):
    return {
        "action": action,
        "unit_id": unit.id,
        "college": unit.college.name,
        "batch": unit.batch.batch_name,
        "track": unit.batch.track,
        "group_code": unit.group_code,
        "target_id": target.id if target else None,
        "target_college": target.college.name if target else "",
        "candidate_count": len(candidates or []),
        "reason": reason,
        "major_count": unit.unit_majors.count(),
        "dry_run": dry_run,
    }
