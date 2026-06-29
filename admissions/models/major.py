from django.db import models

from .base import TimeStampedModel
from .college import College


class Major(TimeStampedModel):
    code = models.CharField("专业代码", max_length=20, unique=True)
    name = models.CharField("专业名称", max_length=120)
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
