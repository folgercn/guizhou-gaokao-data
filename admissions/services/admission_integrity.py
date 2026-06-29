from admissions.models import AdmissionUnit, VerificationStatus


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
    total = queryset.count()
    units = queryset
    if limit:
        units = units[:limit]
    for unit in units:
        majors = list(unit.unit_majors.order_by("major_code").values_list("major_code", "major_name")[:3])
        rows.append(
            {
                "unit": unit,
                "major_count": unit.unit_majors.count(),
                "major_examples": majors,
                "repair_candidates": rejected_unit_repair_candidates(unit),
            }
        )
    return {"total": total, "rows": rows}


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
