from __future__ import annotations

import re
from collections import Counter, defaultdict

from django.db.models import Count, F, Max, Min, Q, Sum

from admissions.models import (
    AdmissionBatch,
    AdmissionResult,
    CharterFact,
    College,
    CollegeMajorMetric,
    CollegeRank,
    EnrollmentPlan,
    ExamTrack,
    ScoreSegment,
    VerificationStatus,
)

MAX_LIMIT = 100
DEFAULT_LIMIT = 40
MAX_SNIPPET_LENGTH = 400

EXAM_TYPE_PATTERN = re.compile(r"招考类型：([^；;]+)")

TRACK_ALIASES = {
    "physics": ExamTrack.PHYSICS,
    "物理": ExamTrack.PHYSICS,
    "物理类": ExamTrack.PHYSICS,
    "首选物理": ExamTrack.PHYSICS,
    "理科": ExamTrack.PHYSICS,
    "history": ExamTrack.HISTORY,
    "历史": ExamTrack.HISTORY,
    "历史类": ExamTrack.HISTORY,
    "首选历史": ExamTrack.HISTORY,
    "文科": ExamTrack.HISTORY,
}

TRACK_LABELS = {
    ExamTrack.PHYSICS: "物理类",
    ExamTrack.HISTORY: "历史类",
}

OWNERSHIP_ALIASES = {
    "public": College.Ownership.PUBLIC,
    "公办": College.Ownership.PUBLIC,
    "private": College.Ownership.PRIVATE,
    "民办": College.Ownership.PRIVATE,
    "sino_foreign": College.Ownership.SINO_FOREIGN,
    "中外合作": College.Ownership.SINO_FOREIGN,
    "中外合作办学": College.Ownership.SINO_FOREIGN,
    "independent": College.Ownership.INDEPENDENT,
    "独立学院": College.Ownership.INDEPENDENT,
    "other": College.Ownership.OTHER,
    "其他": College.Ownership.OTHER,
    "unknown": College.Ownership.UNKNOWN,
    "未知": College.Ownership.UNKNOWN,
}

OWNERSHIP_LABELS = dict(College.Ownership.choices)

FACT_TYPE_LABELS = dict(CharterFact.FactType.choices)
FACT_TYPE_ALIASES = {
    **{k: k for k in FACT_TYPE_LABELS},
    **{v: k for k, v in FACT_TYPE_LABELS.items()},
    "调剂": CharterFact.FactType.ADJUSTMENT,
    "体检": CharterFact.FactType.BODY_LIMIT,
    "色盲": CharterFact.FactType.BODY_LIMIT,
    "色弱": CharterFact.FactType.BODY_LIMIT,
    "视力": CharterFact.FactType.BODY_LIMIT,
    "语种": CharterFact.FactType.LANGUAGE_LIMIT,
    "外语": CharterFact.FactType.LANGUAGE_LIMIT,
    "单科": CharterFact.FactType.SINGLE_SUBJECT_LIMIT,
    "单科成绩": CharterFact.FactType.SINGLE_SUBJECT_LIMIT,
    "收费": CharterFact.FactType.TUITION,
    "办学地点": CharterFact.FactType.CAMPUS,
    "中外": CharterFact.FactType.SINO_FOREIGN,
    "联合培养": CharterFact.FactType.SINO_FOREIGN,
}

STRATEGY_ALIASES = {
    "all": "all",
    "全部": "all",
    "rush": "rush",
    "冲": "rush",
    "冲刺": "rush",
    "stable": "stable",
    "稳": "stable",
    "稳妥": "stable",
    "safe": "safe",
    "保": "safe",
    "保底": "safe",
}

COLLEGE_SHORT_NAMES = {
    "贵大": "贵州大学",
    "贵师大": "贵州师范大学",
    "贵医": "贵州医科大学",
    "贵医大": "贵州医科大学",
    "遵医": "遵义医科大学",
    "遵医大": "遵义医科大学",
    "贵财": "贵州财经大学",
    "贵财大": "贵州财经大学",
    "贵民大": "贵州民族大学",
    "贵理工": "贵州理工学院",
    "川大": "四川大学",
    "电子科大": "电子科技大学",
    "成电": "电子科技大学",
    "西南交大": "西南交通大学",
    "西南财大": "西南财经大学",
    "重大": "重庆大学",
    "西交": "西安交通大学",
    "西电": "西安电子科技大学",
    "哈工大": "哈尔滨工业大学",
    "北邮": "北京邮电大学",
    "北航": "北京航空航天大学",
    "北理": "北京理工大学",
    "北师大": "北京师范大学",
    "清华": "清华大学",
    "北大": "北京大学",
    "人大": "中国人民大学",
    "中科大": "中国科学技术大学",
    "复旦": "复旦大学",
    "上交": "上海交通大学",
    "同济": "同济大学",
    "浙大": "浙江大学",
    "南大": "南京大学",
    "武大": "武汉大学",
    "华科": "华中科技大学",
    "中大": "中山大学",
    "厦大": "厦门大学",
    "华南理工": "华南理工大学",
    "国防科大": "国防科技大学",
    "中南": "中南大学",
    "湖大": "湖南大学",
    "云大": "云南大学",
}

METRIC_TYPE_LABELS = dict(CollegeMajorMetric.MetricType.choices)


def clamp_limit(limit: int | None, default: int = DEFAULT_LIMIT, maximum: int = MAX_LIMIT) -> int:
    if limit is None:
        return default
    try:
        value = int(limit)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"limit 必须为整数，收到：{limit!r}") from exc
    if value < 1:
        return 1
    return min(value, maximum)


def normalize_track(track: str | None) -> str | None:
    if track is None:
        return None
    cleaned = str(track).strip().lower()
    if not cleaned:
        return None
    normalized = TRACK_ALIASES.get(cleaned) or TRACK_ALIASES.get(str(track).strip())
    if not normalized:
        raise ValueError(f"无法识别的科类：{track!r}。合法值：physics/物理/物理类、history/历史/历史类。")
    return normalized


def normalize_ownership(ownership: str | None) -> str | None:
    if ownership is None:
        return None
    cleaned = str(ownership).strip()
    if not cleaned:
        return None
    normalized = OWNERSHIP_ALIASES.get(cleaned.lower()) or OWNERSHIP_ALIASES.get(cleaned)
    if not normalized:
        raise ValueError(f"无法识别的办学性质：{ownership!r}。合法值：公办/民办/中外合作办学/独立学院。")
    return normalized


def normalize_fact_type(fact_type: str | None) -> str | None:
    if fact_type is None:
        return None
    cleaned = str(fact_type).strip()
    if not cleaned or cleaned.lower() in {"all", "全部"}:
        return None
    normalized = FACT_TYPE_ALIASES.get(cleaned.lower()) or FACT_TYPE_ALIASES.get(cleaned)
    if not normalized:
        valid = "、".join(f"{k}({v})" for k, v in FACT_TYPE_LABELS.items())
        raise ValueError(f"无法识别的章程条款类型：{fact_type!r}。合法值：{valid}。")
    return normalized


def normalize_strategy(strategy: str | None) -> str:
    if strategy is None:
        return "all"
    cleaned = str(strategy).strip().lower()
    if not cleaned:
        return "all"
    normalized = STRATEGY_ALIASES.get(cleaned) or STRATEGY_ALIASES.get(str(strategy).strip())
    if not normalized:
        raise ValueError(f"无法识别的策略：{strategy!r}。合法值：all/全部、rush/冲、stable/稳、safe/保。")
    return normalized


def normalize_batch_variants(batch: str | None) -> list[str] | None:
    if batch is None:
        return None
    cleaned = re.sub(r"\s+", "", str(batch).strip())
    if not cleaned or cleaned.lower() in {"all", "全部", "不限"}:
        return None
    if cleaned in {"本科", "普通本科", "本科批"}:
        return ["本科批"]
    if cleaned in {"高职", "专科", "高职专科", "高职专科批", "高职(专科)批", "高职（专科）批"}:
        return ["高职（专科）批", "高职(专科)批"]

    half = cleaned.replace("（", "(").replace("）", ")")
    full = cleaned.replace("(", "（").replace(")", "）")
    variants = []
    for item in (cleaned, half, full):
        if item and item not in variants:
            variants.append(item)
    return variants


def _name_bracket_variants(name: str) -> list[str]:
    half = name.replace("（", "(").replace("）", ")")
    full = name.replace("(", "（").replace(")", "）")
    variants = []
    for item in (name, half, full):
        if item and item not in variants:
            variants.append(item)
    return variants


def apply_batch_filter(queryset, batch: str | None, field_name: str = "batch__batch_name"):
    variants = normalize_batch_variants(batch)
    if not variants:
        return queryset, None
    exact_q = Q()
    for variant in variants:
        exact_q |= Q(**{field_name: variant})
    # 基于全局 AdmissionBatch 判断用户输入是否为标准完整批次名，避免标准批次 0 命中时静默泄漏征集志愿
    is_canonical_batch = AdmissionBatch.objects.filter(batch_name__in=variants).exists()
    if is_canonical_batch:
        return queryset.filter(exact_q), variants
    fuzzy_q = Q()
    for variant in variants:
        fuzzy_q |= Q(**{f"{field_name}__icontains": variant})
    return queryset.filter(fuzzy_q), variants


def apply_exam_type_filter(queryset, exam_type: str | None):
    if exam_type is None:
        return queryset, None
    cleaned = str(exam_type).strip()
    if not cleaned or cleaned.lower() in {"all", "全部", "不限"}:
        return queryset, None
    # notes 格式通常为「投档；招考类型：一般统考生；序号：123」，同时避免前缀误匹配
    q = (
        Q(notes__contains=f"招考类型：{cleaned}；")
        | Q(notes__contains=f"招考类型：{cleaned};")
        | Q(notes__endswith=f"招考类型：{cleaned}")
    )
    return queryset.filter(q), cleaned


def split_keywords(text: str | None) -> list[str]:
    if not text:
        return []
    parts = re.split(r"[,，、;/；\s]+", str(text).strip())
    result = []
    for part in parts:
        token = part.strip()
        if token and token not in result:
            result.append(token)
    return result


def extract_exam_type(notes: str | None) -> str:
    if not notes:
        return ""
    match = EXAM_TYPE_PATTERN.search(notes)
    return match.group(1).strip() if match else ""


def college_tags(college: College) -> list[str]:
    tags = []
    if college.is_985:
        tags.append("985")
    if college.is_211:
        tags.append("211")
    if college.is_double_first_class:
        tags.append("双一流")
    return tags


def serialize_college_brief(college: College) -> dict:
    return {
        "name": college.name,
        "code": college.code,
        "province": college.province,
        "city": college.city,
        "ownership": OWNERSHIP_LABELS.get(college.ownership, college.ownership),
        "education_level": college.education_level,
        "authority": college.authority,
        "tags": college_tags(college),
        "official_site": college.official_site,
        "admission_site": college.admission_site,
    }


def _safe_int(value: int | str, field_name: str, min_value: int | None = None, max_value: int | None = None) -> int:
    try:
        num = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} 必须为整数，收到：{value!r}") from exc
    if min_value is not None and num < min_value:
        raise ValueError(f"{field_name} 不能小于 {min_value}，收到：{num}。")
    if max_value is not None and num > max_value:
        raise ValueError(f"{field_name} 不能大于 {max_value}，收到：{num}。")
    return num


def _pick_primary_same_name_college(colleges: list[College]) -> College | None:
    """当多条记录校名完全相同（仅 code 不同）时，优先选择有投档/计划/章程数据的主记录。"""
    if len(colleges) <= 1:
        return colleges[0] if colleges else None
    distinct_norm_names = {c.name.replace("（", "(").replace("）", ")") for c in colleges}
    if len(distinct_norm_names) != 1:
        return None
    scored = []
    for c in colleges:
        res_cnt = AdmissionResult.objects.filter(college=c).count()
        plan_cnt = EnrollmentPlan.objects.filter(unit__college=c).count()
        fact_cnt = CharterFact.objects.filter(college=c).count()
        has_code = 1 if (c.code or "").strip() else 0
        scored.append((res_cnt > 0, res_cnt, plan_cnt, fact_cnt, has_code, -c.id, c))
    scored.sort(reverse=True)
    return scored[0][-1]


def resolve_colleges(college_name: str, limit: int = 10) -> tuple[College | None, list[College], str]:
    raw = (college_name or "").strip()
    if not raw:
        raise ValueError("college_name 不能为空。")

    expanded = COLLEGE_SHORT_NAMES.get(raw, raw)
    base_qs = College.objects.exclude(verification_status=VerificationStatus.REJECTED)

    expanded_variants = _name_bracket_variants(expanded)
    exact_matches = list(base_qs.filter(name__in=expanded_variants)[:limit])
    if len(exact_matches) == 1:
        return exact_matches[0], exact_matches, expanded
    if len(exact_matches) > 1:
        primary = _pick_primary_same_name_college(exact_matches)
        if primary is not None:
            return primary, exact_matches, expanded
        return None, exact_matches, expanded

    # 若展开后未精确命中，再用原始输入试一次精确匹配（兼容全半角括号）
    if expanded != raw:
        raw_exact = list(base_qs.filter(name__in=_name_bracket_variants(raw))[:limit])
        if len(raw_exact) == 1:
            return raw_exact[0], raw_exact, raw
        if len(raw_exact) > 1:
            primary = _pick_primary_same_name_college(raw_exact)
            if primary is not None:
                return primary, raw_exact, raw

    starts_q = Q()
    for variant in expanded_variants:
        starts_q |= Q(name__startswith=variant)
    starts_matches = list(base_qs.filter(starts_q).order_by("name")[:limit])
    if len(starts_matches) == 1:
        return starts_matches[0], starts_matches, expanded
    if starts_matches:
        return None, starts_matches, expanded

    contains_q = Q()
    for variant in expanded_variants:
        contains_q |= Q(name__icontains=variant)
    contains_matches = list(base_qs.filter(contains_q).order_by("name")[:limit])
    if len(contains_matches) == 1:
        return contains_matches[0], contains_matches, expanded
    if contains_matches:
        return None, contains_matches, expanded

    if expanded != raw:
        raw_contains_q = Q()
        for variant in _name_bracket_variants(raw):
            raw_contains_q |= Q(name__icontains=variant)
        raw_contains = list(base_qs.filter(raw_contains_q).order_by("name")[:limit])
        if len(raw_contains) == 1:
            return raw_contains[0], raw_contains, raw
        if raw_contains:
            return None, raw_contains, raw

    return None, [], expanded


def _college_candidate_summary(colleges: list[College]) -> list[dict]:
    if not colleges:
        return []
    college_ids = [c.id for c in colleges]
    counts = (
        AdmissionResult.objects.filter(college_id__in=college_ids)
        .values("college_id", "year")
        .annotate(n=Count("id"))
    )
    count_map: dict[int, dict[int, int]] = defaultdict(dict)
    for row in counts:
        count_map[row["college_id"]][row["year"]] = row["n"]

    items = []
    for college in colleges:
        year_counts = count_map.get(college.id, {})
        items.append(
            {
                "name": college.name,
                "code": college.code,
                "province": college.province,
                "city": college.city,
                "ownership": OWNERSHIP_LABELS.get(college.ownership, college.ownership),
                "tags": college_tags(college),
                "result_counts_by_year": {str(y): year_counts[y] for y in sorted(year_counts, reverse=True)},
            }
        )
    return items


def build_plan_lookup_for_results(results: list[AdmissionResult]) -> dict[tuple, dict]:
    """为缺少学费或计划数的投档记录轻度关联 2026 招生计划元数据（优先同批次，再兜底同校同科类同名专业）。"""
    exact_keys = set()
    fallback_keys = set()
    for r in results:
        if not r.college_id or not r.unit_major_id:
            continue
        major_name = (r.unit_major.major_name or "").strip()
        if not major_name:
            continue
        if r.year != 2026 or r.unit_major.tuition is None or r.plan_count is None:
            exact_keys.add((r.college_id, r.batch.track, r.batch.batch_name, major_name))
            fallback_keys.add((r.college_id, r.batch.track, major_name))

    if not fallback_keys:
        return {}

    college_ids = {k[0] for k in fallback_keys}
    major_names = {k[2] for k in fallback_keys}
    plans = (
        EnrollmentPlan.objects.filter(
            year=2026,
            unit__college_id__in=college_ids,
            unit_major__major_name__in=major_names,
        )
        .select_related("batch", "unit", "unit_major")
        .order_by("id")
    )
    hint_map: dict[tuple, dict] = {}
    for plan in plans:
        if not plan.unit_major:
            continue
        major_name = (plan.unit_major.major_name or "").strip()
        exact_key = (plan.unit.college_id, plan.batch.track, plan.batch.batch_name, major_name)
        fb_key = (plan.unit.college_id, plan.batch.track, major_name)
        if fb_key not in fallback_keys:
            continue
        hint = {
            "tuition": plan.unit_major.tuition,
            "plan_count": plan.plan_count,
            "study_years": plan.unit_major.study_years,
            "campus": plan.unit_major.campus,
            "subject_requirement": plan.unit_major.subject_requirement or plan.unit.subject_requirement,
            "is_sino_foreign": bool(plan.unit.is_sino_foreign or plan.unit_major.is_sino_foreign),
            "has_adjustment": plan.unit.has_adjustment,
        }
        if exact_key in exact_keys and exact_key not in hint_map:
            hint_map[exact_key] = hint
        if fb_key not in hint_map:
            hint_map[fb_key] = hint
    return hint_map


def _serialize_admission_result(r: AdmissionResult, plan_hints: dict[tuple, dict], include_college: bool = True, tier: str | None = None, target_rank: int | None = None) -> dict:
    unit = r.unit
    unit_major = r.unit_major
    major_name = unit_major.major_name if unit_major else ""
    major_code = unit_major.major_code if unit_major else ""
    hint = None
    if major_name:
        m_name = major_name.strip()
        hint = plan_hints.get((r.college_id, r.batch.track, r.batch.batch_name, m_name)) or plan_hints.get(
            (r.college_id, r.batch.track, m_name)
        )
    is_sino_foreign = bool(
        (unit and unit.is_sino_foreign)
        or (unit_major and unit_major.is_sino_foreign)
        or (r.college.ownership == College.Ownership.SINO_FOREIGN)
        or ("中外合作" in (r.notes or ""))
        or ("中外合作" in major_name)
    )

    tuition = unit_major.tuition if (unit_major and unit_major.tuition is not None) else None
    campus = (unit_major.campus if unit_major else "") or ""

    item: dict = {}
    if tier is not None:
        item["tier"] = tier
    item.update(
        {
            "year": r.year,
            "track": TRACK_LABELS.get(r.batch.track, r.batch.track),
            "batch_name": r.batch.batch_name,
            "exam_type": extract_exam_type(r.notes),
        }
    )
    if include_college:
        item.update(
            {
                "college_name": r.college.name,
                "college_code": r.college.code,
                "province": r.college.province,
                "city": r.college.city,
                "ownership": OWNERSHIP_LABELS.get(r.college.ownership, r.college.ownership),
                "tags": college_tags(r.college),
            }
        )
    item.update(
        {
            "group_code": unit.group_code if unit else "",
            "major_code": major_code,
            "major_name": major_name,
            "min_score": r.min_score,
            "min_rank": r.min_rank,
            "plan_count": r.plan_count,
            "admitted_count": r.admitted_count,
            "tuition": tuition,
            "campus": campus,
            "is_sino_foreign": is_sino_foreign,
        }
    )
    if target_rank is not None and r.min_rank is not None:
        item["rank_gap"] = r.min_rank - target_rank
    if hint and (r.year != 2026 or tuition is None or r.plan_count is None):
        item["plan_2026_hint"] = hint
    return item


def get_dataset_overview() -> dict:
    result_stats = list(
        AdmissionResult.objects.values("year", "batch__track")
        .annotate(count=Count("id"))
        .order_by("-year", "batch__track")
    )
    result_years = sorted({row["year"] for row in result_stats}, reverse=True)
    results_by_year_track = {}
    for row in result_stats:
        year_key = str(row["year"])
        results_by_year_track.setdefault(year_key, {})[TRACK_LABELS.get(row["batch__track"], row["batch__track"])] = row["count"]

    batches_by_year = {}
    for year in result_years:
        batch_rows = list(
            AdmissionResult.objects.filter(year=year)
            .values("batch__batch_name")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        batches_by_year[str(year)] = [
            {"batch_name": row["batch__batch_name"], "count": row["count"]} for row in batch_rows
        ]

    seg_stats = list(
        ScoreSegment.objects.values("year", "track")
        .annotate(count=Count("id"), lowest_score=Min("score"), highest_score=Max("score"))
        .order_by("-year", "track")
    )
    score_segments = [
        {
            "year": row["year"],
            "track": TRACK_LABELS.get(row["track"], row["track"]),
            "segments": row["count"],
            "min_score": row["lowest_score"],
            "max_score": row["highest_score"],
        }
        for row in seg_stats
    ]

    plan_stats = list(
        EnrollmentPlan.objects.values("year", "batch__track")
        .annotate(count=Count("id"), total_plan=Sum("plan_count"))
        .order_by("-year", "batch__track")
    )
    enrollment_plans = [
        {
            "year": row["year"],
            "track": TRACK_LABELS.get(row["batch__track"], row["batch__track"]),
            "records": row["count"],
            "total_plan_count": row["total_plan"] or 0,
        }
        for row in plan_stats
    ]

    return {
        "province": "贵州",
        "category": "普通类（物理/历史）",
        "admission_result_years": result_years,
        "results_by_year_track": results_by_year_track,
        "batches_by_year": batches_by_year,
        "score_segments": score_segments,
        "enrollment_plans": enrollment_plans,
        "totals": {
            "colleges": College.objects.count(),
            "colleges_active": College.objects.exclude(verification_status=VerificationStatus.REJECTED).count(),
            "colleges_verified": College.objects.filter(verification_status=VerificationStatus.VERIFIED).count(),
            "admission_results": AdmissionResult.objects.count(),
            "score_segments": ScoreSegment.objects.count(),
            "enrollment_plans": EnrollmentPlan.objects.count(),
            "charter_facts": CharterFact.objects.count(),
            "major_metrics": CollegeMajorMetric.objects.count(),
            "college_ranks": CollegeRank.objects.count(),
        },
        "notes": [
            "贵州普通类志愿填报应以全省位次（min_rank）为核心参考，最低分仅作辅助。",
            "投档结果按招考类型区分（如一般统考生、国家专项计划、地方专项计划、中外合作办学、民族班、预科等）；推荐工具默认仅筛一般统考生，可通过 exam_type='all' 放开。",
            "已自动兼容 2025 半角「高职(专科)批」与 2026 全角「高职（专科）批」。",
            "2026 招生计划数据目前物理类覆盖完整，历史类覆盖部分样本；2025/2026 投档录取与一分一段均为物理+历史全量官方数据。",
        ],
    }


def _lookup_score_by_rank(year: int, track: str, rank: int) -> dict | None:
    qs = ScoreSegment.objects.filter(year=year, track=track)
    if not qs.exists():
        return None
    # 达到或覆盖目标位次的最高分（累计人数 >= rank 的记录中分数最高的那一档）
    matched = qs.filter(cumulative_count__gte=rank).order_by("-score").first()
    if matched is None:
        lowest = qs.order_by("score").first()
        return {
            "year": year,
            "track": TRACK_LABELS.get(track, track),
            "boundary": "below_min",
            "score": lowest.score,
            "segment_count": lowest.segment_count,
            "cumulative_count": lowest.cumulative_count,
            "cumulative_ratio": float(lowest.cumulative_ratio) if lowest.cumulative_ratio is not None else None,
            "note": f"目标位次 {rank} 低于 {year} 年一分一段最低统计位次 {lowest.cumulative_count}（对应 {lowest.score} 分）。",
        }
    higher = qs.filter(score__gt=matched.score).order_by("score").first()
    return {
        "year": year,
        "track": TRACK_LABELS.get(track, track),
        "boundary": "exact_range",
        "score": matched.score,
        "segment_count": matched.segment_count,
        "cumulative_count": matched.cumulative_count,
        "cumulative_ratio": float(matched.cumulative_ratio) if matched.cumulative_ratio is not None else None,
        "rank_range_in_score": [
            (higher.cumulative_count + 1) if higher else 1,
            matched.cumulative_count,
        ],
    }


def convert_score_and_rank(
    track: str,
    score: int | None = None,
    rank: int | None = None,
    year: int = 2026,
) -> dict:
    norm_track = normalize_track(track)
    if not norm_track:
        raise ValueError("track 不能为空，请传入 physics/物理 或 history/历史。")
    if score is None and rank is None:
        raise ValueError("请至少提供 score 或 rank 其中之一。")

    qs = ScoreSegment.objects.filter(year=year, track=norm_track)
    if not qs.exists():
        available = sorted(
            ScoreSegment.objects.filter(track=norm_track).values_list("year", flat=True).distinct(),
            reverse=True,
        )
        raise ValueError(f"未找到 {year} 年{TRACK_LABELS[norm_track]}一分一段数据。可用年份：{available}。")

    result: dict = {
        "year": year,
        "track": TRACK_LABELS[norm_track],
        "track_code": norm_track,
    }
    target_rank: int | None = None

    if score is not None:
        score_val = _safe_int(score, "score", min_value=0, max_value=1000)
        exact = qs.filter(score=score_val).first()
        if exact:
            higher = qs.filter(score__gt=score_val).order_by("score").first()
            target_rank = exact.cumulative_count
            result.update(
                {
                    "mode": "score_to_rank",
                    "input_score": score_val,
                    "boundary": "exact",
                    "score": exact.score,
                    "segment_count": exact.segment_count,
                    "rank": exact.cumulative_count,
                    "rank_range_in_score": [
                        (higher.cumulative_count + 1) if higher else 1,
                        exact.cumulative_count,
                    ],
                    "cumulative_ratio": float(exact.cumulative_ratio) if exact.cumulative_ratio is not None else None,
                }
            )
        else:
            highest = qs.order_by("-score").first()
            lowest = qs.order_by("score").first()
            if score_val > highest.score:
                target_rank = highest.cumulative_count
                result.update(
                    {
                        "mode": "score_to_rank",
                        "input_score": score_val,
                        "boundary": "above_max",
                        "score": highest.score,
                        "segment_count": highest.segment_count,
                        "rank": highest.cumulative_count,
                        "note": f"输入分数 {score_val} 高于 {year} 年一分一段最高统计分 {highest.score} 分（累计 {highest.cumulative_count} 位）。",
                    }
                )
            elif score_val < lowest.score:
                target_rank = lowest.cumulative_count
                result.update(
                    {
                        "mode": "score_to_rank",
                        "input_score": score_val,
                        "boundary": "below_min",
                        "score": lowest.score,
                        "segment_count": lowest.segment_count,
                        "rank": lowest.cumulative_count,
                        "note": f"输入分数 {score_val} 低于 {year} 年一分一段最低统计分 {lowest.score} 分（累计 {lowest.cumulative_count} 位）。",
                    }
                )
            else:
                upper = qs.filter(score__gt=score_val).order_by("score").first()
                lower = qs.filter(score__lt=score_val).order_by("-score").first()
                target_rank = lower.cumulative_count if lower else upper.cumulative_count
                result.update(
                    {
                        "mode": "score_to_rank",
                        "input_score": score_val,
                        "boundary": "between_segments",
                        "rank": target_rank,
                        "nearest_higher": {"score": upper.score, "rank": upper.cumulative_count} if upper else None,
                        "nearest_lower": {"score": lower.score, "rank": lower.cumulative_count} if lower else None,
                        "note": f"一分一段中未出现精确 {score_val} 分，已返回相邻上下两档供参考。",
                    }
                )
    else:
        rank_val = _safe_int(rank, "rank", min_value=1, max_value=10_000_000)
        target_rank = rank_val
        matched = _lookup_score_by_rank(year, norm_track, rank_val)
        result.update(
            {
                "mode": "rank_to_score",
                "input_rank": rank_val,
                "boundary": matched["boundary"],
                "score": matched["score"],
                "rank": matched["cumulative_count"],
                "segment_count": matched["segment_count"],
                "rank_range_in_score": matched.get("rank_range_in_score"),
                "cumulative_ratio": matched.get("cumulative_ratio"),
            }
        )
        if "note" in matched:
            result["note"] = matched["note"]

    available_years = sorted(
        set(ScoreSegment.objects.filter(track=norm_track).values_list("year", flat=True)),
        reverse=True,
    )
    equivalents = []
    if target_rank is not None:
        for eq_year in available_years:
            eq = _lookup_score_by_rank(eq_year, norm_track, target_rank)
            if eq:
                equivalents.append(eq)
    result["cross_year_equivalents"] = equivalents
    return result


def query_college_admission(
    college_name: str,
    track: str | None = None,
    year: int | None = None,
    batch: str | None = None,
    major_keyword: str | None = None,
    exam_type: str | None = None,
    limit: int = 50,
) -> dict:
    norm_track = normalize_track(track)
    safe_limit = clamp_limit(limit, default=50)
    exact_college, candidates, expanded_name = resolve_colleges(college_name, limit=10)

    if exact_college is None:
        if not candidates:
            return {
                "found": False,
                "query": college_name,
                "expanded_query": expanded_name,
                "message": f"未在院校库中找到与「{college_name}」匹配的高校，请尝试更短或更准确的高校名称。",
            }
        return {
            "found": False,
            "ambiguous": True,
            "query": college_name,
            "expanded_query": expanded_name,
            "message": f"匹配到 {len(candidates)} 所候选高校，请使用精确校名重新查询。",
            "matched_colleges": _college_candidate_summary(candidates),
        }

    qs = AdmissionResult.objects.filter(college=exact_college).select_related(
        "batch", "college", "unit", "unit_major"
    )
    if norm_track:
        qs = qs.filter(batch__track=norm_track)
    if year is not None:
        qs = qs.filter(year=_safe_int(year, "year", min_value=2000, max_value=2100))
    qs, batch_variants = apply_batch_filter(qs, batch)
    qs, applied_exam_type = apply_exam_type_filter(qs, exam_type)
    major_keywords = split_keywords(major_keyword)
    if major_keywords:
        mq = Q()
        for kw in major_keywords:
            mq |= Q(unit_major__major_name__icontains=kw) | Q(unit_major__major_code__icontains=kw)
        qs = qs.filter(mq)

    all_for_summary = list(qs.values("year", "batch__track", "batch__batch_name", "notes", "min_score", "min_rank"))
    group_buckets: dict[tuple[int, str, str, str], dict] = {}
    for row in all_for_summary:
        et = extract_exam_type(row["notes"])
        key = (row["year"], row["batch__track"], row["batch__batch_name"], et)
        bucket = group_buckets.setdefault(
            key,
            {
                "year": row["year"],
                "track": TRACK_LABELS.get(row["batch__track"], row["batch__track"]),
                "batch_name": row["batch__batch_name"],
                "exam_type": et,
                "major_count": 0,
                "min_of_min_score": None,
                "max_of_min_score": None,
                "best_min_rank": None,
                "worst_min_rank": None,
            },
        )
        bucket["major_count"] += 1
        sc = row["min_score"]
        rk = row["min_rank"]
        if sc is not None:
            bucket["min_of_min_score"] = sc if bucket["min_of_min_score"] is None else min(bucket["min_of_min_score"], sc)
            bucket["max_of_min_score"] = sc if bucket["max_of_min_score"] is None else max(bucket["max_of_min_score"], sc)
        if rk is not None:
            bucket["best_min_rank"] = rk if bucket["best_min_rank"] is None else min(bucket["best_min_rank"], rk)
            bucket["worst_min_rank"] = rk if bucket["worst_min_rank"] is None else max(bucket["worst_min_rank"], rk)

    summary_by_group = sorted(
        group_buckets.values(),
        key=lambda x: (-x["year"], x["track"], x["batch_name"], x["best_min_rank"] or 10**9),
    )

    total_matched = len(all_for_summary)
    ordered_qs = qs.order_by(
        "-year",
        "batch__track",
        "batch__batch_name",
        F("min_rank").asc(nulls_last=True),
        F("min_score").desc(nulls_last=True),
    )
    records_objs = list(ordered_qs[:safe_limit])
    plan_hints = build_plan_lookup_for_results(records_objs)
    records = [_serialize_admission_result(r, plan_hints, include_college=False) for r in records_objs]

    return {
        "found": True,
        "college": serialize_college_brief(exact_college),
        "applied_filters": {
            "track": TRACK_LABELS[norm_track] if norm_track else "全部",
            "year": year if year is not None else "全部",
            "batch": batch_variants or "全部",
            "major_keywords": major_keywords,
            "exam_type": applied_exam_type or "全部",
            "limit": safe_limit,
        },
        "total_matched": total_matched,
        "returned_count": len(records),
        "truncated": total_matched > len(records),
        "summary_by_group": summary_by_group,
        "records": records,
    }


def _compute_tier_ranges(target_rank: int) -> dict[str, tuple[int, int] | None]:
    """计算严格互斥衔接的冲/稳/保位次区间，确保任何 rank 下不会出现区间重叠或边界错标。"""
    r = max(1, int(target_rank))
    stable_min = max(1, min(int(r * 0.97), r - 80))
    stable_max = max(int(r * 1.08), r + 80)

    rush_min = max(1, min(int(r * 0.80), r - 150))
    rush_max = stable_min - 1
    rush_range: tuple[int, int] | None = (rush_min, rush_max) if rush_max >= rush_min and rush_max >= 1 else None

    safe_min = stable_max + 1
    safe_max = max(int(r * 1.28), r + 250, safe_min)

    return {
        "rush": rush_range,
        "stable": (stable_min, stable_max),
        "safe": (safe_min, safe_max),
    }


def _classify_tier(min_rank: int, stable_min: int, stable_max: int) -> str:
    if min_rank < stable_min:
        return "冲"
    if min_rank <= stable_max:
        return "稳"
    return "保"


def _balanced_sample_by_tier(
    rush_list: list[AdmissionResult],
    stable_list: list[AdmissionResult],
    safe_list: list[AdmissionResult],
    target_rank: int,
    limit: int,
) -> list[tuple[str, AdmissionResult]]:
    # 各档内部按与 target_rank 接近度排序（同时保留代表性）
    rush_sorted = sorted(rush_list, key=lambda x: abs((x.min_rank or target_rank) - target_rank))
    stable_sorted = sorted(stable_list, key=lambda x: abs((x.min_rank or target_rank) - target_rank))
    safe_sorted = sorted(safe_list, key=lambda x: abs((x.min_rank or target_rank) - target_rank))

    buckets = [
        ("冲", rush_sorted, max(1, round(limit * 0.30)) if rush_sorted else 0),
        ("稳", stable_sorted, max(1, round(limit * 0.40)) if stable_sorted else 0),
        ("保", safe_sorted, max(1, round(limit * 0.30)) if safe_sorted else 0),
    ]
    # 防止 3 档最小值为 1 时总配额超过 limit
    if limit < 3:
        buckets = [(label, items, 1 if items else 0) for label, items, _ in buckets]

    picked: dict[str, list[AdmissionResult]] = {label: [] for label, _, _ in buckets}
    remaining = limit

    # 第一轮按基准配额取
    for label, items, quota in buckets:
        if remaining <= 0:
            break
        take = min(quota, len(items), remaining)
        picked[label] = items[:take]
        remaining -= take

    # 第二轮将空余配额顺延给还有剩余数据的档位（优先稳→冲→保）
    for label in ("稳", "冲", "保"):
        if remaining <= 0:
            break
        items = dict((b[0], b[1]) for b in buckets)[label]
        already = len(picked[label])
        if already < len(items):
            take = min(len(items) - already, remaining)
            picked[label].extend(items[already : already + take])
            remaining -= take

    # 输出按 min_rank 从小到大（高分冲→中段稳→低分保）
    combined: list[tuple[str, AdmissionResult]] = []
    for label in ("冲", "稳", "保"):
        for item in sorted(picked[label], key=lambda x: (x.min_rank or 10**9, x.college.name)):
            combined.append((label, item))
    return combined[:limit]


def recommend_colleges_by_score_or_rank(
    track: str,
    score: int | None = None,
    rank: int | None = None,
    reference_year: int = 2026,
    result_year: int = 2026,
    strategy: str = "all",
    rank_min: int | None = None,
    rank_max: int | None = None,
    batch: str = "本科批",
    major_keyword: str | None = None,
    provinces: str | None = None,
    ownership: str | None = None,
    only_985: bool = False,
    only_211: bool = False,
    only_double_first_class: bool = False,
    exam_type: str = "一般统考生",
    exclude_sino_foreign: bool = False,
    limit: int = 40,
) -> dict:
    norm_track = normalize_track(track)
    if not norm_track:
        raise ValueError("track 不能为空，请传入 physics/物理 或 history/历史。")
    norm_strategy = normalize_strategy(strategy)
    norm_ownership = normalize_ownership(ownership)
    safe_limit = clamp_limit(limit, default=40)

    conversion = None
    target_rank: int | None = _safe_int(rank, "rank", min_value=1, max_value=10_000_000) if rank is not None else None
    safe_ref_year = _safe_int(reference_year, "reference_year", min_value=2000, max_value=2100)
    safe_result_year = _safe_int(result_year, "result_year", min_value=2000, max_value=2100)
    if target_rank is None and score is not None:
        conversion = convert_score_and_rank(track=norm_track, score=_safe_int(score, "score", min_value=0, max_value=1000), year=safe_ref_year)
        target_rank = conversion.get("rank")
    elif target_rank is not None:
        conversion = convert_score_and_rank(track=norm_track, rank=target_rank, year=safe_ref_year)

    custom_range = rank_min is not None or rank_max is not None
    if target_rank is None and not custom_range:
        raise ValueError("请提供 score、rank，或显式指定 rank_min / rank_max。")

    tier_ranges = _compute_tier_ranges(target_rank) if target_rank is not None else None
    empty_rush_strategy = False
    if custom_range:
        eff_min = _safe_int(rank_min, "rank_min", min_value=1, max_value=10_000_000) if rank_min is not None else 1
        eff_max = _safe_int(rank_max, "rank_max", min_value=1, max_value=10_000_000) if rank_max is not None else 10**9
        # 同时传入自定义区间与 strategy 时，取两者交集
        if tier_ranges is not None and norm_strategy != "all":
            target_tier_range = tier_ranges[norm_strategy]
            if target_tier_range is None:
                empty_rush_strategy = True
                eff_min, eff_max = 1, 0
            else:
                eff_min = max(eff_min, target_tier_range[0])
                eff_max = min(eff_max, target_tier_range[1])
    elif norm_strategy == "rush":
        if tier_ranges["rush"] is None:
            empty_rush_strategy = True
            eff_min, eff_max = 1, 0
        else:
            eff_min, eff_max = tier_ranges["rush"]
    elif norm_strategy == "stable":
        eff_min, eff_max = tier_ranges["stable"]
    elif norm_strategy == "safe":
        eff_min, eff_max = tier_ranges["safe"]
    else:
        eff_min = tier_ranges["rush"][0] if tier_ranges["rush"] is not None else tier_ranges["stable"][0]
        eff_max = tier_ranges["safe"][1]

    qs = (
        AdmissionResult.objects.filter(
            year=safe_result_year,
            batch__track=norm_track,
            min_rank__isnull=False,
            min_rank__gte=eff_min,
            min_rank__lte=eff_max,
        )
        .exclude(college__verification_status=VerificationStatus.REJECTED)
        .select_related("batch", "college", "unit", "unit_major")
    )

    qs, batch_variants = apply_batch_filter(qs, batch)
    qs, applied_exam_type = apply_exam_type_filter(qs, exam_type)

    province_list = split_keywords(provinces)
    if province_list:
        pq = Q()
        for prov in province_list:
            pq |= Q(college__province__icontains=prov) | Q(college__city__icontains=prov)
        qs = qs.filter(pq)

    if norm_ownership:
        qs = qs.filter(college__ownership=norm_ownership)
    if only_985:
        qs = qs.filter(college__is_985=True)
    if only_211:
        qs = qs.filter(college__is_211=True)
    if only_double_first_class:
        qs = qs.filter(college__is_double_first_class=True)

    major_keywords = split_keywords(major_keyword)
    if major_keywords:
        mq = Q()
        for kw in major_keywords:
            mq |= Q(unit_major__major_name__icontains=kw) | Q(unit_major__major_code__icontains=kw)
        qs = qs.filter(mq)

    if exclude_sino_foreign:
        qs = qs.exclude(
            Q(unit__is_sino_foreign=True)
            | Q(unit_major__is_sino_foreign=True)
            | Q(college__ownership=College.Ownership.SINO_FOREIGN)
            | Q(notes__contains="中外合作")
            | Q(unit_major__major_name__icontains="中外合作")
        )

    tier_counts = {"冲": 0, "稳": 0, "保": 0}
    selected_pairs: list[tuple[str | None, AdmissionResult]] = []

    if empty_rush_strategy or eff_max < eff_min:
        total_matched = 0
    elif tier_ranges is not None and target_rank is not None:
        stable_min, stable_max = tier_ranges["stable"]
        if norm_strategy == "all" and not custom_range:
            matched_rows = list(qs.order_by("min_rank", "college__name"))
            total_matched = len(matched_rows)
            rush_list: list[AdmissionResult] = []
            stable_list: list[AdmissionResult] = []
            safe_list: list[AdmissionResult] = []
            for row in matched_rows:
                tier = _classify_tier(row.min_rank, stable_min, stable_max)
                tier_counts[tier] += 1
                if tier == "冲":
                    rush_list.append(row)
                elif tier == "稳":
                    stable_list.append(row)
                else:
                    safe_list.append(row)
            selected_pairs = _balanced_sample_by_tier(rush_list, stable_list, safe_list, target_rank, safe_limit)
        else:
            # 非均衡抽样分支直接走聚合统计 + 数据库 limit 切片，避免宽区间全量加载
            tier_counts["冲"] = qs.filter(min_rank__lt=stable_min).count()
            tier_counts["稳"] = qs.filter(min_rank__gte=stable_min, min_rank__lte=stable_max).count()
            tier_counts["保"] = qs.filter(min_rank__gt=stable_max).count()
            total_matched = tier_counts["冲"] + tier_counts["稳"] + tier_counts["保"]
            for row in qs.order_by("min_rank", "college__name")[:safe_limit]:
                selected_pairs.append((_classify_tier(row.min_rank, stable_min, stable_max), row))
    else:
        total_matched = qs.count()
        for row in qs.order_by("min_rank", "college__name")[:safe_limit]:
            selected_pairs.append((None, row))

    selected_objs = [pair[1] for pair in selected_pairs]
    plan_hints = build_plan_lookup_for_results(selected_objs)
    recommendations = [
        _serialize_admission_result(obj, plan_hints, include_college=True, tier=tier, target_rank=target_rank)
        for tier, obj in selected_pairs
    ]

    return {
        "target": {
            "track": TRACK_LABELS[norm_track],
            "reference_year": safe_ref_year,
            "result_year": safe_result_year,
            "input_score": score,
            "target_rank": target_rank,
            "strategy": norm_strategy,
            "effective_rank_range": None if eff_max < eff_min else [eff_min, eff_max if eff_max < 10**9 else None],
            "tier_ranges": {
                "冲": list(tier_ranges["rush"]) if tier_ranges["rush"] is not None else None,
                "稳": list(tier_ranges["stable"]),
                "保": list(tier_ranges["safe"]),
            }
            if tier_ranges
            else None,
            "cross_year_equivalents": conversion.get("cross_year_equivalents", []) if conversion else [],
        },
        "applied_filters": {
            "batch": batch_variants or "全部",
            "exam_type": applied_exam_type or "全部",
            "provinces": province_list,
            "ownership": OWNERSHIP_LABELS.get(norm_ownership, norm_ownership) if norm_ownership else "全部",
            "only_985": bool(only_985),
            "only_211": bool(only_211),
            "only_double_first_class": bool(only_double_first_class),
            "major_keywords": major_keywords,
            "exclude_sino_foreign": bool(exclude_sino_foreign),
            "limit": safe_limit,
        },
        "tier_counts": tier_counts,
        "total_matched": total_matched,
        "returned_count": len(recommendations),
        "truncated": total_matched > len(recommendations),
        "recommendations": recommendations,
    }


def search_majors_admission(
    major_keyword: str,
    track: str,
    year: int = 2026,
    batch: str = "本科批",
    score_min: int | None = None,
    score_max: int | None = None,
    rank_min: int | None = None,
    rank_max: int | None = None,
    provinces: str | None = None,
    ownership: str | None = None,
    exam_type: str = "一般统考生",
    limit: int = 40,
) -> dict:
    keywords = split_keywords(major_keyword)
    if not keywords:
        raise ValueError("major_keyword 不能为空。")
    norm_track = normalize_track(track)
    if not norm_track:
        raise ValueError("track 不能为空，请传入 physics/物理 或 history/历史。")
    norm_ownership = normalize_ownership(ownership)
    safe_limit = clamp_limit(limit, default=40)

    safe_year = _safe_int(year, "year", min_value=2000, max_value=2100)
    qs = (
        AdmissionResult.objects.filter(year=safe_year, batch__track=norm_track)
        .exclude(college__verification_status=VerificationStatus.REJECTED)
        .select_related("batch", "college", "unit", "unit_major")
    )
    mq = Q()
    for kw in keywords:
        mq |= Q(unit_major__major_name__icontains=kw) | Q(unit_major__major_code__icontains=kw)
    qs = qs.filter(mq)

    qs, batch_variants = apply_batch_filter(qs, batch)
    qs, applied_exam_type = apply_exam_type_filter(qs, exam_type)

    if score_min is not None:
        qs = qs.filter(min_score__gte=_safe_int(score_min, "score_min", min_value=0, max_value=1000))
    if score_max is not None:
        qs = qs.filter(min_score__lte=_safe_int(score_max, "score_max", min_value=0, max_value=1000))
    if rank_min is not None:
        qs = qs.filter(min_rank__gte=_safe_int(rank_min, "rank_min", min_value=1, max_value=10_000_000))
    if rank_max is not None:
        qs = qs.filter(min_rank__lte=_safe_int(rank_max, "rank_max", min_value=1, max_value=10_000_000))

    province_list = split_keywords(provinces)
    if province_list:
        pq = Q()
        for prov in province_list:
            pq |= Q(college__province__icontains=prov) | Q(college__city__icontains=prov)
        qs = qs.filter(pq)
    if norm_ownership:
        qs = qs.filter(college__ownership=norm_ownership)

    total_matched = qs.count()
    objs = list(
        qs.order_by(
            F("min_rank").asc(nulls_last=True),
            F("min_score").desc(nulls_last=True),
            "college__name",
        )[:safe_limit]
    )
    plan_hints = build_plan_lookup_for_results(objs)
    records = [_serialize_admission_result(r, plan_hints, include_college=True) for r in objs]

    return {
        "applied_filters": {
            "major_keywords": keywords,
            "track": TRACK_LABELS[norm_track],
            "year": int(year),
            "batch": batch_variants or "全部",
            "exam_type": applied_exam_type or "全部",
            "score_range": [score_min, score_max],
            "rank_range": [rank_min, rank_max],
            "provinces": province_list,
            "ownership": OWNERSHIP_LABELS.get(norm_ownership, norm_ownership) if norm_ownership else "全部",
            "limit": safe_limit,
        },
        "total_matched": total_matched,
        "returned_count": len(records),
        "truncated": total_matched > len(records),
        "records": records,
    }


def get_college_profile(college_name: str) -> dict:
    exact_college, candidates, expanded_name = resolve_colleges(college_name, limit=10)
    if exact_college is None:
        if not candidates:
            return {
                "found": False,
                "query": college_name,
                "expanded_query": expanded_name,
                "message": f"未在院校库中找到与「{college_name}」匹配的高校。",
            }
        return {
            "found": False,
            "ambiguous": True,
            "query": college_name,
            "expanded_query": expanded_name,
            "message": f"匹配到 {len(candidates)} 所候选高校，请使用精确校名重新查询。",
            "matched_colleges": _college_candidate_summary(candidates),
        }

    ranks = [
        {
            "year": r.year,
            "ranking_name": r.ranking_name,
            "rank_text": r.rank_text,
            "category": r.category,
        }
        for r in CollegeRank.objects.filter(college=exact_college).order_by("-year", "ranking_name", "rank_text")[:15]
    ]

    metrics_by_type = {}
    for metric_code, metric_label in METRIC_TYPE_LABELS.items():
        top_items = list(
            CollegeMajorMetric.objects.filter(college=exact_college, metric_type=metric_code)
            .order_by("-score", "-vote_count", "major_name")[:10]
        )
        if top_items:
            metrics_by_type[metric_label] = [
                {
                    "major_name": m.major_name,
                    "score": float(m.score),
                    "vote_count": m.vote_count,
                }
                for m in top_items
            ]

    admission_overview = [
        {
            "year": row["year"],
            "track": TRACK_LABELS.get(row["batch__track"], row["batch__track"]),
            "batch_name": row["batch__batch_name"],
            "major_count": row["n"],
            "min_of_min_score": row["lowest_score"],
            "max_of_min_score": row["highest_score"],
            "best_min_rank": row["best_rank"],
            "worst_min_rank": row["worst_rank"],
        }
        for row in AdmissionResult.objects.filter(college=exact_college)
        .values("year", "batch__track", "batch__batch_name")
        .annotate(
            n=Count("id"),
            lowest_score=Min("min_score"),
            highest_score=Max("min_score"),
            best_rank=Min("min_rank"),
            worst_rank=Max("min_rank"),
        )
        .order_by("-year", "batch__track", "batch__batch_name")
    ]

    plan_overview = [
        {
            "year": row["year"],
            "track": TRACK_LABELS.get(row["batch__track"], row["batch__track"]),
            "batch_name": row["batch__batch_name"],
            "major_count": row["n"],
            "total_plan_count": row["total_plan"] or 0,
        }
        for row in EnrollmentPlan.objects.filter(unit__college=exact_college)
        .values("year", "batch__track", "batch__batch_name")
        .annotate(n=Count("id"), total_plan=Sum("plan_count"))
        .order_by("-year", "batch__track", "batch__batch_name")
    ]

    intro = (exact_college.intro or "").strip()
    if len(intro) > 500:
        intro = intro[:500] + "..."

    charter_counts = Counter(
        CharterFact.objects.filter(college=exact_college).values_list("fact_type", flat=True)
    )

    return {
        "found": True,
        "college": {
            **serialize_college_brief(exact_college),
            "intro": intro,
        },
        "rankings": ranks,
        "major_metrics_top10": metrics_by_type,
        "guizhou_admission_overview": admission_overview,
        "guizhou_plan_overview": plan_overview,
        "charter_fact_counts": {
            FACT_TYPE_LABELS.get(k, k): v for k, v in charter_counts.most_common()
        },
    }


def get_college_charter_risks(
    college_name: str,
    fact_type: str | None = None,
    keyword: str | None = None,
    limit: int = 30,
) -> dict:
    norm_fact_type = normalize_fact_type(fact_type)
    safe_limit = clamp_limit(limit, default=30)
    exact_college, candidates, expanded_name = resolve_colleges(college_name, limit=10)
    if exact_college is None:
        if not candidates:
            return {
                "found": False,
                "query": college_name,
                "expanded_query": expanded_name,
                "message": f"未在院校库中找到与「{college_name}」匹配的高校。",
            }
        return {
            "found": False,
            "ambiguous": True,
            "query": college_name,
            "expanded_query": expanded_name,
            "message": f"匹配到 {len(candidates)} 所候选高校，请使用精确校名重新查询。",
            "matched_colleges": _college_candidate_summary(candidates),
        }

    base_qs = CharterFact.objects.filter(college=exact_college)
    counts_rows = list(base_qs.values("fact_type").annotate(n=Count("id")).order_by("-n"))
    fact_type_counts = {FACT_TYPE_LABELS.get(r["fact_type"], r["fact_type"]): r["n"] for r in counts_rows}

    qs = base_qs.select_related("source_document")
    if norm_fact_type:
        qs = qs.filter(fact_type=norm_fact_type)
    keywords = split_keywords(keyword)
    if keywords:
        kq = Q()
        for kw in keywords:
            kq |= Q(keyword__icontains=kw) | Q(snippet__icontains=kw)
        qs = qs.filter(kq)

    total_matched = qs.count()
    facts = []
    for fact in qs.order_by("fact_type", "-confidence", "id")[:safe_limit]:
        snippet = (fact.snippet or "").strip()
        if len(snippet) > MAX_SNIPPET_LENGTH:
            snippet = snippet[:MAX_SNIPPET_LENGTH] + "..."
        facts.append(
            {
                "fact_type": FACT_TYPE_LABELS.get(fact.fact_type, fact.fact_type),
                "keyword": fact.keyword,
                "snippet": snippet,
                "confidence": float(fact.confidence),
                "source_title": fact.source_document.title if fact.source_document else "",
                "source_url": fact.source_document.url if fact.source_document else "",
            }
        )

    return {
        "found": True,
        "college": serialize_college_brief(exact_college),
        "applied_filters": {
            "fact_type": FACT_TYPE_LABELS.get(norm_fact_type, norm_fact_type) if norm_fact_type else "全部",
            "keywords": keywords,
            "limit": safe_limit,
        },
        "fact_type_counts": fact_type_counts,
        "total_matched": total_matched,
        "returned_count": len(facts),
        "truncated": total_matched > len(facts),
        "facts": facts,
    }


def query_enrollment_plans(
    college_name: str | None = None,
    track: str | None = None,
    major_keyword: str | None = None,
    batch: str | None = None,
    tuition_max: int | None = None,
    sino_foreign: bool | None = None,
    year: int = 2026,
    limit: int = 40,
) -> dict:
    norm_track = normalize_track(track)
    safe_limit = clamp_limit(limit, default=40)

    safe_year = _safe_int(year, "year", min_value=2000, max_value=2100)
    qs = (
        EnrollmentPlan.objects.filter(year=safe_year)
        .exclude(unit__college__verification_status=VerificationStatus.REJECTED)
        .select_related("batch", "unit__college", "unit_major")
    )

    resolved_college = None
    if college_name and college_name.strip():
        exact_college, candidates, expanded_name = resolve_colleges(college_name, limit=10)
        if exact_college is None:
            if not candidates:
                return {
                    "found": False,
                    "query": college_name,
                    "expanded_query": expanded_name,
                    "message": f"未在院校库中找到与「{college_name}」匹配的高校。",
                }
            return {
                "found": False,
                "ambiguous": True,
                "query": college_name,
                "expanded_query": expanded_name,
                "message": f"匹配到 {len(candidates)} 所候选高校，请使用精确校名重新查询。",
                "matched_colleges": _college_candidate_summary(candidates),
            }
        resolved_college = exact_college
        qs = qs.filter(unit__college=exact_college)

    if norm_track:
        qs = qs.filter(batch__track=norm_track)

    qs, batch_variants = apply_batch_filter(qs, batch)

    major_keywords = split_keywords(major_keyword)
    if major_keywords:
        mq = Q()
        for kw in major_keywords:
            mq |= Q(unit_major__major_name__icontains=kw) | Q(unit_major__major_code__icontains=kw)
        qs = qs.filter(mq)

    if tuition_max is not None:
        qs = qs.filter(unit_major__tuition__isnull=False, unit_major__tuition__lte=_safe_int(tuition_max, "tuition_max", min_value=0, max_value=1_000_000))

    if sino_foreign is True:
        qs = qs.filter(Q(unit__is_sino_foreign=True) | Q(unit_major__is_sino_foreign=True))
    elif sino_foreign is False:
        qs = qs.filter(unit__is_sino_foreign=False, unit_major__is_sino_foreign=False)

    total_matched = qs.count()
    objs = list(
        qs.order_by("batch__track", "batch__batch_name", "unit__college__name", "unit__group_code", "unit_major__major_code")[
            :safe_limit
        ]
    )
    records = []
    for plan in objs:
        unit = plan.unit
        um = plan.unit_major
        records.append(
            {
                "year": plan.year,
                "track": TRACK_LABELS.get(plan.batch.track, plan.batch.track),
                "batch_name": plan.batch.batch_name,
                "college_name": unit.college.name,
                "province": unit.college.province,
                "ownership": OWNERSHIP_LABELS.get(unit.college.ownership, unit.college.ownership),
                "tags": college_tags(unit.college),
                "group_code": unit.group_code,
                "subject_requirement": (um.subject_requirement if um else "") or unit.subject_requirement,
                "has_adjustment": unit.has_adjustment,
                "major_code": um.major_code if um else "",
                "major_name": um.major_name if um else "",
                "plan_count": plan.plan_count,
                "tuition": um.tuition if um else None,
                "study_years": um.study_years if um else "",
                "campus": um.campus if um else "",
                "is_sino_foreign": bool(unit.is_sino_foreign or (um and um.is_sino_foreign)),
                "body_limit": um.body_limit if um else "",
                "language_limit": um.language_limit if um else "",
                "single_subject_limit": um.single_subject_limit if um else "",
                "notes": plan.notes,
            }
        )

    return {
        "found": True,
        "college": serialize_college_brief(resolved_college) if resolved_college else None,
        "applied_filters": {
            "year": int(year),
            "track": TRACK_LABELS[norm_track] if norm_track else "全部",
            "batch": batch_variants or "全部",
            "major_keywords": major_keywords,
            "tuition_max": tuition_max,
            "sino_foreign": sino_foreign,
            "limit": safe_limit,
        },
        "total_matched": total_matched,
        "returned_count": len(records),
        "truncated": total_matched > len(records),
        "hint": "可传入 college_name / track / major_keyword / tuition_max / sino_foreign 进一步缩小范围。"
        if not any([college_name, norm_track, major_keywords, batch_variants, tuition_max is not None, sino_foreign is not None])
        else "",
        "records": records,
    }
