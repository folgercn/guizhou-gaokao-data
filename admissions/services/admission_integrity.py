from admissions.models import AdmissionUnit, VerificationStatus


def rejected_college_admission_units(limit=50):
    rows = []
    units = (
        AdmissionUnit.objects.filter(college__verification_status=VerificationStatus.REJECTED)
        .select_related("college", "batch", "source_document")
        .prefetch_related("unit_majors")
        .order_by("college__name", "batch__track", "group_code")
    )
    for unit in units:
        majors = list(unit.unit_majors.order_by("major_code").values_list("major_code", "major_name")[:3])
        rows.append(
            {
                "unit": unit,
                "major_count": unit.unit_majors.count(),
                "major_examples": majors,
            }
        )
        if limit and len(rows) >= limit:
            break
    return rows
