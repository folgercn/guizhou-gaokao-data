# 数据维护命令

## 院校核验

生成院校核验证据：

```bash
.venv/bin/python manage.py build_college_evidence
```

刷新院校核验状态：

```bash
.venv/bin/python manage.py audit_colleges
```

审计明显由 OCR/切行产生的无效院校：

```bash
.venv/bin/python manage.py audit_invalid_colleges --limit 0
```

确认无误后只标记为“已废弃”，不删除原始记录：

```bash
.venv/bin/python manage.py audit_invalid_colleges --fix --limit 0
.venv/bin/python manage.py audit_colleges --show-issues --issue-limit 20
.venv/bin/python manage.py mark_plan_major_quality --year 2026 --apply
```

查看已废弃院校关联的招生单元，后续用于修复解析归属：

```bash
.venv/bin/python manage.py audit_rejected_admission_units --limit 50
.venv/bin/python manage.py audit_rejected_admission_units --year 2026 --track physics --limit 50
.venv/bin/python manage.py audit_rejected_admission_units --year 2026 --track history --limit 50
.venv/bin/python manage.py repair_rejected_admission_units --year 2026
.venv/bin/python manage.py repair_rejected_admission_units --year 2026 --apply
```

页面核验入口：

- `/data-todo/`：汇总当前数据待办，集中进入缺章程、缺录取、计划质量和院校核验问题。
- `/completeness/`：按院校科类查看缺章程、缺录取结果、计划质量问题、未关联专业目录。
- `/colleges/?status=needs_review`：主管部门、办学层次等字段有冲突。
- `/colleges/?status=pending`：证据源不足，后续补来源。
- `/colleges/?status=rejected`：明显无效或已废弃院校记录。
- `/colleges/?ownership=public`：公办院校。
- `/colleges/?ownership=private`：民办院校。
- `/colleges/?ownership=sino_foreign`：中外合作办学院校。
- `/colleges/?has_conflict=1`：只看字段冲突院校。
- `/colleges/verification-issues/`：查看院校待核验/需复核原因、候选院校和招生计划使用。
- `/colleges/verification-issues/?reason=字段冲突`：只看字段冲突。
- `/colleges/verification-issues/?reason=证据源不足`：只看证据源不足。

## 招生计划专业质量

专业目录关联：

```bash
.venv/bin/python manage.py link_admission_majors --year 2026
```

标记特殊类型：

```bash
.venv/bin/python manage.py mark_special_plan_majors --year 2026
```

标记质量状态：

```bash
.venv/bin/python manage.py mark_plan_major_quality --year 2026
```

质量汇总：

```bash
.venv/bin/python manage.py audit_plan_major_quality --year 2026 --limit 10
.venv/bin/python manage.py audit_unlinked_plan_majors --year 2026 --review-status pending --quality-status unlinked --limit 20
```

复核进度：

```bash
.venv/bin/python manage.py audit_plan_major_review --year 2026 --issues-only --limit 10
```

当前数据待办和处理入口：

```bash
.venv/bin/python manage.py audit_data_todo
```

质量正常的计划专业可批量确认为已核验，避免和真正问题混在一起：

```bash
.venv/bin/python manage.py mark_plan_major_review --year 2026 --quality-status ok --current-review-status pending --status confirmed --note 自动确认质量正常专业
.venv/bin/python manage.py mark_plan_major_review --year 2026 --quality-status ok --current-review-status pending --status confirmed --note 自动确认质量正常专业 --apply
```

已识别为预科、试验班、军警等特殊招生项时，可按特殊类型精确批量确认；艺术类和 OCR 疑似先人工看样例：

```bash
.venv/bin/python manage.py mark_plan_major_review --year 2026 --quality-status manual_review --special-type preparatory --current-review-status pending --status confirmed --note 自动确认已识别预科特殊招生项
.venv/bin/python manage.py mark_plan_major_review --year 2026 --quality-status manual_review --special-type preparatory --current-review-status pending --status confirmed --note 自动确认已识别预科特殊招生项 --apply
```

页面核验入口：

- `/enrollment-plans/`：按年份、科类、批次、院校、专业查询贵州招生计划。
- `/enrollment-plans/?track=physics&quality_status=unlinked`：首选物理且未关联专业目录的招生计划。
- `/enrollment-plans/?track=history&special_type=preparatory`：首选历史预科计划。
- `/enrollment-plans/?sino_foreign=1`：只看中外合作/联合培养计划。
- `/enrollment-plans/?adjustment=1`：只看存在专业调剂的专业组。
- `/enrollment-plans/?tuition_min=30000`：只看高学费计划，用于筛中外合作、民办高收费等风险。
- `/majors/`：查询国家专业目录。
- `/majors/?kind=category`：查询国家专业类目录。
- `/plan-majors/?track=physics`：普通类首选物理。
- `/plan-majors/?track=history`：普通类首选历史。
- `/plan-majors/?quality_status=ocr_suspect`：疑似 OCR 噪声。
- `/plan-majors/?quality_status=unlinked`：未关联专业目录。
- `/plan-majors/?quality_status=manual_review`：需人工复核。

## 录取结果和一分一段

页面查询入口：

- `/admission-results/`：按年份、科类、批次、院校、专业查询录取/投档结果。
- `/admission-results/?year=2025&track=physics&batch=本科批`：2025 首选物理本科批。
- `/admission-results/?year=2025&track=history&batch=本科批`：2025 首选历史本科批。
- `/score-segments/`：按年份、科类、分数区间查询一分一段。
- `/score-segments/?year=2026&track=physics&score_min=500&score_max=650`：物理类分数区间。
- `/score-segments/?year=2026&track=history&score_min=500&score_max=650`：历史类分数区间。

查看顺序建议：

1. 先看 `/completeness/`，确认目标院校科类是否缺章程或录取结果。
2. 再看 `/enrollment-plans/`，确认专业组、组内专业、计划数、学费、校区和调剂信息。
3. 用 `/admission-results/` 查往年最低位次，最低分只做辅助。
4. 最后用 `/score-segments/` 把分数换算到 2026 位次区间。

## 院校详情

院校详情页展示：

- 基础资料：985、211、双一流、公办/民办/中外合作、主管部门、官网、招生网。
- 核验证据：教育部名单、阳光高考院校库、招生章程等来源对照。
- 关联章程：可点开原始章程文档。
- 院校排名：展示已采集的排名来源。
- 专业评价指标：展示专业满意度、推荐指数、推荐人数等阳光高考指标。

## 章程事实

页面查询入口：

- `/charter-facts/`：跨院校查询招生章程结构化事实。
- `/charter-facts/?fact_type=adjustment`：专业调剂相关片段。
- `/charter-facts/?fact_type=transfer_major`：转专业相关片段。
- `/charter-facts/?fact_type=sino_foreign`：中外合作相关片段。
- `/charter-facts/?fact_type=body_limit`：体检限制相关片段。
- `/charter-facts/?fact_type=language_limit`：语种限制相关片段。

## 基础质量审计

```bash
.venv/bin/python manage.py audit_data_quality
```

该命令用于确认数据源、原始文档、招生章程、院校、计划和录取结果的基础完整性。
