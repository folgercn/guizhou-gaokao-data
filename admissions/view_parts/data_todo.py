from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import reverse

from admissions.models import AdmissionUnitMajor, CharterCoverage, VerificationStatus
from admissions.services.data_todo import build_data_todo_summary


@login_required
def data_todo(request):
    year = int(request.GET.get("year") or 2026)
    result_year = int(request.GET.get("result_year") or 2025)
    summary = build_data_todo_summary(year=year, result_year=result_year)
    return render(
        request,
        "admissions/data_todo.html",
        {
            "summary": summary,
            "tasks": _tasks(summary),
            "year": year,
            "result_year": result_year,
        },
    )


def _tasks(summary):
    year = summary["year"]
    result_year = summary["result_year"]
    return [
        {
            "title": "补章程缺口",
            "count": summary["completeness"]["missing_charter"],
            "status": "待补来源",
            "url": f"{reverse('data_completeness')}?year={year}&result_year={result_year}&gap=missing_charter",
        },
        {
            "title": "补录取结果缺口",
            "count": summary["completeness"]["missing_results"],
            "status": "待补投档/录取数据",
            "url": f"{reverse('data_completeness')}?year={year}&result_year={result_year}&gap=missing_results",
        },
        {
            "title": "复核 OCR 疑似专业",
            "count": summary["plan_pending"].get(AdmissionUnitMajor.QualityStatus.OCR_SUSPECT, 0),
            "status": "待对照原文",
            "url": f"{reverse('plan_major_list')}?year={year}&quality_status=ocr_suspect&review_status=pending",
        },
        {
            "title": "复核未关联专业目录",
            "count": summary["plan_pending"].get(AdmissionUnitMajor.QualityStatus.UNLINKED, 0),
            "status": "待匹配目录",
            "url": f"{reverse('plan_major_list')}?year={year}&quality_status=unlinked&review_status=pending",
        },
        {
            "title": "复核人工标记专业",
            "count": summary["plan_pending"].get(AdmissionUnitMajor.QualityStatus.MANUAL_REVIEW, 0),
            "status": "待人工确认",
            "url": f"{reverse('plan_major_list')}?year={year}&quality_status=manual_review&review_status=pending",
        },
        {
            "title": "院校证据源不足",
            "count": summary["college_issues"]["by_status"].get(VerificationStatus.PENDING, 0),
            "status": "待补第二证据源",
            "url": f"{reverse('college_verification_issue_list')}?status=pending",
        },
        {
            "title": "院校字段冲突",
            "count": summary["college_issues"]["by_status"].get(VerificationStatus.NEEDS_REVIEW, 0),
            "status": "待定准字段",
            "url": f"{reverse('college_verification_issue_list')}?status=needs_review",
        },
        {
            "title": "暂无章程院校",
            "count": summary["unresolved_no_info_charters"],
            "status": "后续复查",
            "url": f"{reverse('charter_list')}?status=no_info",
        },
        {
            "title": "分校区引用主校章程",
            "count": summary["referenced_no_info_charters"],
            "status": "已单独归类",
            "url": f"{reverse('charter_list')}?status=no_info&q=引用主校章程",
        },
    ]
