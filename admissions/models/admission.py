from django.conf import settings
from django.db import models

from .base import ExamTrack, TimeStampedModel
from .college import College
from .document import SourceDocument
from .major import Major, MajorCategory


class AdmissionBatch(TimeStampedModel):
    year = models.PositiveSmallIntegerField("年份", default=2027)
    province = models.CharField("省份", max_length=40, default="贵州")
    category = models.CharField("招生类别", max_length=40, default="普通类")
    track = models.CharField("首选科目", max_length=20, choices=ExamTrack.choices)
    batch_name = models.CharField("批次", max_length=120)
    admission_mode = models.CharField("投档模式", max_length=120, blank=True)
    volunteer_unit_type = models.CharField("志愿单位类型", max_length=120, default="院校专业组")
    source_url = models.URLField("来源地址", max_length=800, blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "招生批次"
        verbose_name_plural = "招生批次"
        unique_together = [("year", "province", "category", "track", "batch_name")]
        ordering = ["-year", "track", "batch_name"]

    def __str__(self):
        return f"{self.year} {self.province} {self.get_track_display()} {self.batch_name}"


class AdmissionUnit(TimeStampedModel):
    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.PROTECT, related_name="admission_units")
    batch = models.ForeignKey(AdmissionBatch, verbose_name="招生批次", on_delete=models.PROTECT, related_name="units")
    group_code = models.CharField("专业组代码", max_length=60)
    group_name = models.CharField("专业组名称", max_length=160, blank=True)
    subject_requirement = models.CharField("选科要求", max_length=200, blank=True)
    adjustment_scope = models.CharField("调剂范围", max_length=240, blank=True)
    has_adjustment = models.BooleanField("存在专业调剂", default=True)
    is_sino_foreign = models.BooleanField("中外合作/联合培养专业组", default=False)
    cooperation_notes = models.CharField("合作办学说明", max_length=240, blank=True)
    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "志愿单位/院校专业组"
        verbose_name_plural = "志愿单位/院校专业组"
        unique_together = [("batch", "college", "group_code")]
        ordering = ["batch", "college__name", "group_code"]

    def __str__(self):
        name = self.group_name or self.group_code
        return f"{self.batch.year} {self.college} {name}"


class AdmissionUnitMajor(TimeStampedModel):
    class SpecialType(models.TextChoices):
        NONE = "", "普通专业"
        PREPARATORY = "preparatory", "预科"
        EXPERIMENTAL_CLASS = "experimental_class", "试验班/实验班"
        MILITARY_POLICE = "military_police", "军警特殊方向"
        ART = "art", "艺术类"
        MANUAL_REVIEW = "manual_review", "待人工复核"

    class QualityStatus(models.TextChoices):
        OK = "ok", "正常"
        OCR_SUSPECT = "ocr_suspect", "疑似 OCR 噪声"
        UNLINKED = "unlinked", "未关联目录"
        MANUAL_REVIEW = "manual_review", "需人工复核"

    class RiskLevel(models.TextChoices):
        LOW = "low", "低"
        MEDIUM = "medium", "中"
        HIGH = "high", "高"
        UNKNOWN = "unknown", "未知"

    class ReviewStatus(models.TextChoices):
        PENDING = "pending", "待复核"
        CONFIRMED = "confirmed", "已确认"
        FIXED = "fixed", "已修正"
        IGNORED = "ignored", "忽略"

    unit = models.ForeignKey(AdmissionUnit, verbose_name="志愿单位/专业组", on_delete=models.CASCADE, related_name="unit_majors")
    major = models.ForeignKey(Major, verbose_name="专业目录", on_delete=models.SET_NULL, null=True, blank=True)
    major_category = models.ForeignKey(MajorCategory, verbose_name="专业类目录", on_delete=models.SET_NULL, null=True, blank=True)
    major_code = models.CharField("招生专业代码", max_length=60)
    major_name = models.CharField("招生专业名称", max_length=160)
    special_type = models.CharField("特殊类型", max_length=40, choices=SpecialType.choices, blank=True)
    quality_status = models.CharField("质量状态", max_length=40, choices=QualityStatus.choices, default=QualityStatus.OK)
    plan_count = models.PositiveIntegerField("计划数", null=True, blank=True)
    tuition = models.PositiveIntegerField("学费/年", null=True, blank=True)
    study_years = models.CharField("学制", max_length=40, blank=True)
    campus = models.CharField("校区", max_length=120, blank=True)
    subject_requirement = models.CharField("专业选科要求", max_length=200, blank=True)
    body_limit = models.CharField("体检限制", max_length=240, blank=True)
    language_limit = models.CharField("语种限制", max_length=200, blank=True)
    single_subject_limit = models.CharField("单科限制", max_length=200, blank=True)
    is_sino_foreign = models.BooleanField("中外合作/联合培养专业", default=False)
    cooperation_notes = models.CharField("合作办学说明", max_length=240, blank=True)
    is_adjustment_risk = models.BooleanField("调剂风险专业", default=False)
    risk_level = models.CharField("风险等级", max_length=20, choices=RiskLevel.choices, default=RiskLevel.UNKNOWN)
    risk_note = models.TextField("风险备注", blank=True)
    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.SET_NULL, null=True, blank=True)
    review_status = models.CharField("复核状态", max_length=20, choices=ReviewStatus.choices, default=ReviewStatus.PENDING)
    review_note = models.TextField("复核备注", blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="复核人", on_delete=models.SET_NULL, null=True, blank=True)
    reviewed_at = models.DateTimeField("复核时间", null=True, blank=True)

    class Meta:
        verbose_name = "专业组内专业"
        verbose_name_plural = "专业组内专业"
        unique_together = [("unit", "major_code", "major_name")]
        ordering = ["unit", "major_code"]

    def __str__(self):
        return f"{self.unit} {self.major_name}"
