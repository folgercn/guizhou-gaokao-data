from admissions.models import CharterCoverage, College, CollegeVerificationEvidence


REFERENCE_NOTE_PREFIX = "分校区引用主校章程"


CAMPUS_CHARTER_REFERENCES = [
    ("上海交通大学医学院", "上海交通大学"),
    ("复旦大学医学院", "复旦大学"),
    ("北京邮电大学(宏福校区)", "北京邮电大学"),
    ("电子科技大学(沙河校区)", "电子科技大学"),
    ("合肥工业大学(宣城校区)", "合肥工业大学"),
    ("哈尔滨工业大学(威海)", "哈尔滨工业大学"),
    ("山东大学威海分校", "山东大学"),
    ("北京师范大学(珠海校区)", "北京师范大学"),
    ("中国石油大学(北京)克拉玛依校区", "中国石油大学(北京)"),
    ("东北大学秦皇岛分校", "东北大学"),
    ("大连理工大学(盘锦校区)", "大连理工大学"),
]


def apply_campus_charter_references(year=2026, apply=False):
    results = []
    created = 0
    updated = 0
    skipped = 0
    for campus_name, parent_name in CAMPUS_CHARTER_REFERENCES:
        item = _reference_preview(year, campus_name, parent_name)
        if item["status"] == "ready" and apply:
            change = _save_reference(item)
            created += change["created"]
            updated += change["updated"]
            item["status"] = "applied"
        elif item["status"] != "ready":
            skipped += 1
        results.append(item)
    return {"items": results, "created": created, "updated": updated, "skipped": skipped}


def referenced_no_info_count(year=2026):
    return CharterCoverage.objects.filter(
        year=year,
        status=CharterCoverage.Status.NO_INFO,
        error_message__startswith=REFERENCE_NOTE_PREFIX,
    ).count()


def unresolved_no_info_count(year=2026):
    return (
        CharterCoverage.objects.filter(year=year, status=CharterCoverage.Status.NO_INFO)
        .exclude(error_message__startswith=REFERENCE_NOTE_PREFIX)
        .count()
    )


def _reference_preview(year, campus_name, parent_name):
    campus = _charter_for_name(year, campus_name)
    parent = _charter_for_name(year, parent_name)
    college = College.objects.filter(name=campus_name).exclude(verification_status="rejected").first()
    status = "ready"
    reason = ""
    if not campus:
        status = "missing_campus"
        reason = "未找到分校区章程覆盖行"
    elif campus.status != CharterCoverage.Status.NO_INFO:
        status = "skip"
        reason = f"分校区章程状态为 {campus.get_status_display()}"
    elif not parent or parent.status != CharterCoverage.Status.FETCHED:
        status = "missing_parent_charter"
        reason = "未找到已采集的主校章程"
    elif not college:
        status = "missing_college"
        reason = "未找到分校区院校基础资料"
    return {
        "campus_name": campus_name,
        "parent_name": parent_name,
        "campus": campus,
        "parent": parent,
        "college": college,
        "status": status,
        "reason": reason,
    }


def _save_reference(item):
    campus = item["campus"]
    parent = item["parent"]
    college = item["college"]
    source_url = parent.charter_url or parent.detail_url
    note = f"{REFERENCE_NOTE_PREFIX}：{item['campus_name']} 参考 {item['parent_name']} 2026 招生章程"
    evidence_values = [
        (CollegeVerificationEvidence.FieldName.NAME, campus.school_name),
        (CollegeVerificationEvidence.FieldName.PROVINCE, campus.province),
        (CollegeVerificationEvidence.FieldName.AUTHORITY, campus.authority),
    ]
    created = 0
    updated = 0
    for field_name, value in [(field, value) for field, value in evidence_values if value]:
        _, was_created = CollegeVerificationEvidence.objects.update_or_create(
            college=college,
            field_name=field_name,
            field_value=value,
            source_kind=CollegeVerificationEvidence.SourceKind.MANUAL,
            source_url=source_url,
            defaults={
                "source_title": f"{item['parent_name']}招生章程（分校区参考）",
                "source_document": parent.source_document,
                "is_manual_confirmed": True,
                "notes": note,
            },
        )
        if was_created:
            created += 1
        else:
            updated += 1
    campus.error_message = note
    campus.save(update_fields=["error_message", "updated_at"])
    return {"created": created, "updated": updated}


def _charter_for_name(year, name):
    return CharterCoverage.objects.select_related("source_document").filter(year=year, school_name=name).order_by("status").first()
