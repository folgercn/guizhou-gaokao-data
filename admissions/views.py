from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import render

from .models import (
    AdmissionUnit,
    CharterCoverage,
    College,
    CrawlRun,
    Source,
    SourceDocument,
    VolunteerPlan,
)


@login_required
def dashboard(request):
    stats = {
        "sources": Source.objects.count(),
        "enabled_sources": Source.objects.filter(enabled=True).count(),
        "documents": SourceDocument.objects.count(),
        "colleges": College.objects.count(),
        "admission_units": AdmissionUnit.objects.count(),
        "volunteer_plans": VolunteerPlan.objects.filter(family__memberships__user=request.user).distinct().count(),
        "charter_found": CharterCoverage.objects.count(),
        "charter_fetched": CharterCoverage.objects.filter(status=CharterCoverage.Status.FETCHED).count(),
        "charter_no_info": CharterCoverage.objects.filter(status=CharterCoverage.Status.NO_INFO).count(),
        "charter_failed": CharterCoverage.objects.filter(status=CharterCoverage.Status.FAILED).count(),
    }
    source_groups = Source.objects.values("source_type").annotate(total=Count("id")).order_by("source_type")
    latest_runs = CrawlRun.objects.select_related("source").order_by("-started_at")[:10]
    latest_docs = SourceDocument.objects.select_related("source").order_by("-fetched_at", "-created_at")[:10]
    return render(
        request,
        "admissions/dashboard.html",
        {"stats": stats, "source_groups": source_groups, "latest_runs": latest_runs, "latest_docs": latest_docs},
    )


@login_required
def crawl_logs(request):
    runs = CrawlRun.objects.select_related("source").order_by("-started_at")[:100]
    return render(request, "admissions/crawl_logs.html", {"runs": runs})

# Create your views here.
