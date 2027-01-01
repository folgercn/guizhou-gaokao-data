# 网站本地架设与运维手册（IT 专业人员专享）

本手册指导技术人员在本地或内网服务器 **30 秒一键恢复整套 Django 5.2 高考志愿资料库网站**（包含全部 18 个查询/审计页面，以及 `44.27 万` 条脱敏后的完整公共业务数据：2025/2026 投档录取、一分一段、招生计划、全国高校核验证据、7,290 条院校排名、2,953 份章程覆盖、8.21 万条章程结构化避坑条款及 6.73 万条专业满意度指标）。

---

## 一、环境要求

- Python `>= 3.12`
- 如需重新解析官方原始 PDF（仅增量爬取时需要）：系统需安装 `poppler`（提供 `pdftotext` 工具，macOS: `brew install poppler`，Ubuntu/Debian: `sudo apt-get install poppler-utils`）。
- 仅运行网站和恢复公开数据库快照：**纯 Python 环境即可，无需额外系统工具**。

---

## 二、30 秒本地架设网站（含全量脱敏业务数据）

```bash
# 1. 克隆仓库
git clone https://github.com/folgercn/guizhou-gaokao-data.git
cd guizhou-gaokao-data

# 2. 创建虚拟环境并安装依赖
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. 初始化空数据库结构
.venv/bin/python manage.py migrate

# 4. 一键导入公开脱敏全量网站数据（来自 datasets/site_db/guizhou_gaokao_site_public.sql.gz）
#    注：该快照已彻底剔除用户账号、家庭空间、学生档案等隐私表，并自动校验外键完整性
.venv/bin/python manage.py load_public_site_db

# 5. 创建你自己的本地登录管理员账号（因快照不含原管理员密码）
.venv/bin/python manage.py createsuperuser

# 6. 启动网站
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

启动后在浏览器打开 `http://127.0.0.1:8000/`，用第 5 步创建的账号登录即可使用全部页面。

> 如果本地数据库已有旧数据、希望强制用公开快照覆盖还原，执行：
> ```bash
> .venv/bin/python manage.py load_public_site_db --force
> ```

---

## 三、网站核心页面路由一览

| 页面分类 | 路由路径 | 核心功能说明 |
| --- | --- | --- |
| **投档录取查询** | `/admission-results/` | 支持按 **2026 / 2025 年份**、物理/历史科类、批次/征集轮次、**位次区间**、分数区间、学校/专业及招考类型检索 |
| **一分一段查询** | `/score-segments/` | 支持 **2026 / 2025 年份**、物理/历史及分数区间检索累计位次 |
| **招生计划查询** | `/enrollment-plans/` | 按物理/历史、院校专业组、高学费、中外合作、调剂风险筛选 2026 计划 |
| **院校库与详情** | `/colleges/`、`/colleges/<id>/` | 查 985/211/双一流、公办民办、多源核验证据、排名、专业满意度、关联章程 |
| **专业目录** | `/majors/` | 查询国家本科/专科专业目录与专业类目录 |
| **招生章程与避坑事实** | `/charters/`、`/charter-facts/` | 跨学校按关键词检索 8.21 万条章程体检、语种、单科、调剂、转专业条款 |
| **数据完整性与待办** | `/completeness/`、`/data-todo/` | 按院校科类追踪缺章程、缺录取、计划质量问题 |
| **数据治理与源管理** | `/sources/`、`/documents/`、`/plan-majors/`、`/ppocr-plan/`、`/colleges/verification-issues/`、`/admission-units/rejected/`、`/logs/` | 官方数据源配置、原始文档溯源、计划质量审核、PP-OCR 校对与采集日志 |
| **后台管理** | `/admin/` | Django Admin 原生管理后台（含家庭空间与学生档案录入入口） |

---

## 四、开发者常用维护命令（增量更新、复核与重新导出）

```bash
# 1. 解析并入库指定年份官方投档/录取 PDF
.venv/bin/python manage.py parse_admission_results --year 2026 --force

# 2. 对指定年份投档结果执行 4 道自动复核（支持传入第三方 Excel 交叉对账）
.venv/bin/python manage.py audit_admission_results --year 2026

# 3. 解析并入库一分一段 PDF
.venv/bin/python manage.py parse_score_segments --force

# 4. 全局数据质量与待办审计
.venv/bin/python manage.py audit_data_quality
.venv/bin/python manage.py audit_data_todo

# 5. 重新导出全套公开数据集（datasets/excel/ + datasets/sql/ + datasets/site_db/ + MANIFEST + 核验报告）
.venv/bin/python manage.py export_public_dataset
```

更多数据源清洗与后台巡检命令请参考 [docs/operations.md](operations.md) 与 [docs/data-design.md](data-design.md)。

如需为大模型客户端（Antigravity / Cursor / Claude Desktop 等）提供只读 MCP 直读接口及在线申请页 `/mcp-guide/`，请参考 [docs/MCP.md](MCP.md)。

---

## 五、GitHub Actions 自动 CI/CD 流水线

项目采用一体化自动 CI/CD 工作流 [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml)，将测试门禁与生产发布串联，避免“未测先上线”：

- **触发与门禁机制**
  - **Pull Request（目标 `main`）**：仅运行 `CI / Test`（Python 语法编译检查、Django 系统检查、迁移一致性检查及 19 个稳定测试模块），同一 PR 的新提交自动取消旧运行。
  - **推送 / 合并到 `main`**：先执行 `CI / Test`；**仅当测试全部通过**后才会串联触发 `Deploy to Production`，测试失败时自动阻断发布。
  - **手动触发（`workflow_dispatch`）**：提供两个可选参数：
    - `force_reload_db`（默认 `false`）：强制重载公开网站数据库快照（向部署脚本传递 `FORCE_RELOAD_DB=1`）。
    - `skip_ci`（默认 `false`）：紧急回滚/发布时跳过 `CI / Test` 直接部署。
- **部署后自动健康检查与烟雾测试**
  - 若服务器本机 `guizhou-gaokao-mcp` 服务已启用（`systemctl is-enabled`），强制校验其处于运行状态且 `http://127.0.0.1:8001/healthz` 返回正常。
  - 对生产 HTTPS 核心入口执行带重试的 HTTP 200 烟雾测试：`/`（含标题内容校验）、`/admission-results/`、`/colleges/`、`/mcp-guide/`、`/accounts/login/` 与 `/static/css/app.css`，并在 GitHub Actions Summary 输出本次部署报告。
- **所需 GitHub Secrets**
  - `DEPLOY_HOST`：生产服务器地址
  - `DEPLOY_USER`：部署用户
  - `DEPLOY_SSH_KEY`：部署私钥
  - `DEPLOY_HOST_KEY`：服务器 SSH 公钥指纹（`known_hosts`）
- **推荐仓库设置**
  - 开启 `main` 分支保护，将 `CI / Test` 设为 Required Status Check；
  - 开启 `Allow auto-merge`（自动合并）与 `Automatically delete head branches`（合并后自动清理功能分支）；
  - 可在 GitHub Environment `production` 中限制 Deployment branches 仅允许 `main`（避免手动触发误发布非主分支代码）。

---

## 六、网站流量统计（百度统计）

项目已内置百度统计异步脚本注入，仅在公开页面加载（后台运维路由如 `/ops/`、`/data-todo/` 等会自动排除），前台不展示可见计数器。

1. 前往百度统计（`https://tongji.baidu.com`）添加站点域名（例如 `gaokao.d-gz.com`），获取统计代码 `https://hm.baidu.com/hm.js?<32位ID>` 中的 **32 位站点 ID**。
2. 在生产服务器 `/opt/guizhou-gaokao-data/.env` 中配置（由 `prod_settings.py` 加载，且不在 CI/CD `rsync` 同步目录内，发布不会覆盖）：
   ```dotenv
   BAIDU_TONGJI_SITE_ID=<32位ID>
   ```
3. 重启 Web 服务使环境变量生效。留空或未设置时不会加载统计脚本。
4. 在百度统计后台点击「代码安装检查」确认生效。为保证 `hm.gif` 跨域来源校验与流量归因正常，项目已将 `SECURE_REFERRER_POLICY` 设置为 `strict-origin-when-cross-origin`（保持与现代浏览器默认一致，不向第三方泄露路径与查询参数）。
