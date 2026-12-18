"""Standalone, read-only HTTP and WebSocket entry point for the LEX risk collector."""

import os

import uvicorn
from fastapi import FastAPI, WebSocket


def validate_auth():
    token = os.getenv("AUTH_INTERNAL_TOKEN", "")
    if (os.getenv("AUTH_ENABLED", "").lower() not in ("true", "1", "yes")
            or os.getenv("AUTH_MODE") != "internal" or not token.strip()):
        raise ValueError("Risk reader requires AUTH_ENABLED=true, AUTH_MODE=internal and AUTH_INTERNAL_TOKEN")
    if not token.isascii() or not token.isprintable() or token != token.strip():
        raise ValueError("The internal token must be valid in an HTTP header")
    if os.getenv("MT5_WS_AUTH_TOKEN") and os.getenv("MT5_WS_AUTH_TOKEN") != token:
        raise ValueError("Use the same internal token for HTTP and WebSocket")


def create_app(pool, pumping) -> FastAPI:
    validate_auth()
    from http_routers.monitoring import ServerInfoResp, get_server_info
    from http_routers.query import SourceSnapshotResp, get_source_snapshot
    from http_routers.ws import ws_stream_events

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.state.pool = pool
    app.state.pumping = pumping
    app.state.risk_invalidations_only = True
    # Register individual handlers so the rest of the Manager API remains unreachable.
    app.get("/api/v1/monitoring/server-info", response_model=ServerInfoResp)(get_server_info)
    app.get("/api/v1/query/source-snapshot", response_model=SourceSnapshotResp)(get_source_snapshot)

    @app.websocket("/api/v1/ws/events")
    async def events(ws: WebSocket):
        # Never read credentials from a query string. The Java collector only needs invalidations.
        await ws_stream_events(
            ws,
            event_types="order.add,order.update,order.delete,position.add,position.update,position.delete,deal.add",
        )

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "risk-reader"}

    return app


def main():
    validate_auth()
    from connection_pool import create_pool_from_env
    from pumping import PumpingManager

    server = os.environ["MT5_ACCESS_SERVER"].strip()
    if ":" in server:
        host, port = server.rsplit(":", 1)
    else:
        host, port = server, os.getenv("MT5_PORT", "443")
    login = int(os.environ["MANAGER_LOGIN"])
    password = os.environ["MANAGER_PASSWORD"]
    if not host or not 0 < int(port) < 65536 or login <= 0 or not password:
        raise ValueError("Invalid MT5 Manager connection settings")
    pool = create_pool_from_env(host=host, port=int(port), login=login, password=password,
                                pump_mode=0, pool_name="manager", api_type="manager")
    try:
        # The reader only needs trade invalidations. Do not subscribe to symbol
        # updates or poll unrelated quotes using the full Manager service defaults.
        pumping = PumpingManager(
            server=f"{host}:{int(port)}", login=login, password=password, pump_mode="orders",
            reconnect_interval=float(os.getenv("MT5_PUMPING_RECONNECT_INTERVAL", "5")),
        )
        pumping.set_watch_symbols([])
        pumping.set_query_pool(pool)
        try:
            pumping.start()
            uvicorn.run(create_app(pool, pumping), host=os.getenv("HTTP_HOST", "127.0.0.1"),
                        port=int(os.getenv("HTTP_PORT", "8080")), access_log=False)
        finally:
            pumping.stop()
    finally:
        pool.shutdown()


if __name__ == "__main__":
    main()
