<div align="center">

# 贵州省普通类高考志愿公开数据集与本地资料库系统（2025–2026）

**面向贵州考生、家长、老师与开发者的开源高考投档数据仓库**

[![Province](https://img.shields.io/badge/省份-贵州普通类(物理%2F历史)-1F4E78?style=flat-square)](#)
[![Years](https://img.shields.io/badge/覆盖年份-2025_%26_2026-2E7D32?style=flat-square)](#)
[![Records](https://img.shields.io/badge/投档录取记录-77,675条-0277BD?style=flat-square)](#)
[![Colleges](https://img.shields.io/badge/高校库-3,082所-6A1B9A?style=flat-square)](#)
[![Accuracy](https://img.shields.io/badge/36份官方PDF溯源-0断号_%2F_0数值差异-D84315?style=flat-square)](docs/verification-report.md)
[![Stack](https://img.shields.io/badge/Tech-Excel_%7C_SQL_%7C_Django_5.2-37474F?style=flat-square)](#)

</div>

---

> **一句话看懂怎么用本仓库**：
> - **不会电脑编程 / 不需要搭网站** → 直接点进 [`datasets/excel/`](datasets/excel/) 下载 Excel 表格即可查分数、查位次、筛专业！
> - **IT 专业 / 数据分析 / 想在本地把 18 页网站跑起来** → 看 [`datasets/sql/README.md`](datasets/sql/README.md) 或 [`docs/DEPLOY.md`](docs/DEPLOY.md)。

---

## 一、请按需选择你的入口（严格分流）

### 入口 A：我是家长 / 考生 / 老师（直接下载 Excel 表格，零技术门槛）

直接下载下面 **4 个已经排好版、带筛选表头和学校标签（985/211/双一流/公办民办）的 Excel 文件**（点击文件后点右上角 `Download raw file` / `Raw` 即可保存）：

| 表格文件 | 包含数据（物理 + 历史全批次） | 体积 | 详细用法说明 |
| --- | --- | ---: | --- |
| [贵州省2026年高考普通类投档录取汇总.xlsx](datasets/excel/%E8%B4%B5%E5%B7%9E%E7%9C%812026%E5%B9%B4%E9%AB%98%E8%80%83%E6%99%AE%E9%80%9A%E7%B1%BB%E6%8A%95%E6%A1%A3%E5%BD%95%E5%8F%96%E6%B1%87%E6%80%BB.xlsx) | **39,463 条**（物理 27,636 + 历史 11,827，含提前批 A/B/C、本科及 1/2 次征集、高职提前批及征集） | 3.82 MB | [Excel 家长使用手册](datasets/excel/README.md) |
| [贵州省2025年高考普通类投档录取汇总.xlsx](datasets/excel/%E8%B4%B5%E5%B7%9E%E7%9C%812025%E5%B9%B4%E9%AB%98%E8%80%83%E6%99%AE%E9%80%9A%E7%B1%BB%E6%8A%95%E6%A1%A3%E5%BD%95%E5%8F%96%E6%B1%87%E6%80%BB.xlsx) | **38,212 条**（物理 26,167 + 历史 12,045，已补齐旧方法漏掉的 198 条记录） | 3.77 MB | [Excel 家长使用手册](datasets/excel/README.md) |
| [贵州省2025-2026年高考普通类一分一段表.xlsx](datasets/excel/%E8%B4%B5%E5%B7%9E%E7%9C%812025-2026%E5%B9%B4%E9%AB%98%E8%80%83%E6%99%AE%E9%80%9A%E7%B1%BB%E4%B8%80%E5%88%86%E4%B8%80%E6%AE%B5%E8%A1%A8.xlsx) | **2,407 条**（2026 物理/历史 + 2025 物理/历史官方分数段与累计位次） | 81.81 KB | [Excel 家长使用手册](datasets/excel/README.md) |
| [全国普通高校基础信息与专业目录.xlsx](datasets/excel/%E5%85%A8%E5%9B%BD%E6%99%AE%E9%80%9A%E9%AB%98%E6%A0%A1%E5%9F%BA%E7%A1%80%E4%BF%A1%E6%81%AF%E4%B8%8E%E4%B8%93%E4%B8%9A%E7%9B%AE%E5%BD%95.xlsx) | **3,082 所高校**（含省市、公办/民办、官网）+ **2,331 个国家专业** + **370 个专业类** | 288.28 KB | [Excel 家长使用手册](datasets/excel/README.md) |

> **家长 3 步选志愿法**（详见 [datasets/excel/README.md](datasets/excel/README.md)）：
> 1. 打开《一分一段表》，找到孩子分数对应的 **累计人数（全省位次）**；
> 2. 打开《2026 投档汇总》和《2025 投档汇总》的“物理类”或“历史类”工作表，用表头下拉箭头按 **最低位次区间** 筛选（例如 24,000～28,000 名）；
> 3. 再结合表格里自带的 **办学性质（公办/民办/中外合作）** 与 **招考类型（一般统考/国家专项/地方专项）** 排除不可接受项。

---

### 入口 B：我是 IT 专业人员 / 数据分析师 / 开发者

您可以根据需要选择「纯 SQL 分析」或「30 秒整站部署」：

| 需求方向 | 存放路径 | 说明文档 |
| --- | --- | --- |
| **直接用 SQL / Python / BI 分析数据** | [`datasets/sql/`](datasets/sql/)（含建表、2025/2026 对比视图、6 个分主题 SQL + 可选 `optional/` 章程避坑压缩包） | **[SQL 数据集说明与查询案例](datasets/sql/README.md)** |
| **把整套 18 页全功能 Web 网站跑在本地** | [`datasets/site_db/guizhou_gaokao_site_public.sql.gz`](datasets/site_db/guizhou_gaokao_site_public.sql.gz)（25.49 MB，44.27 万条全量脱敏网站业务数据） + Django 5.2 源码 | **[IT 网站架设与运维手册](docs/DEPLOY.md)** |
| **让大模型（LLM）通过 MCP 直读查询数据** | `admissions/mcp_server.py`（8 个只读工具，Streamable HTTP + Bearer Token 鉴权） + `/mcp-guide/` 申请页 | **[MCP 接入与部署手册](docs/MCP.md)** |
| **核查文件 SHA-256 与 36 份官方 PDF 链接** | [`datasets/MANIFEST.md`](datasets/MANIFEST.md) | **[全量数据质量核验报告](docs/verification-report.md)** |

---

## 二、仓库目录导航

```text
.
├── README.md                          # 本页：总览与人群分流入口
├── datasets/                          # ★ 公开数据集中心（无需运行代码即可取数）
│   ├── MANIFEST.md                    # 所有导出文件 SHA-256 与 36 份官方 PDF 原文链接
│   ├── excel/                         # 【非技术用户】4 份精排 Excel + 家长使用说明
│   ├── sql/                           # 【开发者/数据分析】建表脚本、两年对比视图、分主题 SQL + 说明
│   │   └── optional/                  # 可选扩展包：8.21 万条章程避坑条款 + 6.73 万条专业满意度 (.sql.gz)
│   └── site_db/                       # 【整站部署】脱敏全量网站业务库快照 (.sql.gz)
├── docs/                              # 技术与核验文档
│   ├── DEPLOY.md                      # 【IT 专业】30 秒网站架设、数据恢复与采集运维手册
│   ├── MCP.md                         # 【LLM 接入】只读 MCP 服务（8 个工具）接入与部署手册
│   ├── verification-report.md         # 2025/2026 全量 4 道硬核复核报告（含第三方 Excel 交叉对账）
│   ├── data-design.md                 # 核心业务建模说明（院校 -> 专业组 -> 专业 -> 调剂风险）
│   └── operations.md                  # 数据清洗、质检与后台维护命令参考
├── admissions/                        # Django 核心应用：官方采集器、bbox 解析器、4 道复核、导出/恢复与 18 页前端
├── accounts/                          # 多家庭空间与学生档案模型（纯代码模型，仓库不含任何个人数据）
├── config/ & templates/ & static/     # Django 工程配置、页面模板与样式
├── manage.py & requirements.txt       # 启动入口与 Python 依赖
```

---

## 三、我们做了什么（完整工作与数据成果）

### 1. 做了哪些事
1. **官方原始 PDF 全量采集与 SHA-256 溯源**：
   - 从贵州省招生考试院官网“阳光平台”与“资料下载”抓取 **2025 年（12 份投档/录取 + 2 份一分一段）** 与 **2026 年（20 份投档/录取 + 2 份一分一段）** 共 **36 份官方原始 PDF**，全部留存 URL 与原件 SHA-256。
   - 同步汇集教育部全国高等学校名单、阳光高考院校库、**2,953 份高校招生章程**、**7,290 条院校榜单排名**、**67,262 条专业满意度/推荐人数**、**2,701 条国家专业/专业类目录**，以及 **2026 贵州物理类招生计划（21,450 条全量 + 历史类 651 条）**。
2. **攻克 PDF 解析漏行与错位痛点**：
   - 经实测，省招考院公布的投档/录取表均为**原生矢量文字 PDF**（非扫描图片），**不能走易错的 OCR，也不适合脆弱的裸文本正则**（旧行级正则曾漏掉 2025 物理本科批 `130` 条含 `5A0` 类字母数字代码行与高职提前批 `68` 条，共漏 `198` 条）。
   - 我们实现了 `pdftotext -bbox` 坐标提取 + **表头自适应列识别** + **基于“多行垂直重心对齐”的动态规划行切分**（[admission_result_parser.py](admissions/services/admission_result_parser.py)），精准解决长专业名/长校名 2～3 行折行串行、2025/2026 提前批列顺序反转（`录取人数/志愿` 互换）、`征集` 非整数字段及 `5A0` 编码问题。
3. **4 道自动化硬校验闭环**（[admission_result_audit.py](admissions/services/admission_result_audit.py)）：
   - **序号 `1..N` 连续性校验**：32 份投档/录取 PDF **100% 零断号、零漏行**；
   - **字段合法性与分数-位次单调性校验**：空/脏院校名、0 投档与分位次矛盾均为 **0 条**；
   - **2025 & 2026 官方一分一段位次区间校验**：2026 年 `38,631` 条有分位次记录 **0 条越界**；2025 年 `36,140` 条中 `36,139` 条完全落入区间（仅 1 条因原表《香港中文大学人文类》622 分/744 位特殊投档口径引起，已核对官方 PDF 原件留证）；
   - **外部汇总表全量交叉对账**：将 2026 年入库数据与一份流传较广的 38,460 条第三方汇总 Excel 逐键逐值比对，**投档数 / 最低分 / 最低位次数值差异 0 条、仅第三方有 0 条**，且我们的官方数据集额外补全了对方缺失的 **1,003 条提前批 A/B 段与高职提前批记录**。
4. **抽取 8.21 万条招生章程避坑条款 & 建成 18 页 Web 资料库**：
   - 从全国 2,881 份招生章程文本抽取学费、色盲/色弱体检、语种、单科线、调剂退档、中外合作、异地校区、转专业等 **82,143 条结构化事实**，打包于网站全量快照及 `optional/` 扩展 SQL 中。
   - 建成 18 个页面涵盖筛选查询与数据质检，并编写 `export_public_dataset` 与 `load_public_site_db` 实现**零隐私脱敏打包与 30 秒整站一键复原**。

### 2. 核心数据规模总表

| 数据资产 | 数量 | 覆盖范围与说明 |
| --- | ---: | --- |
| **2026 贵州普通类投档/录取结果** | **39,463 条** | 物理 27,636 + 历史 11,827（覆盖提前批 A/B/C、本科及 1/2 次征集、高职提前批/专科及 1/2 次征集） |
| **2025 贵州普通类投档/录取结果** | **38,212 条** | 物理 26,167 + 历史 12,045（已用新版坐标解析器全量修复，补齐原漏掉的 198 条） |
| **2025–2026 贵州一分一段表** | **2,407 条** | 2026 物理 640 / 历史 561；2025 物理 626 / 历史 580 |
| **2026 贵州招生计划** | **22,101 条** | 物理类全量 21,450 条 + 历史类部分 651 条 |
| **全国高校库与核验证据** | **3,082 所 / 44,426 条** | 含 985 / 211 / 双一流、公办民办、主管部门、官网招生网、7,290 条院校排名 |
| **国家专业目录与专业类** | **2,331 + 370 条** | 覆盖本科与高职（专科）两级目录 |
| **招生章程与结构化避坑事实** | **2,953 份 / 82,143 条** | 9 类关键填报限制条款原文切片 |
| **专业满意度与推荐指标** | **67,262 条** | 来自阳光高考高校专业评价数据 |

---

## 四、快速预览（三类典型用法）

- **查历年同位次学校**（不懂代码的家长）：打开 `datasets/excel/贵州省2026年高考普通类投档录取汇总.xlsx` → 选 `物理类` → 点 `最低位次` 下拉筛选 → 输入区间，3 秒出清单。详细图文说明看 [`datasets/excel/README.md`](datasets/excel/README.md)。
- **写 SQL 查 2025 vs 2026 两年位次对比**（数据分析师）：
  ```bash
  sqlite3 guizhou.db < datasets/sql/00_schema.sql
  sqlite3 guizhou.db < datasets/sql/01_colleges_and_majors.sql
  sqlite3 guizhou.db < datasets/sql/03_admission_results_2025.sql
  sqlite3 guizhou.db < datasets/sql/04_admission_results_2026.sql
  sqlite3 -header -column guizhou.db "SELECT college_name, major_name, min_rank_2026, min_rank_2025, rank_diff_26_vs_25 FROM v_admission_results_2025_2026 WHERE track='physics' AND batch_name='本科批' AND min_rank_2026 BETWEEN 22000 AND 28000 ORDER BY min_rank_2026 LIMIT 20;"
  ```
  更多 SQL 案例看 [`datasets/sql/README.md`](datasets/sql/README.md)。
- **本地运行整套 18 页 Web 查询网站**（IT 部署）：
  ```bash
  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
  .venv/bin/python manage.py migrate
  .venv/bin/python manage.py load_public_site_db
  .venv/bin/python manage.py createsuperuser
  .venv/bin/python manage.py runserver 127.0.0.1:8000
  ```
  完整安装、页面清单与增量爬虫/导出运维说明看 [`docs/DEPLOY.md`](docs/DEPLOY.md)。

---

## 五、数据口径、隐私原则与免责声明

1. **投档位次 vs 一分一段累计位次**：同分考生存在小数分或同分排序规则，同一分数下各院校投档最低位次会落在官方一分一段该分的 `[上一分累计+1, 本分累计]` 区间内，属正常官方口径。
2. **关于 2026 提前批 A 段 `1407 空军招飞局`**：该记录（序号 369，航空飞行与指挥）因学校核验规则将“招飞局”判定为机构而非普通高校未写入 `AdmissionResult`，已在 [`docs/verification-report.md`](docs/verification-report.md) 如实留痕，如需招飞参考可直接查阅官方原 PDF。
3. **绝对零个人隐私**：公开仓储与数据库快照仅包含省教育考试院、教育部、阳光高考等官方公开招考信息，**已彻底剔除所有后台登录账号、家庭空间、学生个人成绩及志愿草稿表**。
4. **公益免责声明**：本仓库所有数据均整理自上述公开官方文件，仅供高考生家庭学习研究与志愿填报辅助参考；正式填报志愿时请务必以贵州省招生考试院及目标高校当年最新发布的《招生专业目录》与《招生章程》官方原件为准。
