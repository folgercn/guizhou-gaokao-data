from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render

from admissions.models import ExamTrack, ScoreSegment


@login_required
def score_segment_list(request):
    available_years = list(
        ScoreSegment.objects.values_list("year", flat=True).distinct().order_by("-year")
    )
    default_year = available_years[0] if available_years else 2026
    year = _to_int(request.GET.get("year")) or default_year
    if year not in available_years:
        available_years = sorted({*available_years, year}, reverse=True)
    track = request.GET.get("track", "").strip()
    score_min = _to_int(request.GET.get("score_min"))
    score_max = _to_int(request.GET.get("score_max"))
    rows = ScoreSegment.objects.filter(year=year).select_related("source_document").order_by("track", "-score")
    if track:
        rows = rows.filter(track=track)
    if score_min is not None:
        rows = rows.filter(score__gte=score_min)
    if score_max is not None:
        rows = rows.filter(score__lte=score_max)
    page = Paginator(rows, 80).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/score_segment_list.html",
        {
            "page": page,
            "year": year,
            "available_years": available_years,
            "track": track,
            "score_min": "" if score_min is None else score_min,
            "score_max": "" if score_max is None else score_max,
            "tracks": ExamTrack.choices,
            "page_query": _page_query(request),
        },
    )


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
