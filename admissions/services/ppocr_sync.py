from dataclasses import dataclass

from django.db import transaction
from django.db.models import Q

from admissions.models import AdmissionBatch, AdmissionPlanOcrRow, AdmissionUnit, AdmissionUnitMajor, College, EnrollmentPlan, SourceDocument


SPORTS_ART_RE = "体育|运动|艺术|美术|音乐"
SYNC_NOTE = "由 ppocr_v5_bbox_v1 暂存行同步。"


@dataclass(frozen=True)
class SyncAction:
    action_type: str
    row_id: int
    old_major_id: int | None = None
    fields: tuple[str, ...] = ()


def build_ppocr_sync_report(document_id=3183, parser_version="ppocr_v5_bbox_v1", limit_examples=20, match_batch_name=True):
    document = SourceDocument.objects.get(id=document_id)
    actions = classify_ppocr_sync_actions(document, parser_version, match_batch_name=match_batch_name)
    return {
        "document_id": document.id,
        "parser_version": parser_version,
        "new_candidates": len(actions["new"]),
        "null_fill_candidates": len(actions["null_fill"]),
        "conflict_candidates": len(actions["conflict"]),
        "skipped_reviewed": actions["skipped_reviewed"],
        "skipped_sports_art": actions["skipped_sports_art"],
        "examples": {
            key: [_action_preview(action) for action in value[:limit_examples]]
            for key, value in actions.items()
            if key in {"new", "null_fill", "conflict"}
        },
    }


def classify_ppocr_sync_actions(document, parser_version="ppocr_v5_bbox_v1", match_batch_name=True):
    staged_rows = (
        AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version=parser_version, row_type=AdmissionPlanOcrRow.RowType.MAJOR)
        .exclude(Q(major_name__regex=SPORTS_ART_RE) | Q(reviewed=True))
        .order_by("page_no", "row_order", "id")
    )
    old_rows = (
        AdmissionUnitMajor.objects.filter(Q(source_document=document) | Q(unit__source_document=document))
        .select_related("unit", "unit__batch", "unit__college")
    )
    old_map = {}
    for row in old_rows:
        key = _major_match_key(row.unit.batch.year, row.unit.batch.track, row.unit.batch.batch_name, row.unit.group_code, row.major_code, match_batch_name)
        old_map.setdefault(key, []).append(row)
    actions = {"new": [], "null_fill": [], "conflict": [], "skipped_reviewed": 0, "skipped_sports_art": _sports_art_count(document, parser_version)}
    actions["skipped_reviewed"] = AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version=parser_version, row_type=AdmissionPlanOcrRow.RowType.MAJOR, reviewed=True).count()
    for row in staged_rows:
        old = _match_old_major(old_map, row, match_batch_name)
        if not old:
            actions["new"].append(SyncAction("new", row.id))
            continue
        null_fields = _null_fill_fields(row, old)
        if null_fields:
            actions["null_fill"].append(SyncAction("null_fill", row.id, old.id, tuple(null_fields)))
        conflict_fields = _conflict_fields(row, old)
        if conflict_fields:
            actions["conflict"].append(SyncAction("conflict", row.id, old.id, tuple(conflict_fields)))
    return actions


@transaction.atomic
def sync_ppocr_to_main(
    document_id=3183,
    parser_version="ppocr_v5_bbox_v1",
    apply=False,
    include_conflicts=False,
    include_new=True,
    include_null_fill=True,
    text_conflicts_only=False,
    match_batch_name=True,
):
    document = SourceDocument.objects.get(id=document_id)
    actions = classify_ppocr_sync_actions(document, parser_version, match_batch_name=match_batch_name)
    result = build_ppocr_sync_report(document_id=document.id, parser_version=parser_version, match_batch_name=match_batch_name)
    result.update({"apply": apply, "created": 0, "updated": 0, "plans_created": 0, "plans_updated": 0})
    if not apply:
        return result
    if include_new:
        for action in actions["new"]:
            row = AdmissionPlanOcrRow.objects.get(id=action.row_id)
            created = _create_main_from_staged(row, document)
            result["created"] += int(created["major_created"])
            result["plans_created"] += int(created["plan_created"])
            result["plans_updated"] += int(not created["plan_created"])
    if include_null_fill:
        for action in actions["null_fill"]:
            row = AdmissionPlanOcrRow.objects.get(id=action.row_id)
            old = AdmissionUnitMajor.objects.get(id=action.old_major_id)
            _update_existing_from_staged(row, old, action.fields)
            _sync_plan_count(old, document)
            result["updated"] += 1
            result["plans_updated"] += 1
    if include_conflicts:
        for action in actions["conflict"]:
            if text_conflicts_only and set(action.fields) != {"major_name"}:
                continue
            row = AdmissionPlanOcrRow.objects.get(id=action.row_id)
            old = AdmissionUnitMajor.objects.get(id=action.old_major_id)
            _update_existing_from_staged(row, old, action.fields)
            _sync_plan_count(old, document)
            result["updated"] += 1
            result["plans_updated"] += 1
    return result


def _create_main_from_staged(row, document):
    college, _ = College.objects.get_or_create(name=_base_college_name(row.college_name), defaults={"province": _province_from_college_label(row.college_name)})
    batch, _ = AdmissionBatch.objects.get_or_create(
        year=row.year,
        province="贵州",
        category="普通类",
        track=row.track,
        batch_name=row.batch_name or "普通类",
        defaults={"volunteer_unit_type": "院校/专业代码", "source_url": document.url},
    )
    unit, _ = AdmissionUnit.objects.update_or_create(
        batch=batch,
        college=college,
        group_code=row.college_code,
        defaults={"group_name": row.college_name, "source_document": document, "notes": "招生专业目录中的4位院校代码，未覆盖院校国标代码。"},
    )
    major, major_created = AdmissionUnitMajor.objects.get_or_create(
        unit=unit,
        major_code=row.major_code,
        major_name=row.major_name,
        defaults=_major_defaults(row, document),
    )
    if not major_created:
        _update_existing_from_staged(row, major, ("plan_count", "tuition", "study_years", "subject_requirement", "language_limit", "body_limit"))
    plan = EnrollmentPlan.objects.filter(year=row.year, batch=batch, unit=unit, unit_major=major).first()
    if not plan:
        EnrollmentPlan.objects.create(year=row.year, batch=batch, unit=unit, unit_major=major, plan_count=row.plan_count or 0, source_document=document, notes=SYNC_NOTE)
        plan_created = True
    else:
        plan.plan_count = row.plan_count or 0
        plan.source_document = document
        plan.save(update_fields=["plan_count", "source_document", "updated_at"])
        plan_created = False
    return {"major_created": major_created, "plan_created": plan_created}


def _major_defaults(row, document):
    return {
        "plan_count": row.plan_count,
        "tuition": row.tuition,
        "study_years": row.study_years,
        "subject_requirement": row.subject_requirement,
        "language_limit": row.language_limit,
        "body_limit": row.notes,
        "source_document": document,
        "quality_status": AdmissionUnitMajor.QualityStatus.OK,
        "review_status": AdmissionUnitMajor.ReviewStatus.PENDING,
        "is_sino_foreign": "sino_foreign" in (row.tags or []) or "中外合作" in row.major_name or "合作办学" in row.notes,
    }


def _update_existing_from_staged(row, old, fields):
    update_fields = []
    if "major_name" in fields:
        old.major_name = row.major_name
        update_fields.append("major_name")
    if "plan_count" in fields:
        old.plan_count = row.plan_count
        update_fields.append("plan_count")
    if "tuition" in fields:
        old.tuition = row.tuition
        update_fields.append("tuition")
    if "study_years" in fields:
        old.study_years = row.study_years
        update_fields.append("study_years")
    if "subject_requirement" in fields:
        old.subject_requirement = row.subject_requirement
        update_fields.append("subject_requirement")
    if "language_limit" in fields:
        old.language_limit = row.language_limit
        update_fields.append("language_limit")
    if "body_limit" in fields:
        old.body_limit = row.notes
        update_fields.append("body_limit")
    if update_fields:
        update_fields.append("updated_at")
        old.save(update_fields=update_fields)


def _sync_plan_count(major, document):
    plan = EnrollmentPlan.objects.filter(year=major.unit.batch.year, batch=major.unit.batch, unit=major.unit, unit_major=major).first()
    if not plan:
        EnrollmentPlan.objects.create(year=major.unit.batch.year, batch=major.unit.batch, unit=major.unit, unit_major=major, plan_count=major.plan_count or 0, source_document=document, notes=SYNC_NOTE)
        return
    plan.plan_count = major.plan_count or 0
    plan.source_document = document
    plan.save(update_fields=["plan_count", "source_document", "updated_at"])


def _null_fill_fields(row, old):
    fields = []
    for field in ("plan_count", "tuition", "study_years", "subject_requirement", "language_limit"):
        if getattr(old, field) in (None, "") and getattr(row, field) not in (None, ""):
            fields.append(field)
    if not old.body_limit and row.notes:
        fields.append("body_limit")
    return fields


def _conflict_fields(row, old):
    fields = []
    for field in ("major_name", "plan_count", "tuition", "study_years", "subject_requirement", "language_limit"):
        new_value = getattr(row, field)
        old_value = getattr(old, field)
        if new_value not in (None, "") and old_value not in (None, "") and new_value != old_value:
            fields.append(field)
    return fields


def _major_match_key(year, track, batch_name, group_code, major_code, match_batch_name=True):
    batch_part = batch_name or "" if match_batch_name else ""
    return (year, track or "", batch_part, group_code or "", major_code or "")


def _match_old_major(old_map, row, match_batch_name=True):
    candidates = old_map.get(_major_match_key(row.year, row.track, row.batch_name, row.college_code, row.major_code, match_batch_name), [])
    if len(candidates) <= 1:
        return candidates[0] if candidates else None
    row_name = _normalize_major_name(row.major_name)
    for candidate in candidates:
        if _normalize_major_name(candidate.major_name) == row_name:
            return candidate
    return None


def _normalize_major_name(value):
    return (value or "").replace("（", "(").replace("）", ")").replace(" ", "").strip()


def _action_preview(action):
    row = AdmissionPlanOcrRow.objects.get(id=action.row_id)
    old = AdmissionUnitMajor.objects.filter(id=action.old_major_id).first() if action.old_major_id else None
    return {
        "page_no": row.page_no,
        "college_code": row.college_code,
        "college_name": row.college_name,
        "major_code": row.major_code,
        "major_name": row.major_name,
        "plan_count": row.plan_count,
        "tuition": row.tuition,
        "old_major_id": action.old_major_id,
        "old_major_name": old.major_name if old else "",
        "fields": list(action.fields),
    }


def _sports_art_count(document, parser_version):
    return AdmissionPlanOcrRow.objects.filter(source_document=document, parser_version=parser_version, row_type=AdmissionPlanOcrRow.RowType.MAJOR).filter(major_name__regex=SPORTS_ART_RE).count()


def _base_college_name(label):
    return (label or "").split("（", 1)[0].split("(", 1)[0].strip(" ：:，,。._") or (label or "")


def _province_from_college_label(label):
    for province in ["北京", "天津", "河北", "山西", "内蒙古", "辽宁", "吉林", "黑龙江", "上海", "江苏", "浙江", "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南", "广东", "广西", "海南", "重庆", "四川", "贵州", "云南", "西藏", "陕西", "甘肃", "青海", "宁夏", "新疆"]:
        if province in (label or ""):
            return province
    return ""
