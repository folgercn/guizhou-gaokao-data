from collections import Counter, defaultdict

from django.db import transaction
from django.db.models import Q

from admissions.models import (
    AdmissionPlanOcrRow,
    AdmissionResult,
    AdmissionUnit,
    AdmissionUnitMajor,
    EnrollmentPlan,
    RiskNote,
    SourceDocument,
    VolunteerChoice,
)


SPORTS_ART_RE = "体育|运动|艺术|美术|音乐"


def build_plan_reconciliation(document_id=3183, parser_version="ppocr_v5_bbox_v1", include_sports_art=False, limit=20):
    document = SourceDocument.objects.get(id=document_id)
    staged = _staged_rows(document, parser_version, include_sports_art=include_sports_art)
    main = _main_majors(document)
    plans = _enrollment_plans(document)
    has_staging_base = staged.exists()
    staged_by_key = _latest_staged_by_key(staged)
    staged_keys = {_row_key(row) for row in staged if row.college_code and row.major_code}
    main_keys = {_major_key(major) for major in main}
    duplicate_plans = _duplicate_plan_groups(document)
    split_units = _split_unit_groups(document)
    staged_total = sum(row.plan_count or 0 for row in staged_by_key.values())
    main_total = sum(major.plan_count or 0 for major in main)
    plan_table_total = sum(plan.plan_count or 0 for plan in plans)
    return {
        "document_id": document.id,
        "parser_version": parser_version,
        "has_staging_base": has_staging_base,
        "staged_rows": staged.count(),
        "staged_keys": len(staged_keys),
        "duplicate_staged_keys": staged.count() - len(staged_keys),
        "main_majors": main.count(),
        "matched": len(staged_keys & main_keys) if has_staging_base else 0,
        "missing_in_main": len(staged_keys - main_keys) if has_staging_base else 0,
        "ghost_majors": len(main_keys - staged_keys) if has_staging_base else 0,
        "staged_plan_total": staged_total,
        "main_plan_total": main_total,
        "plan_total_delta": main_total - staged_total,
        "enrollment_plan_total": plan_table_total,
        "enrollment_plan_delta": plan_table_total - main_total,
        "duplicate_plan_groups": len(duplicate_plans),
        "duplicate_plan_rows": sum(group["count"] - 1 for group in duplicate_plans),
        "split_unit_groups": len(split_units),
        "examples": {
            "missing_in_main": sorted(staged_keys - main_keys)[:limit] if has_staging_base else [],
            "ghost_majors": sorted(main_keys - staged_keys)[:limit] if has_staging_base else [],
            "duplicate_plans": duplicate_plans[:limit],
            "split_units": split_units[:limit],
        },
    }


@transaction.atomic
def deduplicate_enrollment_plans(document_id=3183, apply=False):
    document = SourceDocument.objects.get(id=document_id)
    groups = _duplicate_plan_groups(document)
    deleted = 0
    updated = 0
    if not apply:
        return {"document_id": document.id, "apply": False, "groups": len(groups), "deleted": 0, "updated": 0}
    for group in groups:
        plans = list(EnrollmentPlan.objects.filter(id__in=group["ids"]).select_related("unit_major").order_by("-updated_at", "-id"))
        keep = plans[0]
        expected = keep.unit_major.plan_count if keep.unit_major and keep.unit_major.plan_count is not None else keep.plan_count
        if keep.plan_count != expected:
            keep.plan_count = expected
            keep.save(update_fields=["plan_count", "updated_at"])
            updated += 1
        remove_ids = [plan.id for plan in plans[1:]]
        deleted += EnrollmentPlan.objects.filter(id__in=remove_ids).delete()[0]
    return {"document_id": document.id, "apply": True, "groups": len(groups), "deleted": deleted, "updated": updated}


@transaction.atomic
def sync_enrollment_plan_counts(document_id=3183, apply=False):
    document = SourceDocument.objects.get(id=document_id)
    plans = _enrollment_plans(document).select_related("unit_major")
    mismatches = []
    for plan in plans:
        if not plan.unit_major:
            continue
        expected = plan.unit_major.plan_count or 0
        if plan.plan_count != expected:
            mismatches.append((plan, expected))
    if not apply:
        return {"document_id": document.id, "apply": False, "mismatches": len(mismatches), "updated": 0}
    updated = 0
    for plan, expected in mismatches:
        plan.plan_count = expected
        plan.save(update_fields=["plan_count", "updated_at"])
        updated += 1
    return {"document_id": document.id, "apply": True, "mismatches": len(mismatches), "updated": updated}


@transaction.atomic
def purge_ghost_plan_majors(document_id=3183, parser_version="ppocr_v5_bbox_v1", apply=False, include_sports_art=False):
    document = SourceDocument.objects.get(id=document_id)
    staged_keys = {_row_key(row) for row in _staged_rows(document, parser_version, include_sports_art=include_sports_art) if row.college_code and row.major_code}
    ghosts = [major for major in _main_majors(document).select_related("unit", "unit__batch") if _major_key(major) not in staged_keys]
    protected = []
    purgeable = []
    for major in ghosts:
        reason = _protected_major_reason(major)
        if reason:
            protected.append({"id": major.id, "key": _major_key(major), "reason": reason})
        else:
            purgeable.append(major)
    if not apply:
        return {"document_id": document.id, "apply": False, "ghosts": len(ghosts), "purgeable": len(purgeable), "protected": len(protected), "deleted": 0}
    deleted = 0
    for major in purgeable:
        EnrollmentPlan.objects.filter(unit_major=major).delete()
        deleted += major.delete()[0]
    return {"document_id": document.id, "apply": True, "ghosts": len(ghosts), "purgeable": len(purgeable), "protected": len(protected), "deleted": deleted}


@transaction.atomic
def merge_split_admission_units(document_id=3183, parser_version="ppocr_v5_bbox_v1", apply=False):
    document = SourceDocument.objects.get(id=document_id)
    groups = _split_unit_groups(document)
    if not apply:
        return {"document_id": document.id, "apply": False, "groups": len(groups), "merged_units": 0, "moved_majors": 0, "deleted_majors": 0}
    merged_units = 0
    moved_majors = 0
    deleted_majors = 0
    for group in groups:
        units = list(AdmissionUnit.objects.filter(id__in=group["unit_ids"]).select_related("batch").order_by("batch__batch_name", "id"))
        target = _select_target_unit(units, document, parser_version)
        for unit in units:
            if unit.id == target.id:
                continue
            for major in list(unit.unit_majors.all()):
                existing = AdmissionUnitMajor.objects.filter(unit=target, major_code=major.major_code).first()
                if existing:
                    _fill_major_blanks(existing, major)
                    EnrollmentPlan.objects.filter(unit_major=major).update(unit=target, unit_major=existing)
                    RiskNote.objects.filter(unit_major=major).update(unit=target, unit_major=existing)
                    if not _protected_major_reason(major):
                        deleted_majors += major.delete()[0]
                else:
                    major.unit = target
                    major.save(update_fields=["unit", "updated_at"])
                    EnrollmentPlan.objects.filter(unit_major=major).update(unit=target, batch=target.batch)
                    RiskNote.objects.filter(unit_major=major).update(unit=target)
                    moved_majors += 1
            EnrollmentPlan.objects.filter(unit=unit, unit_major__isnull=True).update(unit=target, batch=target.batch)
            RiskNote.objects.filter(unit=unit, unit_major__isnull=True).update(unit=target)
            VolunteerChoice.objects.filter(unit=unit).update(unit=target)
            if not unit.unit_majors.exists():
                unit.delete()
                merged_units += 1
    return {"document_id": document.id, "apply": True, "groups": len(groups), "merged_units": merged_units, "moved_majors": moved_majors, "deleted_majors": deleted_majors}


def _staged_rows(document, parser_version, include_sports_art=False):
    rows = AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version=parser_version, row_type=AdmissionPlanOcrRow.RowType.MAJOR)
    if not include_sports_art:
        rows = rows.exclude(major_name__regex=SPORTS_ART_RE)
    return rows


def _latest_staged_by_key(rows):
    staged_by_key = {}
    for row in rows.order_by("page_no", "row_order", "id"):
        key = _row_key(row)
        if key[2] and key[3]:
            staged_by_key[key] = row
    return staged_by_key


def _main_majors(document):
    return AdmissionUnitMajor.objects.filter(Q(source_document=document) | Q(unit__source_document=document))


def _row_key(row):
    return (row.year, row.track or "", row.college_code or "", row.major_code or "", _normalize_major_name(row.major_name))


def _major_key(major):
    return (major.unit.batch.year, major.unit.batch.track or "", major.unit.group_code or "", major.major_code or "", _normalize_major_name(major.major_name))


def _normalize_major_name(value):
    return (value or "").replace("（", "(").replace("）", ")").replace(" ", "").strip()


def _duplicate_plan_groups(document):
    plans = _enrollment_plans(document)
    grouped = defaultdict(list)
    for plan in plans.only("id", "year", "batch_id", "unit_id", "unit_major_id"):
        grouped[(plan.year, plan.batch_id, plan.unit_id, plan.unit_major_id)].append(plan.id)
    return [{"key": key, "count": len(ids), "ids": sorted(ids)} for key, ids in grouped.items() if len(ids) > 1]


def _enrollment_plans(document):
    return EnrollmentPlan.objects.filter(Q(source_document=document) | Q(unit_major__source_document=document) | Q(unit__source_document=document))


def _split_unit_groups(document):
    units = AdmissionUnit.objects.filter(source_document=document).select_related("batch", "college").order_by("college__name", "group_code", "id")
    grouped = defaultdict(list)
    for unit in units:
        grouped[(unit.batch.year, unit.batch.track, unit.college_id, unit.group_code)].append(unit)
    result = []
    for key, rows in grouped.items():
        if len(rows) > 1:
            result.append(
                {
                    "key": key,
                    "count": len(rows),
                    "unit_ids": [row.id for row in rows],
                    "batch_names": [row.batch.batch_name for row in rows],
                }
            )
    return result


def _protected_major_reason(major):
    if AdmissionResult.objects.filter(unit_major=major).exists():
        return "has_admission_result"
    if RiskNote.objects.filter(unit_major=major).exists():
        return "has_risk_note"
    return ""


def _select_target_unit(units, document, parser_version):
    staged_batches = Counter(
        AdmissionPlanOcrRow.objects.filter(
            source_document=document,
            parser_version=parser_version,
            row_type=AdmissionPlanOcrRow.RowType.MAJOR,
            college_code=units[0].group_code,
        ).values_list("batch_name", flat=True)
    )
    if staged_batches:
        for unit in units:
            if staged_batches[unit.batch.batch_name]:
                return unit
    return max(units, key=lambda unit: (unit.unit_majors.count(), -len(unit.batch.batch_name), -unit.id))


def _fill_major_blanks(target, source):
    update_fields = []
    for field in ("plan_count", "tuition", "study_years", "subject_requirement", "language_limit", "body_limit", "campus"):
        if getattr(target, field) in (None, "") and getattr(source, field) not in (None, ""):
            setattr(target, field, getattr(source, field))
            update_fields.append(field)
    if update_fields:
        target.save(update_fields=[*update_fields, "updated_at"])
