# 贵州2027普通类高考志愿资料库

面向贵州省 2027 年普通类高考志愿填报。系统优先解决资料完整性、来源追溯、招生章程留存和多人复用。

## 技术栈

- Django 5.2 LTS
- SQLite
- Django Admin
- Scrapy/trafilatura/requests/BeautifulSoup/pypdf

## 快速启动

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py seed_sources
.venv/bin/python manage.py collect_sources --limit 3
.venv/bin/python manage.py collect_charters --pages 1 --max-schools 20
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

访问：

- 首页：http://127.0.0.1:8000/
- 后台：http://127.0.0.1:8000/admin/
- 采集日志：http://127.0.0.1:8000/logs/

## 数据原则

- 只做普通类：首选物理、首选历史。
- 公共资料全用户共享：政策、院校、专业、招生计划、录取结果、招生章程。
- 学生档案和志愿方案按家庭空间隔离，支持儿子同学多人复用。
- 每条采集数据保留来源 URL、采集时间、原始文件 SHA256、本地保存路径和日志。
- 数据源后台可配置并发数、请求超时、重试次数、下载间隔和采集间隔。
- 志愿分析以院校专业组为核心，不只看学校：院校 -> 专业组 -> 组内专业 -> 调剂风险。

## 当前重点源

- 贵州省招生考试院
- 贵州省普通高校招生考试考生综合信息平台
- 阳光高考招生章程
- 阳光高考院校库
- 2026 贵州普通类一分一段：物理类、历史类

## 后续采集路线

1. 完整保存官方网页、PDF、招生章程原文。
2. 扩展 Scrapy 采集器，逐步全量保存阳光高考招生章程。
3. 逐步解析一分一段、招生计划、录取结果。
4. 增加数据完整性报表：缺章程、缺计划、缺录取位次、缺专业组内专业。

维护命令见 `docs/operations.md`。
