from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from admissions.models import EnrollmentPlan, ExamTrack


@login_required
def enrollment_plan_list(request):
    query = request.GET.get("q", "").strip()
    year = int(request.GET.get("year") or 2026)
    track = request.GET.get("track", "").strip()
    batch_name = request.GET.get("batch", "").strip()
    rows = (
        EnrollmentPlan.objects.filter(year=year)
        .select_related("batch", "unit__college", "unit_major", "source_document")
        .order_by("batch__track", "batch__batch_name", "unit__college__name", "unit__group_code", "unit_major__major_code")
    )
    if track:
        rows = rows.filter(batch__track=track)
    if batch_name:
        rows = rows.filter(batch__batch_name=batch_name)
    if query:
        rows = rows.filter(
            Q(unit__college__name__icontains=query)
            | Q(unit__group_code__icontains=query)
            | Q(unit_major__major_code__icontains=query)
            | Q(unit_major__major_name__icontains=query)
        )
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/enrollment_plan_list.html",
        {
            "page": page,
            "query": query,
            "year": year,
            "track": track,
            "batch_name": batch_name,
            "tracks": ExamTrack.choices,
            "batch_names": _batch_names(year, track),
            "page_query": _page_query(request),
        },
    )


def _batch_names(year, track):
    rows = EnrollmentPlan.objects.filter(year=year)
    if track:
        rows = rows.filter(batch__track=track)
    return rows.values_list("batch__batch_name", flat=True).distinct().order_by("batch__batch_name")


def _page_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""
