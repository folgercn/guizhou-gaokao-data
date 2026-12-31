# 贵州高考只读 MCP 服务接入与部署手册

本服务基于官方 Python `mcp` SDK（Streamable HTTP + Bearer Token 鉴权），将贵州省普通类高考公开数据集（2025–2026）封装为 **8 个只读 MCP 工具**，供大模型客户端（Antigravity、Cursor、Claude Desktop、Cherry Studio 等）直读查询，**不访问任何用户账号、家庭空间或志愿表等隐私数据**。

---

## 一、已提供的 8 个只读工具

| 工具名 | 用途 | 典型提问 |
| --- | --- | --- |
| `get_dataset_overview` | 数据集总览、覆盖年份、批次列表与口径说明 | “这个高考库里有哪些年份和批次的数据？” |
| `convert_score_and_rank` | 一分一段分数↔位次互查 + 2025/2026 同位次等效分对照 | “2026 贵州物理 580 分排全省多少名？相当于 2025 年多少分？” |
| `query_college_admission` | 查指定高校在贵州 2025/2026 录取分数、位次与专业明细（支持“贵大/川大/电子科大”等简称） | “贵大 2026 年物理类计算机相关专业多少分、多少位次？” |
| `recommend_colleges_by_score_or_rank` | 根据分数/位次反推“冲/稳/保”高校与专业（默认一般统考生、均衡分层） | “物理 580 分想学计算机，川渝公办大学有哪些冲稳保选择？” |
| `search_majors_admission` | 按专业关键词反查开设院校与投档分数/位次 | “物理类口腔医学 2026 年哪些公办本科在招、位次要求是多少？” |
| `get_college_profile` | 高校画像：985/211/双一流标签、省市、官网、排名、专业满意度 Top10 与在黔概览 | “帮我看看电子科技大学的排名、口碑最好的专业和在贵州招录范围” |
| `get_college_charter_risks` | 检索招生章程结构化避坑条款（体检、语种、单科、转专业、调剂、学费、校区等） | “某大学招生章程里对色盲色弱和转专业有什么限制？” |
| `query_enrollment_plans` | 查询 2026 招生计划、选科要求、学费/年、学制、校区与中外合作/调剂标识 | “查一下某高校 2026 年物理类招生计划和每年学费” |

---

## 二、客户端接入配置

- **远程端点**：`https://gaokao.d-gz.com/mcp`（Streamable HTTP，兼容 `/mcp/`）
- **在线引导与 Token 申请页**：`https://gaokao.d-gz.com/mcp-guide/`（无需登录即可查看使用方法、提问示例、一键复制配置并提交申请留言与联系邮箱）
- **后台审批与发卡入口**：
  - 审批申请：https://gaokao.d-gz.com/admin/admissions/mcptokenrequest/（选中申请执行「通过并生成专属 Token（页面显示明文）」即可一键签发）
  - 令牌管理：https://gaokao.d-gz.com/admin/admissions/mcpaccesstoken/（支持手动新增签发、查看调用次数与最后使用时间、批量停用/吊销，**实时热生效无需重启 MCP 服务**）
- **鉴权方式**：请求头 `Authorization: Bearer <你的Token>`（同时兼容 `X-API-Key: <你的Token>`）；数据库仅存储 SHA-256 哈希，明文仅在签发时展示一次，且该表严格隔离、绝不导出至公开快照。

### 通用 JSON 配置示例（Cursor / Antigravity / 其他支持 Streamable HTTP 的客户端）

```json
{
  "mcpServers": {
    "guizhou-gaokao": {
      "url": "https://gaokao.d-gz.com/mcp",
      "headers": {
        "Authorization": "Bearer <替换为你的真实Token>"
      }
    }
  }
}
```

> 安全提示：请勿将真实 `GAOKAO_MCP_TOKEN` 提交到 Git 仓库或公开发帖；如需多人分权或轮换，可在 `GAOKAO_MCP_TOKEN` 中使用英文逗号配置多个 Token（`token1,token2`）。

---

## 三、本地启动与验证

```bash
# 1. 设置至少一个强随机 Token
export GAOKAO_MCP_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"

# 2. 启动只读 MCP 服务（默认监听 127.0.0.1:8001）
.venv/bin/python manage.py run_mcp_server --host 127.0.0.1 --port 8001

# 3. 健康检查（仅本机内部使用）
curl -fsS http://127.0.0.1:8001/healthz

# 4. 列出工具（需携带 Bearer Token 和 Accept 头）
curl -fsS http://127.0.0.1:8001/mcp \
  -H "Host: gaokao.d-gz.com" \
  -H "Authorization: Bearer ${GAOKAO_MCP_TOKEN}" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

---

## 四、生产部署架构参考（`gaokao.d-gz.com`）

### 1. systemd 服务（`/etc/systemd/system/guizhou-gaokao-mcp.service`）

```ini
[Unit]
Description=Guizhou Gaokao Read-Only MCP Server
After=network.target

[Service]
User=gaokao
Group=gaokao
WorkingDirectory=/opt/guizhou-gaokao-data/app
EnvironmentFile=/opt/guizhou-gaokao-data/.env
Environment="DJANGO_SETTINGS_MODULE=prod_settings"
Environment="PYTHONPATH=/opt/guizhou-gaokao-data:/opt/guizhou-gaokao-data/app"
ExecStart=/opt/guizhou-gaokao-data/.venv/bin/python manage.py run_mcp_server --host 127.0.0.1 --port 8001
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

### 2. Nginx 反向代理参考（仅转发 `/mcp` 与 `/mcp/`，不暴露 `/healthz`）

在 `http {}` 块定义限流区：

```nginx
limit_req_zone $binary_remote_addr zone=gaokao_mcp:10m rate=30r/m;
```

在 `server {}`（443 SSL）块内追加：

```nginx
location = /mcp {
    limit_req zone=gaokao_mcp burst=20 nodelay;
    proxy_pass http://127.0.0.1:8001;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_read_timeout 60s;
}

location = /mcp/ {
    limit_req zone=gaokao_mcp burst=20 nodelay;
    proxy_pass http://127.0.0.1:8001;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_read_timeout 60s;
}
```
