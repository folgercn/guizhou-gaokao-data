import re

from admissions.models import AdmissionUnitMajor, Major, MajorCategory


def link_admission_majors_to_catalog(year=None, limit=None, force=False, dry_run=False, progress=None):
    major_map = _major_name_map()
    category_map = _major_category_name_map()
    queryset = AdmissionUnitMajor.objects.select_related("major", "unit__batch").order_by("id")
    if year:
        queryset = queryset.filter(unit__batch__year=year)
    if not force:
        queryset = queryset.filter(major__isnull=True)
    if limit:
        queryset = queryset[:limit]

    total = queryset.count() if hasattr(queryset, "count") else len(queryset)
    linked = category_linked = skipped = cleared = changed = 0
    examples = []
    for index, unit_major in enumerate(queryset, start=1):
        level = _catalog_level_for_unit_major(unit_major)
        category = _match_major_category(category_map, level, unit_major.major_name) if level and _prefers_major_category(unit_major.major_name) else None
        major = _match_major(major_map, level, unit_major.major_name) if level and not category else None
        category = category or (_match_major_category(category_map, level, unit_major.major_name) if level and not major else None)
        if major:
            should_change = unit_major.major_id != major.id or unit_major.major_category_id
            if should_change:
                changed += 1
                _append_change_example(examples, unit_major, "major", major)
            if unit_major.major_id != major.id or unit_major.major_category_id:
                if not dry_run:
                    unit_major.major = major
                    unit_major.major_category = None
                    unit_major.save(update_fields=["major", "major_category", "updated_at"])
            linked += 1
        elif category:
            should_change = unit_major.major_category_id != category.id or unit_major.major_id
            if should_change:
                changed += 1
                _append_change_example(examples, unit_major, "category", category)
            if unit_major.major_category_id != category.id or unit_major.major_id:
                if not dry_run:
                    unit_major.major = None
                    unit_major.major_category = category
                    unit_major.save(update_fields=["major", "major_category", "updated_at"])
            category_linked += 1
        elif force and (unit_major.major_id or unit_major.major_category_id):
            changed += 1
            _append_change_example(examples, unit_major, "clear", None)
            if not dry_run:
                unit_major.major = None
                unit_major.major_category = None
                unit_major.save(update_fields=["major", "major_category", "updated_at"])
            cleared += 1
            skipped += 1
        else:
            skipped += 1
        if progress and (index == 1 or index % 1000 == 0 or index == total):
            progress(index, total, linked + category_linked, skipped, cleared)
    return {
        "total": total,
        "linked": linked,
        "category_linked": category_linked,
        "skipped": skipped,
        "cleared": cleared,
        "changed": changed,
        "examples": examples,
    }


def _append_change_example(examples, unit_major, target_type, target):
    if len(examples) >= 30:
        return
    examples.append(
        {
            "id": unit_major.id,
            "college": unit_major.unit.college.name,
            "major_code": unit_major.major_code,
            "major_name": unit_major.major_name,
            "from_major": unit_major.major.name if unit_major.major_id else "",
            "from_category": unit_major.major_category.name if unit_major.major_category_id else "",
            "target_type": target_type,
            "to": getattr(target, "name", "") if target else "",
        }
    )


def _major_name_map():
    items = {}
    for major in Major.objects.all().order_by("code"):
        level = _catalog_level_for_major(major)
        if level:
            items.setdefault((level, _normalize_major_name(major.name)), major)
    return items


def _major_category_name_map():
    items = {}
    for category in MajorCategory.objects.all().order_by("code"):
        level = _catalog_level_for_major_category(category)
        if level:
            items.setdefault((level, _normalize_major_name(category.name)), category)
    return items


def _normalize_major_name(name):
    text = str(name or "").strip()
    text = text.strip("“”\"'‘’`")
    text = re.sub(r"[（(〈<《].*$", "", text)
    text = text.replace("、", "")
    text = re.sub(r"(专业|类)$", "", text) if len(text) > 4 else text
    return re.sub(r"\s+", "", text)


def _match_major(major_map, level, major_name):
    for candidate in _normalized_major_name_candidates(major_name):
        major = major_map.get((level, candidate))
        if major:
            return major
    return None


def _match_major_category(category_map, level, major_name):
    for candidate in _normalized_major_name_candidates(major_name):
        category = category_map.get((level, candidate))
        if category:
            return category
    return None


def _prefers_major_category(name):
    return "类" in str(name or "")


def _normalized_major_name_candidates(name):
    base = _normalize_major_name(name)
    candidates = [base]
    candidates.extend(_noisy_prefix_candidates(base))
    _append_punctuation_compact_candidate(candidates, base)
    _append_known_suffix_candidates(candidates, base)
    _append_category_prefix_candidate(candidates, base)
    for suffix in ["思想政治", "普通类", "普通", "航海类", "航海", "不限", "物理", "化学", "生物", "政治", "历史", "地理"]:
        if base.endswith(suffix) and len(base) >= len(suffix) + 2:
            stripped = base[: -len(suffix)]
            _append_normalized_candidate(candidates, stripped)
            _append_normalized_candidate(candidates, re.sub(r"[A-Z]$", "", stripped))
            _append_subject_tail_candidates(candidates, stripped)
    for suffix in ["理", "文"]:
        if base.endswith(suffix) and len(base) >= 4:
            _append_normalized_candidate(candidates, base[: -len(suffix)])
    if re.search(r"[\u4e00-\u9fff][A-Z]$", base):
        _append_normalized_candidate(candidates, base[:-1])
    if re.search(r"[\u4e00-\u9fff][A-Z][=|、]*$", base):
        _append_normalized_candidate(candidates, re.sub(r"[A-Z][=|、]*$", "", base))
    if base.endswith("化") and len(base) >= 4:
        _append_normalized_candidate(candidates, base[:-1])
    if re.search(r"[\u4e00-\u9fff]\d+$", base):
        _append_normalized_candidate(candidates, re.sub(r"\d+$", "", base))
    for suffix in ["限", "言", "用", "于", "招", "业"]:
        if base.endswith(suffix) and len(base) >= 4:
            _append_normalized_candidate(candidates, base[: -len(suffix)])
    if base.endswith("学学") and len(base) >= 4:
        _append_normalized_candidate(candidates, base[:-1])
    if base.endswith(("医学", "药学", "护理学", "中药学", "中医学")):
        candidates.append(base)
    if not base.endswith("学") and len(base) > 2:
        candidates.append(f"{base}学")
    return list(dict.fromkeys(candidate for candidate in candidates if candidate))


def _append_normalized_candidate(candidates, value):
    value = str(value or "").strip()
    if not value:
        return
    candidates.append(value)
    normalized = _normalize_major_name(value)
    if normalized != value:
        candidates.append(normalized)


def _append_punctuation_compact_candidate(candidates, value):
    compacted = re.sub(r"[，,、]", "", str(value or ""))
    if compacted != value:
        _append_normalized_candidate(candidates, compacted)


def _append_known_suffix_candidates(candidates, value):
    text = str(value or "").strip()
    for suffix in ["地方专项计划", "国家专项计划", "高校专项计划", "优师专项", "民族班", "定向"]:
        if text.endswith(suffix) and len(text) >= len(suffix) + 2:
            stripped = text[: -len(suffix)]
            _append_normalized_candidate(candidates, stripped)
            _append_normalized_candidate(candidates, re.sub(r"[A-Z]$", "", stripped))


def _append_category_prefix_candidate(candidates, value):
    text = str(value or "")
    if "类" not in text:
        return
    index = text.index("类")
    prefix = text[: index + 1]
    rest = text[index + 1 :]
    if rest:
        cleaned_rest = re.sub(r"[，,、;；。：:()\[\]（）\]、色盲限校区班及]+", "", rest)
        prefix_body = prefix[:-1]
        if len(rest) > 12:
            return
        if (
            "类" in rest
            or len(cleaned_rest) > 3
            or re.search(r"(大学|学院|[A-Za-z]{2,}|\d{3,}|统考|一般)", rest)
        ) and not cleaned_rest.startswith(prefix_body):
            return
    if len(prefix) >= 3:
        _append_normalized_candidate(candidates, prefix)


def _append_subject_tail_candidates(candidates, value):
    value = str(value or "").strip()
    for suffix in ["思想政治", "不限", "物理", "化学", "生物", "政治", "历史", "地理"]:
        if value.endswith(suffix) and len(value) >= len(suffix) + 2:
            stripped = value[: -len(suffix)]
            _append_normalized_candidate(candidates, stripped)
            _append_normalized_candidate(candidates, re.sub(r"[A-Z]$", "", stripped))


def _noisy_prefix_candidates(base):
    candidates = []
    for pattern in [
        r"(代码|校选代码|再选科目|计划语种|学费|办学地点|学地点|学点|校区|年校区).*$",
        r"[A-Za-z]{2,}.*$",
        r"[，,、;；。].*$",
    ]:
        cleaned = re.sub(pattern, "", base).strip()
        if cleaned and cleaned != base and len(cleaned) >= 2:
            candidates.append(cleaned)
    return candidates


def _catalog_level_for_unit_major(unit_major):
    text = str(unit_major.unit.batch.batch_name or "")
    if "专科" in text or "高职" in text:
        return Major.EducationLevel.VOCATIONAL_COLLEGE
    if "本科" in text:
        return Major.EducationLevel.UNDERGRADUATE
    study_years = str(unit_major.study_years or "").strip()
    if study_years.startswith("3"):
        return Major.EducationLevel.VOCATIONAL_COLLEGE
    if re.match(r"^[456789]", study_years):
        return Major.EducationLevel.UNDERGRADUATE
    college_level = str(unit_major.unit.college.education_level or "")
    if "专科" in college_level or "高职" in college_level:
        return Major.EducationLevel.VOCATIONAL_COLLEGE
    if "本科" in college_level:
        return Major.EducationLevel.UNDERGRADUATE
    return ""


def _catalog_level_for_major(major):
    if major.education_level == Major.EducationLevel.VOCATIONAL_COLLEGE:
        return Major.EducationLevel.VOCATIONAL_COLLEGE
    if major.education_level in {Major.EducationLevel.UNDERGRADUATE, Major.EducationLevel.VOCATIONAL_UNDERGRADUATE, ""}:
        return Major.EducationLevel.UNDERGRADUATE
    return ""


def _catalog_level_for_major_category(category):
    if category.education_level == Major.EducationLevel.VOCATIONAL_COLLEGE:
        return Major.EducationLevel.VOCATIONAL_COLLEGE
    if category.education_level in {Major.EducationLevel.UNDERGRADUATE, Major.EducationLevel.VOCATIONAL_UNDERGRADUATE, ""}:
        return Major.EducationLevel.UNDERGRADUATE
    return ""
