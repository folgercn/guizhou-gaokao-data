from admissions.models import CharterCoverage, College, CollegeVerificationEvidence


def build_charter_evidence(limit=None):
    rows = CharterCoverage.objects.select_related("source_document").filter(status=CharterCoverage.Status.FETCHED).order_by("school_name")
    if limit:
        rows = rows[:limit]
    created = 0
    updated = 0
    for row in rows:
        college, _ = College.objects.get_or_create(name=row.school_name, code="", defaults={"province": row.province, "authority": row.authority})
        for field_name, value in _evidence_values(row):
            _, was_created = CollegeVerificationEvidence.objects.update_or_create(
                college=college,
                field_name=field_name,
                field_value=value,
                source_kind=CollegeVerificationEvidence.SourceKind.CHSI_CHARTER,
                source_url=row.charter_url or row.detail_url,
                defaults={
                    "source_title": row.charter_title or "阳光高考招生章程",
                    "source_document": row.source_document,
                    "notes": "由招生章程覆盖表生成",
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1
    return {"created": created, "updated": updated}


def _evidence_values(row):
    values = [
        (CollegeVerificationEvidence.FieldName.NAME, row.school_name),
        (CollegeVerificationEvidence.FieldName.PROVINCE, row.province),
        (CollegeVerificationEvidence.FieldName.AUTHORITY, row.authority),
    ]
    if "“双一流”建设高校" in row.tags or "双一流" in row.tags:
        values.append((CollegeVerificationEvidence.FieldName.IS_DOUBLE_FIRST_CLASS, "是"))
    return [(field, value) for field, value in values if value]
