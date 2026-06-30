from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from admissions.models import CharterFact


@login_required
def charter_fact_list(request):
    query = request.GET.get("q", "").strip()
    fact_type = request.GET.get("fact_type", "").strip()
    review = request.GET.get("review", "").strip()
    rows = (
        CharterFact.objects.select_related("college", "charter", "source_document")
        .order_by("college__name", "fact_type", "keyword", "id")
    )
    if fact_type:
        rows = rows.filter(fact_type=fact_type)
    if review == "pending":
        rows = rows.filter(needs_review=True)
    elif review == "confirmed":
        rows = rows.filter(needs_review=False)
    if query:
        rows = rows.filter(
            Q(college__name__icontains=query)
            | Q(keyword__icontains=query)
            | Q(snippet__icontains=query)
            | Q(charter__charter_title__icontains=query)
        )
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/charter_fact_list.html",
        {
            "page": page,
            "query": query,
            "fact_type": fact_type,
            "review": review,
            "fact_types": CharterFact.FactType.choices,
            "page_query": _page_query(request),
        },
    )


def _page_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""
