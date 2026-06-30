from admissions.models import CharterCoverage


MISSING_LINK_ERROR = "未找到招生章程原文链接"


def normalize_missing_link_failures(apply=False):
    rows = CharterCoverage.objects.filter(
        status=CharterCoverage.Status.FAILED,
        error_message=MISSING_LINK_ERROR,
    )
    count = rows.count()
    if apply and count:
        rows.update(status=CharterCoverage.Status.NO_INFO, error_message="")
    return {"matched": count, "updated": count if apply else 0}
