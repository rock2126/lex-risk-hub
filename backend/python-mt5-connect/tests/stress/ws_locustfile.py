# -*- coding: utf-8 -*-
import json
import os
import time
from urllib.parse import urlencode

import websocket
from locust import User, task, between, events

try:
    import pytest
    pytestmark = [pytest.mark.stress]
except ImportError:
    pass

TEST_LOGIN = int(os.environ.get("TEST_LOGIN", "90994021"))

_WS_AUTH_TOKEN = os.environ.get("MT5_WS_AUTH_TOKEN", "")

QUOTE_SYMBOLS = "EURUSD,GBPUSD"


class WSUser(User):

    abstract = True

    CONNECT_TIMEOUT = 5.0

    def _ws_base(self) -> str:
        host = (self.host or "127.0.0.1:9001").strip()
        for prefix in ("wss://", "ws://", "https://", "http://"):
            if host.startswith(prefix):
                host = host[len(prefix):]
                break
        return f"ws://{host}/api/v1/ws"

    def _ws_url(self, path: str, params: dict = None) -> str:
        url = f"{self._ws_base()}{path}"
        query_params = dict(params or {})
        if _WS_AUTH_TOKEN:
            query_params.setdefault("auth", _WS_AUTH_TOKEN)
        query_params = {k: v for k, v in query_params.items() if v is not None}
        if query_params:
            url = f"{url}?{urlencode(query_params)}"
        return url

    def _ws_task(self, name: str, path: str, params: dict = None,
                 extra_read: bool = False, extra_read_timeout: float = 3.0) -> None:
        start_time = time.time()
        ws = None
        exception = None
        response_length = 0

        try:
            url = self._ws_url(path, params)
            ws = websocket.create_connection(url, timeout=self.CONNECT_TIMEOUT)

            raw = ws.recv()
            response_length += len(raw.encode("utf-8"))
            msg = json.loads(raw)
            if msg.get("type") != "welcome":
                raise ValueError(f"expected welcome message, got type={msg.get('type')!r}")

            if extra_read:
                try:
                    ws.settimeout(extra_read_timeout)
                    extra_raw = ws.recv()
                    response_length += len(extra_raw.encode("utf-8"))
                except websocket.WebSocketTimeoutException:
                    pass
        except Exception as e:
            exception = e
        finally:
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass

        response_time = (time.time() - start_time) * 1000
        events.request.fire(
            request_type="WS",
            name=name,
            response_time=response_time,
            response_length=response_length,
            exception=exception,
        )


class WSNotificationUser(WSUser):

    weight = 4
    wait_time = between(1.5, 3.5)

    @task(6)
    def ws_events(self):
        self._ws_task(
            "WS/events",
            "/events",
            params={"login": TEST_LOGIN, "symbols": QUOTE_SYMBOLS},
        )

    @task(4)
    def ws_orders(self):
        self._ws_task("WS/orders", "/orders", params={"login": TEST_LOGIN})

    @task(4)
    def ws_deals(self):
        self._ws_task("WS/deals", "/deals", params={"login": TEST_LOGIN})

    @task(4)
    def ws_positions(self):
        self._ws_task("WS/positions", "/positions", params={"login": TEST_LOGIN})

    @task(2)
    def ws_margin_calls(self):
        self._ws_task("WS/margin-calls", "/margin-calls", params={"login": TEST_LOGIN})

    @task(2)
    def ws_config_notifications(self):
        self._ws_task("WS/config-notifications", "/config-notifications")


class WSQuotesUser(WSUser):

    weight = 6
    wait_time = between(1.0, 2.0)

    @task
    def ws_quotes(self):
        self._ws_task(
            "WS/quotes",
            "/quotes",
            params={"symbols": QUOTE_SYMBOLS},
            extra_read=True,
            extra_read_timeout=3.0,
        )
