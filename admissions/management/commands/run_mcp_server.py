import os

import uvicorn
from django.core.management.base import BaseCommand, CommandError

from admissions.mcp_server import _has_any_active_db_token, create_asgi_app, parse_mcp_tokens


class Command(BaseCommand):
    help = "启动贵州高考只读 MCP HTTP 服务（Streamable HTTP + Bearer Token 鉴权）"

    def add_arguments(self, parser):
        parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
        parser.add_argument("--port", type=int, default=8001, help="监听端口，默认 8001")
        parser.add_argument("--log-level", default="info", help="uvicorn 日志级别，默认 info")
        parser.add_argument(
            "--allow-db-only",
            action="store_true",
            help="允许启动时暂未配置环境变量 Token（后续可在后台签发动态 Token；无有效 Token 时请求自动返回 503）",
        )

    def handle(self, *args, **options):
        tokens = parse_mcp_tokens(os.getenv("GAOKAO_MCP_TOKEN"))
        has_db_tokens = _has_any_active_db_token()
        if not tokens and not has_db_tokens and not options["allow_db_only"]:
            raise CommandError("未配置 GAOKAO_MCP_TOKEN 环境变量且数据库无启用中的 MCP 令牌，拒绝启动无鉴权 MCP 服务。")

        app = create_asgi_app(tokens=tokens, enable_db_tokens=True)
        host = options["host"]
        port = options["port"]
        log_level = options["log_level"]
        self.stdout.write(
            self.style.SUCCESS(
                f"正在启动贵州高考只读 MCP 服务：http://{host}:{port}/mcp（健康检查：/healthz）"
            )
        )
        uvicorn.run(
            app,
            host=host,
            port=port,
            log_level=log_level,
            proxy_headers=False,
        )
