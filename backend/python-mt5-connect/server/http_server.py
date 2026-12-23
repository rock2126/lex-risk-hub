import logging
import os
import threading
from copy import copy

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger(__name__)

HTTP_ENABLED = os.environ.get("HTTP_ENABLED", "true").lower() in ("true", "1", "yes")
HTTP_PORT = int(os.environ.get("HTTP_PORT", 8080))
HTTP_HOST = os.environ.get("HTTP_HOST", "0.0.0.0")


_METHOD_ALIASES = {
    "get_pool_stats": "GetConnectionPoolStats",
    "ws_stream_events": "StreamEvents",
    "ws_orders": "SubscribeOrderNotifications",
    "ws_deals": "SubscribeDealNotifications",
    "ws_positions": "SubscribePositionNotifications",
    "ws_margin_calls": "SubscribeMarginCallNotifications",
    "ws_config_notifications": "SubscribeConfigNotifications",
    "ws_quotes": "SubscribeQuotes",
}


def _enabled_routes(router, methods):
    if methods is None:
        return router
    selected = copy(router)
    selected.routes = [
        route
        for route in router.routes
        if _METHOD_ALIASES.get(route.name, route.name).replace("_", "").lower() in methods
    ]
    return selected


def create_app(
    pool, cache=None, pumping=None, admin_service=None, quotes_service=None, *, services=None, subset=None
) -> FastAPI:
    from http_routers.admin import router as admin_router
    from http_routers.balance import router as balance_router
    from http_routers.config import router as config_router
    from http_routers.monitoring import router as monitoring_router
    from http_routers.query import router as query_router
    from http_routers.quotes import router as quotes_router
    from http_routers.reports import router as reports_router
    from http_routers.trade import router as trade_router
    from http_routers.trade_async import router as trade_async_router
    from http_routers.ws import router as ws_router
    from services import (
        AdminService,
        AsyncTradeService,
        BalanceService,
        ConfigService,
        MonitoringService,
        QueryService,
        QuotesService,
        ReportsService,
        TradeService,
    )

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

    enabled = None
    if services is not None:
        bindings = {
            TradeService: "trade_service",
            BalanceService: "balance_service",
            AsyncTradeService: "async_trade_service",
            AdminService: "admin_service",
            QueryService: "query_service",
            QuotesService: "quotes_service",
            MonitoringService: "monitoring_service",
            ConfigService: "config_service",
            ReportsService: "reports_service",
        }
        enabled = set()
        for service in services:
            if type(service) in bindings:
                setattr(app.state, bindings[type(service)], service)
            enabled.update(service.METHODS)
        if QueryService in {type(s) for s in services}:
            enabled.add("GetSourceSnapshot")
        if subset:
            enabled.intersection_update(subset)
        enabled = {name.lower() for name in enabled}

    for router, prefix, tag in (
        (trade_router, "trade", "Trade"),
        (balance_router, "balance", "Balance"),
        (trade_async_router, "trade-async", "TradeAsync"),
        (query_router, "query", "Query"),
        (admin_router, "admin", "Admin"),
        (quotes_router, "quotes", "Quotes"),
        (monitoring_router, "monitoring", "Monitoring"),
        (ws_router, "ws", "WebSocket Stream"),
        (config_router, "config", "Config"),
        (reports_router, "reports", "Reports"),
    ):
        app.include_router(_enabled_routes(router, enabled), prefix=f"/api/v1/{prefix}", tags=[tag])

    @app.get("/health", tags=["System"], summary="健康检查")
    async def health():
        return {"status": "ok", "service": "python-mt5-connect"}

    return app


def start_http_server(
    pool, cache=None, pumping=None, admin_service=None, quotes_service=None, *, services=None, subset=None
):
    if not HTTP_ENABLED:
        logger.info("HTTP server disabled (HTTP_ENABLED=false)")
        return None

    app = create_app(
        pool,
        cache,
        pumping,
        admin_service=admin_service,
        quotes_service=quotes_service,
        services=services,
        subset=subset,
    )
    config = uvicorn.Config(
        app,
        host=HTTP_HOST,
        port=HTTP_PORT,
        log_level="info",
        access_log=False,
        timeout_graceful_shutdown=10,
    )
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True, name="http-server")
    t.start()
    logger.info("HTTP server started on %s:%d  docs=/docs", HTTP_HOST, HTTP_PORT)
    return server, t
