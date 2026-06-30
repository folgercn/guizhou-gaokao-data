from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render

from admissions.models import ExamTrack
from admissions.services.data_completeness import build_completeness_report, filter_completeness_rows


@login_required
def data_completeness(request):
    year = int(request.GET.get("year") or 2026)
    result_year = int(request.GET.get("result_year") or 2025)
    track = request.GET.get("track", "").strip()
    gap = request.GET.get("gap", "").strip()
    report = build_completeness_report(year=year, result_year=result_year, track=track)
    rows = filter_completeness_rows(report["rows"], gap=gap)
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/data_completeness.html",
        {
            "page": page,
            "summary": report["summary"],
            "year": year,
            "result_year": result_year,
            "track": track,
            "gap": gap,
            "tracks": ExamTrack.choices,
            "gap_types": _data_gap_types(),
            "page_query": _page_query(request),
        },
    )


def _data_gap_types():
    return [
        ("missing_charter", "缺章程"),
        ("missing_results", "缺录取结果"),
        ("quality_issues", "计划质量问题"),
        ("unlinked_majors", "未关联专业目录"),
    ]


def _page_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""
