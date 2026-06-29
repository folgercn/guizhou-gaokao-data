from django.conf import settings
from django.db import models

from .admission import AdmissionUnit, AdmissionUnitMajor
from .base import ExamTrack, TimeStampedModel
from .college import College


class VolunteerPlan(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        REVIEWING = "reviewing", "复核中"
        FINAL = "final", "最终版"
        ARCHIVED = "archived", "归档"

    family = models.ForeignKey("accounts.Family", verbose_name="家庭空间", on_delete=models.CASCADE, related_name="volunteer_plans")
    student = models.ForeignKey("accounts.StudentProfile", verbose_name="学生", on_delete=models.CASCADE, related_name="volunteer_plans")
    title = models.CharField("方案名称", max_length=160)
    year = models.PositiveSmallIntegerField("年份", default=2027)
    track = models.CharField("首选科目", max_length=20, choices=ExamTrack.choices)
    target_score = models.PositiveSmallIntegerField("参考分", null=True, blank=True)
    target_rank = models.PositiveIntegerField("参考位次", null=True, blank=True)
    status = models.CharField("状态", max_length=20, choices=Status.choices, default=Status.DRAFT)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "志愿方案"
        verbose_name_plural = "志愿方案"
        ordering = ["-year", "family__name", "student__name", "title"]

    def __str__(self):
        return f"{self.student} {self.title}"


class VolunteerChoice(TimeStampedModel):
    class Strategy(models.TextChoices):
        RUSH = "rush", "冲刺"
        STEADY = "steady", "稳妥"
        SAFE = "safe", "保底"
        RISK = "risk", "风险"

    plan = models.ForeignKey(VolunteerPlan, verbose_name="志愿方案", on_delete=models.CASCADE, related_name="choices")
    order = models.PositiveSmallIntegerField("顺序")
    unit = models.ForeignKey(AdmissionUnit, verbose_name="志愿单位/专业组", on_delete=models.PROTECT)
    strategy = models.CharField("梯度", max_length=20, choices=Strategy.choices)
    obey_adjustment = models.BooleanField("服从专业调剂", default=True)
    preferred_major_names = models.TextField("想读专业", blank=True)
    rejected_major_names = models.TextField("不能接受的组内专业", blank=True)
    risk_summary = models.TextField("风险摘要", blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "志愿项"
        verbose_name_plural = "志愿项"
        unique_together = [("plan", "order")]
        ordering = ["plan", "order"]

    def __str__(self):
        return f"{self.plan} 第{self.order}志愿 {self.unit}"


class RiskNote(TimeStampedModel):
    class Level(models.TextChoices):
        LOW = "low", "低"
        MEDIUM = "medium", "中"
        HIGH = "high", "高"
        BLOCKER = "blocker", "不可接受"

    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.CASCADE, null=True, blank=True)
    unit = models.ForeignKey(AdmissionUnit, verbose_name="专业组", on_delete=models.CASCADE, null=True, blank=True)
    unit_major = models.ForeignKey(AdmissionUnitMajor, verbose_name="专业", on_delete=models.CASCADE, null=True, blank=True)
    volunteer_choice = models.ForeignKey(VolunteerChoice, verbose_name="志愿项", on_delete=models.CASCADE, null=True, blank=True)
    category = models.CharField("风险类别", max_length=80)
    level = models.CharField("风险等级", max_length=20, choices=Level.choices, default=Level.MEDIUM)
    title = models.CharField("标题", max_length=160)
    detail = models.TextField("说明")
    source_url = models.URLField("来源地址", max_length=800, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="核验人", on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = "风险备注"
        verbose_name_plural = "风险备注"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_level_display()} {self.title}"
