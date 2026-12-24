import asyncio
import hmac
import json
import logging
import os
import threading
import uuid
from copy import copy
from urllib.parse import parse_qs

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from mt5_utils import ERROR_INVALID_PARAM
from trade_command import build_command_from_http, encode_trade_response, match_trade_route

logger = logging.getLogger(__name__)

HTTP_ENABLED = os.environ.get("HTTP_ENABLED", "true").lower() in ("true", "1", "yes")
HTTP_PORT = int(os.environ.get("HTTP_PORT", 8080))
HTTP_HOST = os.environ.get("HTTP_HOST", "0.0.0.0")


class _TradeFastPathASGI:
    """Zero-Pydantic outermost ASGI fast path for hot trade routes (preserves auth/CORS/boundaries)."""

    def __init__(self, app: FastAPI, enabled_methods: set[str] | None = None):
        self.app = app
        self._enabled = enabled_methods

    def __getattr__(self, name):
        return getattr(self.app, name)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        matched = match_trade_route(scope["method"], scope["path"])
        if matched is None:
            await self.app(scope, receive, send)
            return
        op, ticket = matched
        if self._enabled is not None and op.lower() not in self._enabled:
            await self.app(scope, receive, send)
            return
        svc = getattr(self.app.state, "trade_service", None)
        dispatcher = getattr(svc, "dispatcher", None) if svc is not None else None
        if dispatcher is None:
            await self.app(scope, receive, send)
            return

        headers = {}
        for k, v in scope.get("headers") or ():
            lk = k.lower()
            if lk == b"origin":
                await self.app(scope, receive, send)
                return
            if lk in (b"x-internal-token", b"idempotency-key"):
                headers[lk] = v

        if os.environ.get("AUTH_ENABLED", "false").lower() in ("true", "1", "yes"):
            mode = os.environ.get("AUTH_MODE", "all")
            token = headers.get(b"x-internal-token")
            expected = os.environ.get("AUTH_INTERNAL_TOKEN", "")
            if mode not in ("internal", "all") or not token or not expected or not hmac.compare_digest(token, expected.encode()):
                await self.app(scope, receive, send)
                return

        if op == "CancelOrder":
            qs = parse_qs((scope.get("query_string") or b"").decode("latin-1"))
            login_vals = qs.get("login")
            try:
                login = int(login_vals[0]) if login_vals else 0
            except (ValueError, TypeError):
                await self.app(scope, receive, send)
                return
            if login <= 0:
                await self.app(scope, receive, send)
                return
            data = {"login": login}
        else:
            chunks = []
            while True:
                msg = await receive()
                body_part = msg.get("body")
                if body_part:
                    chunks.append(body_part)
                if not msg.get("more_body", False):
                    break
            raw_body = b"".join(chunks) if len(chunks) != 1 else chunks[0]
            try:
                data = json.loads(raw_body) if raw_body else {}
            except Exception:
                sent_replay = False

                async def _replay():
                    nonlocal sent_replay
                    if not sent_replay:
                        sent_replay = True
                        return {"type": "http.request", "body": raw_body, "more_body": False}
                    return {"type": "http.request", "body": b"", "more_body": False}

                await self.app(scope, _replay, send)
                return
            if not isinstance(data, dict) or (
                op == "SendOrder" and not {"login", "symbol", "volume_lots", "order_type"}.issubset(data.keys())
            ) or (op in ("ClosePosition", "ModifyOrder", "ModifyPosition") and "login" not in data):
                sent_replay = False

                async def _replay_dict():
                    nonlocal sent_replay
                    if not sent_replay:
                        sent_replay = True
                        return {"type": "http.request", "body": raw_body, "more_body": False}
                    return {"type": "http.request", "body": b"", "more_body": False}

                await self.app(scope, _replay_dict, send)
                return

        idem_raw = headers.get(b"idempotency-key")
        ref = idem_raw.decode("utf-8", "strict") if idem_raw else uuid.uuid4().hex[:30]
        try:
            cmd = build_command_from_http(op, data, ref, ticket=ticket)
        except (ValueError, TypeError, OverflowError) as exc:
            body_bytes = encode_trade_response(op, {"code": ERROR_INVALID_PARAM, "message": str(exc)})
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body_bytes)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body_bytes})
            return

        future = dispatcher.submit_command(cmd)
        row = await asyncio.wrap_future(future)
        body_bytes = encode_trade_response(op, row)
        resp_headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body_bytes)).encode()),
        ]
        if row.get("dealer_ms") is not None:
            resp_headers.append((b"x-mt5-dealer-ms", f"{row['dealer_ms']:.3f}".encode()))
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": resp_headers,
            }
        )
        await send({"type": "http.response.body", "body": body_bytes})


_METHOD_ALIASES = {
    "ws_stream_events": "StreamEvents",
    "ws_orders": "SubscribeOrderNotifications",
    "ws_deals": "SubscribeDealNotifications",
    "ws_positions": "SubscribePositionNotifications",
    "ws_margin_calls": "SubscribeMarginCallNotifications",
    "ws_users": "SubscribeUserNotifications",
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
    from http_routers.batch_trade import router as batch_trade_router
    from http_routers.config import router as config_router
    from http_routers.monitoring import router as monitoring_router
    from http_routers.query import router as query_router
    from http_routers.quotes import router as quotes_router
    from http_routers.reports import router as reports_router
    from http_routers.trade import router as trade_router
    from http_routers.ws import router as ws_router
    from services import (
        AdminService,
        BalanceService,
        BatchTradeService,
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
            BatchTradeService: "batch_trade_service",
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
        (batch_trade_router, "batch-trade", "BatchTrade"),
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

    app.state.enabled_methods = enabled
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
    asgi_app = _TradeFastPathASGI(app, getattr(app.state, "enabled_methods", None))
    config = uvicorn.Config(
        asgi_app,
        host=HTTP_HOST,
        port=HTTP_PORT,
        log_level="info",
        access_log=False,
        http="auto",
        backlog=2048,
        timeout_keep_alive=120,
        timeout_graceful_shutdown=10,
    )
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True, name="http-server")
    t.start()
    logger.info("HTTP server started on %s:%d  docs=/docs", HTTP_HOST, HTTP_PORT)
    return server, t
