from django.db import models

from .admission import AdmissionBatch, AdmissionUnit, AdmissionUnitMajor
from .base import ExamTrack, TimeStampedModel
from .college import College
from .document import SourceDocument


class EnrollmentPlan(TimeStampedModel):
    year = models.PositiveSmallIntegerField("年份")
    batch = models.ForeignKey(AdmissionBatch, verbose_name="招生批次", on_delete=models.PROTECT)
    unit = models.ForeignKey(AdmissionUnit, verbose_name="志愿单位/专业组", on_delete=models.PROTECT)
    unit_major = models.ForeignKey(AdmissionUnitMajor, verbose_name="专业组内专业", on_delete=models.PROTECT, null=True, blank=True)
    plan_count = models.PositiveIntegerField("计划数")
    notes = models.TextField("备注", blank=True)
    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "招生计划"
        verbose_name_plural = "招生计划"
        ordering = ["-year", "batch", "unit"]

    def __str__(self):
        return f"{self.year} {self.unit} 计划{self.plan_count}"


class AdmissionResult(TimeStampedModel):
    year = models.PositiveSmallIntegerField("年份")
    batch = models.ForeignKey(AdmissionBatch, verbose_name="招生批次", on_delete=models.PROTECT)
    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.PROTECT)
    unit = models.ForeignKey(AdmissionUnit, verbose_name="志愿单位/专业组", on_delete=models.PROTECT, null=True, blank=True)
    unit_major = models.ForeignKey(AdmissionUnitMajor, verbose_name="专业组内专业", on_delete=models.PROTECT, null=True, blank=True)
    min_score = models.PositiveSmallIntegerField("最低分", null=True, blank=True)
    min_rank = models.PositiveIntegerField("最低位次", null=True, blank=True)
    avg_score = models.DecimalField("平均分", max_digits=6, decimal_places=1, null=True, blank=True)
    max_score = models.PositiveSmallIntegerField("最高分", null=True, blank=True)
    plan_count = models.PositiveIntegerField("计划数", null=True, blank=True)
    admitted_count = models.PositiveIntegerField("录取数", null=True, blank=True)
    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "录取结果"
        verbose_name_plural = "录取结果"
        ordering = ["-year", "batch", "min_rank"]
        indexes = [models.Index(fields=["year", "min_rank"]), models.Index(fields=["year", "min_score"])]

    def __str__(self):
        return f"{self.year} {self.college} {self.min_score or '-'}分 {self.min_rank or '-'}位"


class ScoreSegment(TimeStampedModel):
    year = models.PositiveSmallIntegerField("年份")
    province = models.CharField("省份", max_length=40, default="贵州")
    track = models.CharField("首选科目", max_length=20, choices=ExamTrack.choices)
    score = models.PositiveSmallIntegerField("分数")
    segment_count = models.PositiveIntegerField("本段人数")
    cumulative_count = models.PositiveIntegerField("累计人数")
    cumulative_ratio = models.DecimalField("累计比例%", max_digits=8, decimal_places=3, null=True, blank=True)
    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "一分一段"
        verbose_name_plural = "一分一段"
        unique_together = [("year", "province", "track", "score")]
        ordering = ["-year", "track", "-score"]
        indexes = [
            models.Index(fields=["year", "track", "score"]),
            models.Index(fields=["year", "track", "cumulative_count"]),
        ]

    def __str__(self):
        return f"{self.year} {self.get_track_display()} {self.score}分 {self.cumulative_count}位"
