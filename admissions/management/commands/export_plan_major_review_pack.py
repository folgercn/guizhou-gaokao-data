import os
import json
import difflib
from django.core.management.base import BaseCommand
from django.db.models import Q

from admissions.models import AdmissionUnitMajor, AdmissionPlanOcrRow, Major
from admissions.services.ocr_noise_audit import ocr_noise_reasons
from admissions.services.major_linker import _catalog_level_for_unit_major, _normalize_major_name


class Command(BaseCommand):
    help = "导出高考招生专业中待复核或异常的数据包为 JSONL 格式"

    def add_arguments(self, parser):
        parser.add_argument("--document-id", type=int, required=True, help="来源文档 ID")
        parser.add_argument("--track", type=str, required=True, help="首选科目 (physics/history)")
        parser.add_argument("--output", type=str, required=True, help="输出的 JSONL 文件路径")

    def handle(self, *args, **options):
        document_id = options["document_id"]
        track = options["track"]
        output_path = options["output"]

        self.stdout.write(f"正在读取文档 {document_id} (科目: {track}) 的专业数据...")

        # 查询所有该文档和科目的专业
        queryset = AdmissionUnitMajor.objects.filter(
            source_document_id=document_id,
            unit__batch__track=track
        ).select_related("unit__college", "unit__batch")

        # 加载 OCR 原始行并建立索引以加快查找
        ocr_rows = AdmissionPlanOcrRow.objects.filter(source_document_id=document_id)
        
        ocr_map = {}
        page_ocr_map = {}
        for ocr in ocr_rows:
            key = (ocr.college_code, ocr.major_code)
            ocr_map.setdefault(key, []).append(ocr)
            page_ocr_map.setdefault(ocr.page_no, []).append(ocr)

        for page_no, rows in page_ocr_map.items():
            rows.sort(key=lambda r: r.row_order)

        # 缓存专业目录名称
        level_major_names_cache = {}

        def get_candidates(row):
            level = _catalog_level_for_unit_major(row)
            if level not in level_major_names_cache:
                majors = Major.objects.all()
                if level:
                    majors = majors.filter(education_level=level)
                level_major_names_cache[level] = list(majors.values_list("name", flat=True).distinct())
            
            base_name = _normalize_major_name(row.major_name)
            if not base_name:
                base_name = row.major_name
                
            all_names = level_major_names_cache[level]
            # cutoff=0.3 比较宽松，确保 OCR 识别错字时也能关联到
            return difflib.get_close_matches(base_name, all_names, n=5, cutoff=0.3)

        def is_abnormal(row):
            if row.quality_status != AdmissionUnitMajor.QualityStatus.OK:
                return True
            if row.review_status == AdmissionUnitMajor.ReviewStatus.PENDING:
                return True
            if not row.major_id and not row.major_category_id:
                return True
            if row.plan_count is None:
                return True
            if row.tuition is None:
                return True
            if not row.study_years or row.study_years.strip() not in {"2", "3", "4", "5", "8"}:
                return True
            if ocr_noise_reasons(row.major_name):
                return True
            return False

        # 创建输出目录
        output_dir = os.path.dirname(os.path.abspath(output_path))
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)

        exported_count = 0
        total_count = 0

        with open(output_path, "w", encoding="utf-8") as f:
            for row in queryset:
                total_count += 1
                if not is_abnormal(row):
                    continue

                # 匹配 OCR 原始行
                key = (row.unit.group_code, row.major_code)
                matching_ocrs = ocr_map.get(key, [])
                
                matched_ocr = None
                if matching_ocrs:
                    major_ocrs = [r for r in matching_ocrs if r.row_type == AdmissionPlanOcrRow.RowType.MAJOR]
                    matched_ocr = major_ocrs[0] if major_ocrs else matching_ocrs[0]

                source_page = None
                raw_line_text = ""
                nearby_rows = []

                if matched_ocr:
                    source_page = matched_ocr.page_no
                    raw_line_text = matched_ocr.raw_line_text
                    
                    page_rows = page_ocr_map.get(matched_ocr.page_no, [])
                    try:
                        idx = page_rows.index(matched_ocr)
                        start_idx = max(0, idx - 5)
                        end_idx = min(len(page_rows), idx + 6)
                        # 获取同一页邻近的行文本，排除当前行
                        nearby_rows = [r.raw_line_text for r in page_rows[start_idx:end_idx] if r != matched_ocr]
                    except ValueError:
                        pass

                # 推荐专业目录候选
                candidates = get_candidates(row)

                data = {
                    "unit_major_id": row.id,
                    "source_document_id": row.source_document_id,
                    "year": row.unit.batch.year,
                    "track": row.unit.batch.track,
                    "batch_name": row.unit.batch.batch_name,
                    "college_code": row.unit.college.code,
                    "college_name": row.unit.college.name,
                    "major_code": row.major_code,
                    "major_name": row.major_name,
                    "plan_count": row.plan_count,
                    "subject_requirement": row.subject_requirement,
                    "language_limit": row.language_limit,
                    "study_years": row.study_years,
                    "tuition": row.tuition,
                    "campus": row.campus,
                    "body_limit": row.body_limit,
                    "quality_status": row.quality_status,
                    "review_status": row.review_status,
                    "source_page": source_page,
                    "raw_line_text": raw_line_text,
                    "nearby_rows": nearby_rows,
                    "major_catalog_candidates": candidates
                }

                f.write(json.dumps(data, ensure_ascii=False) + "\n")
                exported_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"导出完成：共扫描 {total_count} 条，导出异常数据 {exported_count} 条到 {output_path}"
            )
        )
