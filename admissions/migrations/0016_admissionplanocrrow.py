import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("admissions", "0015_admissionunitmajor_review_note_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="AdmissionPlanOcrRow",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="创建时间")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="更新时间")),
                ("parser_version", models.CharField(default="ppocr_v5_bbox_v1", max_length=80, verbose_name="解析器版本")),
                ("page_no", models.PositiveIntegerField(verbose_name="页码")),
                ("row_order", models.PositiveIntegerField(default=0, verbose_name="页内顺序")),
                (
                    "row_type",
                    models.CharField(
                        choices=[("batch", "批次"), ("college", "院校"), ("major", "专业"), ("note", "备注"), ("unknown", "未识别")],
                        default="unknown",
                        max_length=20,
                        verbose_name="行类型",
                    ),
                ),
                ("raw_line_text", models.TextField(verbose_name="OCR 原始行")),
                ("source_bbox", models.JSONField(blank=True, default=list, verbose_name="原文坐标")),
                ("confidence", models.DecimalField(blank=True, decimal_places=4, max_digits=6, null=True, verbose_name="置信度")),
                ("year", models.PositiveSmallIntegerField(default=2026, verbose_name="年份")),
                ("track", models.CharField(blank=True, max_length=20, verbose_name="首选科目")),
                ("batch_name", models.CharField(blank=True, max_length=120, verbose_name="批次")),
                ("college_code", models.CharField(blank=True, max_length=60, verbose_name="院校/专业组代码")),
                ("college_name", models.CharField(blank=True, max_length=160, verbose_name="院校名称")),
                ("major_code", models.CharField(blank=True, max_length=60, verbose_name="专业代码")),
                ("major_name", models.CharField(blank=True, max_length=160, verbose_name="专业名称")),
                ("subject_requirement", models.CharField(blank=True, max_length=200, verbose_name="再选科目")),
                ("plan_count", models.PositiveIntegerField(blank=True, null=True, verbose_name="计划人数")),
                ("language_limit", models.CharField(blank=True, max_length=200, verbose_name="语种")),
                ("study_years", models.CharField(blank=True, max_length=40, verbose_name="学制")),
                ("tuition", models.PositiveIntegerField(blank=True, null=True, verbose_name="学费")),
                ("campus", models.CharField(blank=True, max_length=120, verbose_name="校区")),
                ("notes", models.TextField(blank=True, verbose_name="备注")),
                ("tags", models.JSONField(blank=True, default=list, verbose_name="标签")),
                (
                    "review_status",
                    models.CharField(
                        choices=[("ok", "通过"), ("ocr_suspect", "OCR 疑似"), ("unlinked", "未关联"), ("manual_review", "人工复核"), ("ignored", "忽略")],
                        default="ok",
                        max_length=20,
                        verbose_name="复核状态",
                    ),
                ),
                ("issue_reason", models.CharField(blank=True, max_length=120, verbose_name="问题原因")),
                ("reviewed", models.BooleanField(default=False, verbose_name="已人工复核")),
                (
                    "source_document",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="admission_plan_ocr_rows",
                        to="admissions.sourcedocument",
                        verbose_name="来源文档",
                    ),
                ),
            ],
            options={
                "verbose_name": "招生计划 OCR 暂存行",
                "verbose_name_plural": "招生计划 OCR 暂存行",
                "ordering": ["source_document_id", "page_no", "row_order", "id"],
                "unique_together": {("source_document", "parser_version", "page_no", "row_order")},
            },
        ),
        migrations.AddIndex(
            model_name="admissionplanocrrow",
            index=models.Index(fields=["source_document", "page_no"], name="admissions__source__4b7d6b_idx"),
        ),
        migrations.AddIndex(
            model_name="admissionplanocrrow",
            index=models.Index(fields=["review_status"], name="admissions__review_b8ce8b_idx"),
        ),
        migrations.AddIndex(
            model_name="admissionplanocrrow",
            index=models.Index(fields=["major_code", "major_name"], name="admissions__major_c_3ac1e3_idx"),
        ),
    ]
