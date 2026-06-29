from django.contrib import admin

from .models import Family, FamilyMembership, StudentPreference, StudentProfile


class FamilyMembershipInline(admin.TabularInline):
    model = FamilyMembership
    extra = 1
    autocomplete_fields = ["user"]


@admin.register(Family)
class FamilyAdmin(admin.ModelAdmin):
    list_display = ["name", "owner", "created_at"]
    search_fields = ["name", "owner__username", "owner__first_name", "owner__last_name"]
    autocomplete_fields = ["owner"]
    inlines = [FamilyMembershipInline]


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ["name", "family", "exam_year", "track", "estimated_score", "estimated_rank", "actual_score", "actual_rank"]
    list_filter = ["exam_year", "track", "province"]
    search_fields = ["name", "family__name", "selected_subjects"]
    autocomplete_fields = ["family"]


@admin.register(StudentPreference)
class StudentPreferenceAdmin(admin.ModelAdmin):
    list_display = ["student", "max_tuition", "accept_private_college", "accept_high_fee_program", "obey_adjustment_default"]
    list_filter = ["accept_private_college", "accept_high_fee_program", "accept_remote_campus", "obey_adjustment_default"]
    search_fields = ["student__name", "preferred_regions", "preferred_majors", "rejected_majors"]
    autocomplete_fields = ["student"]
