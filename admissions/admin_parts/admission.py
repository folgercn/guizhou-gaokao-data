from django.contrib import admin

from admissions.models import (
    AdmissionBatch,
    AdmissionResult,
    AdmissionUnit,
    AdmissionUnitMajor,
    EnrollmentPlan,
    ScoreSegment,
)


class AdmissionUnitMajorInline(admin.TabularInline):
    model = AdmissionUnitMajor
    extra = 0
    autocomplete_fields = ["major", "major_category", "source_document"]
    fields = ["major_code", "major_name", "special_type", "quality_status", "review_status", "major", "major_category", "plan_count", "tuition", "campus", "is_sino_foreign", "is_adjustment_risk", "risk_level"]


@admin.register(AdmissionBatch)
class AdmissionBatchAdmin(admin.ModelAdmin):
    list_display = ["year", "province", "category", "track", "batch_name", "volunteer_unit_type"]
    list_filter = ["year", "province", "track", "category"]
    search_fields = ["batch_name", "admission_mode", "source_url"]


@admin.register(AdmissionUnit)
class AdmissionUnitAdmin(admin.ModelAdmin):
    list_display = ["college", "batch", "group_code", "group_name", "subject_requirement", "has_adjustment", "is_sino_foreign"]
    list_filter = ["batch__year", "batch__track", "has_adjustment", "is_sino_foreign"]
    search_fields = ["college__name", "group_code", "group_name", "subject_requirement", "adjustment_scope", "cooperation_notes"]
    autocomplete_fields = ["college", "batch", "source_document"]
    inlines = [AdmissionUnitMajorInline]


@admin.register(AdmissionUnitMajor)
class AdmissionUnitMajorAdmin(admin.ModelAdmin):
    list_display = ["unit", "major_code", "major_name", "special_type", "quality_status", "review_status", "reviewed_by", "major", "major_category", "plan_count", "tuition", "campus", "is_sino_foreign", "is_adjustment_risk", "risk_level"]
    list_filter = ["special_type", "quality_status", "review_status", "risk_level", "is_sino_foreign", "is_adjustment_risk", "unit__batch__year", "unit__batch__track", "major_category__education_level"]
    search_fields = ["unit__college__name", "unit__group_code", "major_code", "major_name", "campus", "cooperation_notes", "risk_note", "review_note"]
    autocomplete_fields = ["unit", "major", "major_category", "source_document", "reviewed_by"]


@admin.register(EnrollmentPlan)
class EnrollmentPlanAdmin(admin.ModelAdmin):
    list_display = ["year", "batch", "unit", "unit_major", "plan_count"]
    list_filter = ["year", "batch__track", "batch__batch_name"]
    search_fields = ["unit__college__name", "unit__group_code", "unit_major__major_name", "notes"]
    autocomplete_fields = ["batch", "unit", "unit_major", "source_document"]


@admin.register(AdmissionResult)
class AdmissionResultAdmin(admin.ModelAdmin):
    list_display = ["year", "batch", "college", "unit", "unit_major", "min_score", "min_rank"]
    list_filter = ["year", "batch__track", "batch__batch_name"]
    search_fields = ["college__name", "unit__group_code", "unit_major__major_name", "notes"]
    autocomplete_fields = ["batch", "college", "unit", "unit_major", "source_document"]


@admin.register(ScoreSegment)
class ScoreSegmentAdmin(admin.ModelAdmin):
    list_display = ["year", "province", "track", "score", "segment_count", "cumulative_count", "cumulative_ratio"]
    list_filter = ["year", "province", "track"]
    search_fields = ["score", "cumulative_count"]
    autocomplete_fields = ["source_document"]
