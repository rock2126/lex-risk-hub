# -*- coding: utf-8 -*-
"""Locust 压力测试配置 — WebSocket 端点

覆盖 mt-manager-api 暴露的全部 7 个 WebSocket 端点 (server/http_routers/ws.py):
    /api/v1/ws/events
    /api/v1/ws/orders
    /api/v1/ws/deals
    /api/v1/ws/positions
    /api/v1/ws/margin-calls
    /api/v1/ws/quotes
    /api/v1/ws/config-notifications

设计要点:
- Locust 的 User/task 模型是"请求-响应"式的, 而 WS 是长连接流。这里把每个 task
  建模为一次完整的 "连接 -> 等待 welcome -> (可选)再读一条 -> 断开" 循环, 用
  welcome 消息作为"连接是否成功"的判定信号 (与 tests/test_all_http.py 的
  check_ws() 判定逻辑一致: 收到的第一条消息 type 必须是 "welcome")。
- 不使用 gevent.monkey.patch_all() —— tests/stress/locustfile.py 在同一个
  Locust 进程里已经在 import 时做过 monkey patch, 所有 task 运行时该 patch
  已经全局生效, 因此这里的同步 `websocket-client` 调用 (create_connection /
  recv) 会自动变成 gevent 协作式的 (不会阻塞其他 greenlet)。
- 使用 events.request.fire(...) 手动上报自定义指标, request_type="WS",
  与 tests/stress/locustfile.py 里 gRPC 的 _record_request() 手法一致。

运行方式 (与 gRPC / HTTP locustfile 一起加载):
    uv run locust \
        -f tests/stress/locustfile.py,tests/stress/http_locustfile.py,tests/stress/ws_locustfile.py \
        --host=127.0.0.1:9001 --users 50 --spawn-rate 10 --run-time 3m --headless
"""
import json
import os
import time
from urllib.parse import urlencode

import websocket
from locust import User, task, between, events

# 标记为压力测试 (与 tests/stress/locustfile.py 保持一致)
try:
    import pytest
    pytestmark = [pytest.mark.stress]
except ImportError:
    pass

# 真实存在的 dev 测试账户 (demo\TEST\COPY\DEV\USD 组), 与 tests/README.md 一致
TEST_LOGIN = int(os.environ.get("TEST_LOGIN", "90994021"))

# 可选: 若服务端设置了 MT5_WS_AUTH_TOKEN, 通过同名环境变量传入 auth 参数
_WS_AUTH_TOKEN = os.environ.get("MT5_WS_AUTH_TOKEN", "")

# 行情品种 (与 README /quotes 示例保持一致的组合)
QUOTE_SYMBOLS = "EURUSD,GBPUSD"


class WSUser(User):
    """WebSocket 压力测试用户基类 — 提供连接/校验/上报的公共逻辑。"""

    abstract = True

    # 连接 + 等待 welcome 消息的超时 (秒)。websocket-client 的 create_connection()
    # timeout 参数同时作用于 TCP 连接建立和后续 recv() 的 socket 超时。
    CONNECT_TIMEOUT = 5.0

    def _ws_base(self) -> str:
        """从 Locust --host 派生 ws:// base url，兼容裸 host:port 或带 scheme 的写法。"""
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
        # 丢弃 None 值 (可选参数不传即为"全部/不过滤")
        query_params = {k: v for k, v in query_params.items() if v is not None}
        if query_params:
            url = f"{url}?{urlencode(query_params)}"
        return url

    def _ws_task(self, name: str, path: str, params: dict = None,
                 extra_read: bool = False, extra_read_timeout: float = 3.0) -> None:
        """
        执行一次 "连接 -> 等待 welcome -> (可选)再读一条 -> 断开" 循环,
        并用 events.request.fire(...) 上报一条 WS 请求指标。

        成功判定: 连接成功 且 在 CONNECT_TIMEOUT 内收到 type == "welcome" 的消息。
        失败判定: 连接失败 / 等待 welcome 超时 / 收到的消息类型不是 welcome / 任意异常。
        extra_read=True 时会在 welcome 之后再尝试读一条消息 (短超时), 用于确认
        /quotes 端点有真实数据在流动; 但这第二条消息超时不算失败 —— 低频通知端点
        (orders/deals/positions/margin-calls) 通常也不会启用这个参数, 因为在短暂
        连接窗口内没有真实业务事件触发是完全正常的。
        """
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
                    # 短窗口内没有第二条消息是正常情况 (tick 可能间歇性到达), 不算失败
                    pass
        except Exception as e:
            exception = e
        finally:
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass

        response_time = (time.time() - start_time) * 1000  # 毫秒
        events.request.fire(
            request_type="WS",
            name=name,
            response_time=response_time,
            response_length=response_length,
            exception=exception,
        )


class WSNotificationUser(WSUser):
    """低/中频通知类 WS 端点: events / orders / deals / positions / margin-calls /
    config-notifications。这些端点只在真实业务事件发生时才会推送数据, 所以这里
    只以 welcome 消息作为成功信号, wait_time 比 quotes 稍长一些。
    """

    weight = 4
    wait_time = between(1.5, 3.5)

    @task(6)
    def ws_events(self):
        """通用事件流 — 相对高频 (event_types 留空 = 订阅全部事件类型)"""
        self._ws_task(
            "WS/events",
            "/events",
            params={"login": TEST_LOGIN, "symbols": QUOTE_SYMBOLS},
        )

    @task(4)
    def ws_orders(self):
        """订单通知流"""
        self._ws_task("WS/orders", "/orders", params={"login": TEST_LOGIN})

    @task(4)
    def ws_deals(self):
        """成交通知流"""
        self._ws_task("WS/deals", "/deals", params={"login": TEST_LOGIN})

    @task(4)
    def ws_positions(self):
        """持仓通知流"""
        self._ws_task("WS/positions", "/positions", params={"login": TEST_LOGIN})

    @task(2)
    def ws_margin_calls(self):
        """追保通知流 — 窄频事件, 权重较低"""
        self._ws_task("WS/margin-calls", "/margin-calls", params={"login": TEST_LOGIN})

    @task(2)
    def ws_config_notifications(self):
        """配置变更通知流 (无参数) — 窄频事件, 权重较低"""
        self._ws_task("WS/config-notifications", "/config-notifications")


class WSQuotesUser(WSUser):
    """行情推送 /quotes — 高频端点, 单独一个 User 类给更高权重和更短的
    wait_time, 并在 welcome 之后额外尝试读一条 tick 消息来确认真实数据在流动。
    """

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
