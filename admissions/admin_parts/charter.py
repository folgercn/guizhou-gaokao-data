from django.contrib import admin

from admissions.models import CharterCoverage, CharterFact


@admin.register(CharterCoverage)
class CharterCoverageAdmin(admin.ModelAdmin):
    list_display = ["year", "school_name", "province", "authority", "status", "list_page", "charter_title"]
    list_filter = ["year", "status", "province", "authority"]
    search_fields = ["school_name", "school_id", "charter_title", "detail_url", "charter_url"]
    autocomplete_fields = ["source", "source_document"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(CharterFact)
class CharterFactAdmin(admin.ModelAdmin):
    list_display = ["college", "fact_type", "keyword", "confidence", "needs_review"]
    list_filter = ["fact_type", "needs_review"]
    search_fields = ["college__name", "keyword", "snippet"]
    autocomplete_fields = ["charter", "college", "source_document"]
    readonly_fields = ["snippet_hash", "created_at", "updated_at"]
