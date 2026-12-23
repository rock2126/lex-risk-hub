"""python-mt5-connect — HTTP/REST 服务入口 (FastAPI + OpenAPI 3)

在 gRPC 服务基础上增加标准 HTTP REST API，自动生成 OpenAPI 3 / Swagger 文档。

环境变量:
    HTTP_ENABLED    是否启用 HTTP 服务 (default: true)
    HTTP_HOST       HTTP 监听地址 (default: 0.0.0.0)
    HTTP_PORT       HTTP 监听端口 (default: 8080)

Swagger UI:   http://host:8080/docs
ReDoc:        http://host:8080/redoc
OpenAPI JSON: http://host:8080/openapi.json
"""
import logging
import os
import threading
from typing import Optional

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger(__name__)

HTTP_ENABLED = os.environ.get("HTTP_ENABLED", "true").lower() in ("true", "1", "yes")
HTTP_PORT = int(os.environ.get("HTTP_PORT", 8080))
HTTP_HOST = os.environ.get("HTTP_HOST", "0.0.0.0")


def create_app(pool, cache=None, pumping=None, admin_service=None, quotes_service=None) -> FastAPI:
    """构建 FastAPI 应用，挂载所有路由。"""
    from http_routers.trade import router as trade_router
    from http_routers.balance import router as balance_router
    from http_routers.trade_async import router as trade_async_router
    from http_routers.query import router as query_router
    from http_routers.admin import router as admin_router
    from http_routers.quotes import router as quotes_router
    from http_routers.monitoring import router as monitoring_router
    from http_routers.ws import router as ws_router
    from http_routers.config import router as config_router
    from http_routers.reports import router as reports_router

    app = FastAPI(
        title="python-mt5-connect",
        version="1.0.0",
        description=(
            "python-mt5-connect HTTP REST API\n\n"
            "提供 MT5 交易平台的标准 HTTP/JSON 接口，支持下单、平仓、账户管理、行情查询等操作。\n\n"
            "**认证**: 通过 `AUTH_ENABLED` 环境变量开启，支持 ApiKey + HMAC、JWT Bearer、"
            "内部服务令牌三种方式。"
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.pool = pool
    app.state.cache = cache
    app.state.pumping = pumping
    app.state.admin_service = admin_service
    app.state.quotes_service = quotes_service

    app.include_router(trade_router, prefix="/api/v1/trade", tags=["Trade"])
    app.include_router(balance_router, prefix="/api/v1/balance", tags=["Balance"])
    app.include_router(trade_async_router, prefix="/api/v1/trade-async", tags=["TradeAsync"])
    app.include_router(query_router, prefix="/api/v1/query", tags=["Query"])
    app.include_router(admin_router, prefix="/api/v1/admin", tags=["Admin"])
    app.include_router(quotes_router, prefix="/api/v1/quotes", tags=["Quotes"])
    app.include_router(monitoring_router, prefix="/api/v1/monitoring", tags=["Monitoring"])
    app.include_router(ws_router, prefix="/api/v1/ws", tags=["WebSocket Stream"])
    app.include_router(config_router, prefix="/api/v1/config", tags=["Config"])
    app.include_router(reports_router, prefix="/api/v1/reports", tags=["Reports"])

    @app.get("/health", tags=["System"], summary="健康检查")
    def health():
        return {"status": "ok", "service": "python-mt5-connect"}

    return app


def start_http_server(pool, cache=None, pumping=None, admin_service=None, quotes_service=None) -> Optional[threading.Thread]:
    """在 daemon 线程中启动 uvicorn，不阻塞主线程 (gRPC)。"""
    if not HTTP_ENABLED:
        logger.info("HTTP server disabled (HTTP_ENABLED=false)")
        return None

    app = create_app(pool, cache, pumping, admin_service=admin_service, quotes_service=quotes_service)
    config = uvicorn.Config(
        app,
        host=HTTP_HOST,
        port=HTTP_PORT,
        log_level="info",
        access_log=True,
    )
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True, name="http-server")
    t.start()
    logger.info("HTTP server started on %s:%d  docs=/docs", HTTP_HOST, HTTP_PORT)
    return t
