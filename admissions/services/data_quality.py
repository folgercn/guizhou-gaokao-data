from django.db.models import Count, Q

from admissions.models import (
    AdmissionResult,
    AdmissionUnit,
    AdmissionUnitMajor,
    CharterCoverage,
    CharterFact,
    College,
    CollegeMajorMetric,
    CollegeRank,
    CollegeVerificationEvidence,
    EnrollmentPlan,
    Major,
    MajorCategory,
    ScoreSegment,
    Source,
    SourceDocument,
)


def build_data_quality_report():
    report = {
        "counts": _counts(),
        "sources": list(Source.objects.values("source_type").annotate(count=Count("id")).order_by("source_type")),
        "documents": list(SourceDocument.objects.values("source__source_type").annotate(count=Count("id")).order_by("source__source_type")),
        "score_segments": list(ScoreSegment.objects.values("year", "track").annotate(count=Count("id")).order_by("year", "track")),
        "admission_results": list(AdmissionResult.objects.values("year", "batch__track", "batch__batch_name").annotate(count=Count("id")).order_by("year", "batch__track", "batch__batch_name")),
        "rejected_admission_units": _rejected_admission_unit_breakdown(),
        "warnings": [],
    }
    report["warnings"].extend(_warnings(report))
    return report


def format_data_quality_report(report):
    lines = ["数据质量审计"]
    lines.append("核心数量:")
    for key, value in report["counts"].items():
        lines.append(f"- {key}: {value}")
    lines.append("一分一段:")
    for row in report["score_segments"]:
        lines.append(f"- {row['year']} {row['track']}: {row['count']}")
    lines.append("录取/投档结果:")
    for row in report["admission_results"]:
        lines.append(f"- {row['year']} {row['batch__track']} {row['batch__batch_name']}: {row['count']}")
    lines.append("污染招生单元:")
    if report["rejected_admission_units"]:
        for row in report["rejected_admission_units"]:
            lines.append(f"- {row['batch__year']} {row['batch__track']}: {row['count']}")
    else:
        lines.append("- 无")
    lines.append("告警:")
    if report["warnings"]:
        lines.extend(f"- {warning}" for warning in report["warnings"])
    else:
        lines.append("- 无")
    return "\n".join(lines)


def _counts():
    plan_majors_2026 = AdmissionUnitMajor.objects.filter(unit__batch__year=2026)
    return {
        "sources": Source.objects.count(),
        "documents": SourceDocument.objects.count(),
        "colleges": College.objects.count(),
        "college_evidence": CollegeVerificationEvidence.objects.count(),
        "college_ranks": CollegeRank.objects.count(),
        "major_metrics": CollegeMajorMetric.objects.count(),
        "majors": Major.objects.count(),
        "major_categories": MajorCategory.objects.count(),
        "charters": CharterCoverage.objects.count(),
        "charter_facts": CharterFact.objects.count(),
        "plan_majors_2026": plan_majors_2026.count(),
        "plan_majors_linked_to_catalog": plan_majors_2026.filter(Q(major__isnull=False) | Q(major_category__isnull=False)).count(),
        "plan_majors_special_type": plan_majors_2026.exclude(special_type="").count(),
        "plan_majors_quality_ok": plan_majors_2026.filter(quality_status=AdmissionUnitMajor.QualityStatus.OK).count(),
        "plan_majors_quality_issues": plan_majors_2026.exclude(quality_status=AdmissionUnitMajor.QualityStatus.OK).count(),
        "plans_2026": EnrollmentPlan.objects.filter(year=2026).count(),
        "rejected_college_admission_units": AdmissionUnit.objects.filter(college__verification_status="rejected").count(),
        "score_segments": ScoreSegment.objects.count(),
        "admission_results": AdmissionResult.objects.count(),
    }


def _warnings(report):
    warnings = []
    counts = report["counts"]
    if counts["score_segments"] == 0:
        warnings.append("一分一段为空")
    if counts["admission_results"] == 0:
        warnings.append("录取/投档结果为空")
    if counts["plan_majors_2026"] == 0:
        warnings.append("2026 招生计划专业为空")
    if counts["major_metrics"] == 0:
        warnings.append("院校专业评价指标为空")
    if counts["majors"] == 0:
        warnings.append("国家专业目录为空")
    if counts["major_categories"] == 0:
        warnings.append("国家专业类目录为空")
    if counts["rejected_college_admission_units"]:
        warnings.append(f"存在 {counts['rejected_college_admission_units']} 个招生单元关联已废弃院校，需回看原文修复归属")
    if AdmissionResult.objects.filter(unit_major__major_name__contains="一般统考生").exists():
        warnings.append("录取结果专业名疑似混入招考类型：一般统考生")
    if AdmissionResult.objects.filter(unit_major__major_name__regex=r"\d{4}.+一般统考生").exists():
        warnings.append("录取结果专业名疑似串入下一行院校/专业")
    if (
        SourceDocument.objects.filter(source__source_type=Source.SourceType.ADMISSION_PLAN, metadata__admission_plan_text__status="low_quality")
        .exclude(metadata__admission_plan_parse__status="success")
        .exists()
    ):
        warnings.append("存在低质量招生计划 PDF 文本，需 OCR 或寻找可复制版本")
    return warnings


def _rejected_admission_unit_breakdown():
    return list(
        AdmissionUnit.objects.filter(college__verification_status="rejected")
        .values("batch__year", "batch__track")
        .annotate(count=Count("id"))
        .order_by("batch__year", "batch__track")
    )
