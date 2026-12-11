import re

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from admissions.models import AdmissionResult, CharterFact, College, ExamTrack, ScoreSegment, VerificationStatus

ENROLL_TYPE_CHOICES = [
    ("general", "仅看一般统考生", "招考类型：一般统考生"),
    ("all", "全部招考类型", ""),
    ("national_special", "国家专项计划", "招考类型：国家专项计划"),
    ("local_special", "地方专项计划", "招考类型：地方专项计划"),
    ("sino_foreign", "中外合作办学", "招考类型：中外合作办学"),
    ("preparatory", "预科", "招考类型：预科"),
]
ENROLL_TYPE_MAP = {code: marker for code, _label, marker in ENROLL_TYPE_CHOICES}

BATCH_PRIORITY = {
    "本科批": 0,
    "高职（专科）批": 1,
    "本科提前批A段": 2,
    "本科提前批B段": 3,
    "本科提前批C段": 4,
    "高职（专科）提前批": 5,
}
ENROLL_TYPE_RE = re.compile(r"招考类型：([^；;]+)")


def student_home(request):
    """Public parent & student portal home with score/rank matching and 冲/稳/保 comparison."""
    available_years = list(
        AdmissionResult.objects.values_list("year", flat=True).distinct().order_by("-year")
    )
    latest_year = available_years[0] if available_years else 2026
    prev_year = latest_year - 1

    track = request.GET.get("track", "physics").strip()
    if track not in {ExamTrack.PHYSICS, ExamTrack.HISTORY}:
        track = ExamTrack.PHYSICS

    score = _to_int(request.GET.get("score"))
    if score is not None:
        score = max(0, min(750, score))
    rank = _to_int(request.GET.get("rank"))
    if rank is not None and rank <= 0:
        rank = None

    has_query = score is not None or rank is not None
    batch_names = _ordered_batch_names(latest_year, track)

    raw_batch = request.GET.get("batch", "").strip()
    if raw_batch:
        batch_name = raw_batch
    elif has_query and "本科批" in batch_names:
        batch_name = "本科批"
    else:
        batch_name = "all"

    tier = request.GET.get("tier", "all").strip()
    if tier not in {"all", "chong", "wen", "bao", ""}:
        tier = "all"
    if not tier:
        tier = "all"

    ownership = request.GET.get("ownership", "").strip()
    tag = request.GET.get("tag", "").strip()
    province = request.GET.get("province", "").strip()
    enroll_type = request.GET.get("enroll_type", "general").strip()
    if enroll_type not in ENROLL_TYPE_MAP:
        enroll_type = "general"
    query = request.GET.get("q", "").strip()

    provinces = list(
        College.objects.exclude(verification_status=VerificationStatus.REJECTED)
        .exclude(province="")
        .values_list("province", flat=True)
        .distinct()
        .order_by("province")
    )

    resolution = _resolve_score_and_rank(latest_year, track, score, rank) if has_query else {}
    resolved_rank = resolution.get("resolved_rank")

    page = None
    tier_ranges = None
    counts = {"all": 0, "chong": 0, "wen": 0, "bao": 0}

    if resolved_rank is not None:
        tier_ranges = _compute_tier_ranges(resolved_rank)
        qs = (
            AdmissionResult.objects.filter(
                year=latest_year,
                batch__track=track,
                min_rank__isnull=False,
                min_rank__gte=tier_ranges["chong"][0],
                min_rank__lte=tier_ranges["bao"][1],
            )
            .select_related("batch", "college", "unit", "unit_major")
            .order_by("min_rank", "college__name", "unit__group_code")
        )
        if batch_name and batch_name != "all":
            qs = qs.filter(batch__batch_name=batch_name)
        if ownership == "public":
            qs = qs.filter(college__ownership=College.Ownership.PUBLIC)
        elif ownership == "private":
            qs = qs.filter(college__ownership=College.Ownership.PRIVATE)
        if tag == "985":
            qs = qs.filter(college__is_985=True)
        elif tag == "211":
            qs = qs.filter(college__is_211=True)
        elif tag == "dfc":
            qs = qs.filter(college__is_double_first_class=True)
        if province:
            qs = qs.filter(college__province=province)

        marker = ENROLL_TYPE_MAP.get(enroll_type, "")
        if marker:
            qs = qs.filter(notes__contains=marker)

        if query:
            qs = qs.filter(
                Q(college__name__icontains=query)
                | Q(unit_major__major_name__icontains=query)
                | Q(unit__group_code__icontains=query)
                | Q(notes__icontains=query)
            )

        counts = _count_tiers(qs, tier_ranges)
        if tier in {"chong", "wen", "bao"}:
            t_min, t_max = tier_ranges[tier]
            qs = qs.filter(min_rank__gte=t_min, min_rank__lte=t_max) if t_max >= t_min else qs.none()

        page = Paginator(qs, 30).get_page(request.GET.get("page"))
        _attach_row_details(page.object_list, prev_year, track, tier_ranges)

    context = {
        "latest_year": latest_year,
        "prev_year": prev_year,
        "track": track,
        "tracks": ExamTrack.choices,
        "score": "" if score is None else score,
        "rank": "" if rank is None else rank,
        "batch_name": batch_name,
        "batch_names": batch_names,
        "tier": tier,
        "ownership": ownership,
        "tag": tag,
        "province": province,
        "provinces": provinces,
        "enroll_type": enroll_type,
        "enroll_type_choices": [(c, lbl) for c, lbl, _ in ENROLL_TYPE_CHOICES],
        "query": query,
        "has_query": has_query,
        "resolution": resolution,
        "tier_ranges": tier_ranges,
        "counts": counts,
        "page": page,
        "page_query": _page_query(request),
        "tier_query": _tier_query(request),
        "summary_stats": None
        if has_query
        else {
            "total_results": AdmissionResult.objects.count(),
            "total_colleges": College.objects.exclude(verification_status=VerificationStatus.REJECTED)
            .exclude(name="")
            .count(),
            "total_segments": ScoreSegment.objects.count(),
            "total_facts": CharterFact.objects.count(),
        },
    }
    return render(request, "admissions/home.html", context)


def _resolve_score_and_rank(latest_year, track, score, rank):
    seg_years = list(
        ScoreSegment.objects.filter(track=track)
        .values_list("year", flat=True)
        .distinct()
        .order_by("-year")
    )
    if not seg_years:
        return {"resolved_rank": rank} if rank is not None else {}

    seg_year = latest_year if latest_year in seg_years else seg_years[0]
    qs = ScoreSegment.objects.filter(year=seg_year, track=track)

    if score is not None:
        seg = qs.filter(score=score).first()
        exact = True
        if not seg:
            exact = False
            above = qs.filter(score__gt=score).order_by("score").first()
            below = qs.filter(score__lt=score).order_by("-score").first()
            if above and below:
                seg = above if abs(above.score - score) <= abs(below.score - score) else below
            else:
                seg = above or below
        if not seg:
            return {"resolved_rank": rank} if rank is not None else {}

        prev_seg = qs.filter(score__gt=seg.score).order_by("score").first()
        rank_start = (prev_seg.cumulative_count + 1) if prev_seg else 1
        if rank_start > seg.cumulative_count:
            rank_start = seg.cumulative_count
        return {
            "mode": "score",
            "seg_year": seg_year,
            "input_score": score,
            "matched_score": seg.score,
            "exact": exact,
            "resolved_rank": seg.cumulative_count,
            "same_score_count": seg.segment_count,
            "rank_range_start": rank_start,
            "rank_range_end": seg.cumulative_count,
        }

    if rank is not None:
        seg = qs.filter(cumulative_count__gte=rank).order_by("cumulative_count").first()
        if not seg:
            seg = qs.order_by("-cumulative_count").first()
        return {
            "mode": "rank",
            "seg_year": seg_year,
            "resolved_rank": rank,
            "approx_score": seg.score if seg else None,
        }

    return {}


def _compute_tier_ranges(resolved_rank):
    r = max(1, int(resolved_rank))
    chong_min = max(1, min(int(r * 0.70), r - 300))
    chong_max = max(0, min(int(r * 0.95), r - 1))
    wen_min = max(1, int(r * 0.95))
    wen_max = max(int(r * 1.15), r + 300)
    bao_min = wen_max + 1
    bao_max = max(int(r * 1.50), r + 1500)
    return {
        "chong": (chong_min, chong_max),
        "wen": (wen_min, wen_max),
        "bao": (bao_min, bao_max),
    }


def _count_tiers(qs, tier_ranges):
    c_min, c_max = tier_ranges["chong"]
    w_min, w_max = tier_ranges["wen"]
    b_min, b_max = tier_ranges["bao"]
    chong_cnt = qs.filter(min_rank__gte=c_min, min_rank__lte=c_max).count() if c_max >= c_min else 0
    wen_cnt = qs.filter(min_rank__gte=w_min, min_rank__lte=w_max).count()
    bao_cnt = qs.filter(min_rank__gte=b_min, min_rank__lte=b_max).count()
    return {
        "chong": chong_cnt,
        "wen": wen_cnt,
        "bao": bao_cnt,
        "all": chong_cnt + wen_cnt + bao_cnt,
    }


def _attach_row_details(rows, prev_year, track, tier_ranges):
    rows_list = list(rows)
    if not rows_list:
        return

    college_ids = {row.college_id for row in rows_list}
    prev_rows = (
        AdmissionResult.objects.filter(
            year=prev_year,
            batch__track=track,
            college_id__in=college_ids,
        )
        .select_related("batch", "unit_major")
        .order_by("min_rank")
    )

    by_batch_name = {}
    by_batch_code = {}
    by_college_name = {}
    for prev in prev_rows:
        b_name = prev.batch.batch_name if prev.batch_id else ""
        m_name = prev.unit_major.major_name if prev.unit_major_id else ""
        m_code = prev.unit_major.major_code if prev.unit_major_id else ""
        if m_name:
            by_batch_name.setdefault((prev.college_id, b_name, m_name), prev)
            by_college_name.setdefault((prev.college_id, m_name), prev)
        if m_code:
            by_batch_code.setdefault((prev.college_id, b_name, m_code), prev)

    c_min, c_max = tier_ranges["chong"]
    w_min, w_max = tier_ranges["wen"]

    for row in rows_list:
        match = ENROLL_TYPE_RE.search(row.notes or "")
        row.enroll_type_label = match.group(1).strip() if match else ""

        if row.min_rank is not None and c_max >= c_min and c_min <= row.min_rank <= c_max:
            row.tier_code, row.tier_label = "chong", "冲"
        elif row.min_rank is not None and w_min <= row.min_rank <= w_max:
            row.tier_code, row.tier_label = "wen", "稳"
        else:
            row.tier_code, row.tier_label = "bao", "保"

        b_name = row.batch.batch_name if row.batch_id else ""
        m_name = row.unit_major.major_name if row.unit_major_id else ""
        m_code = row.unit_major.major_code if row.unit_major_id else ""
        prev = (
            by_batch_name.get((row.college_id, b_name, m_name))
            or by_batch_code.get((row.college_id, b_name, m_code))
            or by_college_name.get((row.college_id, m_name))
        )
        row.prev_score = prev.min_score if prev else None
        row.prev_rank = prev.min_rank if prev else None
        if prev and prev.min_rank is not None and row.min_rank is not None:
            row.rank_diff = row.min_rank - prev.min_rank
        else:
            row.rank_diff = None


def _ordered_batch_names(year, track):
    names = set(
        AdmissionResult.objects.filter(year=year, batch__track=track)
        .values_list("batch__batch_name", flat=True)
        .order_by("batch__batch_name")
        .distinct()
    )
    return sorted(names, key=lambda name: (BATCH_PRIORITY.get(name, 99), name))


def _to_int(value):
    if value in (None, ""):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _page_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""


def _tier_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    query.pop("tier", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""
