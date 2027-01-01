from django.urls import path

from . import views
from .view_parts.admission_result import admission_result_list
from .view_parts.charter_fact import charter_fact_list
from .view_parts.college_verification import college_verification_issue_list
from .view_parts.data_completeness import data_completeness
from .view_parts.data_todo import data_todo
from .view_parts.disclaimer import disclaimer_page
from .view_parts.enrollment_plan import enrollment_plan_list
from .view_parts.major_catalog import major_catalog_list
from .view_parts.mcp_guide import mcp_guide
from .view_parts.ppocr_review import ppocr_plan_page_image, ppocr_plan_review
from .view_parts.score_segment import score_segment_list
from .view_parts.student_home import student_home

urlpatterns = [
    path("", student_home, name="home"),
    path("ops/", views.dashboard, name="dashboard"),
    path("data-todo/", data_todo, name="data_todo"),
    path("completeness/", data_completeness, name="data_completeness"),
    path("enrollment-plans/", enrollment_plan_list, name="enrollment_plan_list"),
    path("majors/", major_catalog_list, name="major_catalog_list"),
    path("admission-results/", admission_result_list, name="admission_result_list"),
    path("score-segments/", score_segment_list, name="score_segment_list"),
    path("sources/", views.source_list, name="source_list"),
    path("plan-majors/", views.plan_major_list, name="plan_major_list"),
    path("ppocr-plan/", ppocr_plan_review, name="ppocr_plan_review"),
    path("ppocr-plan/documents/<int:document_id>/pages/<int:page_no>.png", ppocr_plan_page_image, name="ppocr_plan_page_image"),
    path("plan-majors/<int:major_id>/", views.plan_major_detail, name="plan_major_detail"),
    path("admission-units/rejected/", views.rejected_admission_unit_list, name="rejected_admission_unit_list"),
    path("colleges/", views.college_list, name="college_list"),
    path("colleges/verification-issues/", college_verification_issue_list, name="college_verification_issue_list"),
    path("colleges/<int:college_id>/", views.college_detail, name="college_detail"),
    path("documents/", views.document_list, name="document_list"),
    path("documents/<int:document_id>/", views.document_detail, name="document_detail"),
    path("documents/<int:document_id>/raw/", views.document_raw, name="document_raw"),
    path("charters/", views.charter_list, name="charter_list"),
    path("charter-facts/", charter_fact_list, name="charter_fact_list"),
    path("logs/", views.crawl_logs, name="crawl_logs"),
    path("mcp-guide/", mcp_guide, name="mcp_guide"),
    path("disclaimer/", disclaimer_page, name="disclaimer"),
]
