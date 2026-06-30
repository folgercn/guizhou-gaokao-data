from django.db.models import Count

from admissions.models import AdmissionUnitMajor, CharterCoverage
from admissions.services.campus_charter_reference import referenced_no_info_count, unresolved_no_info_count
from admissions.services.college_audit import college_verification_issue_summary
from admissions.services.data_completeness import build_completeness_report


def build_data_todo_summary(year=2026, result_year=2025):
    completeness = build_completeness_report(year=year, result_year=result_year)
    college_summary = college_verification_issue_summary()
    plan_quality = _plan_quality_counts(year)
    plan_pending = _plan_pending_issue_counts(year)
    charter_status = _charter_status_counts(year)
    return {
        "year": year,
        "result_year": result_year,
        "completeness": completeness["summary"],
        "plan_quality": plan_quality,
        "plan_pending": plan_pending,
        "plan_pending_total": sum(plan_pending.values()),
        "plan_pending_type_count": len([total for total in plan_pending.values() if total]),
        "college_issues": college_summary,
        "college_issue_total": sum(college_summary["by_status"].values()),
        "college_issue_type_count": len([total for total in college_summary["by_status"].values() if total]),
        "charter_status": charter_status,
        "referenced_no_info_charters": referenced_no_info_count(year),
        "unresolved_no_info_charters": unresolved_no_info_count(year),
        "total_open": _total_open(completeness["summary"], plan_pending, college_summary),
    }


def _plan_quality_counts(year):
    rows = (
        AdmissionUnitMajor.objects.filter(unit__batch__year=year)
        .values("quality_status")
        .annotate(total=Count("id"))
        .order_by("quality_status")
    )
    return {row["quality_status"]: row["total"] for row in rows}


def _plan_pending_issue_counts(year):
    rows = (
        AdmissionUnitMajor.objects.filter(
            unit__batch__year=year,
            review_status=AdmissionUnitMajor.ReviewStatus.PENDING,
        )
        .exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK)
        .values("quality_status")
        .annotate(total=Count("id"))
        .order_by("quality_status")
    )
    return {row["quality_status"]: row["total"] for row in rows}


def _charter_status_counts(year):
    rows = CharterCoverage.objects.filter(year=year).values("status").annotate(total=Count("id")).order_by("status")
    return {row["status"]: row["total"] for row in rows}


def _total_open(completeness, plan_pending, college_summary):
    return (
        completeness["missing_charter"]
        + completeness["missing_results"]
        + sum(plan_pending.values())
        + sum(college_summary["by_status"].values())
    )
