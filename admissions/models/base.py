from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        abstract = True


class ExamTrack(models.TextChoices):
    PHYSICS = "physics", "普通类-首选物理"
    HISTORY = "history", "普通类-首选历史"


class VerificationStatus(models.TextChoices):
    PENDING = "pending", "待核验"
    VERIFIED = "verified", "已核验"
    NEEDS_REVIEW = "needs_review", "需复核"
    REJECTED = "rejected", "已废弃"
