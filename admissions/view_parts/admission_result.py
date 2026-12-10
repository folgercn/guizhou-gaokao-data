from django.core.paginator import Paginator
from django.db.models import F, Q
from django.shortcuts import render

from admissions.models import AdmissionResult, College, ExamTrack, VerificationStatus

ENROLL_TYPE_FILTERS = [
    ("", "全部招考类型", ""),
    ("general", "仅看一般统考生", "招考类型：一般统考生"),
    ("national_special", "国家专项计划", "招考类型：国家专项计划"),
    ("local_special", "地方专项计划", "招考类型：地方专项计划"),
    ("sino_foreign", "中外合作办学", "招考类型：中外合作办学"),
    ("preparatory", "预科", "招考类型：预科"),
]
ENROLL_TYPE_MAP = {code: marker for code, _label, marker in ENROLL_TYPE_FILTERS}


def admission_result_list(request):
    query = request.GET.get("q", "").strip()
    available_years = list(
        AdmissionResult.objects.values_list("year", flat=True).distinct().order_by("-year")
    )
    default_year = available_years[0] if available_years else 2025
    year = _to_int(request.GET.get("year")) or default_year
    if year not in available_years:
        available_years = sorted({*available_years, year}, reverse=True)
    track = request.GET.get("track", "").strip()
    batch_name = request.GET.get("batch", "").strip()
    rank_min = _to_int(request.GET.get("rank_min"))
    rank_max = _to_int(request.GET.get("rank_max"))
    score_min = _to_int(request.GET.get("score_min"))
    score_max = _to_int(request.GET.get("score_max"))
    ownership = request.GET.get("ownership", "").strip()
    tag = request.GET.get("tag", "").strip()
    province = request.GET.get("province", "").strip()
    enroll_type = request.GET.get("enroll_type", "").strip()

    rows = (
        AdmissionResult.objects.filter(year=year)
        .exclude(college__verification_status=VerificationStatus.REJECTED)
        .select_related("batch", "college", "unit", "unit_major", "source_document")
        .order_by("batch__track", "batch__batch_name", F("min_rank").asc(nulls_last=True), "college__name")
    )
    if track:
        rows = rows.filter(batch__track=track)
    if batch_name:
        rows = rows.filter(batch__batch_name=batch_name)
    if rank_min is not None:
        rows = rows.filter(min_rank__gte=rank_min)
    if rank_max is not None:
        rows = rows.filter(min_rank__lte=rank_max)
    if score_min is not None:
        rows = rows.filter(min_score__gte=score_min)
    if score_max is not None:
        rows = rows.filter(min_score__lte=score_max)
    if ownership == "public":
        rows = rows.filter(college__ownership=College.Ownership.PUBLIC)
    elif ownership == "private":
        rows = rows.filter(college__ownership=College.Ownership.PRIVATE)
    if tag == "985":
        rows = rows.filter(college__is_985=True)
    elif tag == "211":
        rows = rows.filter(college__is_211=True)
    elif tag == "dfc":
        rows = rows.filter(college__is_double_first_class=True)
    if province:
        rows = rows.filter(college__province=province)
    marker = ENROLL_TYPE_MAP.get(enroll_type, "")
    if marker:
        rows = rows.filter(notes__contains=marker)
    if query:
        rows = rows.filter(
            Q(college__name__icontains=query)
            | Q(unit__group_code__icontains=query)
            | Q(unit_major__major_code__icontains=query)
            | Q(unit_major__major_name__icontains=query)
            | Q(notes__icontains=query)
        )
    provinces = (
        College.objects.exclude(verification_status=VerificationStatus.REJECTED)
        .exclude(province="")
        .values_list("province", flat=True)
        .distinct()
        .order_by("province")
    )
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/admission_result_list.html",
        {
            "page": page,
            "query": query,
            "year": year,
            "available_years": available_years,
            "track": track,
            "batch_name": batch_name,
            "rank_min": "" if rank_min is None else rank_min,
            "rank_max": "" if rank_max is None else rank_max,
            "score_min": "" if score_min is None else score_min,
            "score_max": "" if score_max is None else score_max,
            "ownership": ownership,
            "tag": tag,
            "province": province,
            "provinces": provinces,
            "enroll_type": enroll_type,
            "enroll_type_choices": [(c, lbl) for c, lbl, _ in ENROLL_TYPE_FILTERS],
            "tracks": ExamTrack.choices,
            "batch_names": _batch_names(year, track),
            "page_query": _page_query(request),
        },
    )


def _batch_names(year, track):
    rows = AdmissionResult.objects.filter(year=year)
    if track:
        rows = rows.filter(batch__track=track)
    return rows.values_list("batch__batch_name", flat=True).distinct().order_by("batch__batch_name")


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
