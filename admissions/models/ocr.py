from django.db import models

from .base import TimeStampedModel
from .document import SourceDocument


class AdmissionPlanOcrRow(TimeStampedModel):
    class RowType(models.TextChoices):
        BATCH = "batch", "批次"
        COLLEGE = "college", "院校"
        MAJOR = "major", "专业"
        NOTE = "note", "备注"
        UNKNOWN = "unknown", "未识别"

    class ReviewStatus(models.TextChoices):
        OK = "ok", "通过"
        OCR_SUSPECT = "ocr_suspect", "OCR 疑似"
        UNLINKED = "unlinked", "未关联"
        MANUAL_REVIEW = "manual_review", "人工复核"
        IGNORED = "ignored", "忽略"

    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.CASCADE, related_name="admission_plan_ocr_rows")
    parser_version = models.CharField("解析器版本", max_length=80, default="ppocr_v5_bbox_v1")
    page_no = models.PositiveIntegerField("页码")
    row_order = models.PositiveIntegerField("页内顺序", default=0)
    row_type = models.CharField("行类型", max_length=20, choices=RowType.choices, default=RowType.UNKNOWN)
    raw_line_text = models.TextField("OCR 原始行")
    source_bbox = models.JSONField("原文坐标", default=list, blank=True)
    confidence = models.DecimalField("置信度", max_digits=6, decimal_places=4, null=True, blank=True)

    year = models.PositiveSmallIntegerField("年份", default=2026)
    track = models.CharField("首选科目", max_length=20, blank=True)
    batch_name = models.CharField("批次", max_length=120, blank=True)
    college_code = models.CharField("院校/专业组代码", max_length=60, blank=True)
    college_name = models.CharField("院校名称", max_length=160, blank=True)
    major_code = models.CharField("专业代码", max_length=60, blank=True)
    major_name = models.CharField("专业名称", max_length=160, blank=True)
    subject_requirement = models.CharField("再选科目", max_length=200, blank=True)
    plan_count = models.PositiveIntegerField("计划人数", null=True, blank=True)
    language_limit = models.CharField("语种", max_length=200, blank=True)
    study_years = models.CharField("学制", max_length=40, blank=True)
    tuition = models.PositiveIntegerField("学费", null=True, blank=True)
    campus = models.CharField("校区", max_length=120, blank=True)
    notes = models.TextField("备注", blank=True)
    tags = models.JSONField("标签", default=list, blank=True)

    review_status = models.CharField("复核状态", max_length=20, choices=ReviewStatus.choices, default=ReviewStatus.OK)
    issue_reason = models.CharField("问题原因", max_length=120, blank=True)
    reviewed = models.BooleanField("已人工复核", default=False)

    class Meta:
        verbose_name = "招生计划 OCR 暂存行"
        verbose_name_plural = "招生计划 OCR 暂存行"
        ordering = ["source_document_id", "page_no", "row_order", "id"]
        unique_together = [("source_document", "parser_version", "page_no", "row_order")]
        indexes = [
            models.Index(fields=["source_document", "page_no"]),
            models.Index(fields=["review_status"]),
            models.Index(fields=["major_code", "major_name"]),
        ]

    def __str__(self):
        return f"{self.source_document_id} P{self.page_no} {self.raw_line_text[:40]}"
