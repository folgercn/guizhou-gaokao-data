from django.db import models

from .base import TimeStampedModel, VerificationStatus
from .document import SourceDocument


class College(TimeStampedModel):
    class Ownership(models.TextChoices):
        PUBLIC = "public", "公办"
        PRIVATE = "private", "民办"
        SINO_FOREIGN = "sino_foreign", "中外合作办学"
        INDEPENDENT = "independent", "独立学院"
        OTHER = "other", "其他"
        UNKNOWN = "unknown", "未知"

    name = models.CharField("院校名称", max_length=160)
    code = models.CharField("院校代码", max_length=40, blank=True, db_index=True)
    province = models.CharField("省份", max_length=40, blank=True)
    city = models.CharField("城市", max_length=60, blank=True)
    ownership = models.CharField("办学性质", max_length=30, choices=Ownership.choices, default=Ownership.UNKNOWN)
    education_level = models.CharField("办学层次", max_length=80, blank=True)
    authority = models.CharField("主管部门", max_length=120, blank=True)
    is_985 = models.BooleanField("985", default=False)
    is_211 = models.BooleanField("211", default=False)
    is_double_first_class = models.BooleanField("双一流", default=False)
    official_site = models.URLField("学校官网", max_length=500, blank=True)
    admission_site = models.URLField("本科招生网", max_length=500, blank=True)
    intro = models.TextField("学校简介", blank=True)
    verification_status = models.CharField(
        "核验状态",
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING,
    )
    source_document = models.ForeignKey(
        SourceDocument,
        verbose_name="来源文档",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "院校"
        verbose_name_plural = "院校"
        ordering = ["name"]
        unique_together = [("name", "code")]

    def __str__(self):
        return self.name


class CollegeTag(TimeStampedModel):
    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.CASCADE, related_name="tags")
    tag = models.CharField("标签", max_length=80)
    source_url = models.URLField("来源地址", max_length=800, blank=True)
    notes = models.CharField("备注", max_length=240, blank=True)

    class Meta:
        verbose_name = "院校标签"
        verbose_name_plural = "院校标签"
        unique_together = [("college", "tag")]
        ordering = ["college__name", "tag"]

    def __str__(self):
        return f"{self.college} {self.tag}"


class CollegeRank(TimeStampedModel):
    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.CASCADE, related_name="ranks")
    year = models.PositiveSmallIntegerField("年份")
    ranking_name = models.CharField("榜单名称", max_length=120)
    rank_text = models.CharField("排名", max_length=80)
    category = models.CharField("分类", max_length=120, blank=True)
    source_url = models.URLField("来源地址", max_length=800, blank=True)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "院校排名"
        verbose_name_plural = "院校排名"
        ordering = ["-year", "ranking_name", "rank_text"]
        unique_together = [("college", "year", "ranking_name", "category")]

    def __str__(self):
        return f"{self.college} {self.year} {self.ranking_name} {self.rank_text}"


class CollegeVerificationEvidence(TimeStampedModel):
    class FieldName(models.TextChoices):
        NAME = "name", "院校名称"
        CODE = "code", "院校代码"
        SCHOOL_IDENTIFIER = "school_identifier", "学校标识码"
        PROVINCE = "province", "省份"
        CITY = "city", "城市"
        OWNERSHIP = "ownership", "办学性质"
        EDUCATION_LEVEL = "education_level", "办学层次"
        AUTHORITY = "authority", "主管部门"
        IS_985 = "is_985", "985"
        IS_211 = "is_211", "211"
        IS_DOUBLE_FIRST_CLASS = "is_double_first_class", "双一流"
        OFFICIAL_SITE = "official_site", "学校官网"
        ADMISSION_SITE = "admission_site", "本科招生网"

    class SourceKind(models.TextChoices):
        MOE_LIST = "moe_list", "教育部高校名单"
        CHSI_COLLEGE = "chsi_college", "阳光高考院校库"
        CHSI_CHARTER = "chsi_charter", "阳光高考招生章程"
        SCHOOL_OFFICIAL = "school_official", "学校官网"
        MANUAL = "manual", "人工核验"
        OTHER = "other", "其他"

    college = models.ForeignKey(College, verbose_name="院校", on_delete=models.CASCADE, related_name="verification_evidence")
    field_name = models.CharField("核验字段", max_length=40, choices=FieldName.choices)
    field_value = models.CharField("核验值", max_length=240, blank=True)
    source_kind = models.CharField("来源类型", max_length=40, choices=SourceKind.choices)
    source_title = models.CharField("来源名称", max_length=200, blank=True)
    source_url = models.URLField("来源链接", max_length=800, blank=True)
    source_document = models.ForeignKey(SourceDocument, verbose_name="来源文档", on_delete=models.SET_NULL, null=True, blank=True)
    published_date = models.DateField("发布日期", null=True, blank=True)
    is_manual_confirmed = models.BooleanField("人工确认", default=False)
    notes = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "院校核验证据"
        verbose_name_plural = "院校核验证据"
        ordering = ["college__name", "field_name", "source_kind"]
        unique_together = [("college", "field_name", "field_value", "source_kind", "source_url")]
        indexes = [models.Index(fields=["field_name", "field_value"]), models.Index(fields=["source_kind"])]

    def __str__(self):
        return f"{self.college} {self.get_field_name_display()}={self.field_value}"
