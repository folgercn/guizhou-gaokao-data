import re

from django.conf import settings

_BAIDU_TONGJI_SITE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

OPS_URL_NAMES = frozenset(
    {
        "dashboard",
        "data_todo",
        "data_completeness",
        "source_list",
        "plan_major_list",
        "plan_major_detail",
        "ppocr_plan_review",
        "rejected_admission_unit_list",
        "college_verification_issue_list",
        "document_list",
        "document_detail",
        "charter_list",
        "crawl_logs",
    }
)


def analytics(request):
    url_name = getattr(getattr(request, "resolver_match", None), "url_name", None)
    if url_name in OPS_URL_NAMES:
        return {"baidu_tongji_site_id": ""}

    site_id = (getattr(settings, "BAIDU_TONGJI_SITE_ID", "") or "").strip()
    if not _BAIDU_TONGJI_SITE_ID_RE.fullmatch(site_id):
        return {"baidu_tongji_site_id": ""}

    return {"baidu_tongji_site_id": site_id}
