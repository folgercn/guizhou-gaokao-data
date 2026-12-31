from django.conf import settings
from django.db import models

from .base import TimeStampedModel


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
