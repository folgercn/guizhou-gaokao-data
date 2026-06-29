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


class CrawlRun(TimeStampedModel):
    class Status(models.TextChoices):
        RUNNING = "running", "运行中"
        SUCCESS = "success", "成功"
        FAILED = "failed", "失败"
        SKIPPED = "skipped", "跳过"

    source = models.ForeignKey(
        Source,
        verbose_name="数据源",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crawl_runs",
    )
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
