from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html

from admissions.models import McpAccessToken, McpTokenRequest
from admissions.models.mcp_access import format_token_prefix, hash_mcp_token

MCP_PUBLIC_ENDPOINT = "https://gaokao.d-gz.com/mcp"


class McpAccessTokenInline(admin.TabularInline):
    model = McpAccessToken
    extra = 0
    can_delete = False
    fields = ["token_prefix", "is_active", "expires_at", "request_count", "last_used_at", "created_at"]
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(McpTokenRequest)
class McpTokenRequestAdmin(admin.ModelAdmin):
    list_display = [
        "applicant_name",
        "email",
        "client_type",
        "status",
        "issued_tokens_summary",
        "created_at",
        "handled_by",
        "handled_at",
    ]
    list_filter = ["status", "client_type", "created_at"]
    search_fields = ["applicant_name", "email", "purpose", "admin_note"]
    readonly_fields = ["request_ip", "user_agent", "created_at", "updated_at"]
    inlines = [McpAccessTokenInline]
    actions = ["approve_and_issue_token", "mark_approved", "mark_rejected"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("tokens")

    @admin.display(description="已发令牌")
    def issued_tokens_summary(self, obj):
        tokens = list(obj.tokens.all())
        if not tokens:
            return "未发放"
        active_count = sum(1 for t in tokens if t.is_active)
        latest = tokens[0]
        return f"{active_count}/{len(tokens)} 启用（{latest.token_prefix}）"

    @admin.action(description="通过并生成专属 Token（页面显示明文）")
    def approve_and_issue_token(self, request, queryset):
        now = timezone.now()
        for req_obj in queryset:
            token_obj, raw_token = McpAccessToken.issue_token(
                label=f"{req_obj.applicant_name} ({req_obj.email})",
                email=req_obj.email,
                request_obj=req_obj,
                created_by=request.user,
                notes=f"由申请 #{req_obj.id} 审批签发",
            )
            req_obj.status = McpTokenRequest.Status.APPROVED
            req_obj.handled_by = request.user
            req_obj.handled_at = now
            req_obj.save(update_fields=["status", "handled_by", "handled_at", "updated_at"])
            self.message_user(
                request,
                format_html(
                    "已为 <strong>{}</strong>（{}）生成专属 Token（明文仅本次显示，请立即复制发送；端点 {}）：<code>{}</code>（标识：{}）",
                    req_obj.applicant_name,
                    req_obj.email,
                    MCP_PUBLIC_ENDPOINT,
                    raw_token,
                    token_obj.token_prefix,
                ),
                level=messages.SUCCESS,
            )

    @admin.action(description="仅标记为已通过/已发放（不生成新 Token）")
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


@admin.register(McpAccessToken)
class McpAccessTokenAdmin(admin.ModelAdmin):
    list_display = [
        "label",
        "email",
        "token_prefix",
        "is_active",
        "expires_at",
        "request_count",
        "last_used_at",
        "created_at",
        "created_by",
    ]
    list_filter = ["is_active", "created_at", "expires_at"]
    search_fields = ["label", "email", "token_prefix", "notes"]
    readonly_fields = [
        "token_prefix",
        "token_hash",
        "request_count",
        "last_used_at",
        "created_by",
        "created_at",
        "updated_at",
    ]
    actions = ["revoke_tokens", "activate_tokens"]

    def get_fields(self, request, obj=None):
        if obj is None:
            return ["label", "email", "request", "is_active", "expires_at", "notes"]
        return [
            "label",
            "email",
            "request",
            "is_active",
            "expires_at",
            "notes",
            "token_prefix",
            "token_hash",
            "request_count",
            "last_used_at",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def save_model(self, request, obj, form, change):
        if not change:
            raw_token = McpAccessToken.generate_raw_token()
            obj.token_prefix = format_token_prefix(raw_token)
            obj.token_hash = hash_mcp_token(raw_token)
            obj.created_by = request.user
            super().save_model(request, obj, form, change)
            self.message_user(
                request,
                format_html(
                    "已签发新 MCP 访问令牌 <strong>{}</strong>（明文仅本次显示，请立即复制；端点 {}）：<code>{}</code>",
                    obj.label,
                    MCP_PUBLIC_ENDPOINT,
                    raw_token,
                ),
                level=messages.SUCCESS,
            )
            return
        super().save_model(request, obj, form, change)

    @admin.action(description="批量停用（立即吊销）")
    def revoke_tokens(self, request, queryset):
        updated = queryset.update(is_active=False)
        self.message_user(request, f"已停用 {updated} 个令牌，吊销已实时生效。", level=messages.WARNING)

    @admin.action(description="批量重新启用")
    def activate_tokens(self, request, queryset):
        updated = queryset.update(is_active=True)
        self.message_user(request, f"已重新启用 {updated} 个令牌。", level=messages.SUCCESS)
