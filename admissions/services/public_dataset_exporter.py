import gzip
import hashlib
import math
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db import connection
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from admissions.models import (
    AdmissionResult,
    CharterFact,
    College,
    CollegeMajorMetric,
    CollegeRank,
    EnrollmentPlan,
    Major,
    MajorCategory,
    ScoreSegment,
    Source,
    SourceDocument,
)
from admissions.services.admission_result_audit import audit_admission_results

PUBLIC_SITE_TABLES = [
    "admissions_source",
    "admissions_sourcedocument",
    "admissions_crawlrun",
    "admissions_college",
    "admissions_collegetag",
    "admissions_collegerank",
    "admissions_collegeverificationevidence",
    "admissions_majorcategory",
    "admissions_major",
    "admissions_collegemajor",
    "admissions_collegemajormetric",
    "admissions_chartercoverage",
    "admissions_charterfact",
    "admissions_admissionbatch",
    "admissions_admissionunit",
    "admissions_admissionunitmajor",
    "admissions_enrollmentplan",
    "admissions_admissionresult",
    "admissions_scoresegment",
    "admissions_admissionplanocrrow",
]
USER_FK_NULL_COLUMNS = {
    "admissions_admissionunitmajor": {"reviewed_by_id"},
}
EXCLUDED_SITE_TABLES = {
    "admissions_volunteerplan",
    "admissions_volunteerchoice",
    "admissions_risknote",
    "admissions_mcptokenrequest",
    "admissions_mcpaccesstoken",
}

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
SUBHEADER_FILL = PatternFill("solid", fgColor="D9E1F2")
SUBHEADER_FONT = Font(bold=True, size=11)
TITLE_FONT = Font(bold=True, size=14, color="1F4E78")

OWNERSHIP_LABELS = dict(College.Ownership.choices)
LEVEL_LABELS = {
    "undergraduate": "本科",
    "vocational": "高职(专科)",
    "unknown": "未知",
    **dict(Major.EducationLevel.choices),
}
VERIFICATION_LABELS = dict(College._meta.get_field("verification_status").choices)
FACT_TYPE_LABELS = dict(CharterFact.FactType.choices)
METRIC_TYPE_LABELS = dict(CollegeMajorMetric.MetricType.choices)


def export_public_dataset(output_dir=None, include_site_db=True):
    """Export public Excel workbooks, portable SQL files, optional facts bundle, and sanitized site DB snapshot."""
    base_dir = Path(output_dir) if output_dir else Path(settings.BASE_DIR) / "datasets"
    excel_dir = base_dir / "excel"
    sql_dir = base_dir / "sql"
    optional_dir = sql_dir / "optional"
    site_dir = base_dir / "site_db"
    for directory in (excel_dir, sql_dir, optional_dir, site_dir):
        directory.mkdir(parents=True, exist_ok=True)

    exported_files = []

    for year in (2025, 2026):
        path, rows_count = _export_admission_results_excel(year, excel_dir)
        exported_files.append(_file_entry(path, base_dir, f"{year}年普通类投档/录取汇总（物理+历史）", rows_count))

    seg_path, seg_count = _export_score_segments_excel(excel_dir)
    exported_files.append(_file_entry(seg_path, base_dir, "2025-2026年贵州普通类一分一段表", seg_count))

    col_path, col_count = _export_colleges_and_majors_excel(excel_dir)
    exported_files.append(_file_entry(col_path, base_dir, "全国普通高校基础信息与国家专业目录", col_count))

    sql_entries = _export_portable_sql(sql_dir, optional_dir, base_dir)
    exported_files.extend(sql_entries)

    if include_site_db:
        site_path, site_rows = export_sanitized_site_db(site_dir / "guizhou_gaokao_site_public.sql.gz")
        exported_files.append(_file_entry(site_path, base_dir, "脱敏完整网站业务库快照（20张公共表）", site_rows))

    manifest_path = _write_manifest(base_dir, exported_files)
    return {"output_dir": str(base_dir), "files": exported_files, "manifest": str(manifest_path)}


def export_sanitized_site_db(output_path):
    """Dump all public admissions_* tables into a deterministic gzipped SQL file with user/family privacy stripped."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    total_rows = 0

    with connection.cursor() as cursor:
        existing_tables = {
            row[0]
            for row in cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'admissions_%'"
            ).fetchall()
        }
        tables = [t for t in PUBLIC_SITE_TABLES if t in existing_tables and t not in EXCLUDED_SITE_TABLES]

        with open(output_path, "wb") as raw_fh:
            with gzip.GzipFile(fileobj=raw_fh, mode="wb", compresslevel=9, mtime=0) as gz:
                def write_line(text):
                    gz.write((text + "\n").encode("utf-8"))

                write_line("-- 贵州高考志愿公开网站业务库快照（已脱敏，不含任何用户账号、家庭空间、学生成绩及个人志愿方案）")
                write_line("PRAGMA foreign_keys = OFF;")
                write_line("BEGIN TRANSACTION;")
                for table in tables:
                    cols_info = cursor.execute(f"PRAGMA table_info({table})").fetchall()
                    col_names = [info[1] for info in cols_info]
                    null_cols = USER_FK_NULL_COLUMNS.get(table, set())
                    select_exprs = [
                        f"NULL AS {_quote_ident(col)}" if col in null_cols else _quote_ident(col)
                        for col in col_names
                    ]
                    quoted_cols = ", ".join(_quote_ident(col) for col in col_names)
                    sql = f"SELECT {', '.join(select_exprs)} FROM {_quote_ident(table)} ORDER BY id"
                    cursor.execute(sql)
                    while True:
                        batch = cursor.fetchmany(500)
                        if not batch:
                            break
                        for row in batch:
                            vals = ", ".join(_sql_literal(v) for v in row)
                            write_line(f"INSERT INTO {_quote_ident(table)} ({quoted_cols}) VALUES ({vals});")
                            total_rows += 1
                write_line("COMMIT;")
                write_line("PRAGMA foreign_keys = ON;")

    return output_path, total_rows


def _export_admission_results_excel(year, excel_dir):
    filename = f"贵州省{year}年高考普通类投档录取汇总.xlsx"
    path = excel_dir / filename
    wb = Workbook()
    ws_summary = wb.active
    ws_summary.title = "汇总说明"

    qs = (
        AdmissionResult.objects.filter(year=year)
        .select_related("batch", "college", "unit", "unit_major", "source_document")
        .order_by("batch__track", "batch__batch_name", "min_rank", "college__name", "id")
    )

    by_track = {"physics": [], "history": []}
    batch_stats = defaultdict(int)
    for r in qs.iterator(chunk_size=2000):
        track = r.batch.track
        batch_name = r.batch.batch_name
        batch_stats[(track, batch_name)] += 1
        notes_map = _parse_notes_dict(r.notes)
        college = r.college
        row_data = [
            batch_name,
            notes_map["result_kind"],
            r.unit.group_code if r.unit_id else "",
            college.name if college else "",
            college.province if college else "",
            OWNERSHIP_LABELS.get(college.ownership, college.ownership) if college else "",
            "是" if (college and college.is_985) else "",
            "是" if (college and college.is_211) else "",
            "是" if (college and college.is_double_first_class) else "",
            college.authority if college else "",
            r.unit_major.major_code if r.unit_major_id else "",
            r.unit_major.major_name if r.unit_major_id else "",
            notes_map.get("招考类型", ""),
            notes_map.get("类别", ""),
            r.plan_count,
            r.admitted_count,
            r.min_score,
            r.min_rank,
            notes_map.get("录取最低志愿", ""),
            _to_int_or_blank(notes_map.get("序号", "")),
        ]
        by_track.setdefault(track, []).append(row_data)

    _populate_summary_sheet(
        ws_summary,
        title=f"贵州省 {year} 年普通类高考投档与录取汇总数据说明",
        notes=[
            "1. 数据来源：贵州省招生考试院官网“阳光平台—投档情况 / 录取情况”公开发布的原始 PDF（非第三方整理表）。",
            "2. 解析核验：全部官方 PDF 采用坐标定位与重心对齐算法解析，序号 1..N 零断号、零空缺、最低位次与同年度一分一段校验完成。",
            "3. 使用提示：院校代码与专业代码已按文本保存前导零；筛选志愿时请优先看【最低位次】，再结合【招考类型】（如国家专项、地方专项、预科）避免误读。",
            "4. 特别提醒：本表格已自动关联本库核验过的高校所在省市、公办/民办/中外合作、985/211/双一流及主管部门标签，方便直接筛选避坑。",
        ],
        stats_rows=[
            ("首选物理" if track == "physics" else "首选历史", batch_name, count)
            for (track, batch_name), count in sorted(batch_stats.items())
        ],
        total_count=len(by_track["physics"]) + len(by_track["history"]),
    )

    headers = [
        "批次", "类型", "院校代码", "院校名称", "所在省市", "办学性质",
        "985", "211", "双一流", "主管部门", "专业代码", "专业名称",
        "招考类型", "类别", "计划数", "投档/录取数", "最低分", "最低位次",
        "录取最低志愿", "原表序号",
    ]
    widths = [18, 8, 10, 26, 10, 12, 6, 6, 8, 16, 10, 38, 18, 12, 9, 12, 9, 11, 13, 10]
    text_cols = {2, 10}  # 0-based indices for 院校代码、专业代码

    for sheet_name, rows in (("物理类", by_track["physics"]), ("历史类", by_track["history"])):
        ws = wb.create_sheet(sheet_name)
        _write_table_sheet(ws, headers, rows, widths, text_cols=text_cols)

    wb.save(path)
    return path, len(by_track["physics"]) + len(by_track["history"])


def _export_score_segments_excel(excel_dir):
    path = excel_dir / "贵州省2025-2026年高考普通类一分一段表.xlsx"
    wb = Workbook()
    ws_summary = wb.active
    ws_summary.title = "汇总说明"

    qs = ScoreSegment.objects.order_by("-year", "track", "-score")
    grouped = defaultdict(list)
    for s in qs.iterator(chunk_size=1000):
        label = f"{s.year}{'物理类' if s.track == 'physics' else '历史类'}"
        grouped[label].append([
            s.year,
            "物理类" if s.track == "physics" else "历史类",
            s.score,
            s.segment_count,
            s.cumulative_count,
            float(s.cumulative_ratio) if s.cumulative_ratio is not None else None,
        ])

    stats_rows = [(k[:4], k[4:], len(v)) for k, v in grouped.items()]
    _populate_summary_sheet(
        ws_summary,
        title="贵州省 2025–2026 年普通类高考分数段统计表（一分一段）",
        notes=[
            "1. 数据来源：贵州省招生考试院官方公布的 2025 年、2026 年普通类物理/历史分数段统计表 PDF 原件。",
            "2. 如何使用：查出考生高考分数对应的【累计人数(位次)】，再用该位次去 2025/2026 投档汇总表筛选目标院校专业。",
            "3. 最高分段提示：部分高分段采用合并统计（如 2026 物理 691 及以上），投档表中高于该分的记录均落在该合并位次内。",
        ],
        stats_rows=stats_rows,
        total_count=sum(len(v) for v in grouped.values()),
        stats_headers=("年份", "科类", "分段记录数"),
    )

    headers = ["年份", "科类", "分数", "本段人数", "累计人数(位次)", "累计比例%"]
    widths = [8, 10, 10, 12, 16, 12]
    for sheet_name in ("2026物理类", "2026历史类", "2025物理类", "2025历史类"):
        if sheet_name in grouped:
            ws = wb.create_sheet(sheet_name)
            _write_table_sheet(ws, headers, grouped[sheet_name], widths)

    wb.save(path)
    return path, sum(len(v) for v in grouped.values())


def _export_colleges_and_majors_excel(excel_dir):
    path = excel_dir / "全国普通高校基础信息与专业目录.xlsx"
    wb = Workbook()

    ws_col = wb.active
    ws_col.title = "全国普通高校"
    college_rows = []
    for c in College.objects.exclude(verification_status="rejected").order_by("province", "name"):
        college_rows.append([
            c.name,
            c.code,
            c.province,
            c.city,
            OWNERSHIP_LABELS.get(c.ownership, c.ownership),
            LEVEL_LABELS.get(c.education_level, c.education_level),
            c.authority,
            "是" if c.is_985 else "",
            "是" if c.is_211 else "",
            "是" if c.is_double_first_class else "",
            c.official_site,
            c.admission_site,
            VERIFICATION_LABELS.get(c.verification_status, c.verification_status),
        ])
    _write_table_sheet(
        ws_col,
        ["院校名称", "国标代码", "所在省市", "城市", "办学性质", "办学层次", "主管部门", "985", "211", "双一流", "官网", "招生网", "核验状态"],
        college_rows,
        [28, 13, 12, 12, 12, 12, 20, 6, 6, 8, 30, 30, 10],
        text_cols={1},
    )

    ws_major = wb.create_sheet("国家专业目录")
    major_rows = []
    for m in Major.objects.order_by("education_level", "code"):
        major_rows.append([
            LEVEL_LABELS.get(m.education_level, m.education_level),
            m.code,
            m.name,
            m.discipline,
            m.category,
            m.study_years,
            m.degree_type,
        ])
    _write_table_sheet(
        ws_major,
        ["层次", "专业代码", "专业名称", "学科门类", "专业类", "修业年限", "授予学位"],
        major_rows,
        [12, 12, 30, 16, 20, 12, 14],
        text_cols={1},
    )

    ws_cat = wb.create_sheet("国家专业类")
    cat_rows = []
    for mc in MajorCategory.objects.order_by("education_level", "code"):
        cat_rows.append([
            LEVEL_LABELS.get(mc.education_level, mc.education_level),
            mc.code,
            mc.name,
            mc.discipline,
        ])
    _write_table_sheet(
        ws_cat,
        ["层次", "专业类代码", "专业类名称", "学科门类"],
        cat_rows,
        [12, 14, 28, 18],
        text_cols={1},
    )

    wb.save(path)
    return path, len(college_rows) + len(major_rows) + len(cat_rows)


def _populate_summary_sheet(ws, title, notes, stats_rows, total_count, stats_headers=("科类", "批次", "记录数")):
    ws["A1"] = title
    ws["A1"].font = TITLE_FONT
    row_idx = 3
    for line in notes:
        ws.cell(row=row_idx, column=1, value=line)
        row_idx += 1
    row_idx += 1
    for col_i, h in enumerate(stats_headers, start=1):
        cell = ws.cell(row=row_idx, column=col_i, value=h)
        cell.fill = SUBHEADER_FILL
        cell.font = SUBHEADER_FONT
    row_idx += 1
    for item in stats_rows:
        for col_i, val in enumerate(item, start=1):
            ws.cell(row=row_idx, column=col_i, value=val)
        row_idx += 1
    ws.cell(row=row_idx, column=1, value="总计").font = Font(bold=True)
    ws.cell(row=row_idx, column=len(stats_headers), value=total_count).font = Font(bold=True)
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 16


def _write_table_sheet(ws, headers, rows, widths, text_cols=None):
    text_cols = text_cols or set()
    ws.append(headers)
    for col_i in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_i)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = "A2"
    for row in rows:
        ws.append(row)
    if text_cols:
        for r_idx in range(2, len(rows) + 2):
            for c_idx in text_cols:
                cell = ws.cell(row=r_idx, column=c_idx + 1)
                cell.number_format = "@"
    last_col = get_column_letter(len(headers))
    ws.auto_filter.ref = f"A1:{last_col}{max(len(rows) + 1, 1)}"
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


def _export_portable_sql(sql_dir, optional_dir, base_dir):
    entries = []
    schema_path = sql_dir / "00_schema.sql"
    schema_sql = """-- 贵州高考志愿公开数据集标准 SQL 表结构（面向 SQLite 3，可按需适配 MySQL 8 / PostgreSQL）
-- 包含基础表、常用索引与 2025/2026 两年投档对比视图

CREATE TABLE IF NOT EXISTS colleges (
    id INTEGER PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    code VARCHAR(32) NOT NULL DEFAULT '',
    province VARCHAR(60) NOT NULL DEFAULT '',
    city VARCHAR(60) NOT NULL DEFAULT '',
    ownership VARCHAR(20) NOT NULL DEFAULT 'unknown',
    education_level VARCHAR(20) NOT NULL DEFAULT 'unknown',
    authority VARCHAR(160) NOT NULL DEFAULT '',
    is_985 INTEGER NOT NULL DEFAULT 0,
    is_211 INTEGER NOT NULL DEFAULT 0,
    is_double_first_class INTEGER NOT NULL DEFAULT 0,
    official_site VARCHAR(800) NOT NULL DEFAULT '',
    admission_site VARCHAR(800) NOT NULL DEFAULT '',
    verification_status VARCHAR(20) NOT NULL DEFAULT 'pending'
);
CREATE INDEX IF NOT EXISTS idx_colleges_name ON colleges(name);
CREATE INDEX IF NOT EXISTS idx_colleges_province ON colleges(province);

CREATE TABLE IF NOT EXISTS major_categories (
    id INTEGER PRIMARY KEY,
    education_level VARCHAR(20) NOT NULL,
    code VARCHAR(32) NOT NULL,
    name VARCHAR(160) NOT NULL,
    discipline VARCHAR(120) NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS majors (
    id INTEGER PRIMARY KEY,
    education_level VARCHAR(20) NOT NULL,
    code VARCHAR(32) NOT NULL,
    name VARCHAR(160) NOT NULL,
    discipline VARCHAR(120) NOT NULL DEFAULT '',
    category VARCHAR(120) NOT NULL DEFAULT '',
    study_years VARCHAR(40) NOT NULL DEFAULT '',
    degree_type VARCHAR(80) NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_majors_code ON majors(code);
CREATE INDEX IF NOT EXISTS idx_majors_name ON majors(name);

CREATE TABLE IF NOT EXISTS college_ranks (
    id INTEGER PRIMARY KEY,
    college_id INTEGER NOT NULL,
    year INTEGER NOT NULL,
    ranking_name VARCHAR(120) NOT NULL,
    rank_text VARCHAR(60) NOT NULL,
    category VARCHAR(120) NOT NULL DEFAULT '',
    source_url VARCHAR(800) NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS data_sources (
    id INTEGER PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    source_type VARCHAR(40) NOT NULL,
    publisher VARCHAR(160) NOT NULL DEFAULT '',
    url VARCHAR(800) NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS score_segments (
    id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    province VARCHAR(40) NOT NULL,
    track VARCHAR(20) NOT NULL,
    score INTEGER NOT NULL,
    segment_count INTEGER NOT NULL,
    cumulative_count INTEGER NOT NULL,
    cumulative_ratio REAL
);
CREATE INDEX IF NOT EXISTS idx_score_segments_lookup ON score_segments(year, track, score);

CREATE TABLE IF NOT EXISTS admission_results (
    id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    province VARCHAR(40) NOT NULL DEFAULT '贵州',
    track VARCHAR(20) NOT NULL,
    batch_name VARCHAR(120) NOT NULL,
    result_kind VARCHAR(20) NOT NULL DEFAULT '',
    college_id INTEGER NOT NULL,
    college_code VARCHAR(16) NOT NULL DEFAULT '',
    college_name VARCHAR(200) NOT NULL,
    major_code VARCHAR(32) NOT NULL DEFAULT '',
    major_name VARCHAR(200) NOT NULL DEFAULT '',
    exam_type VARCHAR(80) NOT NULL DEFAULT '',
    category VARCHAR(80) NOT NULL DEFAULT '',
    plan_count INTEGER,
    admitted_count INTEGER,
    min_score INTEGER,
    min_rank INTEGER,
    lowest_volunteer VARCHAR(40) NOT NULL DEFAULT '',
    seq INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    source_url VARCHAR(800) NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ar_year_track_rank ON admission_results(year, track, min_rank);
CREATE INDEX IF NOT EXISTS idx_ar_college_major ON admission_results(college_name, major_name);
CREATE INDEX IF NOT EXISTS idx_ar_batch ON admission_results(year, track, batch_name);

CREATE TABLE IF NOT EXISTS enrollment_plans_2026 (
    id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    track VARCHAR(20) NOT NULL,
    batch_name VARCHAR(120) NOT NULL,
    college_id INTEGER NOT NULL,
    college_name VARCHAR(200) NOT NULL,
    group_code VARCHAR(60) NOT NULL,
    subject_requirement VARCHAR(200) NOT NULL DEFAULT '',
    major_code VARCHAR(60) NOT NULL,
    major_name VARCHAR(160) NOT NULL,
    plan_count INTEGER NOT NULL,
    tuition INTEGER,
    study_years VARCHAR(40) NOT NULL DEFAULT '',
    campus VARCHAR(120) NOT NULL DEFAULT '',
    is_sino_foreign INTEGER NOT NULL DEFAULT 0,
    special_type VARCHAR(40) NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ep2026_track_college ON enrollment_plans_2026(track, college_name);

-- 可选扩展表（对应 optional/06_charter_facts_and_major_metrics.sql.gz）
CREATE TABLE IF NOT EXISTS charter_facts (
    id INTEGER PRIMARY KEY,
    college_id INTEGER NOT NULL,
    college_name VARCHAR(200) NOT NULL,
    fact_type VARCHAR(40) NOT NULL,
    keyword VARCHAR(80) NOT NULL,
    snippet TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cf_college_type ON charter_facts(college_id, fact_type);

CREATE TABLE IF NOT EXISTS college_major_metrics (
    id INTEGER PRIMARY KEY,
    college_id INTEGER NOT NULL,
    college_name VARCHAR(200) NOT NULL,
    metric_type VARCHAR(40) NOT NULL,
    major_name VARCHAR(160) NOT NULL,
    score REAL,
    vote_count INTEGER
);
CREATE INDEX IF NOT EXISTS idx_cmm_college_major ON college_major_metrics(college_id, major_name);

-- 实用查询视图：按年份/科类/院校/专业对比 2025 与 2026 位次（并附院校标签）
DROP VIEW IF EXISTS v_admission_results_2025_2026;
CREATE VIEW v_admission_results_2025_2026 AS
SELECT
    r26.track,
    r26.batch_name,
    r26.college_code,
    r26.college_name,
    c.province,
    c.ownership,
    c.is_985,
    c.is_211,
    c.is_double_first_class,
    r26.major_code,
    r26.major_name,
    r26.exam_type,
    r26.admitted_count AS admitted_2026,
    r26.min_score AS min_score_2026,
    r26.min_rank AS min_rank_2026,
    r25.admitted_count AS admitted_2025,
    r25.min_score AS min_score_2025,
    r25.min_rank AS min_rank_2025,
    CASE
        WHEN r26.min_rank IS NOT NULL AND r25.min_rank IS NOT NULL
        THEN r26.min_rank - r25.min_rank
        ELSE NULL
    END AS rank_diff_26_vs_25
FROM admission_results r26
LEFT JOIN colleges c ON c.id = r26.college_id
LEFT JOIN admission_results r25
    ON r25.year = 2025
    AND r25.track = r26.track
    AND r25.batch_name = r26.batch_name
    AND r25.college_name = r26.college_name
    AND r25.major_name = r26.major_name
    AND r25.exam_type = r26.exam_type
WHERE r26.year = 2026;
"""
    schema_path.write_text(schema_sql, encoding="utf-8")
    entries.append(_file_entry(schema_path, base_dir, "公开 SQL 标准建表脚本与2025/2026对比视图", 10))

    # 01_colleges_and_majors.sql
    p1 = sql_dir / "01_colleges_and_majors.sql"
    c1 = _write_sql_file(
        p1,
        "院校基础库、国家专业目录、专业类、院校排名及官方数据源清单",
        [
            (
                "colleges",
                ["id", "name", "code", "province", "city", "ownership", "education_level", "authority", "is_985", "is_211", "is_double_first_class", "official_site", "admission_site", "verification_status"],
                (
                    (c.id, c.name, c.code, c.province, c.city, c.ownership, c.education_level, c.authority, int(c.is_985), int(c.is_211), int(c.is_double_first_class), c.official_site, c.admission_site, c.verification_status)
                    for c in College.objects.order_by("id").iterator(chunk_size=1000)
                ),
            ),
            (
                "major_categories",
                ["id", "education_level", "code", "name", "discipline"],
                (
                    (mc.id, mc.education_level, mc.code, mc.name, mc.discipline)
                    for mc in MajorCategory.objects.order_by("id").iterator(chunk_size=1000)
                ),
            ),
            (
                "majors",
                ["id", "education_level", "code", "name", "discipline", "category", "study_years", "degree_type"],
                (
                    (m.id, m.education_level, m.code, m.name, m.discipline, m.category, m.study_years, m.degree_type)
                    for m in Major.objects.order_by("id").iterator(chunk_size=1000)
                ),
            ),
            (
                "college_ranks",
                ["id", "college_id", "year", "ranking_name", "rank_text", "category", "source_url"],
                (
                    (r.id, r.college_id, r.year, r.ranking_name, r.rank_text, r.category, r.source_url)
                    for r in CollegeRank.objects.order_by("id").iterator(chunk_size=1000)
                ),
            ),
            (
                "data_sources",
                ["id", "title", "source_type", "publisher", "url", "notes"],
                (
                    (s.id, s.title, s.source_type, s.publisher, s.url, s.notes)
                    for s in Source.objects.order_by("id").iterator(chunk_size=500)
                ),
            ),
        ],
    )
    entries.append(_file_entry(p1, base_dir, "院校库+专业目录+院校排名+数据源 SQL", c1))

    # 02_score_segments_2025_2026.sql
    p2 = sql_dir / "02_score_segments_2025_2026.sql"
    c2 = _write_sql_file(
        p2,
        "2025-2026 贵州普通类一分一段表",
        [
            (
                "score_segments",
                ["id", "year", "province", "track", "score", "segment_count", "cumulative_count", "cumulative_ratio"],
                (
                    (s.id, s.year, s.province, s.track, s.score, s.segment_count, s.cumulative_count, float(s.cumulative_ratio) if s.cumulative_ratio is not None else None)
                    for s in ScoreSegment.objects.order_by("-year", "track", "-score").iterator(chunk_size=1000)
                ),
            ),
        ],
    )
    entries.append(_file_entry(p2, base_dir, "2025-2026 一分一段 SQL", c2))

    # 03 & 04 admission_results
    for idx, year in ((3, 2025), (4, 2026)):
        p = sql_dir / f"0{idx}_admission_results_{year}.sql"
        cnt = _write_sql_file(
            p,
            f"贵州省 {year} 年普通类投档/录取结果全量（来自省招生考试院官方 PDF）",
            [
                (
                    "admission_results",
                    [
                        "id", "year", "province", "track", "batch_name", "result_kind",
                        "college_id", "college_code", "college_name", "major_code", "major_name",
                        "exam_type", "category", "plan_count", "admitted_count",
                        "min_score", "min_rank", "lowest_volunteer", "seq", "notes", "source_url",
                    ],
                    _iter_admission_result_sql_rows(year),
                ),
            ],
        )
        entries.append(_file_entry(p, base_dir, f"{year}年投档/录取结果 SQL", cnt))

    # 05_enrollment_plans_2026.sql
    p5 = sql_dir / "05_enrollment_plans_2026.sql"
    c5 = _write_sql_file(
        p5,
        "2026 贵州普通类招生计划（注：物理类 21,450 条全量，历史类当前仅含提前批/专科等 651 条待补齐）",
        [
            (
                "enrollment_plans_2026",
                [
                    "id", "year", "track", "batch_name", "college_id", "college_name",
                    "group_code", "subject_requirement", "major_code", "major_name",
                    "plan_count", "tuition", "study_years", "campus", "is_sino_foreign", "special_type", "notes",
                ],
                (
                    (
                        ep.id, ep.year, ep.batch.track, ep.batch.batch_name, ep.unit.college_id,
                        ep.unit.college.name, ep.unit.group_code, ep.unit.subject_requirement,
                        ep.unit_major.major_code if ep.unit_major_id else "",
                        ep.unit_major.major_name if ep.unit_major_id else "",
                        ep.plan_count,
                        ep.unit_major.tuition if ep.unit_major_id else None,
                        ep.unit_major.study_years if ep.unit_major_id else "",
                        ep.unit_major.campus if ep.unit_major_id else "",
                        int(ep.unit_major.is_sino_foreign) if ep.unit_major_id else 0,
                        ep.unit_major.special_type if ep.unit_major_id else "",
                        ep.notes,
                    )
                    for ep in EnrollmentPlan.objects.filter(year=2026)
                    .select_related("batch", "unit", "unit__college", "unit_major")
                    .order_by("id")
                    .iterator(chunk_size=2000)
                ),
            ),
        ],
    )
    entries.append(_file_entry(p5, base_dir, "2026 招生计划 SQL（物理全量/历史部分）", c5))

    # optional/06_charter_facts_and_major_metrics.sql.gz
    p6 = optional_dir / "06_charter_facts_and_major_metrics.sql.gz"
    c6 = _write_sql_file(
        p6,
        "可选扩展包：8.2 万条招生章程避坑条款事实 + 6.7 万条阳光高考专业满意度指标",
        [
            (
                "charter_facts",
                ["id", "college_id", "college_name", "fact_type", "keyword", "snippet"],
                (
                    (cf.id, cf.college_id, cf.college.name, cf.fact_type, cf.keyword, cf.snippet)
                    for cf in CharterFact.objects.select_related("college").order_by("id").iterator(chunk_size=2000)
                ),
            ),
            (
                "college_major_metrics",
                ["id", "college_id", "college_name", "metric_type", "major_name", "score", "vote_count"],
                (
                    (m.id, m.college_id, m.college.name, m.metric_type, m.major_name, float(m.score) if m.score is not None else None, m.vote_count)
                    for m in CollegeMajorMetric.objects.select_related("college").order_by("id").iterator(chunk_size=2000)
                ),
            ),
        ],
        compress=True,
    )
    entries.append(_file_entry(p6, base_dir, "可选扩展：章程避坑事实与专业满意度 SQL（压缩包）", c6))

    return entries


def _iter_admission_result_sql_rows(year):
    qs = (
        AdmissionResult.objects.filter(year=year)
        .select_related("batch", "college", "unit", "unit_major", "source_document")
        .order_by("id")
    )
    for r in qs.iterator(chunk_size=2000):
        notes_map = _parse_notes_dict(r.notes)
        seq_text = notes_map.get("序号", "")
        seq_val = int(seq_text) if seq_text.isdigit() else None
        yield (
            r.id,
            r.year,
            r.batch.province,
            r.batch.track,
            r.batch.batch_name,
            notes_map["result_kind"],
            r.college_id,
            r.unit.group_code if r.unit_id else "",
            r.college.name if r.college_id else "",
            r.unit_major.major_code if r.unit_major_id else "",
            r.unit_major.major_name if r.unit_major_id else "",
            notes_map.get("招考类型", ""),
            notes_map.get("类别", ""),
            r.plan_count,
            r.admitted_count,
            r.min_score,
            r.min_rank,
            notes_map.get("录取最低志愿", ""),
            seq_val,
            r.notes,
            r.source_document.url if r.source_document_id else "",
        )


def _write_sql_file(path, header_comment, table_specs, compress=False):
    total_rows = 0

    def emit(write_fn):
        nonlocal total_rows
        write_fn(f"-- {header_comment}\n")
        write_fn("BEGIN TRANSACTION;\n")
        for table_name, columns, row_iter in table_specs:
            cols_sql = ", ".join(columns)
            batch = []
            for row in row_iter:
                vals = ", ".join(_sql_literal(v) for v in row)
                batch.append(f"({vals})")
                total_rows += 1
                if len(batch) >= 200:
                    write_fn(f"INSERT INTO {table_name} ({cols_sql}) VALUES\n  " + ",\n  ".join(batch) + ";\n")
                    batch.clear()
            if batch:
                write_fn(f"INSERT INTO {table_name} ({cols_sql}) VALUES\n  " + ",\n  ".join(batch) + ";\n")
        write_fn("COMMIT;\n")

    if compress:
        with open(path, "wb") as raw_fh:
            with gzip.GzipFile(fileobj=raw_fh, mode="wb", compresslevel=9, mtime=0) as gz:
                emit(lambda s: gz.write(s.encode("utf-8")))
    else:
        with open(path, "w", encoding="utf-8") as fh:
            emit(fh.write)
    return total_rows


def _write_manifest(base_dir, exported_files):
    manifest_path = base_dir / "MANIFEST.md"
    now_str = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    lines = [
        "# 公开数据集文件清单与官方溯源表",
        "",
        f"导出时间：{now_str}",
        "",
        "## 一、导出文件校验清单",
        "",
        "| 文件路径 | 说明 | 记录数 | 体积 | SHA-256 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for entry in exported_files:
        lines.append(
            f"| `{entry['rel_path']}` | {entry['description']} | {entry['rows']:,} | {entry['size_human']} | `{entry['sha256']}` |"
        )

    docs = list(
        SourceDocument.objects.filter(
            source__source_type__in=[Source.SourceType.ADMISSION_RESULT, Source.SourceType.SCORE_SEGMENT]
        )
        .select_related("source")
        .order_by("source__source_type", "title")
    )
    ar_docs_cnt = sum(1 for d in docs if d.source.source_type == Source.SourceType.ADMISSION_RESULT)
    seg_docs_cnt = sum(1 for d in docs if d.source.source_type == Source.SourceType.SCORE_SEGMENT)
    lines.extend([
        "",
        f"## 二、官方 PDF 原件溯源（投档/录取 {ar_docs_cnt} 份 + 一分一段 {seg_docs_cnt} 份）",
        "",
        "| 文档标题 | 类别 | 官方源地址 | 原件 SHA-256 |",
        "| --- | --- | --- | --- |",
    ])
    for doc in docs:
        lines.append(f"| {doc.title} | {doc.source.get_source_type_display()} | {doc.url} | `{doc.sha256}` |")

    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest_path


def _format_summary_row(year, rep):
    total_docs = len(rep.document_checks)
    ok_docs = sum(1 for d in rep.document_checks if d["ok"])
    missing_total = sum(d["missing_count"] for d in rep.document_checks)
    parsed_total = sum(d["parsed_rows"] for d in rep.document_checks)
    skipped_notes = []
    for d in rep.document_checks:
        for ex in d.get("skipped_examples") or []:
            skipped_notes.append(f"seq={ex.get('seq')} {ex.get('college_code')} {ex.get('college_name')}({ex.get('reason')})")
    seg_notes = []
    for iss in rep.segment_issues[:3]:
        seg_notes.append(iss.detail)
    notes = "；".join(skipped_notes + seg_notes) or "全部通过"
    seq_status = f"{ok_docs}/{total_docs} 通过（共 {parsed_total:,} 条，断号 {missing_total}）"
    return (
        f"| {year} | {total_docs} 份 | {seq_status} | {len(rep.field_issues)} 异常 | "
        f"校验 {rep.segment_checked_count:,} 条 / 异常 {len(rep.segment_issues)} 条 | {notes} |"
    )


def write_verification_report(output_path=None):
    """Run 4 verification checks on both 2025 and 2026 and write docs/verification-report.md."""
    report_path = Path(output_path) if output_path else Path(settings.BASE_DIR) / "docs" / "verification-report.md"
    excel_2026 = Path(settings.BASE_DIR) / "贵州省2026年高考投档情况汇总（物理+历史+分析）.xlsx"
    r25 = audit_admission_results(2025)
    r26 = audit_admission_results(2026, excel_path=excel_2026 if excel_2026.exists() else None)
    ar_doc_total = len(r25.document_checks) + len(r26.document_checks)
    seg_doc_total = SourceDocument.objects.filter(source__source_type=Source.SourceType.SCORE_SEGMENT).count()

    lines = [
        "# 2025 & 2026 投档/录取数据质量核验报告",
        "",
        f"本文档记录全部 {ar_doc_total} 份官方投档/录取 PDF 与 {seg_doc_total} 份一分一段 PDF 的自动化 4 道复核结果。",
        "",
        "## 一、复核总览",
        "",
        "| 年份 | 官方 PDF 数 | PDF 序号连续性 | 字段合法性 | 一分一段位次校验 | 备注 |",
        "| --- | ---: | --- | --- | --- | --- |",
        _format_summary_row(2025, r25),
        _format_summary_row(2026, r26),
        "",
    ]
    if r26.excel_reconciliation:
        rec = r26.excel_reconciliation
        lines.extend([
            f"## 二、2026 与第三方汇总表（{rec['excel_total']:,} 条）全量交叉对账",
            "",
            f"- Excel 记录数：`{rec['excel_total']:,}` 条（唯一键 `{rec['excel_unique_keys']:,}`）",
            f"- 官方 PDF 入库总行数：`{rec['db_row_total']:,}` 条",
            f"- **分数 / 位次 / 投档数数值差异：`{len(rec['value_mismatches'])}` 条**",
            f"- **仅 Excel 有而官方 PDF 漏掉：`{len(rec['only_in_excel'])}` 条**",
            f"- 完全一致：`{rec['exact_matches']:,}` 条（另有 `{len(rec['name_diffs'])}` 条仅为下划线/空格符号微小格式差异）",
            f"- 仅官方 PDF 独有：`{rec['only_in_pdf_count']:,}` 条（来自官方补全的本科提前批 A/B 段及高职提前批）",
            "",
        ])

    for year, rep in ((2025, r25), (2026, r26)):
        lines.extend([
            f"## {'三' if year == 2025 else '四'}、{year} 年逐份官方 PDF 核验明细",
            "",
            "| 文档 ID | 解析器 | 原表最大序号 | 识别条数 | 入库条数 | 断号数 | 状态 | 文档标题 |",
            "| ---: | --- | ---: | ---: | ---: | ---: | --- | --- |",
        ])
        for d in rep.document_checks:
            status = "OK" if d["ok"] else "FAIL"
            lines.append(
                f"| {d['document_id']} | `{d['parser']}` | {d['max_seq']:,} | {d['parsed_rows']:,} | {d['db_count']:,} | {d['missing_count']} | {status} | {d['title']} |"
            )
        lines.append("")

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def _file_entry(path, base_dir, description, rows):
    size_bytes = path.stat().st_size
    sha256 = _sha256_file(path)
    return {
        "rel_path": str(path.relative_to(base_dir)),
        "path": str(path),
        "description": description,
        "rows": rows,
        "size_bytes": size_bytes,
        "size_human": _human_size(size_bytes),
        "sha256": sha256,
    }


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _human_size(num):
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024.0:
            return f"{num:.2f} {unit}" if unit != "B" else f"{int(num)} B"
        num /= 1024.0
    return f"{num:.2f} TB"


def _parse_notes_dict(notes):
    parts = [p.strip() for p in (notes or "").split("；") if p.strip()]
    result = {"result_kind": parts[0] if parts and "：" not in parts[0] else ""}
    for part in parts:
        if "：" in part:
            k, v = part.split("：", 1)
            result[k.strip()] = v.strip()
    return result


def _to_int_or_blank(text):
    return int(text) if text and text.isdigit() else None


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _sql_literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(value) if math.isfinite(value) else "NULL"
    text = str(value).replace("'", "''")
    return f"'{text}'"
