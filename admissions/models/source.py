from django.db import models

from .base import TimeStampedModel


class Source(TimeStampedModel):
    class SourceType(models.TextChoices):
        POLICY = "policy", "官方政策"
        SCORE_SEGMENT = "score_segment", "一分一段"
        ADMISSION_PLAN = "admission_plan", "招生计划"
        ADMISSION_RESULT = "admission_result", "录取结果"
        CHARTER = "charter", "招生章程"
        COLLEGE_PROFILE = "college_profile", "院校资料"
        MAJOR_CATALOG = "major_catalog", "专业目录"
        RANKING = "ranking", "排名/评价"
        OTHER = "other", "其他"

    title = models.CharField("来源名称", max_length=200)
    source_type = models.CharField("来源类型", max_length=40, choices=SourceType.choices)
    publisher = models.CharField("发布机构", max_length=160, blank=True)
    url = models.URLField("来源地址", max_length=800, unique=True)
    parser_key = models.CharField("解析器标识", max_length=80, blank=True)
    interval_hours = models.PositiveIntegerField("采集间隔(小时)", default=24)
    request_timeout_seconds = models.PositiveIntegerField("请求超时(秒)", default=30)
    retry_times = models.PositiveIntegerField("重试次数", default=3)
    concurrent_requests = models.PositiveIntegerField("并发请求数", default=4)
    download_delay_seconds = models.DecimalField("下载间隔(秒)", max_digits=5, decimal_places=2, default=0.40)
    enabled = models.BooleanField("启用采集", default=True)
    last_checked_at = models.DateTimeField("上次采集时间", null=True, blank=True)
    next_check_at = models.DateTimeField("下次采集时间", null=True, blank=True)
    last_status = models.CharField("最近状态", max_length=40, blank=True)
    last_error = models.TextField("最近错误", blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "数据源"
        verbose_name_plural = "数据源"
        ordering = ["source_type", "title"]

    def __str__(self):
        return self.title
