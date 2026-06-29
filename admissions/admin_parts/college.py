from django.contrib import admin

from admissions.models import College, CollegeMajor, CollegeMajorMetric, CollegeRank, CollegeTag, CollegeVerificationEvidence, Major, MajorCategory


class CollegeTagInline(admin.TabularInline):
    model = CollegeTag
    extra = 0


class CollegeRankInline(admin.TabularInline):
    model = CollegeRank
    extra = 0


class CollegeVerificationEvidenceInline(admin.TabularInline):
    model = CollegeVerificationEvidence
    extra = 0
    fields = ["field_name", "field_value", "source_kind", "source_title", "source_url", "is_manual_confirmed"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(College)
class CollegeAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "code",
        "province",
        "city",
        "ownership",
        "is_985",
        "is_211",
        "is_double_first_class",
        "verification_status",
    ]
    list_filter = ["province", "ownership", "is_985", "is_211", "is_double_first_class", "verification_status"]
    search_fields = ["name", "code", "province", "city", "intro"]
    autocomplete_fields = ["source_document"]
    inlines = [CollegeVerificationEvidenceInline, CollegeTagInline, CollegeRankInline]


@admin.register(CollegeVerificationEvidence)
class CollegeVerificationEvidenceAdmin(admin.ModelAdmin):
    list_display = ["college", "field_name", "field_value", "source_kind", "source_title", "is_manual_confirmed"]
    list_filter = ["field_name", "source_kind", "is_manual_confirmed"]
    search_fields = ["college__name", "field_value", "source_title", "source_url", "notes"]
    autocomplete_fields = ["college", "source_document"]


@admin.register(Major)
class MajorAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "education_level", "discipline", "category", "degree_type", "study_years"]
    list_filter = ["education_level", "discipline", "category"]
    search_fields = ["code", "name", "discipline", "category"]


@admin.register(MajorCategory)
class MajorCategoryAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "education_level", "discipline"]
    list_filter = ["education_level", "discipline"]
    search_fields = ["code", "name", "discipline"]


@admin.register(CollegeMajor)
class CollegeMajorAdmin(admin.ModelAdmin):
    list_display = ["college", "major", "campus", "is_national_first_class", "is_provincial_first_class", "subject_evaluation", "rank_text"]
    list_filter = ["is_national_first_class", "is_provincial_first_class", "subject_evaluation"]
    search_fields = ["college__name", "major__name", "major__code", "campus", "rank_text"]
    autocomplete_fields = ["college", "major"]


@admin.register(CollegeMajorMetric)
class CollegeMajorMetricAdmin(admin.ModelAdmin):
    list_display = ["college", "major_name", "metric_type", "score", "vote_count", "has_info"]
    list_filter = ["metric_type", "has_info"]
    search_fields = ["college__name", "major_name", "spec_id"]
    autocomplete_fields = ["college", "source_document"]
