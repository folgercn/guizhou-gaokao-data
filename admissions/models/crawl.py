from django.db import models

from .base import TimeStampedModel
from .source import Source


class CrawlRun(TimeStampedModel):
    class Status(models.TextChoices):
        RUNNING = "running", "运行中"
        SUCCESS = "success", "成功"
        FAILED = "failed", "失败"
        SKIPPED = "skipped", "跳过"

    source = models.ForeignKey(Source, verbose_name="数据源", on_delete=models.SET_NULL, null=True, blank=True, related_name="crawl_runs")
    started_at = models.DateTimeField("开始时间")
    finished_at = models.DateTimeField("结束时间", null=True, blank=True)
    status = models.CharField("状态", max_length=20, choices=Status.choices, default=Status.RUNNING)
    documents_found = models.PositiveIntegerField("发现文档数", default=0)
    documents_created = models.PositiveIntegerField("新增文档数", default=0)
    error_message = models.TextField("错误信息", blank=True)
    log_text = models.TextField("日志", blank=True)

    class Meta:
        verbose_name = "采集日志"
        verbose_name_plural = "采集日志"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.source or '全部'} {self.started_at:%Y-%m-%d %H:%M} {self.get_status_display()}"
