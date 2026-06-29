import hashlib

from django.db import models

from .base import TimeStampedModel
from .charter import CharterCoverage
from .college import College
from .document import SourceDocument


class CharterFact(TimeStampedModel):
    class FactType(models.TextChoices):
        ADJUSTMENT = "adjustment", "专业调剂"
        BODY_LIMIT = "body_limit", "体检限制"
        LANGUAGE_LIMIT = "language_limit", "语种限制"
        SINGLE_SUBJECT_LIMIT = "single_subject_limit", "单科限制"
        TUITION = "tuition", "学费"
        CAMPUS = "campus", "校区"
        TRANSFER_MAJOR = "transfer_major", "转专业"
        SINO_FOREIGN = "sino_foreign", "中外合作"
        ADMISSION_RULE = "admission_rule", "录取规则"
        OTHER = "other", "其他"

    charter = models.ForeignKey(CharterCoverage, verbose_name="招生章程覆盖", on_delete=models.CASCADE, related_name="facts")
    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.CASCADE, related_name="charter_facts")
    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.CASCADE, related_name="charter_facts")
    fact_type = models.CharField("事实类型", max_length=40, choices=FactType.choices)
    keyword = models.CharField("命中关键词", max_length=80)
    snippet = models.TextField("原文片段")
    snippet_hash = models.CharField("片段哈希", max_length=64, default="", editable=False)
    confidence = models.DecimalField("置信度", max_digits=4, decimal_places=2, default=0.70)
    needs_review = models.BooleanField("需人工复核", default=True)

    class Meta:
        verbose_name = "章程结构化事实"
        verbose_name_plural = "章程结构化事实"
        ordering = ["college__name", "fact_type", "keyword"]
        unique_together = [("source_document", "fact_type", "keyword", "snippet_hash")]
        indexes = [models.Index(fields=["fact_type"]), models.Index(fields=["keyword"])]

    def __str__(self):
        return f"{self.college} {self.get_fact_type_display()} {self.keyword}"

    def save(self, *args, **kwargs):
        self.snippet_hash = hashlib.sha256(self.snippet.encode("utf-8")).hexdigest()
        super().save(*args, **kwargs)
