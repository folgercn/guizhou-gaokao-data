import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.db import transaction

from admissions.models import AdmissionResult, AdmissionUnit, AdmissionUnitMajor, College, EnrollmentPlan, VerificationStatus, VolunteerChoice


def rejected_college_admission_units(limit=50, year=None, track="", triage_level="", weak_candidate_count=None):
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
    for unit in queryset:
        majors = list(unit.unit_majors.order_by("major_code").values_list("major_code", "major_name")[:3])
        candidates = rejected_unit_repair_candidates(unit)
        same_code_candidates = same_code_candidate_colleges(unit)
        context = rejected_unit_source_context(unit, majors)
        weak_candidates = weak_candidates_from_context(context, unit.college.name, majors)
        triage = rejected_unit_triage(unit, candidates, weak_candidates, context)
        if triage_level and triage["level"] != triage_level:
            continue
        linked_weak_count = len([item for item in weak_candidates if item["college"]])
        if weak_candidate_count is not None and linked_weak_count != weak_candidate_count:
            continue
        if limit and len(rows) >= limit:
            break
        rows.append(
            {
                "unit": unit,
                "major_count": unit.unit_majors.count(),
                "major_examples": majors,
                "repair_candidates": candidates,
                "same_code_candidates": same_code_candidates,
                "source_context": context,
                "weak_candidate_names": weak_candidate_names_from_context(context),
                "weak_candidates": weak_candidates,
                "linked_weak_candidate_count": linked_weak_count,
                "triage": triage,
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


def same_code_candidate_colleges(unit):
    college_ids = (
        AdmissionUnit.objects.filter(batch__year=unit.batch.year, group_code=unit.group_code)
        .exclude(college__verification_status=VerificationStatus.REJECTED)
        .values_list("college_id", flat=True)
        .distinct()
    )
    colleges = College.objects.filter(id__in=list(college_ids)).order_by("name")
    return list(colleges)


def rejected_unit_triage(unit, candidates, weak_candidates, context):
    if len(candidates) == 1:
        if _has_unit_major_conflicts(unit, candidates[0]):
            return {"level": "manual", "label": "候选冲突", "detail": "同代码候选已有相同专业，需人工确认后合并"}
        return {"level": "safe", "label": "可自动修复", "detail": f"同批次同专业组唯一候选：{candidates[0].college.name}"}
    linked_weak = [item for item in weak_candidates if item["college"]]
    if linked_weak:
        names = " / ".join(item["name"] for item in linked_weak[:3])
        sources = " / ".join(sorted({item["source"] for item in linked_weak}))
        return {"level": "manual", "label": "弱候选核验", "detail": f"{sources} 出现可点击院校：{names}"}
    if context:
        return {"level": "manual", "label": "回看原文", "detail": "能定位原文片段，但无唯一候选，需对照 PDF 页面"}
    source_status = unit.source_document.metadata.get("admission_plan_text", {}).get("status", "") if unit.source_document else ""
    if source_status == "low_quality":
        return {"level": "risk", "label": "低质文本", "detail": "低质量 PDF/OCR 未能定位片段，需打开原文核验"}
    return {"level": "risk", "label": "缺少上下文", "detail": "没有可用原文片段或候选，暂不自动处理"}


def rejected_unit_source_context(unit, majors=None, radius=1):
    document = unit.source_document
    if not document:
        return ""
    lines = _document_extracted_lines(document.id, document.metadata.get("admission_plan_text", {}).get("text_path", ""))
    if not lines:
        return ""
    major_terms = [(code, _major_search_term(name)) for code, name in (majors or [])]
    for index, line in enumerate(lines):
        compact = _compact(line)
        for code, term in major_terms:
            if code in compact and term and term in compact:
                return _context_lines(lines, index, radius=radius + 1)
    for index, line in enumerate(lines):
        compact = _compact(line)
        if unit.group_code not in compact:
            continue
        if major_terms and not any(code in compact for code, _term in major_terms):
            continue
        return _context_lines(lines, index, radius=radius)
    for index, line in enumerate(lines):
        if unit.group_code in _compact(line):
            return _context_lines(lines, index, radius=radius)
    return ""


def _context_lines(lines, index, radius=1):
    start = max(index - radius, 0)
    end = min(index + radius + 1, len(lines))
    parts = []
    for line_no in range(start, end):
        compact = _compact(lines[line_no])
        if compact:
            parts.append(f"L{line_no + 1}:{compact}")
    return "\n".join(parts)[:700]


def _major_search_term(name):
    text = re.split(r"[（(\\[]", name or "", maxsplit=1)[0]
    text = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", text)
    return text[:8]


def weak_candidate_names_from_context(context):
    names = []
    for _code, name in re.findall(r"(\d{4})([\u4e00-\u9fffA-Za-z·]{4,40})[（(]", context or ""):
        if _looks_like_college_name(name) and name not in names:
            names.append(name)
    return names[:5]


def weak_candidates_from_context(context, rejected_college_name="", major_examples=None):
    candidates = []
    for name, source in _weak_candidate_names(context, rejected_college_name, major_examples):
        matches = list(College.objects.filter(name=name).exclude(verification_status=VerificationStatus.REJECTED)[:2])
        candidates.append({"name": name, "college": matches[0] if len(matches) == 1 else None, "match_count": len(matches), "source": source})
    return candidates


def _weak_candidate_names(context, rejected_college_name="", major_examples=None):
    rows = [(name, "原文片段") for name in weak_candidate_names_from_context(context)]
    cleaned = cleaned_college_name_candidate(rejected_college_name)
    if cleaned:
        rows.insert(0, (cleaned, "院校名清洗"))
    rows.extend((name, "专业名样例") for name in weak_candidate_names_from_major_examples(major_examples or []))
    seen = set()
    result = []
    for name, source in rows:
        if name not in seen:
            result.append((name, source))
            seen.add(name)
    return result[:5]


def weak_candidate_names_from_major_examples(major_examples):
    names = []
    texts = [_compact(name) for _code, name in major_examples if name]
    if not texts:
        return []
    colleges = sorted(_candidate_colleges_for_weak_match(), key=lambda row: len(row.name), reverse=True)
    for college in colleges:
        aliases = _college_name_aliases(college.name)
        if any(any(_alias_matches(alias, text) for alias in aliases) for text in texts):
            names.append(college.name)
    return _drop_less_specific_college_names(names)[:5]


def _candidate_colleges_for_weak_match():
    return College.objects.exclude(verification_status=VerificationStatus.REJECTED).order_by("name").only("name")


def _college_name_aliases(name):
    compact = _compact(name)
    aliases = {compact}
    no_brackets = re.sub(r"[（(]([^）)]+)[）)]", r"\1", compact)
    aliases.add(no_brackets)
    bracket_match = re.match(r"(.+?)[（(]([^）)]+)[）)]$", compact)
    if bracket_match:
        aliases.add((bracket_match.group(1), bracket_match.group(2).replace("校区", "")))
    if len(compact) < 6:
        return aliases
    if compact.endswith("分校"):
        base = compact[: -len("分校")]
        aliases.add(f"校{base}分")
    for suffix in ["职业技术学院", "工程技术学院", "酒店管理学院", "信息工程学院", "技术学院", "管理学院", "学院", "学校", "大学"]:
        candidate = no_brackets if no_brackets.endswith(suffix) else compact
        if candidate.endswith(suffix) and len(candidate) > len(suffix):
            prefix = candidate[: -len(suffix)]
            if suffix != "大学":
                aliases.add(candidate[:-1])
            aliases.add(f"{suffix}{prefix}")
            if suffix == "学院":
                aliases.add(f"院{prefix}学")
            if suffix == "大学":
                aliases.add(f"学{prefix}大")
            if suffix == "学校":
                aliases.add(f"校{prefix}学")
            if suffix == "职业技术学院":
                aliases.add(f"术学院{prefix}职业技术")
            for size in range(1, min(8, len(prefix)) + 1):
                aliases.add(f"{prefix[-size:]}{suffix}{prefix[:-size]}")
    return aliases


def _alias_matches(alias, text):
    if isinstance(alias, tuple):
        offset = 0
        for part in alias:
            if not part:
                continue
            index = text.find(part, offset)
            if index < 0:
                return False
            offset = index + len(part)
        return True
    if not alias:
        return False
    if alias.endswith("大学"):
        for match in re.finditer(re.escape(alias), text):
            next_char = text[match.end() : match.end() + 1]
            if next_char not in "（(" and not re.match(r"[\u4e00-\u9fff]", next_char):
                return True
        return False
    return alias in text


def _drop_less_specific_college_names(names):
    result = []
    for name in names:
        if any(name != other and name in other for other in names):
            continue
        result.append(name)
    return result


def cleaned_college_name_candidate(name):
    text = str(name or "").strip()
    text = re.sub(r"\d+[A-Za-z]+$", "", text)
    text = re.sub(r"[A-Za-z]+$", "", text)
    text = re.sub(r"\d+[A-Za-z]+(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"(?<=[\u4e00-\u9fff])[A-Za-z]+(?=[\u4e00-\u9fff])", "", text)
    return text if text and text != name and _looks_like_college_name(text) else ""


def _looks_like_college_name(name):
    if name.endswith("高等专科学校"):
        return True
    if any(word in name for word in ["专业", "学费", "办学地点", "普通类", "本科", "专科"]):
        return False
    return name.endswith(("大学", "学院", "学校", "职业技术大学", "高等专科学校"))


@lru_cache(maxsize=64)
def _document_extracted_lines(document_id, text_path):
    path = _safe_data_path(text_path)
    if not path or not path.exists():
        return []
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def _safe_data_path(storage_path):
    if not storage_path:
        return None
    base = Path(settings.DATA_DIR).resolve()
    path = (base / storage_path).resolve()
    if base not in path.parents and path != base:
        return None
    return path


def _compact(text):
    return re.sub(r"\s+", "", text or "")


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


def repair_rejected_admission_units_from_weak_candidates(year=None, track="", dry_run=True, limit=None):
    result = {"checked": 0, "repaired": 0, "skipped": 0, "items": []}
    audit = rejected_college_admission_units(
        limit=limit or 0,
        year=year,
        track=track,
        triage_level="manual",
        weak_candidate_count=1,
    )
    for row in audit["rows"]:
        result["checked"] += 1
        target = next((item["college"] for item in row["weak_candidates"] if item["college"]), None)
        if not target:
            item = _repair_item(row["unit"], "skipped", reason="weak_candidate_missing", dry_run=dry_run)
        else:
            item = repair_rejected_admission_unit_to_college(row["unit"].id, target.id, dry_run=dry_run)
            item["reason"] = item["reason"] or "unique_weak_candidate"
        result[item["action"]] += 1
        result["items"].append(item)
    return result


def repair_rejected_admission_units_from_same_code(year=None, track="", dry_run=True, limit=None):
    result = {"checked": 0, "repaired": 0, "skipped": 0, "items": []}
    units = (
        AdmissionUnit.objects.filter(college__verification_status=VerificationStatus.REJECTED)
        .select_related("college", "batch")
        .order_by("batch__year", "batch__track", "group_code", "id")
    )
    if year:
        units = units.filter(batch__year=year)
    if track:
        units = units.filter(batch__track=track)
    if limit:
        units = units[:limit]
    for unit in units:
        result["checked"] += 1
        target_college = same_code_target_college(unit)
        if not target_college:
            item = _repair_item(unit, "skipped", reason="same_code_candidate_count", dry_run=dry_run)
        else:
            item = repair_rejected_admission_unit_to_college(unit.id, target_college.id, dry_run=dry_run)
            item["reason"] = item["reason"] or "same_code_unique_college"
        result[item["action"]] += 1
        result["items"].append(item)
    return result


def same_code_target_college(unit):
    candidates = same_code_candidate_colleges(unit)
    if len(candidates) != 1:
        return None
    return candidates[0]


def purge_rejected_plan_units(year, track="", dry_run=True, limit=None):
    result = {"checked": 0, "purged": 0, "skipped": 0, "items": []}
    units = (
        AdmissionUnit.objects.filter(batch__year=year, college__verification_status=VerificationStatus.REJECTED)
        .select_related("college", "batch")
        .order_by("batch__track", "batch__batch_name", "group_code", "id")
    )
    if track:
        units = units.filter(batch__track=track)
    if limit:
        units = units[:limit]
    for unit in units:
        item = purge_rejected_plan_unit(unit.id, dry_run=dry_run)
        result["checked"] += 1
        result[item["action"]] += 1
        result["items"].append(item)
    return result


@transaction.atomic
def purge_rejected_plan_unit(unit_id, dry_run=True):
    unit = AdmissionUnit.objects.select_related("batch", "college").get(id=unit_id)
    item = _purge_item(unit, "purged", dry_run=dry_run)
    reason = _blocked_purge_reason(unit)
    if reason:
        return _purge_item(unit, "skipped", reason=reason, dry_run=dry_run)
    if dry_run:
        return item
    EnrollmentPlan.objects.filter(unit=unit).delete()
    unit.unit_majors.all().delete()
    unit.delete()
    return item


@transaction.atomic
def repair_rejected_admission_unit_to_college(unit_id, target_college_id, dry_run=True):
    unit = AdmissionUnit.objects.select_related("batch", "college").get(id=unit_id)
    target_college = College.objects.get(id=target_college_id)
    if unit.college.verification_status != VerificationStatus.REJECTED:
        return _repair_item(unit, "skipped", reason="source_not_rejected", dry_run=dry_run)
    if target_college.verification_status == VerificationStatus.REJECTED:
        return _repair_item(unit, "skipped", reason="target_rejected", dry_run=dry_run)
    target = (
        AdmissionUnit.objects.filter(
            batch=unit.batch,
            college=target_college,
            group_code=unit.group_code,
        )
        .select_related("college", "batch")
        .first()
    )
    if target and _has_unit_major_conflicts(unit, target):
        return _repair_item(unit, "skipped", target=target, reason="unit_major_conflict", dry_run=dry_run)
    item = _repair_item(unit, "repaired", target=target, target_college=target_college, dry_run=dry_run)
    if dry_run:
        return item
    if target:
        EnrollmentPlan.objects.filter(unit=unit).update(unit=target)
        AdmissionResult.objects.filter(unit=unit).update(unit=target, college=target.college)
        AdmissionUnitMajor.objects.filter(unit=unit).update(unit=target)
        unit.delete()
        return item
    unit.college = target_college
    unit.save(update_fields=["college", "updated_at"])
    AdmissionResult.objects.filter(unit=unit).update(college=target_college)
    return item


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


def _blocked_purge_reason(unit):
    if unit.college.verification_status != VerificationStatus.REJECTED:
        return "college_not_rejected"
    if AdmissionResult.objects.filter(unit=unit).exists():
        return "has_admission_results"
    if VolunteerChoice.objects.filter(unit=unit).exists():
        return "has_volunteer_choices"
    return ""


def _purge_item(unit, action, reason="", dry_run=False):
    return {
        "action": action,
        "unit_id": unit.id,
        "college": unit.college.name,
        "year": unit.batch.year,
        "track": unit.batch.track,
        "batch": unit.batch.batch_name,
        "group_code": unit.group_code,
        "major_count": unit.unit_majors.count(),
        "plan_count": EnrollmentPlan.objects.filter(unit=unit).count(),
        "reason": reason,
        "dry_run": dry_run,
    }


def _repair_item(unit, action, target=None, target_college=None, reason="", candidates=None, dry_run=False):
    return {
        "action": action,
        "unit_id": unit.id,
        "college": unit.college.name,
        "batch": unit.batch.batch_name,
        "track": unit.batch.track,
        "group_code": unit.group_code,
        "target_id": target.id if target else None,
        "target_college_id": target_college.id if target_college else (target.college_id if target else None),
        "target_college": target_college.name if target_college else (target.college.name if target else ""),
        "candidate_count": len(candidates or []),
        "reason": reason,
        "major_count": unit.unit_majors.count(),
        "dry_run": dry_run,
    }
