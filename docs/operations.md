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

- `/colleges/?status=needs_review`：主管部门、办学层次等字段有冲突。
- `/colleges/?status=pending`：证据源不足，后续补来源。
- `/colleges/?status=rejected`：明显无效或已废弃院校记录。
- `/colleges/?ownership=public`：公办院校。
- `/colleges/?ownership=private`：民办院校。
- `/colleges/?ownership=sino_foreign`：中外合作办学院校。
- `/colleges/?has_conflict=1`：只看字段冲突院校。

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
```

页面核验入口：

- `/plan-majors/?track=physics`：普通类首选物理。
- `/plan-majors/?track=history`：普通类首选历史。
- `/plan-majors/?quality_status=ocr_suspect`：疑似 OCR 噪声。
- `/plan-majors/?quality_status=unlinked`：未关联专业目录。
- `/plan-majors/?quality_status=manual_review`：需人工复核。

## 基础质量审计

```bash
.venv/bin/python manage.py audit_data_quality
```

该命令用于确认数据源、原始文档、招生章程、院校、计划和录取结果的基础完整性。
