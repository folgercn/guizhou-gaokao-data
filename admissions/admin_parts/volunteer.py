from django.contrib import admin

from admissions.models import RiskNote, VolunteerChoice, VolunteerPlan


class VolunteerChoiceInline(admin.TabularInline):
    model = VolunteerChoice
    extra = 0
    autocomplete_fields = ["unit"]


@admin.register(VolunteerPlan)
class VolunteerPlanAdmin(admin.ModelAdmin):
    list_display = ["title", "family", "student", "year", "track", "target_score", "target_rank", "status"]
    list_filter = ["year", "track", "status"]
    search_fields = ["title", "family__name", "student__name", "notes"]
    autocomplete_fields = ["family", "student"]
    inlines = [VolunteerChoiceInline]


@admin.register(VolunteerChoice)
class VolunteerChoiceAdmin(admin.ModelAdmin):
    list_display = ["plan", "order", "unit", "strategy", "obey_adjustment"]
    list_filter = ["strategy", "obey_adjustment", "plan__year", "plan__track"]
    search_fields = ["plan__title", "unit__college__name", "preferred_major_names", "risk_summary"]
    autocomplete_fields = ["plan", "unit"]


@admin.register(RiskNote)
class RiskNoteAdmin(admin.ModelAdmin):
    list_display = ["title", "category", "level", "college", "unit", "unit_major", "verified_by", "created_at"]
    list_filter = ["level", "category"]
    search_fields = ["title", "detail", "college__name", "unit__group_code", "unit_major__major_name"]
    autocomplete_fields = ["college", "unit", "unit_major", "volunteer_choice", "verified_by"]
