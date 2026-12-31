import hashlib
import secrets

from django.conf import settings
from django.db import models

from .base import TimeStampedModel


def hash_mcp_token(raw_token: str | bytes) -> str:
    data = raw_token if isinstance(raw_token, bytes) else str(raw_token).encode("utf-8", errors="surrogatepass")
    return hashlib.sha256(data).hexdigest()


def format_token_prefix(raw_token: str) -> str:
    if len(raw_token) <= 18:
        return raw_token
    return f"{raw_token[:14]}...{raw_token[-4:]}"


class McpTokenRequest(TimeStampedModel):
    class ClientType(models.TextChoices):
        ANTIGRAVITY = "antigravity", "Antigravity"
        CURSOR = "cursor", "Cursor"
        CLAUDE_DESKTOP = "claude_desktop", "Claude Desktop"
        CHERRY_STUDIO = "cherry_studio", "Cherry Studio"
        CHATWISE = "chatwise", "ChatWise"
        CUSTOM_APP = "custom_app", "自建应用 / 脚本"
        OTHER = "other", "其他"

    class Status(models.TextChoices):
        PENDING = "pending", "待审核"
        APPROVED = "approved", "已通过/已发放"
        REJECTED = "rejected", "已拒绝"

    applicant_name = models.CharField("称呼/姓名", max_length=80)
    email = models.EmailField("联系邮箱", max_length=160, db_index=True)
    client_type = models.CharField(
        "使用客户端",
        max_length=40,
        choices=ClientType.choices,
        default=ClientType.OTHER,
    )
    purpose = models.TextField("使用场景与留言", max_length=1000)
    status = models.CharField(
        "处理状态",
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    admin_note = models.TextField("审批备注", blank=True)
    request_ip = models.GenericIPAddressField("提交IP", null=True, blank=True, db_index=True)
    user_agent = models.CharField("User-Agent", max_length=240, blank=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="处理人",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    handled_at = models.DateTimeField("处理时间", null=True, blank=True)

    class Meta:
        verbose_name = "MCP Token 申请"
        verbose_name_plural = "MCP Token 申请"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["email", "created_at"]),
            models.Index(fields=["request_ip", "created_at"]),
        ]

    def __str__(self):
        return f"{self.applicant_name} ({self.email}) - {self.get_status_display()}"


class McpAccessToken(TimeStampedModel):
    request = models.ForeignKey(
        McpTokenRequest,
        verbose_name="来源申请",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tokens",
    )
    label = models.CharField("持有人/备注名", max_length=120)
    email = models.EmailField("联系邮箱", max_length=160, blank=True, db_index=True)
    token_prefix = models.CharField("Token 标识", max_length=32, db_index=True)
    token_hash = models.CharField("Token 哈希", max_length=64, unique=True)
    is_active = models.BooleanField("启用中", default=True, db_index=True)
    expires_at = models.DateTimeField("过期时间", null=True, blank=True)
    request_count = models.PositiveIntegerField("调用次数", default=0)
    last_used_at = models.DateTimeField("最后使用时间", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="签发人",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "MCP 访问令牌"
        verbose_name_plural = "MCP 访问令牌"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["is_active", "expires_at"]),
        ]

    def __str__(self):
        state = "启用" if self.is_active else "已停用"
        return f"{self.label} [{self.token_prefix}] ({state})"

    @classmethod
    def generate_raw_token(cls) -> str:
        return f"gk_mcp_{secrets.token_urlsafe(32)}"

    @classmethod
    def issue_token(
        cls,
        *,
        label: str,
        email: str = "",
        request_obj: McpTokenRequest | None = None,
        created_by=None,
        expires_at=None,
        notes: str = "",
    ) -> tuple["McpAccessToken", str]:
        raw_token = cls.generate_raw_token()
        instance = cls.objects.create(
            request=request_obj,
            label=label,
            email=email,
            token_prefix=format_token_prefix(raw_token),
            token_hash=hash_mcp_token(raw_token),
            is_active=True,
            expires_at=expires_at,
            created_by=created_by,
            notes=notes,
        )
        return instance, raw_token
