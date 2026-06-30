from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render

from admissions.models import VerificationStatus
from admissions.services.college_audit import college_verification_issues, college_verification_issue_summary


@login_required
def college_verification_issue_list(request):
    status = request.GET.get("status", "").strip()
    reason = request.GET.get("reason", "").strip()
    priority = request.GET.get("priority", "1").strip() != "0"
    rows = college_verification_issues(limit=None, priority=priority)
    if status:
        rows = [row for row in rows if row["status"] == status]
    if reason:
        rows = [row for row in rows if row["reason"] == reason]
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "admissions/college_verification_issue_list.html",
        {
            "page": page,
            "summary": college_verification_issue_summary(),
            "status": status,
            "reason": reason,
            "priority": priority,
            "statuses": VerificationStatus.choices,
            "reasons": ["证据源不足", "字段冲突"],
            "page_query": _page_query(request),
        },
    )


def _page_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    encoded = query.urlencode()
    return f"&{encoded}" if encoded else ""
