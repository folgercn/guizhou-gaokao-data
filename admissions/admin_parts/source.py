from django.contrib import admin

from admissions.models import CrawlRun, Source, SourceDocument


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = [
        "title",
        "source_type",
        "publisher",
        "enabled",
        "interval_hours",
        "concurrent_requests",
        "request_timeout_seconds",
        "retry_times",
        "last_status",
    ]
    list_filter = ["source_type", "enabled", "publisher"]
    search_fields = ["title", "publisher", "url", "parser_key"]


@admin.register(SourceDocument)
class SourceDocumentAdmin(admin.ModelAdmin):
    list_display = ["title", "source", "status", "published_date", "fetched_at", "sha256"]
    list_filter = ["status", "source__source_type", "published_date"]
    search_fields = ["title", "url", "sha256", "storage_path"]
    autocomplete_fields = ["source"]
    readonly_fields = ["sha256", "fetched_at", "storage_path", "metadata"]


@admin.register(CrawlRun)
class CrawlRunAdmin(admin.ModelAdmin):
    list_display = ["source", "status", "started_at", "finished_at", "documents_found", "documents_created"]
    list_filter = ["status", "source__source_type"]
    search_fields = ["source__title", "error_message", "log_text"]
    autocomplete_fields = ["source"]
    readonly_fields = ["started_at", "finished_at", "log_text", "error_message"]
