import json
from collections import Counter
from pathlib import Path

from django.db import transaction

from admissions.models import AdmissionUnitMajor, Major


ALLOWED_ACTIONS = {"confirm", "update", "needs_review"}
ALLOWED_QUALITY_STATUS = {value for value, _label in AdmissionUnitMajor.QualityStatus.choices}
ALLOWED_REVIEW_STATUS = {value for value, _label in AdmissionUnitMajor.ReviewStatus.choices}
ALLOWED_SPECIAL_TYPE = {value for value, _label in AdmissionUnitMajor.SpecialType.choices}


def load_plan_major_llm_suggestions(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("items", "suggestions", "results"):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError("LLM 建议文件必须是 JSON 数组，或包含 items/suggestions/results 数组")


@transaction.atomic
def import_plan_major_llm_suggestions(path, document_id=None, min_confidence=0.9, apply=False):
    suggestions = load_plan_major_llm_suggestions(path)
    result = {
        "total": len(suggestions),
        "apply": apply,
        "eligible": 0,
        "updated": 0,
        "skipped": 0,
        "skip_reasons": Counter(),
        "actions": Counter(),
        "field_updates": Counter(),
        "examples": [],
    }
    for item in suggestions:
        decision = _classify_suggestion(item, document_id=document_id, min_confidence=min_confidence)
        if decision["skip_reason"]:
            result["skipped"] += 1
            result["skip_reasons"][decision["skip_reason"]] += 1
            _append_example(result, item, decision)
            continue
        result["eligible"] += 1
        result["actions"][item.get("action", "")] += 1
        for field in decision["updates"]:
            result["field_updates"][field] += 1
        if apply:
            _apply_updates(decision["major"], decision["updates"], item)
            result["updated"] += 1
        _append_example(result, item, decision)
    result["skip_reasons"] = dict(result["skip_reasons"])
    result["actions"] = dict(result["actions"])
    result["field_updates"] = dict(result["field_updates"])
    return result


def _classify_suggestion(item, document_id=None, min_confidence=0.9):
    major = AdmissionUnitMajor.objects.select_related("unit", "unit__batch").filter(id=item.get("unit_major_id")).first()
    if not major:
        return {"skip_reason": "missing_unit_major", "updates": {}, "major": None}
    if document_id and not (major.source_document_id == document_id or major.unit.source_document_id == document_id):
        return {"skip_reason": "document_mismatch", "updates": {}, "major": major}
    action = item.get("action")
    if action not in ALLOWED_ACTIONS:
        return {"skip_reason": "unsupported_action", "updates": {}, "major": major}
    if action == "needs_review":
        return {
            "skip_reason": "",
            "updates": {
                "quality_status": AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW,
                "review_status": AdmissionUnitMajor.ReviewStatus.PENDING,
            },
            "major": major,
        }
    if not item.get("auto_apply"):
        return {"skip_reason": "not_auto_apply", "updates": {}, "major": major}
    if float(item.get("confidence") or 0) < min_confidence:
        return {"skip_reason": "low_confidence", "updates": {}, "major": major}
    updates, reason = _validated_updates(major, item.get("suggested_fields") or {}, item.get("evidence") or {})
    if reason:
        return {"skip_reason": reason, "updates": {}, "major": major}
    if action == "update":
        if major.quality_status != AdmissionUnitMajor.QualityStatus.OK:
            updates.setdefault("quality_status", AdmissionUnitMajor.QualityStatus.OK)
        if major.review_status != AdmissionUnitMajor.ReviewStatus.FIXED:
            updates.setdefault("review_status", AdmissionUnitMajor.ReviewStatus.FIXED)
    if action == "confirm":
        if major.quality_status != AdmissionUnitMajor.QualityStatus.OK:
            updates.setdefault("quality_status", AdmissionUnitMajor.QualityStatus.OK)
        if major.review_status != AdmissionUnitMajor.ReviewStatus.CONFIRMED:
            updates.setdefault("review_status", AdmissionUnitMajor.ReviewStatus.CONFIRMED)
    if not updates:
        return {"skip_reason": "no_field_updates", "updates": {}, "major": major}
    return {"skip_reason": "", "updates": updates, "major": major}


def _validated_updates(major, fields, evidence):
    if _has_evidence_sensitive_update(major, fields) and not _evidence_supports_major(major, fields, evidence):
        return {}, "evidence_major_mismatch"
    updates = {}
    if fields.get("major_name") and fields["major_name"] != major.major_name:
        updates["major_name"] = fields["major_name"]
    int_error = _add_int_update(updates, "plan_count", major.plan_count, fields.get("plan_count"))
    if int_error:
        return {}, int_error
    int_error = _add_int_update(updates, "tuition", major.tuition, fields.get("tuition"))
    if int_error:
        return {}, int_error
    for field in ("subject_requirement", "language_limit", "study_years", "campus", "body_limit"):
        if fields.get(field) not in (None, "") and fields[field] != getattr(major, field):
            updates[field] = fields[field]
    if fields.get("special_type") not in (None, ""):
        if fields["special_type"] not in ALLOWED_SPECIAL_TYPE:
            return {}, "invalid_special_type"
        if fields["special_type"] != major.special_type:
            updates["special_type"] = fields["special_type"]
    if fields.get("quality_status"):
        if fields["quality_status"] not in ALLOWED_QUALITY_STATUS:
            return {}, "invalid_quality_status"
        if fields["quality_status"] != major.quality_status:
            updates["quality_status"] = fields["quality_status"]
    if fields.get("review_status"):
        if fields["review_status"] not in ALLOWED_REVIEW_STATUS:
            return {}, "invalid_review_status"
        if fields["review_status"] != major.review_status:
            updates["review_status"] = fields["review_status"]
    if fields.get("major_catalog_name"):
        catalog = _major_catalog_by_name(fields["major_catalog_name"])
        if catalog is None:
            return {}, "major_catalog_not_unique"
        if major.major_id != catalog.id:
            updates["major"] = catalog
    return updates, ""


def _has_evidence_sensitive_update(major, fields):
    if fields.get("major_name") and fields["major_name"] != major.major_name:
        return True
    for field in ("plan_count", "tuition", "study_years"):
        if fields.get(field) not in (None, "") and fields.get(field) != getattr(major, field):
            return True
    return False


def _evidence_supports_major(major, fields, evidence):
    raw = _normalize_evidence_text(evidence.get("raw_line_text") or "")
    if not raw:
        return False
    names = [major.major_name]
    if fields.get("major_name"):
        names.append(fields["major_name"])
    return any(_name_token(name) and _name_token(name) in raw for name in names)


def _normalize_evidence_text(value):
    return (value or "").replace("（", "(").replace("）", ")").replace(" ", "").strip()


def _name_token(value):
    normalized = _normalize_evidence_text(value).split("(", 1)[0]
    return normalized[: min(len(normalized), 4)]


def _add_int_update(updates, field, old_value, new_value):
    if new_value in (None, ""):
        return ""
    if not isinstance(new_value, int) or new_value < 0:
        return f"invalid_{field}"
    if old_value != new_value:
        updates[field] = new_value
    return ""


def _major_catalog_by_name(name):
    matches = list(Major.objects.filter(name=name).order_by("education_level", "code")[:2])
    if len(matches) == 1:
        return matches[0]
    return None


def _apply_updates(major, updates, item):
    update_fields = []
    for field, value in updates.items():
        setattr(major, field, value)
        update_fields.append(field if field != "major" else "major_id")
    note = _llm_review_note(item)
    if note and note not in (major.review_note or ""):
        major.review_note = f"{major.review_note}\n{note}".strip()
        update_fields.append("review_note")
    if update_fields:
        major.save(update_fields=[*update_fields, "updated_at"])


def _llm_review_note(item):
    reason = (item.get("reason") or "").strip()
    confidence = item.get("confidence")
    if not reason:
        return ""
    if item.get("action") == "needs_review":
        return f"[LLM复核标记] confidence={confidence}: {reason}"
    if item.get("action") == "update":
        return f"[LLM自动修复] confidence={confidence}: {reason}"
    return f"[LLM自动确认] confidence={confidence}: {reason}"


def _append_example(result, item, decision):
    if len(result["examples"]) >= 20:
        return
    result["examples"].append(
        {
            "unit_major_id": item.get("unit_major_id"),
            "action": item.get("action"),
            "confidence": item.get("confidence"),
            "skip_reason": decision["skip_reason"],
            "updates": sorted(decision["updates"].keys()),
        }
    )
