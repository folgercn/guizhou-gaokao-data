from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from admissions.models import AdmissionUnitMajor, EnrollmentPlan, ExamTrack, VerificationStatus

CANONICAL_BATCH_ORDER = [
    "本科批",
    "普通类",
    "高职（专科）批",
    "本科提前批A段",
    "本科提前批B段",
    "本科提前批C段",
    "高职（专科）提前批",
]
CANONICAL_BATCH_PRIORITY = {name: idx for idx, name in enumerate(CANONICAL_BATCH_ORDER)}
CANONICAL_BATCH_MARKERS = [
    ("本科提前批A段", "本科提前批A段"),
    ("本科提前批B段", "本科提前批B段"),
    ("本科提前批C段", "本科提前批C段"),
    ("高职（专科）提前批", "高职（专科）提前批"),
    ("高职(专科)提前批", "高职（专科）提前批"),
    ("高职（专科）批", "高职（专科）批"),
    ("高职(专科)批", "高职（专科）批"),
    ("本科批", "本科批"),
    ("普通类", "普通类"),
]


def enrollment_plan_list(request):
    query = request.GET.get("q", "").strip()
    year = int(request.GET.get("year") or 2026)
    track = request.GET.get("track", "").strip()
    batch_name = request.GET.get("batch", "").strip()
    group_code = request.GET.get("group_code", "").strip()
    major_code = request.GET.get("major_code", "").strip()
    quality_status = request.GET.get("quality_status", "").strip()
    review_status = request.GET.get("review_status", "").strip()
    special_type = request.GET.get("special_type", "").strip()
    plan_min = _to_int(request.GET.get("plan_min"))
    plan_max = _to_int(request.GET.get("plan_max"))
    tuition_min = _to_int(request.GET.get("tuition_min"))
    tuition_max = _to_int(request.GET.get("tuition_max"))
    sino_foreign = request.GET.get("sino_foreign", "").strip()
    adjustment = request.GET.get("adjustment", "").strip()

    rows = (
        EnrollmentPlan.objects.filter(year=year)
        .exclude(unit__college__verification_status=VerificationStatus.REJECTED)
        .select_related("batch", "unit__college", "unit_major", "source_document")
        .order_by(
            "-unit__college__is_985",
            "-unit__college__is_211",
            "-unit__college__is_double_first_class",
            "batch__track",
            "unit__college__name",
            "unit__group_code",
            "unit_major__major_code",
        )
    )
    if not request.user.is_authenticated and not quality_status:
        rows = rows.exclude(unit_major__quality_status=AdmissionUnitMajor.QualityStatus.OCR_SUSPECT)
    if track:
        rows = rows.filter(batch__track=track)
    if batch_name:
        if batch_name == "高职（专科）批":
            rows = rows.filter(
                Q(batch__batch_name__contains="高职（专科）批")
                | Q(batch__batch_name__contains="高职(专科)批")
            )
        else:
            rows = rows.filter(Q(batch__batch_name=batch_name) | Q(batch__batch_name__contains=batch_name))
    if group_code:
        rows = rows.filter(unit__group_code__icontains=group_code)
    if major_code:
        rows = rows.filter(unit_major__major_code__icontains=major_code)
    if quality_status:
        rows = rows.filter(unit_major__quality_status=quality_status)
    if review_status:
        rows = rows.filter(unit_major__review_status=review_status)
    if special_type:
        rows = rows.filter(unit_major__special_type=special_type)
    if plan_min is not None:
        rows = rows.filter(plan_count__gte=plan_min)
    if plan_max is not None:
        rows = rows.filter(plan_count__lte=plan_max)
    if tuition_min is not None:
        rows = rows.filter(unit_major__tuition__gte=tuition_min)
    if tuition_max is not None:
        rows = rows.filter(unit_major__tuition__lte=tuition_max)
    if sino_foreign == "1":
        rows = rows.filter(Q(unit__is_sino_foreign=True) | Q(unit_major__is_sino_foreign=True))
    elif sino_foreign == "0":
        rows = rows.filter(unit__is_sino_foreign=False, unit_major__is_sino_foreign=False)
    if adjustment == "1":
        rows = rows.filter(unit__has_adjustment=True)
    elif adjustment == "0":
        rows = rows.filter(unit__has_adjustment=False)
    if query:
        rows = rows.filter(
            Q(unit__college__name__icontains=query)
            | Q(unit__group_code__icontains=query)
            | Q(unit_major__major_code__icontains=query)
            | Q(unit_major__major_name__icontains=query)
        )
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    for row in page.object_list:
        row.display_batch_name = _clean_batch_name(row.batch.batch_name)

    return render(
        request,
        "admissions/enrollment_plan_list.html",
        {
            "page": page,
            "query": query,
            "year": year,
            "track": track,
            "batch_name": batch_name,
            "group_code": group_code,
            "major_code": major_code,
            "quality_status": quality_status,
            "review_status": review_status,
            "special_type": special_type,
            "plan_min": plan_min or "",
            "plan_max": plan_max or "",
            "tuition_min": tuition_min or "",
            "tuition_max": tuition_max or "",
            "sino_foreign": sino_foreign,
            "adjustment": adjustment,
            "tracks": ExamTrack.choices,
            "quality_statuses": AdmissionUnitMajor.QualityStatus.choices,
            "review_statuses": AdmissionUnitMajor.ReviewStatus.choices,
            "special_types": AdmissionUnitMajor.SpecialType.choices,
            "batch_names": _batch_names(year, track),
            "page_query": _page_query(request),
        },
    )


def _clean_batch_name(name):
    text = (name or "").strip()
    for marker, canonical in CANONICAL_BATCH_MARKERS:
        if marker in text:
            return canonical
    return text or "-"


def _batch_names(year, track):
    rows = EnrollmentPlan.objects.filter(year=year)
    if track:
        rows = rows.filter(batch__track=track)
    raw_names = rows.values_list("batch__batch_name", flat=True).order_by("batch__batch_name").distinct()
    cleaned = {_clean_batch_name(name) for name in raw_names}
    return sorted(cleaned, key=lambda n: (CANONICAL_BATCH_PRIORITY.get(n, 99), n))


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
