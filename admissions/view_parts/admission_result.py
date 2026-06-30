from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from admissions.models import AdmissionResult, ExamTrack


@login_required
def admission_result_list(request):
    query = request.GET.get("q", "").strip()
    year = int(request.GET.get("year") or 2025)
    track = request.GET.get("track", "").strip()
    batch_name = request.GET.get("batch", "").strip()
    rank_min = _to_int(request.GET.get("rank_min"))
    rank_max = _to_int(request.GET.get("rank_max"))
    score_min = _to_int(request.GET.get("score_min"))
    score_max = _to_int(request.GET.get("score_max"))
    rows = (
        AdmissionResult.objects.filter(year=year)
        .select_related("batch", "college", "unit", "unit_major", "source_document")
        .order_by("batch__track", "batch__batch_name", "min_rank", "college__name")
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
    if query:
        rows = rows.filter(
            Q(college__name__icontains=query)
            | Q(unit__group_code__icontains=query)
            | Q(unit_major__major_code__icontains=query)
            | Q(unit_major__major_name__icontains=query)
        )
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/admission_result_list.html",
        {
            "page": page,
            "query": query,
            "year": year,
            "track": track,
            "batch_name": batch_name,
            "rank_min": rank_min or "",
            "rank_max": rank_max or "",
            "score_min": score_min or "",
            "score_max": score_max or "",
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
