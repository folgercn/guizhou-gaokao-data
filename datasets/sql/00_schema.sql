-- 贵州高考志愿公开数据集标准 SQL 表结构（面向 SQLite 3，可按需适配 MySQL 8 / PostgreSQL）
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
