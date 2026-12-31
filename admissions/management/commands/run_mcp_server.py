import os

import uvicorn
from django.core.management.base import BaseCommand, CommandError

from admissions.mcp_server import create_asgi_app, parse_mcp_tokens


class Command(BaseCommand):
    help = "启动贵州高考只读 MCP HTTP 服务（Streamable HTTP + Bearer Token 鉴权）"

    def add_arguments(self, parser):
        parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
        parser.add_argument("--port", type=int, default=8001, help="监听端口，默认 8001")
        parser.add_argument("--log-level", default="info", help="uvicorn 日志级别，默认 info")

    def handle(self, *args, **options):
        tokens = parse_mcp_tokens(os.getenv("GAOKAO_MCP_TOKEN"))
        if not tokens:
            raise CommandError("未配置 GAOKAO_MCP_TOKEN 环境变量，拒绝启动无鉴权 MCP 服务。")

        app = create_asgi_app(tokens=tokens)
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
