from django.contrib import admin

from admissions.models import CharterCoverage


@admin.register(CharterCoverage)
class CharterCoverageAdmin(admin.ModelAdmin):
    list_display = ["year", "school_name", "province", "authority", "status", "list_page", "charter_title"]
    list_filter = ["year", "status", "province", "authority"]
    search_fields = ["school_name", "school_id", "charter_title", "detail_url", "charter_url"]
    autocomplete_fields = ["source", "source_document"]
    readonly_fields = ["created_at", "updated_at"]
