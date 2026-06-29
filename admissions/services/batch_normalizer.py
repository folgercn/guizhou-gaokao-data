import re

from django.db import transaction

from admissions.models import AdmissionBatch, AdmissionResult, AdmissionUnit, AdmissionUnitMajor, EnrollmentPlan


def normalize_admission_batches(year=2026, dry_run=True):
    result = {"checked": 0, "updated": 0, "merged": 0, "skipped": 0, "items": []}
    for batch in AdmissionBatch.objects.filter(year=year).order_by("track", "batch_name"):
        result["checked"] += 1
        normalized = normalize_batch_name(batch.batch_name)
        if not normalized or normalized == batch.batch_name:
            continue
        item = _normalize_one_batch(batch, normalized, dry_run=dry_run)
        result[item["action"]] += 1
        result["items"].append(item)
    return result


def normalize_batch_name(batch_name):
    text = str(batch_name or "").strip()
    compact = re.sub(r"\s+", "", text)
    if not compact or compact == "普通类":
        return compact
    if re.search(r"高职|专科", compact):
        if "提前" in compact:
            return "高职（专科）提前批"
        return "高职(专科)批"
    if re.search(r"本科.*提前.*A|本科\.?提前批A|本科提前批A", compact):
        return "本科提前批A段"
    if re.search(r"本科.*提前.*C|本科提前批C|提前批CC", compact):
        return "本科提前批C段"
    if re.search(r"本科.*提前.*B|本科提前批B|提前批BB", compact):
        return "本科提前批B段"
    if "本科批" in compact or "普通本科批" in compact or "本科所在批次" in compact:
        return "本科批"
    return ""


@transaction.atomic
def _normalize_one_batch(batch, normalized, dry_run=True):
    original_id = batch.id
    original_name = batch.batch_name
    target = AdmissionBatch.objects.filter(
        year=batch.year,
        province=batch.province,
        category=batch.category,
        track=batch.track,
        batch_name=normalized,
    ).first()
    unit_count = batch.units.count()
    merge_plan = _unit_merge_plan(batch, target) if target else {"blocked": False, "pairs": []}
    if target and merge_plan["blocked"]:
        return {"action": "skipped", "batch_id": original_id, "from": original_name, "to": normalized, "units": unit_count, "reason": "unit_major_conflict"}
    if dry_run:
        return {"action": "merged" if target else "updated", "batch_id": original_id, "from": original_name, "to": normalized, "units": unit_count, "dry_run": True}
    if target:
        _merge_conflicting_units(merge_plan["pairs"])
        EnrollmentPlan.objects.filter(batch=batch).update(batch=target)
        AdmissionResult.objects.filter(batch=batch).update(batch=target)
        AdmissionUnit.objects.filter(batch=batch).update(batch=target)
        batch.delete()
        return {"action": "merged", "batch_id": original_id, "target_id": target.id, "from": original_name, "to": normalized, "units": unit_count}
    batch.batch_name = normalized
    batch.save(update_fields=["batch_name", "updated_at"])
    return {"action": "updated", "batch_id": original_id, "from": original_name, "to": normalized, "units": unit_count}


def _unit_merge_plan(source, target):
    if not target:
        return {"blocked": False, "pairs": []}
    target_units = {(unit.college_id, unit.group_code): unit for unit in AdmissionUnit.objects.filter(batch=target)}
    pairs = []
    for source_unit in AdmissionUnit.objects.filter(batch=source):
        target_unit = target_units.get((source_unit.college_id, source_unit.group_code))
        if not target_unit:
            continue
        if _has_unit_major_conflicts(source_unit, target_unit):
            return {"blocked": True, "pairs": []}
        pairs.append((source_unit, target_unit))
    return {"blocked": False, "pairs": pairs}


def _has_unit_major_conflicts(source_unit, target_unit):
    target_keys = set(target_unit.unit_majors.values_list("major_code", "major_name"))
    return any(key in target_keys for key in source_unit.unit_majors.values_list("major_code", "major_name"))


def _merge_conflicting_units(pairs):
    for source_unit, target_unit in pairs:
        EnrollmentPlan.objects.filter(unit=source_unit).update(unit=target_unit)
        AdmissionResult.objects.filter(unit=source_unit).update(unit=target_unit)
        AdmissionUnitMajor.objects.filter(unit=source_unit).update(unit=target_unit)
        source_unit.delete()
