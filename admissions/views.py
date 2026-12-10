from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render

from .services.admission_integrity import rejected_college_admission_units
from .services.college_audit import college_conflict_ids, college_name_candidates, normalized_evidence_conflicts
from .services.college_evidence_summary import college_evidence_field_coverage, grouped_college_evidence
from .services.data_completeness import build_completeness_report
from .services.document_utils import document_preview, document_storage_path
from .services.plan_major_review import attach_plan_major_review_info, update_plan_major_review
from .services.unlinked_major_audit import classify_unlinked_major
from .models import (
    AdmissionUnit,
    AdmissionUnitMajor,
    AdmissionResult,
    CharterCoverage,
    CharterFact,
    College,
    CollegeMajorMetric,
    CollegeRank,
    CollegeVerificationEvidence,
    CrawlRun,
    EnrollmentPlan,
    ExamTrack,
    Major,
    MajorCategory,
    ScoreSegment,
    Source,
    SourceDocument,
    VerificationStatus,
    VolunteerPlan,
)


def _page_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""


@login_required
def dashboard(request):
    completeness_summary = build_completeness_report(year=2026, result_year=2025)["summary"]
    stats = {
        "sources": Source.objects.count(),
        "enabled_sources": Source.objects.filter(enabled=True).count(),
        "documents": SourceDocument.objects.count(),
        "enrollment_plans_2026": EnrollmentPlan.objects.filter(year=2026).count(),
        "admission_results": AdmissionResult.objects.count(),
        "score_segments": ScoreSegment.objects.count(),
        "majors": Major.objects.count(),
        "major_categories": MajorCategory.objects.count(),
        "college_track_count": completeness_summary["college_track_count"],
        "missing_charter": completeness_summary["missing_charter"],
        "missing_results": completeness_summary["missing_results"],
        "colleges": College.objects.count(),
        "college_verified": College.objects.filter(verification_status=VerificationStatus.VERIFIED).count(),
        "college_needs_review": College.objects.filter(verification_status=VerificationStatus.NEEDS_REVIEW).count(),
        "college_pending": College.objects.filter(verification_status=VerificationStatus.PENDING).count(),
        "college_rejected": College.objects.filter(verification_status=VerificationStatus.REJECTED).count(),
        "admission_units": AdmissionUnit.objects.count(),
        "rejected_admission_units": AdmissionUnit.objects.filter(college__verification_status=VerificationStatus.REJECTED).count(),
        "rejected_admission_units_2026": AdmissionUnit.objects.filter(batch__year=2026, college__verification_status=VerificationStatus.REJECTED).count(),
        "plan_majors_2026": AdmissionUnitMajor.objects.filter(unit__batch__year=2026).count(),
        "plan_quality_ok": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, quality_status=AdmissionUnitMajor.QualityStatus.OK).count(),
        "plan_quality_ocr": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT).count(),
        "plan_quality_unlinked": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, quality_status=AdmissionUnitMajor.QualityStatus.UNLINKED).count(),
        "plan_quality_manual": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, quality_status=AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW).count(),
        "plan_review_pending": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, review_status=AdmissionUnitMajor.ReviewStatus.PENDING).count(),
        "plan_review_pending_issues": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, review_status=AdmissionUnitMajor.ReviewStatus.PENDING).exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK).count(),
        "plan_review_confirmed": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, review_status=AdmissionUnitMajor.ReviewStatus.CONFIRMED).count(),
        "plan_review_fixed": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, review_status=AdmissionUnitMajor.ReviewStatus.FIXED).count(),
        "plan_review_ignored": AdmissionUnitMajor.objects.filter(unit__batch__year=2026, review_status=AdmissionUnitMajor.ReviewStatus.IGNORED).count(),
        "volunteer_plans": VolunteerPlan.objects.filter(family__memberships__user=request.user).distinct().count(),
        "charter_found": CharterCoverage.objects.count(),
        "charter_fetched": CharterCoverage.objects.filter(status=CharterCoverage.Status.FETCHED).count(),
        "charter_no_info": CharterCoverage.objects.filter(status=CharterCoverage.Status.NO_INFO).count(),
        "charter_failed": CharterCoverage.objects.filter(status=CharterCoverage.Status.FAILED).count(),
        "charter_facts": CharterFact.objects.count(),
        "charter_adjustment_facts": CharterFact.objects.filter(fact_type=CharterFact.FactType.ADJUSTMENT).count(),
        "charter_transfer_facts": CharterFact.objects.filter(fact_type=CharterFact.FactType.TRANSFER_MAJOR).count(),
        "charter_sino_foreign_facts": CharterFact.objects.filter(fact_type=CharterFact.FactType.SINO_FOREIGN).count(),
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
def plan_major_list(request):
    query = request.GET.get("q", "").strip()
    quality_status = request.GET.get("quality_status", "").strip()
    review_status = request.GET.get("review_status", "").strip()
    special_type = request.GET.get("special_type", "").strip()
    issue_reason = request.GET.get("issue_reason", "").strip()
    issue_only = request.GET.get("issue_only", "").strip() == "1"
    track = request.GET.get("track", "").strip()
    year = int(request.GET.get("year") or 2026)
    base_rows = AdmissionUnitMajor.objects.filter(unit__batch__year=year)
    if track:
        base_rows = base_rows.filter(unit__batch__track=track)
    rows = base_rows.select_related(
        "unit__batch",
        "unit__college",
        "major",
        "major_category",
        "source_document",
    ).order_by("quality_status", "unit__batch__track", "unit__college__name", "major_code")
    if query:
        rows = rows.filter(
            Q(major_name__icontains=query)
            | Q(major_code__icontains=query)
            | Q(unit__college__name__icontains=query)
            | Q(unit__batch__batch_name__icontains=query)
        )
    if quality_status:
        rows = rows.filter(quality_status=quality_status)
    if review_status:
        rows = rows.filter(review_status=review_status)
    if issue_only:
        rows = rows.exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK)
    if special_type:
        rows = rows.filter(special_type=special_type)
    if issue_reason:
        rows = [row for row in rows if _plan_major_issue_reason(row) == issue_reason]
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    _attach_plan_major_issue_labels(page.object_list)
    attach_plan_major_review_info(page.object_list)
    quality_groups = _choice_labeled_groups(
        base_rows
        .values("quality_status")
        .annotate(total=Count("id"))
        .order_by("quality_status"),
        AdmissionUnitMajor.QualityStatus.choices,
        "quality_status",
    )
    special_groups = _choice_labeled_groups(
        base_rows
        .exclude(special_type="")
        .values("special_type")
        .annotate(total=Count("id"))
        .order_by("special_type"),
        AdmissionUnitMajor.SpecialType.choices,
        "special_type",
    )
    issue_groups = _plan_major_issue_groups(base_rows)
    return render(
        request,
        "admissions/plan_major_list.html",
        {
            "page": page,
            "query": query,
            "year": year,
            "track": track,
            "quality_status": quality_status,
            "review_status": review_status,
            "special_type": special_type,
            "issue_reason": issue_reason,
            "issue_only": issue_only,
            "tracks": ExamTrack.choices,
            "quality_statuses": AdmissionUnitMajor.QualityStatus.choices,
            "review_statuses": AdmissionUnitMajor.ReviewStatus.choices,
            "special_types": AdmissionUnitMajor.SpecialType.choices,
            "quality_groups": quality_groups,
            "review_groups": _choice_labeled_groups(
                base_rows
                .values("review_status")
                .annotate(total=Count("id"))
                .order_by("review_status"),
                AdmissionUnitMajor.ReviewStatus.choices,
                "review_status",
            ),
            "special_groups": special_groups,
            "issue_groups": issue_groups,
            "page_query": _page_query(request),
        },
    )


@login_required
def plan_major_detail(request, major_id):
    row = get_object_or_404(
        AdmissionUnitMajor.objects.select_related(
            "unit__batch",
            "unit__college",
            "unit__source_document",
            "major",
            "major_category",
            "source_document",
        ),
        id=major_id,
    )
    if request.method == "POST":
        update_plan_major_review(row, request.user, request.POST.get("review_status", ""), request.POST.get("review_note", ""))
        return redirect("plan_major_detail", major_id=row.id)
    reason = _plan_major_issue_reason(row)
    row.issue_reason_label = "" if row.major_id or row.major_category_id else _plan_major_issue_reason_labels().get(reason, reason)
    attach_plan_major_review_info([row])
    return render(request, "admissions/plan_major_detail.html", {"row": row, "review_statuses": AdmissionUnitMajor.ReviewStatus.choices})


@login_required
def rejected_admission_unit_list(request):
    year = int(request.GET.get("year") or 0) or None
    track = request.GET.get("track", "").strip()
    triage = request.GET.get("triage", "").strip()
    result = rejected_college_admission_units(limit=0, year=year, track=track, triage_level=triage)
    all_result = rejected_college_admission_units(limit=0, year=year, track=track) if triage else result
    rows = result["rows"]
    triage_groups = _count_rejected_unit_triage_groups(all_result["rows"])
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/rejected_admission_unit_list.html",
        {
            "page": page,
            "total": len(rows),
            "overall_total": result["total"],
            "with_candidates": result["with_candidates"],
            "without_candidates": result["without_candidates"],
            "year": year or "",
            "track": track,
            "triage": triage,
            "triage_groups": triage_groups,
            "tracks": ExamTrack.choices,
            "page_query": _page_query(request),
        },
    )


def _choice_labeled_groups(rows, choices, field):
    labels = dict(choices)
    return [{field: row[field], "label": labels.get(row[field], row[field] or "-"), "total": row["total"]} for row in rows]


def _plan_major_issue_groups(rows):
    counts = {}
    issue_rows = rows.filter(major__isnull=True, major_category__isnull=True).select_related("unit__batch", "unit__college")
    for row in issue_rows:
        reason = _plan_major_issue_reason(row)
        counts[reason] = counts.get(reason, 0) + 1
    labels = _plan_major_issue_reason_labels()
    return [{"value": key, "label": labels.get(key, key), "total": counts[key]} for key in sorted(counts, key=lambda item: (-counts[item], item))]


def _attach_plan_major_issue_labels(rows):
    labels = _plan_major_issue_reason_labels()
    for row in rows:
        if row.major_id or row.major_category_id:
            row.issue_reason_label = ""
            continue
        reason = _plan_major_issue_reason(row)
        row.issue_reason_label = labels.get(reason, reason)


def _plan_major_issue_reason(row):
    return classify_unlinked_major(row)


def _plan_major_issue_reason_labels():
    return {
        "art": "艺术类",
        "empty": "空名称",
        "experimental_class": "试验班/实验班",
        "major_category": "专业类",
        "manual_review": "人工核验",
        "military_police": "军警特殊方向",
        "ocr_noise": "OCR噪声",
        "preparatory": "预科",
        "subject_suffix": "选科尾巴",
    }


def _count_rejected_unit_triage_groups(rows):
    labels = {"safe": "可自动修复", "manual": "人工核验", "risk": "高风险"}
    counts = {key: 0 for key in labels}
    for row in rows:
        counts[row["triage"]["level"]] = counts.get(row["triage"]["level"], 0) + 1
    return [{"value": key, "label": labels.get(key, key), "total": value} for key, value in counts.items() if value]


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
        {
            "page": page,
            "query": query,
            "source_type": source_type,
            "status": status,
            "source_types": Source.SourceType.choices,
            "page_query": _page_query(request),
        },
    )


@login_required
def document_detail(request, document_id):
    document = get_object_or_404(SourceDocument.objects.select_related("source"), id=document_id)
    charters = CharterCoverage.objects.filter(source_document=document).order_by("school_name")
    facts = document.charter_facts.select_related("college").order_by("fact_type", "keyword")
    return render(
        request,
        "admissions/document_detail.html",
        {"document": document, "preview": document_preview(document), "charters": charters, "facts": facts},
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
        {
            "page": page,
            "query": query,
            "source_type": source_type,
            "source_types": Source.SourceType.choices,
            "page_query": _page_query(request),
        },
    )


def college_list(request):
    query = request.GET.get("q", "").strip()
    province = request.GET.get("province", "").strip()
    ownership = request.GET.get("ownership", "").strip()
    tag = request.GET.get("tag", "").strip()
    status = request.GET.get("status", "").strip()
    has_conflict = request.GET.get("has_conflict", "").strip()
    evidence = request.GET.get("evidence", "").strip()
    evidence_field = request.GET.get("evidence_field", "").strip()
    colleges = College.objects.annotate(
        evidence_count=Count("verification_evidence", distinct=True),
        source_count=Count("verification_evidence__source_kind", distinct=True),
    )
    if not (request.user.is_authenticated and status == VerificationStatus.REJECTED):
        colleges = colleges.exclude(verification_status=VerificationStatus.REJECTED).exclude(name="")
    colleges = colleges.order_by("-is_985", "-is_211", "-is_double_first_class", "name")
    if query:
        colleges = colleges.filter(Q(name__icontains=query) | Q(authority__icontains=query) | Q(intro__icontains=query))
    if province:
        colleges = colleges.filter(province=province)
    if ownership:
        colleges = colleges.filter(ownership=ownership)
    if tag == "985":
        colleges = colleges.filter(is_985=True)
    elif tag == "211":
        colleges = colleges.filter(is_211=True)
    elif tag == "dfc":
        colleges = colleges.filter(is_double_first_class=True)
    if status:
        colleges = colleges.filter(verification_status=status)
    if evidence == "none":
        colleges = colleges.filter(source_count=0)
    elif evidence == "single":
        colleges = colleges.filter(source_count=1)
    elif evidence == "multiple":
        colleges = colleges.filter(source_count__gte=2)
    if evidence_field:
        colleges = colleges.filter(verification_evidence__field_name=evidence_field).distinct()
    if has_conflict:
        colleges = colleges.filter(id__in=college_conflict_ids())
    provinces = (
        College.objects.exclude(verification_status=VerificationStatus.REJECTED)
        .exclude(province="")
        .values_list("province", flat=True)
        .distinct()
        .order_by("province")
    )
    page = Paginator(colleges, 50).get_page(request.GET.get("page"))
    if request.user.is_authenticated:
        for college in page.object_list:
            college.name_candidates = college_name_candidates(college) if college.verification_status != VerificationStatus.VERIFIED else []
    return render(
        request,
        "admissions/college_list.html",
        {
            "page": page,
            "query": query,
            "province": province,
            "ownership": ownership,
            "tag": tag,
            "status": status,
            "has_conflict": has_conflict,
            "evidence": evidence,
            "evidence_field": evidence_field,
            "evidence_fields": CollegeVerificationEvidence.FieldName.choices,
            "provinces": provinces,
            "ownerships": College.Ownership.choices,
            "statuses": VerificationStatus.choices,
            "page_query": _page_query(request),
        },
    )


def college_detail(request, college_id):
    college = get_object_or_404(College.objects.select_related("source_document"), id=college_id)
    result_track = request.GET.get("track", "").strip()
    results_qs = (
        AdmissionResult.objects.filter(college=college)
        .select_related("batch", "unit", "unit_major")
        .order_by("-year", "batch__track", "batch__batch_name", F("min_rank").asc(nulls_last=True))
    )
    if result_track in {ExamTrack.PHYSICS, ExamTrack.HISTORY}:
        results_qs = results_qs.filter(batch__track=result_track)
    result_total = results_qs.count()
    admission_results = list(results_qs[:60])

    charter_facts_qs = CharterFact.objects.filter(college=college).order_by("fact_type", "id")
    charter_fact_total = charter_facts_qs.count()
    charter_facts = list(charter_facts_qs[:30])

    ranks = CollegeRank.objects.filter(college=college).order_by("-year", "ranking_name", "category")[:20]
    major_metrics = CollegeMajorMetric.objects.filter(college=college).select_related("source_document").order_by("metric_type", "-score", "-vote_count", "major_name")[:30]

    context = {
        "college": college,
        "result_track": result_track,
        "admission_results": admission_results,
        "result_total": result_total,
        "charter_facts": charter_facts,
        "charter_fact_total": charter_fact_total,
        "ranks": ranks,
        "major_metrics": major_metrics,
    }
    if request.user.is_authenticated:
        evidence_field = request.GET.get("evidence_field", "").strip()
        evidence = college.verification_evidence.select_related("source_document").order_by("field_name", "source_kind")
        if evidence_field:
            evidence = evidence.filter(field_name=evidence_field)
        evidence = list(evidence)
        context.update(
            {
                "evidence": evidence,
                "evidence_groups": grouped_college_evidence(evidence),
                "evidence_coverage": college_evidence_field_coverage(college),
                "evidence_field": evidence_field,
                "evidence_fields": CollegeVerificationEvidence.FieldName.choices,
                "conflicts": normalized_evidence_conflicts(college),
                "candidates": college_name_candidates(college) if college.verification_status != VerificationStatus.VERIFIED else [],
                "admission_usage": list(college.admission_units.values("batch__year", "batch__track").annotate(total=Count("id")).order_by("batch__year", "batch__track")),
                "charters": CharterCoverage.objects.filter(school_name=college.name).select_related("source_document").order_by("-year"),
            }
        )
    return render(request, "admissions/college_detail.html", context)

@login_required
def charter_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    rows = CharterCoverage.objects.select_related("source_document", "source").order_by("school_name")
    if query:
        rows = rows.filter(
            Q(school_name__icontains=query)
            | Q(charter_title__icontains=query)
            | Q(province__icontains=query)
            | Q(error_message__icontains=query)
        )
    if status:
        rows = rows.filter(status=status)
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/charter_list.html",
        {
            "page": page,
            "query": query,
            "status": status,
            "statuses": CharterCoverage.Status.choices,
            "page_query": _page_query(request),
        },
    )
