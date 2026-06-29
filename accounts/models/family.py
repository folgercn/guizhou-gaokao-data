from django.conf import settings
from django.db import models

from .base import TimeStampedModel


class Family(TimeStampedModel):
    name = models.CharField("家庭/小组名称", max_length=120)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="创建人",
        on_delete=models.PROTECT,
        related_name="owned_families",
    )
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "家庭空间"
        verbose_name_plural = "家庭空间"
        ordering = ["name"]

    def __str__(self):
        return self.name


class FamilyMembership(TimeStampedModel):
    class Role(models.TextChoices):
        OWNER = "owner", "所有者"
        ADMIN = "admin", "管理员"
        MEMBER = "member", "成员"
        VIEWER = "viewer", "只读"

    family = models.ForeignKey(
        Family,
        verbose_name="家庭空间",
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="用户",
        on_delete=models.CASCADE,
        related_name="family_memberships",
    )
    role = models.CharField("角色", max_length=20, choices=Role.choices, default=Role.MEMBER)
    is_active = models.BooleanField("启用", default=True)

    class Meta:
        verbose_name = "家庭成员"
        verbose_name_plural = "家庭成员"
        unique_together = [("family", "user")]
        ordering = ["family__name", "user__username"]

    def __str__(self):
        return f"{self.family} - {self.user} ({self.get_role_display()})"
