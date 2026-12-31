from django.contrib import admin
from django.utils import timezone

from admissions.models import McpTokenRequest


@admin.register(McpTokenRequest)
class McpTokenRequestAdmin(admin.ModelAdmin):
    list_display = [
        "applicant_name",
        "email",
        "client_type",
        "status",
        "created_at",
        "handled_by",
        "handled_at",
    ]
    list_filter = ["status", "client_type", "created_at"]
    search_fields = ["applicant_name", "email", "purpose", "admin_note"]
    readonly_fields = ["request_ip", "user_agent", "created_at", "updated_at"]
    actions = ["mark_approved", "mark_rejected"]

    @admin.action(description="批量标记为已通过/已发放")
    def mark_approved(self, request, queryset):
        queryset.update(
            status=McpTokenRequest.Status.APPROVED,
            handled_by=request.user,
            handled_at=timezone.now(),
        )

    @admin.action(description="批量标记为已拒绝")
    def mark_rejected(self, request, queryset):
        queryset.update(
            status=McpTokenRequest.Status.REJECTED,
            handled_by=request.user,
            handled_at=timezone.now(),
        )

    def save_model(self, request, obj, form, change):
        status_changed = change and "status" in form.changed_data
        needs_initial_handler = obj.status != McpTokenRequest.Status.PENDING and obj.handled_by_id is None
        if status_changed or needs_initial_handler:
            obj.handled_by = request.user
            obj.handled_at = timezone.now()
        super().save_model(request, obj, form, change)
