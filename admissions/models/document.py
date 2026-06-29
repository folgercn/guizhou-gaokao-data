from django.db import models

from .base import TimeStampedModel
from .source import Source


class SourceDocument(TimeStampedModel):
    class Status(models.TextChoices):
        FETCHED = "fetched", "已保存原文"
        PARSED = "parsed", "已解析"
        FAILED = "failed", "解析/采集失败"
        MANUAL = "manual", "人工录入"

    source = models.ForeignKey(Source, verbose_name="数据源", on_delete=models.PROTECT, related_name="documents")
    title = models.CharField("文档标题", max_length=240)
    url = models.URLField("原文地址", max_length=800)
    published_date = models.DateField("发布日期", null=True, blank=True)
    fetched_at = models.DateTimeField("采集时间", null=True, blank=True)
    sha256 = models.CharField("SHA256", max_length=64, blank=True, db_index=True)
    content_type = models.CharField("内容类型", max_length=120, blank=True)
    storage_path = models.CharField("本地保存路径", max_length=500, blank=True)
    status = models.CharField("状态", max_length=20, choices=Status.choices, default=Status.FETCHED)
    error_message = models.TextField("错误信息", blank=True)
    metadata = models.JSONField("元信息", default=dict, blank=True)

    class Meta:
        verbose_name = "原始文档"
        verbose_name_plural = "原始文档"
        ordering = ["-fetched_at", "-created_at"]
        indexes = [models.Index(fields=["sha256"]), models.Index(fields=["status"])]

    def __str__(self):
        return self.title
