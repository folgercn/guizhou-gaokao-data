from django.db import models

from .base import TimeStampedModel
from .college import College
from .document import SourceDocument


class Major(TimeStampedModel):
    class EducationLevel(models.TextChoices):
        UNDERGRADUATE = "undergraduate", "普通本科"
        VOCATIONAL_UNDERGRADUATE = "vocational_undergraduate", "职业本科"
        VOCATIONAL_COLLEGE = "vocational_college", "高职专科"
        SECONDARY_VOCATIONAL = "secondary_vocational", "中职"

    code = models.CharField("专业代码", max_length=20, unique=True)
    name = models.CharField("专业名称", max_length=120)
    education_level = models.CharField("目录层次", max_length=40, choices=EducationLevel.choices, blank=True)
    discipline = models.CharField("学科门类", max_length=80, blank=True)
    category = models.CharField("专业类", max_length=80, blank=True)
    degree_type = models.CharField("授予学位", max_length=80, blank=True)
    study_years = models.CharField("标准学制", max_length=40, blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "国家专业目录"
        verbose_name_plural = "国家专业目录"
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"


class MajorCategory(TimeStampedModel):
    code = models.CharField("专业类代码", max_length=20, unique=True)
    name = models.CharField("专业类名称", max_length=120)
    education_level = models.CharField("目录层次", max_length=40, choices=Major.EducationLevel.choices, blank=True)
    discipline = models.CharField("学科门类/专业大类", max_length=80, blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "国家专业类目录"
        verbose_name_plural = "国家专业类目录"
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"


class CollegeMajor(TimeStampedModel):
    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.CASCADE, related_name="college_majors")
    major = models.ForeignKey(Major, verbose_name="专业", on_delete=models.PROTECT, related_name="college_majors")
    campus = models.CharField("校区", max_length=120, blank=True)
    is_national_first_class = models.BooleanField("国家级一流本科专业点", default=False)
    is_provincial_first_class = models.BooleanField("省级一流本科专业点", default=False)
    subject_evaluation = models.CharField("学科评估", max_length=80, blank=True)
    rank_text = models.CharField("专业排名", max_length=120, blank=True)
    source_url = models.URLField("来源地址", max_length=800, blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "院校开设专业"
        verbose_name_plural = "院校开设专业"
        unique_together = [("college", "major", "campus")]
        ordering = ["college__name", "major__code"]

    def __str__(self):
        return f"{self.college} {self.major.name}"


class CollegeMajorMetric(TimeStampedModel):
    class MetricType(models.TextChoices):
        SATISFACTION = "satisfaction", "专业满意度"
        RECOMMEND_COUNT = "recommend_count", "专业推荐人数"
        RECOMMEND_SCORE = "recommend_score", "专业推荐指数"

    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.CASCADE, related_name="major_metrics")
    metric_type = models.CharField("指标类型", max_length=40, choices=MetricType.choices)
    major_name = models.CharField("专业名称", max_length=160)
    score = models.DecimalField("评分/指数", max_digits=3, decimal_places=1)
    vote_count = models.PositiveIntegerField("投票人数", default=0)
    spec_id = models.CharField("阳光高考专业ID", max_length=40, blank=True)
    has_info = models.BooleanField("有专业详情", default=False)
    source_url = models.URLField("来源地址", max_length=800, blank=True)
    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "院校专业评价指标"
        verbose_name_plural = "院校专业评价指标"
        ordering = ["college__name", "metric_type", "-score", "-vote_count"]
        unique_together = [("college", "metric_type", "major_name", "spec_id")]
        indexes = [models.Index(fields=["metric_type", "major_name"]), models.Index(fields=["score", "vote_count"])]

    def __str__(self):
        return f"{self.college} {self.major_name} {self.get_metric_type_display()} {self.score}"
