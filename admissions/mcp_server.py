from __future__ import annotations

import asyncio
import hmac
import json
import os
from collections.abc import Callable
from typing import Any

from django.db import OperationalError, close_old_connections
from django.db.models import F, Q
from django.utils import timezone
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from admissions.models import McpAccessToken
from admissions.models.mcp_access import hash_mcp_token
from admissions.services.mcp_queries import (
    convert_score_and_rank,
    get_college_charter_risks,
    get_college_profile,
    get_dataset_overview,
    query_college_admission,
    query_enrollment_plans,
    recommend_colleges_by_score_or_rank,
    search_majors_admission,
)

DEFAULT_ALLOWED_HOSTS = [
    "gaokao.d-gz.com",
    "gaokao.d-gz.com:443",
    "127.0.0.1:*",
    "localhost:*",
]
DEFAULT_ALLOWED_ORIGINS = [
    "https://gaokao.d-gz.com",
    "http://127.0.0.1:*",
    "http://localhost:*",
]


def parse_mcp_tokens(raw_value: str | None) -> tuple[str, ...]:
    if not raw_value:
        return ()
    tokens: list[str] = []
    for part in str(raw_value).split(","):
        token = part.strip()
        if token and token not in tokens:
            tokens.append(token)
    return tuple(tokens)


def parse_allowed_hosts(raw_value: str | None) -> list[str]:
    if not raw_value:
        return list(DEFAULT_ALLOWED_HOSTS)
    hosts: list[str] = []
    for part in str(raw_value).split(","):
        host = part.strip()
        if host and host not in hosts:
            hosts.append(host)
    return hosts or list(DEFAULT_ALLOWED_HOSTS)


def build_transport_security(allowed_hosts: list[str] | None = None) -> TransportSecuritySettings:
    hosts = allowed_hosts if allowed_hosts is not None else parse_allowed_hosts(os.getenv("GAOKAO_MCP_ALLOWED_HOSTS"))
    origins = list(DEFAULT_ALLOWED_ORIGINS)
    for host in hosts:
        host_clean = host.strip()
        if not host_clean or host_clean.startswith(("127.0.0.1", "localhost")):
            continue
        origin = f"https://{host_clean}"
        if origin not in origins:
            origins.append(origin)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )


async def _run_sync(func: Callable[..., dict[str, Any]], *args: Any, **kwargs: Any) -> dict[str, Any]:
    def _wrapped() -> dict[str, Any]:
        close_old_connections()
        try:
            return func(*args, **kwargs)
        except (ValueError, OverflowError) as exc:
            return {"error": str(exc)}
        finally:
            close_old_connections()

    return await asyncio.to_thread(_wrapped)


def create_mcp_server(allowed_hosts: list[str] | None = None) -> FastMCP:
    mcp = FastMCP(
        name="guizhou-gaokao-data",
        instructions=(
            "贵州省普通类高考（2025-2026）只读公开数据服务。"
            "回答志愿填报问题时应优先以全省位次（min_rank）为核心依据，区分一般统考生与国家/地方专项、中外合作、民族班、预科等招考类型。"
            "可先调用 get_dataset_overview 了解覆盖年份与批次；分数与位次换算及跨年等效分用 convert_score_and_rank；"
            "查某所大学历年录取用 query_college_admission；按分数/位次反推冲稳保用 recommend_colleges_by_score_or_rank；"
            "查专业开设院校用 search_majors_admission；查高校画像/排名/满意度用 get_college_profile；"
            "查章程避坑条款用 get_college_charter_risks；查 2026 招生计划/学费/校区用 query_enrollment_plans。"
        ),
        stateless_http=True,
        json_response=True,
        streamable_http_path="/mcp",
        transport_security=build_transport_security(allowed_hosts),
    )

    @mcp.tool(name="get_dataset_overview")
    async def tool_get_dataset_overview() -> dict[str, Any]:
        """获取贵州高考公开数据集总览：覆盖年份、物理/历史投档记录数、各年份批次清单、一分一段范围、招生计划与章程数据量及口径说明。"""
        return await _run_sync(get_dataset_overview)

    @mcp.tool(name="convert_score_and_rank")
    async def tool_convert_score_and_rank(
        track: str,
        score: int | None = None,
        rank: int | None = None,
        year: int = 2026,
    ) -> dict[str, Any]:
        """贵州一分一段分数与全省位次互查，并自动返回 2025/2026 跨年同位次等效分数对照。

        参数说明：
        - track：科类，支持 "physics"/"物理"/"物理类" 或 "history"/"历史"/"历史类"。
        - score：高考总分（与 rank 二选一）。
        - rank：全省累计位次（与 score 二选一）。
        - year：查询参考年份，默认 2026（可选 2025）。
        """
        return await _run_sync(convert_score_and_rank, track=track, score=score, rank=rank, year=year)

    @mcp.tool(name="query_college_admission")
    async def tool_query_college_admission(
        college_name: str,
        track: str | None = None,
        year: int | None = None,
        batch: str | None = None,
        major_keyword: str | None = None,
        exam_type: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """查询某所高校在贵州 2025/2026 年的投档录取分数、全省位次与分专业明细。支持常见简称（如“贵大”“川大”“电子科大”“西交”）。

        参数说明：
        - college_name：高校全称、常见简称或关键词。
        - track：可选，科类（物理/历史），不填查全部。
        - year：可选，年份（2026 或 2025），不填查全部年份。
        - batch：可选，批次（如“本科批”“高职（专科）批”或“all”），自动兼容全角/半角括号。
        - major_keyword：可选，专业关键词（支持逗号/空格分隔多个词）。
        - exam_type：可选，招考类型（如“一般统考生”“国家专项计划”“中外合作办学”），不填查全部并在结果中显式区分。
        - limit：返回明细条数上限，默认 50，最大 100。
        """
        return await _run_sync(
            query_college_admission,
            college_name=college_name,
            track=track,
            year=year,
            batch=batch,
            major_keyword=major_keyword,
            exam_type=exam_type,
            limit=limit,
        )

    @mcp.tool(name="recommend_colleges_by_score_or_rank")
    async def tool_recommend_colleges_by_score_or_rank(
        track: str,
        score: int | None = None,
        rank: int | None = None,
        reference_year: int = 2026,
        result_year: int = 2026,
        strategy: str = "all",
        rank_min: int | None = None,
        rank_max: int | None = None,
        batch: str = "本科批",
        major_keyword: str | None = None,
        provinces: str | None = None,
        ownership: str | None = None,
        only_985: bool = False,
        only_211: bool = False,
        only_double_first_class: bool = False,
        exam_type: str = "一般统考生",
        exclude_sino_foreign: bool = False,
        limit: int = 40,
    ) -> dict[str, Any]:
        """根据高考分数或全省位次反推“冲/稳/保”可选高校与专业列表。默认仅筛一般统考生，按冲/稳/保均衡抽样返回。

        参数说明：
        - track：科类（物理/历史）。
        - score / rank：分数或位次（二选一）；也可直接用 rank_min / rank_max 指定区间。
        - reference_year：score 换算位次使用的一分一段年份，默认 2026。
        - result_year：要对比检索的投档结果年份，默认 2026（可设 2025 复盘）。
        - strategy："all"/"全部"（均衡返回冲稳保）、"rush"/"冲"、"stable"/"稳"、"safe"/"保"。
        - batch：批次，默认 "本科批"，传 "all" 放开全部批次。
        - major_keyword：可选，专业关键词（支持逗号/空格分隔多个，如 "计算机,软件,人工智能"）。
        - provinces：可选，目标省份或城市（支持逗号/空格分隔多个，如 "四川,重庆,贵州"）。
        - ownership：可选，办学性质（"公办"/"民办"/"中外合作办学"/"独立学院"）。
        - only_985 / only_211 / only_double_first_class：是否仅看对应层次高校。
        - exam_type：招考类型，默认 "一般统考生"；传 "all" 放开全部。
        - exclude_sino_foreign：是否排除中外合作办学项目。
        - limit：返回条数上限，默认 40，最大 100。
        """
        return await _run_sync(
            recommend_colleges_by_score_or_rank,
            track=track,
            score=score,
            rank=rank,
            reference_year=reference_year,
            result_year=result_year,
            strategy=strategy,
            rank_min=rank_min,
            rank_max=rank_max,
            batch=batch,
            major_keyword=major_keyword,
            provinces=provinces,
            ownership=ownership,
            only_985=only_985,
            only_211=only_211,
            only_double_first_class=only_double_first_class,
            exam_type=exam_type,
            exclude_sino_foreign=exclude_sino_foreign,
            limit=limit,
        )

    @mcp.tool(name="search_majors_admission")
    async def tool_search_majors_admission(
        major_keyword: str,
        track: str,
        year: int = 2026,
        batch: str = "本科批",
        score_min: int | None = None,
        score_max: int | None = None,
        rank_min: int | None = None,
        rank_max: int | None = None,
        provinces: str | None = None,
        ownership: str | None = None,
        exam_type: str = "一般统考生",
        limit: int = 40,
    ) -> dict[str, Any]:
        """按专业名称或代码关键词反查在贵州招生的高校及其投档分数/位次，默认按最低位次从高到低（数字从小到大）排序。"""
        return await _run_sync(
            search_majors_admission,
            major_keyword=major_keyword,
            track=track,
            year=year,
            batch=batch,
            score_min=score_min,
            score_max=score_max,
            rank_min=rank_min,
            rank_max=rank_max,
            provinces=provinces,
            ownership=ownership,
            exam_type=exam_type,
            limit=limit,
        )

    @mcp.tool(name="get_college_profile")
    async def tool_get_college_profile(college_name: str) -> dict[str, Any]:
        """获取某所高校的综合画像：基础标签（985/211/双一流/公办民办）、省市、官网/招生网、院校排名、阳光高考专业满意度/推荐指数 Top10，以及在贵州的投档与计划概览。"""
        return await _run_sync(get_college_profile, college_name=college_name)

    @mcp.tool(name="get_college_charter_risks")
    async def tool_get_college_charter_risks(
        college_name: str,
        fact_type: str | None = None,
        keyword: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        """查询某所高校的招生章程结构化避坑条款（体检/色盲色弱限制、语种限制、单科限制、转专业、专业调剂、学费、校区、中外合作、录取规则）。"""
        return await _run_sync(
            get_college_charter_risks,
            college_name=college_name,
            fact_type=fact_type,
            keyword=keyword,
            limit=limit,
        )

    @mcp.tool(name="query_enrollment_plans")
    async def tool_query_enrollment_plans(
        college_name: str | None = None,
        track: str | None = None,
        major_keyword: str | None = None,
        batch: str | None = None,
        tuition_max: int | None = None,
        sino_foreign: bool | None = None,
        year: int = 2026,
        limit: int = 40,
    ) -> dict[str, Any]:
        """查询贵州招生计划明细（默认 2026 年），包含专业组代码、选科要求、计划数、学费/年、学制、校区、是否中外合作、是否调剂与限制备注。"""
        return await _run_sync(
            query_enrollment_plans,
            college_name=college_name,
            track=track,
            major_keyword=major_keyword,
            batch=batch,
            tuition_max=tuition_max,
            sino_foreign=sino_foreign,
            year=year,
            limit=limit,
        )

    return mcp


def _verify_and_touch_db_token(provided_bytes: bytes) -> bool:
    close_old_connections()
    try:
        token_hash = hash_mcp_token(provided_bytes)
        now = timezone.now()
        token_id = (
            McpAccessToken.objects.filter(token_hash=token_hash, is_active=True)
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            .values_list("id", flat=True)
            .first()
        )
        if not token_id:
            return False
        try:
            McpAccessToken.objects.filter(id=token_id).update(
                request_count=F("request_count") + 1,
                last_used_at=now,
            )
        except OperationalError:
            # 统计更新遇到瞬时锁冲突时不阻塞只读查询
            pass
        return True
    finally:
        close_old_connections()


def _has_any_active_db_token() -> bool:
    close_old_connections()
    try:
        now = timezone.now()
        return (
            McpAccessToken.objects.filter(is_active=True)
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            .exists()
        )
    finally:
        close_old_connections()


class BearerAuthMiddleware:
    """纯 ASGI 鉴权中间件：透传 lifespan、提供 /healthz、归一化 /mcp/ 并支持静态 + 数据库动态 Token 热校验。"""

    def __init__(self, app: Any, tokens: tuple[str, ...], enable_db_tokens: bool = True) -> None:
        self.app = app
        self.tokens = tuple(t for t in tokens if t)
        self._token_bytes = tuple(t.encode("utf-8") for t in self.tokens)
        self.enable_db_tokens = enable_db_tokens

    async def _send_json(self, send: Any, status: int, payload: dict[str, Any], extra_headers: list[tuple[bytes, bytes]] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = [
            (b"content-type", b"application/json; charset=utf-8"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        if extra_headers:
            headers.extend(extra_headers)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    def _extract_token(self, headers: list[tuple[bytes, bytes]]) -> str | None:
        auth_value = None
        api_key_value = None
        for raw_key, raw_val in headers:
            key = raw_key.lower()
            if key == b"authorization":
                auth_value = raw_val.decode("latin-1").strip()
            elif key == b"x-api-key":
                api_key_value = raw_val.decode("latin-1").strip()
        if auth_value:
            parts = auth_value.split(" ", 1)
            if len(parts) == 2 and parts[0].lower() == "bearer":
                candidate = parts[1].strip()
                if candidate:
                    return candidate
        if api_key_value:
            return api_key_value
        return None

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()

        if path == "/healthz" and method in {"GET", "HEAD"}:
            await self._send_json(send, 200, {"status": "ok", "service": "guizhou-gaokao-mcp"})
            return

        provided = self._extract_token(scope.get("headers", []))
        provided_bytes = provided.encode("utf-8", errors="surrogatepass") if provided else b""

        authorized = False
        if provided_bytes and self._token_bytes:
            authorized = any(hmac.compare_digest(provided_bytes, expected) for expected in self._token_bytes)

        if not authorized and provided_bytes and self.enable_db_tokens:
            authorized = await asyncio.to_thread(_verify_and_touch_db_token, provided_bytes)

        if not authorized:
            has_any_token = bool(self._token_bytes) or (
                self.enable_db_tokens and await asyncio.to_thread(_has_any_active_db_token)
            )
            if not has_any_token:
                await self._send_json(send, 503, {"error": "MCP server token is not configured"})
                return
            await self._send_json(
                send,
                401,
                {"error": "Unauthorized"},
                extra_headers=[(b"www-authenticate", b"Bearer")],
            )
            return

        if path == "/mcp/":
            scope = dict(scope)
            scope["path"] = "/mcp"
            scope["raw_path"] = b"/mcp"

        await self.app(scope, receive, send)


def create_asgi_app(
    tokens: tuple[str, ...] | None = None,
    allowed_hosts: list[str] | None = None,
    enable_db_tokens: bool = True,
) -> BearerAuthMiddleware:
    resolved_tokens = parse_mcp_tokens(os.getenv("GAOKAO_MCP_TOKEN")) if tokens is None else tokens
    mcp = create_mcp_server(allowed_hosts=allowed_hosts)
    return BearerAuthMiddleware(mcp.streamable_http_app(), tokens=resolved_tokens, enable_db_tokens=enable_db_tokens)
