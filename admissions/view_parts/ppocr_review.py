from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from admissions.models import AdmissionPlanOcrRow, Source, SourceDocument
from admissions.services.ppocr_remote import page_image_path


@login_required
def ppocr_plan_review(request):
    document = _selected_document(request)
    page_no = int(request.GET.get("page_no") or _default_page_no(document) or 1)
    if request.method == "POST":
        _update_row(request)
        return redirect(_review_url(request, document.id, page_no))
    rows = _filtered_rows(request, document, page_no)
    page = Paginator(rows, 80).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/ppocr_plan_review.html",
        {
            "document": document,
            "page_no": page_no,
            "page": page,
            "row_type": request.GET.get("row_type", "").strip(),
            "review_status": request.GET.get("review_status", "").strip(),
            "issue_only": request.GET.get("issue_only", "") == "1",
            "row_types": AdmissionPlanOcrRow.RowType.choices,
            "review_statuses": AdmissionPlanOcrRow.ReviewStatus.choices,
            "documents": SourceDocument.objects.filter(source__source_type=Source.SourceType.ADMISSION_PLAN).order_by("-id")[:20],
            "page_numbers": _page_numbers(document),
            "image_url": reverse("ppocr_plan_page_image", args=[document.id, page_no]),
            "page_query": _page_query(request),
        },
    )


@login_required
def ppocr_plan_page_image(request, document_id, page_no):
    document = get_object_or_404(SourceDocument, id=document_id)
    path = page_image_path(document, page_no)
    if not path.exists():
        raise Http404("页面图片不存在")
    return FileResponse(path.open("rb"), content_type="image/png")


def _selected_document(request):
    document_id = request.GET.get("document_id")
    if document_id:
        return get_object_or_404(SourceDocument, id=document_id)
    document = SourceDocument.objects.filter(title__contains="历史类", source__source_type=Source.SourceType.ADMISSION_PLAN).order_by("-id").first()
    if not document:
        document = SourceDocument.objects.filter(source__source_type=Source.SourceType.ADMISSION_PLAN).order_by("-id").first()
    if not document:
        raise Http404("没有招生目录文档")
    return document


def _default_page_no(document):
    issue_row = (
        AdmissionPlanOcrRow.objects.filter(source_document=document)
        .filter(row_type=AdmissionPlanOcrRow.RowType.UNKNOWN)
        .order_by("page_no", "row_order")
        .first()
    )
    if issue_row:
        return issue_row.page_no
    return AdmissionPlanOcrRow.objects.filter(source_document=document).order_by("page_no").values_list("page_no", flat=True).first()


def _filtered_rows(request, document, page_no):
    rows = AdmissionPlanOcrRow.objects.filter(source_document=document, page_no=page_no).order_by("row_order", "id")
    row_type = request.GET.get("row_type", "").strip()
    review_status = request.GET.get("review_status", "").strip()
    issue_only = request.GET.get("issue_only", "") == "1"
    if row_type:
        rows = rows.filter(row_type=row_type)
    if review_status:
        rows = rows.filter(review_status=review_status)
    if issue_only:
        rows = rows.exclude(row_type=AdmissionPlanOcrRow.RowType.MAJOR, review_status=AdmissionPlanOcrRow.ReviewStatus.OK).exclude(
            row_type=AdmissionPlanOcrRow.RowType.COLLEGE,
            review_status=AdmissionPlanOcrRow.ReviewStatus.OK,
        )
    return rows


def _update_row(request):
    row = get_object_or_404(AdmissionPlanOcrRow, id=request.POST.get("row_id"))
    row.row_type = _choice(request.POST.get("row_type"), AdmissionPlanOcrRow.RowType.choices, row.row_type)
    row.review_status = _choice(request.POST.get("review_status"), AdmissionPlanOcrRow.ReviewStatus.choices, row.review_status)
    row.issue_reason = request.POST.get("issue_reason", "").strip()
    row.college_code = request.POST.get("college_code", "").strip()
    row.college_name = request.POST.get("college_name", "").strip()
    row.major_code = request.POST.get("major_code", "").strip()
    row.major_name = request.POST.get("major_name", "").strip()
    row.subject_requirement = request.POST.get("subject_requirement", "").strip()
    row.plan_count = _to_int_or_none(request.POST.get("plan_count"))
    row.language_limit = request.POST.get("language_limit", "").strip()
    row.study_years = request.POST.get("study_years", "").strip()
    row.tuition = _to_int_or_none(request.POST.get("tuition"))
    row.notes = request.POST.get("notes", "").strip()
    row.reviewed = row.review_status != AdmissionPlanOcrRow.ReviewStatus.MANUAL_REVIEW
    row.save()


def _choice(value, choices, default):
    valid = {key for key, _label in choices}
    return value if value in valid else default


def _to_int_or_none(value):
    if value in (None, ""):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _page_numbers(document):
    return AdmissionPlanOcrRow.objects.filter(source_document=document).values_list("page_no", flat=True).distinct().order_by("page_no")


def _review_url(request, document_id, page_no):
    query = request.GET.copy()
    query["document_id"] = str(document_id)
    query["page_no"] = str(page_no)
    encoded = query.urlencode()
    return f"{reverse('ppocr_plan_review')}?{encoded}"


def _page_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""
