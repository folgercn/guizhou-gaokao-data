from django.db import models

from .base import TimeStampedModel
from .document import SourceDocument
from .source import Source


class CharterCoverage(TimeStampedModel):
    class Status(models.TextChoices):
        DISCOVERED = "discovered", "已发现"
        FETCHED = "fetched", "已采集"
        NO_INFO = "no_info", "暂无章程"
        FAILED = "failed", "采集失败"

    source = models.ForeignKey(Source, verbose_name="数据源", on_delete=models.PROTECT)
    year = models.PositiveSmallIntegerField("年份")
    school_name = models.CharField("院校名称", max_length=160)
    school_id = models.CharField("阳光高考学校ID", max_length=40)
    province = models.CharField("所在地", max_length=60, blank=True)
    authority = models.CharField("主管部门", max_length=160, blank=True)
    tags = models.JSONField("院校标签", default=list, blank=True)
    list_page = models.PositiveSmallIntegerField("列表页码", default=1)
    detail_url = models.URLField("章程列表页", max_length=800, blank=True)
    charter_url = models.URLField("章程原文页", max_length=800, blank=True)
    charter_title = models.CharField("章程标题", max_length=240, blank=True)
    status = models.CharField("状态", max_length=20, choices=Status.choices, default=Status.DISCOVERED)
    source_document = models.ForeignKey(SourceDocument, verbose_name="原始文档", on_delete=models.SET_NULL, null=True, blank=True)
    error_message = models.TextField("错误信息", blank=True)
    fact_parsed_at = models.DateTimeField("结构化解析时间", null=True, blank=True)

    class Meta:
        verbose_name = "招生章程覆盖"
        verbose_name_plural = "招生章程覆盖"
        unique_together = [("source", "year", "school_id")]
        ordering = ["year", "school_name"]
        indexes = [models.Index(fields=["year", "status"]), models.Index(fields=["school_name"])]

    def __str__(self):
        return f"{self.year} {self.school_name} {self.get_status_display()}"
