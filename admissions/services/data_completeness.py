from django.db.models import Count, F, Q

from admissions.models import AdmissionResult, AdmissionUnit, AdmissionUnitMajor, CharterCoverage, ExamTrack


def build_completeness_report(year=2026, result_year=2025, track=""):
    rows = _plan_college_rows(year, track)
    charter_by_name = _charter_by_name(year, [row["college_name"] for row in rows])
    result_counts = _result_counts(result_year, track)
    report_rows = []
    for row in rows:
        charter = charter_by_name.get(row["college_name"], {})
        result_count = result_counts.get((row["college_id"], row["track"]), 0)
        linked_count = row["linked_major_count"]
        major_count = row["major_count"]
        item = {
            **row,
            "track_label": dict(ExamTrack.choices).get(row["track"], row["track"]),
            "unlinked_major_count": max(major_count - linked_count, 0),
            "charter_status": charter.get("status", ""),
            "charter_status_label": charter.get("status_label", "缺章程"),
            "charter_document_id": charter.get("document_id"),
            "result_count": result_count,
            "missing_charter": charter.get("status") != CharterCoverage.Status.FETCHED,
            "missing_results": result_count == 0,
        }
        report_rows.append(item)
    return {
        "year": year,
        "result_year": result_year,
        "track": track,
        "summary": _summary(report_rows),
        "rows": report_rows,
    }


def filter_completeness_rows(rows, gap=""):
    if not gap:
        return rows
    checks = {
        "missing_charter": lambda row: row["missing_charter"],
        "missing_results": lambda row: row["missing_results"],
        "quality_issues": lambda row: row["quality_issue_count"] > 0,
        "unlinked_majors": lambda row: row["unlinked_major_count"] > 0,
    }
    check = checks.get(gap)
    return [row for row in rows if check and check(row)]


def _plan_college_rows(year, track):
    units = AdmissionUnit.objects.filter(batch__year=year, college__verification_status__in=["verified", "needs_review", "pending"])
    if track:
        units = units.filter(batch__track=track)
    return list(
        units.annotate(college_name=F("college__name"), track=F("batch__track"))
        .values("college_id", "college_name", "track")
        .annotate(
            unit_count=Count("id", distinct=True),
            major_count=Count("unit_majors", distinct=True),
            linked_major_count=Count(
                "unit_majors",
                filter=Q(unit_majors__major__isnull=False) | Q(unit_majors__major_category__isnull=False),
                distinct=True,
            ),
            quality_issue_count=Count(
                "unit_majors",
                filter=~Q(unit_majors__quality_status=AdmissionUnitMajor.QualityStatus.OK),
                distinct=True,
            ),
        )
        .order_by("college_name", "track")
    )


def _charter_by_name(year, college_names):
    status_labels = dict(CharterCoverage.Status.choices)
    priorities = {
        CharterCoverage.Status.FETCHED: 0,
        CharterCoverage.Status.DISCOVERED: 1,
        CharterCoverage.Status.NO_INFO: 2,
        CharterCoverage.Status.FAILED: 3,
    }
    rows = (
        CharterCoverage.objects.filter(year=year, school_name__in=college_names)
        .select_related("source_document")
        .order_by("school_name", "status")
    )
    best = {}
    for row in rows:
        current = best.get(row.school_name)
        if current and priorities.get(current["status"], 99) <= priorities.get(row.status, 99):
            continue
        best[row.school_name] = {
            "status": row.status,
            "status_label": status_labels.get(row.status, row.status),
            "document_id": row.source_document_id,
        }
    return best


def _result_counts(result_year, track):
    results = AdmissionResult.objects.filter(year=result_year)
    if track:
        results = results.filter(batch__track=track)
    return {
        (row["college_id"], row["batch__track"]): row["total"]
        for row in results.values("college_id", "batch__track").annotate(total=Count("id"))
    }


def _summary(rows):
    return {
        "college_track_count": len(rows),
        "missing_charter": sum(1 for row in rows if row["missing_charter"]),
        "missing_results": sum(1 for row in rows if row["missing_results"]),
        "quality_issues": sum(1 for row in rows if row["quality_issue_count"] > 0),
        "unlinked_majors": sum(1 for row in rows if row["unlinked_major_count"] > 0),
    }
