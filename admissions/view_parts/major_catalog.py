from django.core.paginator import Paginator
from django.db.models import Case, IntegerField, Q, Value, When
from django.shortcuts import render

from admissions.models import Major, MajorCategory


def major_catalog_list(request):
    query = request.GET.get("q", "").strip()
    education_level = request.GET.get("education_level", "").strip()
    kind = request.GET.get("kind", "major").strip() or "major"
    rows = _base_rows(kind)
    if education_level:
        rows = rows.filter(education_level=education_level)
    if query:
        rows = rows.filter(Q(code__icontains=query) | Q(name__icontains=query) | Q(discipline__icontains=query))
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/major_catalog_list.html",
        {
            "page": page,
            "query": query,
            "kind": kind,
            "education_level": education_level,
            "education_levels": Major.EducationLevel.choices,
            "page_query": _page_query(request),
        },
    )


def _base_rows(kind):
    level_order = Case(
        When(education_level=Major.EducationLevel.UNDERGRADUATE, then=Value(0)),
        When(education_level=Major.EducationLevel.VOCATIONAL_UNDERGRADUATE, then=Value(1)),
        When(education_level=Major.EducationLevel.VOCATIONAL_COLLEGE, then=Value(2)),
        When(education_level=Major.EducationLevel.SECONDARY_VOCATIONAL, then=Value(3)),
        default=Value(4),
        output_field=IntegerField(),
    )
    if kind == "category":
        return MajorCategory.objects.order_by(level_order, "code")
    return Major.objects.order_by(level_order, "code")


def _page_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""
