# 公开 SQL 数据集使用指南（IT / 数据分析 / 开发者专享）

本目录提供**不依赖 Django 框架**的纯标准 SQL 建表与数据脚本（兼容 **SQLite 3**、并可轻松适配 MySQL 8 / PostgreSQL），适合用 SQL、Python、Pandas、DBeaver、Metabase 等工具直接进行志愿分析与二次开发。

---

## 一、文件清单

| 文件 | 用途与内容 | 记录数 | 体积 |
| --- | --- | ---: | ---: |
| `00_schema.sql` | 建表语句（10 张表）+ 高频查询索引 + `v_admission_results_2025_2026` 两年对比视图 | 建表脚本 | 6.40 KB |
| `01_colleges_and_majors.sql` | 全国高校库（3,082 所）+ 国家专业类（370）+ 国家专业目录（2,331）+ 院校排名（7,290）+ 数据源（48） | 13,121 | 1.58 MB |
| `02_score_segments_2025_2026.sql` | 2025 与 2026 贵州普通类物理/历史一分一段表 | 2,407 | 143.89 KB |
| `03_admission_results_2025.sql` | 2025 贵州普通类全部 12 份官方 PDF 投档/录取全量数据 | 38,212 | 11.73 MB |
| `04_admission_results_2026.sql` | 2026 贵州普通类全部 20 份官方 PDF 投档/录取全量数据 | 39,463 | 12.35 MB |
| `05_enrollment_plans_2026.sql` | 2026 贵州招生计划（物理类 21,450 条全量 + 历史类 651 条部分） | 22,101 | 3.09 MB |
| `optional/06_charter_facts_and_major_metrics.sql.gz` | **可选扩展包**：82,143 条招生章程避坑事实 + 67,262 条阳光高考专业满意度/推荐指标 | 149,405 | 6.05 MB |

---

## 二、快速导入 SQLite 3

```bash
# 1. 创建数据库并导入核心表（约 3~5 秒）
sqlite3 guizhou_gaokao.db < datasets/sql/00_schema.sql
sqlite3 guizhou_gaokao.db < datasets/sql/01_colleges_and_majors.sql
sqlite3 guizhou_gaokao.db < datasets/sql/02_score_segments_2025_2026.sql
sqlite3 guizhou_gaokao.db < datasets/sql/03_admission_results_2025.sql
sqlite3 guizhou_gaokao.db < datasets/sql/04_admission_results_2026.sql
sqlite3 guizhou_gaokao.db < datasets/sql/05_enrollment_plans_2026.sql

# 2. 【可选】如需同时查章程避坑条款与专业满意度，再导入扩展包：
gzip -dc datasets/sql/optional/06_charter_facts_and_major_metrics.sql.gz | sqlite3 guizhou_gaokao.db
```

---

## 三、常用分析 SQL 示例

### 1. 查询某位次区间 2026 vs 2025 两年投档位次对比（直接使用内置视图）
```sql
SELECT
    college_name,
    province,
    ownership,
    is_985,
    is_211,
    major_name,
    min_score_2026,
    min_rank_2026,
    min_score_2025,
    min_rank_2025,
    rank_diff_26_vs_25
FROM v_admission_results_2025_2026
WHERE track = 'physics'
  AND batch_name = '本科批'
  AND exam_type = '一般统考生'
  AND min_rank_2026 BETWEEN 22000 AND 28000
  AND (major_name LIKE '%计算机%' OR major_name LIKE '%软件%' OR major_name LIKE '%电子信息%')
ORDER BY min_rank_2026 ASC
LIMIT 30;
```

### 2. 分数换算位次（输入 2026 物理 565 分，查同分段累计人数区间）
```sql
SELECT score, segment_count, cumulative_count, cumulative_ratio
FROM score_segments
WHERE year = 2026 AND track = 'physics' AND score BETWEEN 560 AND 570
ORDER BY score DESC;
```

### 3. 结合 2026 招生计划与章程避坑事实查体检/语种限制（需先导入 optional 包）
```sql
SELECT c.name, f.fact_type, f.keyword, f.snippet
FROM charter_facts f
JOIN colleges c ON c.id = f.college_id
WHERE c.name = '电子科技大学'
  AND f.fact_type IN ('body_limit', 'language_limit', 'adjustment');
```

> **提示**：如果您想直接把包含完整检索页面的 **18 页 Web 网站**架设在本地或内网，请查看 [`docs/DEPLOY.md`](../../docs/DEPLOY.md)。
