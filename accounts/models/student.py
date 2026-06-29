from django.db import models

from .base import TimeStampedModel
from .family import Family


class StudentProfile(TimeStampedModel):
    class Track(models.TextChoices):
        PHYSICS = "physics", "普通类-首选物理"
        HISTORY = "history", "普通类-首选历史"

    family = models.ForeignKey(
        Family,
        verbose_name="家庭空间",
        on_delete=models.CASCADE,
        related_name="students",
    )
    name = models.CharField("学生姓名", max_length=80)
    exam_year = models.PositiveSmallIntegerField("高考年份", default=2027)
    province = models.CharField("省份", max_length=40, default="贵州")
    track = models.CharField("类别", max_length=20, choices=Track.choices, default=Track.PHYSICS)
    estimated_score = models.PositiveSmallIntegerField("预估分", null=True, blank=True)
    estimated_rank = models.PositiveIntegerField("预估位次", null=True, blank=True)
    actual_score = models.PositiveSmallIntegerField("高考分", null=True, blank=True)
    actual_rank = models.PositiveIntegerField("高考位次", null=True, blank=True)
    selected_subjects = models.CharField("再选科目", max_length=120, blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "学生档案"
        verbose_name_plural = "学生档案"
        ordering = ["exam_year", "family__name", "name"]

    def __str__(self):
        return f"{self.name} {self.exam_year} {self.get_track_display()}"


class StudentPreference(TimeStampedModel):
    student = models.OneToOneField(
        StudentProfile,
        verbose_name="学生",
        on_delete=models.CASCADE,
        related_name="preference",
    )
    preferred_regions = models.TextField("偏好地区", blank=True)
    rejected_regions = models.TextField("排除地区", blank=True)
    preferred_majors = models.TextField("偏好专业", blank=True)
    rejected_majors = models.TextField("排除专业", blank=True)
    max_tuition = models.PositiveIntegerField("最高可接受学费/年", null=True, blank=True)
    accept_private_college = models.BooleanField("接受民办/独立学院", default=False)
    accept_high_fee_program = models.BooleanField("接受高收费/中外合作", default=False)
    accept_remote_campus = models.BooleanField("接受异地校区", default=True)
    obey_adjustment_default = models.BooleanField("默认服从专业调剂", default=True)
    notes = models.TextField("其他偏好", blank=True)

    class Meta:
        verbose_name = "学生偏好"
        verbose_name_plural = "学生偏好"

    def __str__(self):
        return f"{self.student} 偏好"
