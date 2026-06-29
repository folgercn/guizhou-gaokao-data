from django.contrib import admin

from admissions.models import College, CollegeMajor, CollegeRank, CollegeTag, Major


class CollegeTagInline(admin.TabularInline):
    model = CollegeTag
    extra = 0


class CollegeRankInline(admin.TabularInline):
    model = CollegeRank
    extra = 0


@admin.register(College)
class CollegeAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "province", "city", "ownership", "is_985", "is_211", "is_double_first_class", "verification_status"]
    list_filter = ["province", "ownership", "is_985", "is_211", "is_double_first_class", "verification_status"]
    search_fields = ["name", "code", "province", "city", "intro"]
    autocomplete_fields = ["source_document"]
    inlines = [CollegeTagInline, CollegeRankInline]


@admin.register(Major)
class MajorAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "discipline", "category", "degree_type", "study_years"]
    list_filter = ["discipline", "category"]
    search_fields = ["code", "name", "discipline", "category"]


@admin.register(CollegeMajor)
class CollegeMajorAdmin(admin.ModelAdmin):
    list_display = ["college", "major", "campus", "is_national_first_class", "is_provincial_first_class", "subject_evaluation", "rank_text"]
    list_filter = ["is_national_first_class", "is_provincial_first_class", "subject_evaluation"]
    search_fields = ["college__name", "major__name", "major__code", "campus", "rank_text"]
    autocomplete_fields = ["college", "major"]
