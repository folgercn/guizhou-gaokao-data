from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render

from .services.document_utils import document_preview, document_storage_path
from .models import (
    AdmissionUnit,
    CharterCoverage,
    College,
    CollegeVerificationEvidence,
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


@login_required
def document_list(request):
    query = request.GET.get("q", "").strip()
    source_type = request.GET.get("type", "").strip()
    status = request.GET.get("status", "").strip()
    docs = SourceDocument.objects.select_related("source").order_by("-fetched_at", "-created_at")
    if query:
        docs = docs.filter(Q(title__icontains=query) | Q(url__icontains=query) | Q(source__title__icontains=query))
    if source_type:
        docs = docs.filter(source__source_type=source_type)
    if status:
        docs = docs.filter(status=status)
    page = Paginator(docs, 30).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/document_list.html",
        {"page": page, "query": query, "source_type": source_type, "status": status, "source_types": Source.SourceType.choices},
    )


@login_required
def document_detail(request, document_id):
    document = get_object_or_404(SourceDocument.objects.select_related("source"), id=document_id)
    charters = CharterCoverage.objects.filter(source_document=document).order_by("school_name")
    return render(
        request,
        "admissions/document_detail.html",
        {"document": document, "preview": document_preview(document), "charters": charters},
    )


@login_required
def document_raw(request, document_id):
    document = get_object_or_404(SourceDocument, id=document_id)
    path = document_storage_path(document)
    if not path or not path.exists():
        raise Http404("原始文件不存在")
    content_type = _preview_content_type(document.content_type)
    response = FileResponse(path.open("rb"), content_type=content_type)
    response["X-Frame-Options"] = "SAMEORIGIN"
    return response


def _preview_content_type(content_type):
    value = content_type or "application/octet-stream"
    lower = value.lower()
    if (lower.startswith("text/html") or lower.startswith("text/plain")) and "charset=" not in lower:
        return f"{value}; charset=utf-8"
    return value


@login_required
def source_list(request):
    query = request.GET.get("q", "").strip()
    source_type = request.GET.get("type", "").strip()
    sources = Source.objects.annotate(
        document_count=Count("documents", distinct=True),
        run_count=Count("crawl_runs", distinct=True),
    ).order_by("source_type", "title")
    if query:
        sources = sources.filter(Q(title__icontains=query) | Q(publisher__icontains=query) | Q(url__icontains=query))
    if source_type:
        sources = sources.filter(source_type=source_type)
    page = Paginator(sources, 30).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/source_list.html",
        {"page": page, "query": query, "source_type": source_type, "source_types": Source.SourceType.choices},
    )


@login_required
def college_list(request):
    query = request.GET.get("q", "").strip()
    province = request.GET.get("province", "").strip()
    colleges = College.objects.order_by("name")
    if query:
        colleges = colleges.filter(Q(name__icontains=query) | Q(authority__icontains=query) | Q(intro__icontains=query))
    if province:
        colleges = colleges.filter(province=province)
    provinces = College.objects.exclude(province="").values_list("province", flat=True).distinct().order_by("province")
    page = Paginator(colleges, 50).get_page(request.GET.get("page"))
    return render(request, "admissions/college_list.html", {"page": page, "query": query, "province": province, "provinces": provinces})


@login_required
def college_detail(request, college_id):
    college = get_object_or_404(College.objects.select_related("source_document"), id=college_id)
    evidence = college.verification_evidence.select_related("source_document").order_by("field_name", "source_kind")
    conflicts = _college_evidence_conflicts(evidence)
    charters = CharterCoverage.objects.filter(school_name=college.name).select_related("source_document").order_by("-year")
    return render(
        request,
        "admissions/college_detail.html",
        {"college": college, "evidence": evidence, "conflicts": conflicts, "charters": charters},
    )


def _college_evidence_conflicts(evidence):
    values_by_field = {}
    for item in evidence:
        if item.field_value:
            values_by_field.setdefault(item.field_name, set()).add(item.field_value)
    return [
        {"field": CollegeVerificationEvidence.FieldName(field).label, "values": sorted(values)}
        for field, values in values_by_field.items()
        if len(values) > 1
    ]


@login_required
def charter_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    rows = CharterCoverage.objects.select_related("source_document", "source").order_by("school_name")
    if query:
        rows = rows.filter(Q(school_name__icontains=query) | Q(charter_title__icontains=query) | Q(province__icontains=query))
    if status:
        rows = rows.filter(status=status)
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/charter_list.html",
        {"page": page, "query": query, "status": status, "statuses": CharterCoverage.Status.choices},
    )
