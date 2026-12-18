"""MT5 WebSocket 路由 — /api/v1/ws/*

通过 FastAPI WebSocket 暴露 gRPC 服务端流接口。

端点列表:
  WS  /api/v1/ws/events                通用事件流 (NotificationService.StreamEvents)
  WS  /api/v1/ws/orders                订单通知  (NotificationService.SubscribeOrderNotifications)
  WS  /api/v1/ws/deals                 成交通知  (NotificationService.SubscribeDealNotifications)
  WS  /api/v1/ws/positions             持仓通知  (NotificationService.SubscribePositionNotifications)
  WS  /api/v1/ws/margin-calls          追保通知  (NotificationService.SubscribeMarginCallNotifications)
  WS  /api/v1/ws/quotes                行情推送  (QuotesService.SubscribeQuotes)
  WS  /api/v1/ws/config-notifications  配置变更  (NotificationService.SubscribeConfigNotifications)

协议 (JSON):
  连接: wss://host/api/v1/ws/events?event_types=order.add,deal.add&login=5001
  鉴权: X-Internal-Token 请求头。旧版客户端仍可使用 auth 参数。
  服务端推送:
    {"type":"event","event_type":"ORDER_ADD","data":{...},"timestamp":N}
    {"type":"heartbeat","timestamp":N}
    {"type":"error","message":"..."}
  客户端消息:
    {"action":"ping"}  →  {"type":"pong","timestamp":...}
"""
import asyncio
import hmac
import json
import logging
import os
import time
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.websockets import WebSocketState

logger = logging.getLogger(__name__)
router = APIRouter()

_HEARTBEAT_INTERVAL = 15  # 秒


def _check_auth(token: Optional[str]) -> bool:
    expected = os.environ.get("MT5_WS_AUTH_TOKEN", "")
    enabled = os.environ.get("AUTH_ENABLED", "false").lower() in ("true", "1", "yes")
    if not expected:
        if not enabled:
            return True
        if os.environ.get("AUTH_MODE", "all") not in ("all", "internal"):
            return False
        expected = os.environ.get("AUTH_INTERNAL_TOKEN", "")
    return bool(expected and token and hmac.compare_digest(token.encode(), expected.encode()))


def _ts() -> int:
    return int(time.time() * 1000)


async def _send_json(ws: WebSocket, data: dict) -> bool:
    try:
        if ws.client_state == WebSocketState.CONNECTED:
            await ws.send_text(json.dumps(data))
            return True
    except Exception as e:
        logger.debug("WS send failed: %s", e)
    return False


def _enqueue_control(queue: asyncio.Queue, item: dict) -> None:
    """控制消息（pong 等）入队，队列满时直接丢弃（尽力而为）。"""
    try:
        queue.put_nowait(item)
    except asyncio.QueueFull:
        pass


async def _run_ws_loop(ws: WebSocket, queue: asyncio.Queue) -> None:
    """
    通用 WebSocket 主循环，收发分离为两个并发协程：
    - sender:   await queue.get() 逐条推送，吞吐不再受 receive 超时限制；
                空闲 _HEARTBEAT_INTERVAL 秒时发送心跳
    - receiver: 阻塞读客户端消息，处理 ping（pong 经 queue 回发，避免并发写）
    任一协程退出（断连/发送失败）即结束整个循环。
    """
    async def _sender() -> None:
        last_hb = time.time()
        while True:
            timeout = _HEARTBEAT_INTERVAL - (time.time() - last_hb)
            try:
                if timeout <= 0:
                    raise asyncio.TimeoutError
                item = await asyncio.wait_for(queue.get(), timeout=timeout)
                if not await _send_json(ws, item):
                    return
            except asyncio.TimeoutError:
                if not await _send_json(ws, {"type": "heartbeat", "timestamp": _ts()}):
                    return
                last_hb = time.time()

    async def _receiver() -> None:
        while True:
            raw = await ws.receive_text()  # 断连时抛异常，结束协程
            try:
                if json.loads(raw).get("action") == "ping":
                    _enqueue_control(queue, {"type": "pong", "timestamp": _ts()})
            except Exception:
                pass

    tasks = [asyncio.create_task(_sender()), asyncio.create_task(_receiver())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# 交易事件需要附加持仓/挂单/账户快照 (供外部系统如 pushgateway 直接使用，避免额外 gRPC 回调)
_TRADE_SNAPSHOT_TYPES = {
    "order.add", "order.update", "order.delete",
    "position.add", "position.update", "position.delete",
    "deal.add",
}
# pumping EventType 控制事件的字符串值
_ET_UNSUBSCRIBED = "system.unsubscribed"
_ET_HEARTBEAT    = "system.heartbeat"


def _enqueue_threadsafe(loop, queue: asyncio.Queue, payload: dict) -> None:
    """
    从 dispatcher 线程向 asyncio queue 投递事件（有界、丢最旧）。

    不使用 run_coroutine_threadsafe(queue.put)：queue 满时 put 协程会在事件循环里
    无界堆积（无背压、内存增长、延迟无上界）。这里改为 put_nowait，满时丢弃最旧
    事件保最新 —— 与 pumping.RingQueue 的语义一致，行情场景丢旧价优于堆积。
    """
    def _put():
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()  # 丢最旧
            except asyncio.QueueEmpty:
                pass
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    try:
        loop.call_soon_threadsafe(_put)
    except RuntimeError:
        pass  # 事件循环已关闭


def _make_dispatcher_thread(pumping, event_types, loop, queue, login=0, symbols=None,
                            *, invalidations_only=False):
    """
    返回 (守护线程, stop_event)。线程订阅 MT5 pumping_manager.dispatcher 并把事件
    放入 asyncio queue；连接关闭后调用方必须 stop_event.set()，线程会在下一次
    get_events 超时（≤5s）内退出并取消订阅，避免线程与订阅泄漏。

    event_types 应使用 EventType 枚举的字符串值，如 "order.add"、"tick" 等。
    """
    import threading

    stop = threading.Event()

    def _run():
        subscriber_id = None
        try:
            subscriber_id = pumping.dispatcher.subscribe(event_types=event_types)
            # get_events 每次最多返回 max_events(100) 个事件后退出，需要循环调用以持续获取
            while not stop.is_set():
                _should_exit = False
                for event in pumping.dispatcher.get_events(subscriber_id, timeout=5.0):
                    if stop.is_set():
                        _should_exit = True
                        break
                    et = getattr(event, "event_type", "")

                    # 控制事件：系统.unsubscribed → 退出；系统.heartbeat → 跳过
                    if et == _ET_UNSUBSCRIBED:
                        _should_exit = True
                        break
                    if et == _ET_HEARTBEAT or not et:
                        continue
                    # The dedicated reader re-fetches authoritative state via HTTP.
                    # Omit event contents and avoid copying full account portfolios.
                    if invalidations_only:
                        _enqueue_threadsafe(loop, queue, {
                            "type": "event", "event_type": et,
                            "timestamp": getattr(event, "timestamp", _ts()),
                        })
                        continue

                    data = dict(event.data) if isinstance(event.data, dict) else {}

                    # login 过滤
                    if login and data.get("login") and data["login"] != login:
                        continue

                    # symbols 过滤（tick 事件）
                    if symbols and data.get("symbol") and data["symbol"] not in symbols:
                        continue

                    # 交易事件附加快照（持仓/挂单/账户），便于下游消费方无需额外查询
                    if et in _TRADE_SNAPSHOT_TYPES:
                        login_id = data.get("login", 0)
                        if login_id:
                            try:
                                with pumping._snapshot_lock:
                                    positions = [
                                        p for p in list(pumping._last_positions.values())
                                        if p.get("login") == login_id
                                    ]
                                    orders = [
                                        o for o in list(pumping._last_orders.values())
                                        if o.get("login") == login_id
                                    ]
                                    acc = pumping._last_account.get(login_id)

                                data["_positions"] = positions
                                data["_orders"] = orders
                                if acc:
                                    data["_account"] = acc

                                missing = []
                                if not positions:
                                    missing.append("positions")
                                if not orders:
                                    missing.append("orders")
                                if not acc:
                                    missing.append("account")
                                data["snapshot_complete"] = len(missing) == 0
                                if missing:
                                    data["snapshot_missing"] = missing
                            except Exception:
                                pass

                    payload = {
                        "type": "event",
                        "event_type": et,
                        "data": data,
                        "timestamp": getattr(event, "timestamp", _ts()),
                    }
                    _enqueue_threadsafe(loop, queue, payload)

                if _should_exit:
                    break
        except Exception as e:
            reason = "Event stream unavailable" if invalidations_only else str(e)
            _enqueue_threadsafe(loop, queue, {"type": "error", "message": reason})
        finally:
            if subscriber_id is not None:
                try:
                    pumping.dispatcher.unsubscribe(subscriber_id)
                except Exception:
                    pass

    return threading.Thread(target=_run, daemon=True), stop


# ---------------------------------------------------------------------------
# 通用接入检查
# ---------------------------------------------------------------------------

async def _ws_accept(ws: WebSocket, auth: Optional[str]) -> bool:
    await ws.accept()
    if not _check_auth(ws.headers.get("x-internal-token", auth)):
        await _send_json(ws, {"type": "error", "message": "Unauthorized"})
        await ws.close(code=4401)
        return False
    pumping = ws.app.state.pumping
    if pumping is None:
        await _send_json(ws, {"type": "error", "message": "Pumping not enabled on server"})
        await ws.close(code=4503)
        return False
    return True


# ---------------------------------------------------------------------------
# /api/v1/ws/events  — NotificationService.StreamEvents
# ---------------------------------------------------------------------------

@router.websocket("/events")
async def ws_stream_events(
    ws: WebSocket,
    auth: Optional[str] = None,
    event_types: Optional[str] = None,
    login: int = 0,
    symbols: Optional[str] = None,
):
    """
    通用事件流。

    - event_types: 逗号分隔, 使用 EventType 值, 如 order.add,deal.add,tick (空=所有)
    - login:       过滤账户号
    - symbols:     逗号分隔品种 (空=所有)
    """
    if not await _ws_accept(ws, auth):
        return

    et_list = [t.strip() for t in event_types.split(",") if t.strip()] if event_types else None
    sym_set  = set(s.strip() for s in symbols.split(",") if s.strip()) if symbols else None

    await _send_json(ws, {
        "type": "welcome",
        "message": "MT5 event stream connected",
        "event_types": et_list or "all",
        "login": login,
        "symbols": list(sym_set) if sym_set else "all",
        "timestamp": _ts(),
    })

    loop  = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=512)

    t, stop = _make_dispatcher_thread(
        ws.app.state.pumping, et_list, loop, queue, login=login, symbols=sym_set,
        invalidations_only=getattr(ws.app.state, "risk_invalidations_only", False) is True,
    )
    t.start()

    try:
        await _run_ws_loop(ws, queue)
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        logger.info("WS /events disconnected (login=%d)", login)


# ---------------------------------------------------------------------------
# /api/v1/ws/orders  — SubscribeOrderNotifications
# ---------------------------------------------------------------------------

@router.websocket("/orders")
async def ws_orders(
    ws: WebSocket,
    auth: Optional[str] = None,
    login: int = 0,
):
    """订单通知流 (ORDER_ADD / ORDER_UPDATE / ORDER_DELETE)"""
    if not await _ws_accept(ws, auth):
        return

    await _send_json(ws, {"type": "welcome", "message": "Order notification stream", "timestamp": _ts()})

    loop  = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=256)

    ORDER_TYPES = ["order.add", "order.update", "order.delete"]
    t, stop = _make_dispatcher_thread(ws.app.state.pumping, ORDER_TYPES, loop, queue, login=login)
    t.start()

    try:
        await _run_ws_loop(ws, queue)
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        logger.info("WS /orders disconnected (login=%d)", login)


# ---------------------------------------------------------------------------
# /api/v1/ws/deals  — SubscribeDealNotifications
# ---------------------------------------------------------------------------

@router.websocket("/deals")
async def ws_deals(
    ws: WebSocket,
    auth: Optional[str] = None,
    login: int = 0,
):
    """成交通知流 (deal.add)"""
    if not await _ws_accept(ws, auth):
        return

    await _send_json(ws, {"type": "welcome", "message": "Deal notification stream", "timestamp": _ts()})

    loop  = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=256)

    DEAL_TYPES = ["deal.add"]
    t, stop = _make_dispatcher_thread(ws.app.state.pumping, DEAL_TYPES, loop, queue, login=login)
    t.start()

    try:
        await _run_ws_loop(ws, queue)
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        logger.info("WS /deals disconnected (login=%d)", login)


# ---------------------------------------------------------------------------
# /api/v1/ws/positions  — SubscribePositionNotifications
# ---------------------------------------------------------------------------

@router.websocket("/positions")
async def ws_positions(
    ws: WebSocket,
    auth: Optional[str] = None,
    login: int = 0,
):
    """持仓通知流 (POSITION_ADD / POSITION_UPDATE / POSITION_DELETE)"""
    if not await _ws_accept(ws, auth):
        return

    await _send_json(ws, {"type": "welcome", "message": "Position notification stream", "timestamp": _ts()})

    loop  = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=256)

    POS_TYPES = ["position.add", "position.update", "position.delete"]
    t, stop = _make_dispatcher_thread(ws.app.state.pumping, POS_TYPES, loop, queue, login=login)
    t.start()

    try:
        await _run_ws_loop(ws, queue)
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        logger.info("WS /positions disconnected (login=%d)", login)


# ---------------------------------------------------------------------------
# /api/v1/ws/margin-calls  — SubscribeMarginCallNotifications
# ---------------------------------------------------------------------------

@router.websocket("/margin-calls")
async def ws_margin_calls(
    ws: WebSocket,
    auth: Optional[str] = None,
    login: int = 0,
):
    """追保通知流 (margin.call / margin.stopout)"""
    if not await _ws_accept(ws, auth):
        return

    await _send_json(ws, {"type": "welcome", "message": "Margin call notification stream", "timestamp": _ts()})

    loop  = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=128)

    MARGIN_TYPES = ["margin.call", "margin.stopout"]
    t, stop = _make_dispatcher_thread(ws.app.state.pumping, MARGIN_TYPES, loop, queue, login=login)
    t.start()

    try:
        await _run_ws_loop(ws, queue)
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        logger.info("WS /margin-calls disconnected (login=%d)", login)


# ---------------------------------------------------------------------------
# /api/v1/ws/quotes  — QuotesService.SubscribeQuotes
# ---------------------------------------------------------------------------

@router.websocket("/quotes")
async def ws_quotes(
    ws: WebSocket,
    auth: Optional[str] = None,
    symbols: Optional[str] = None,
):
    """
    行情推送 (tick 事件)。

    - symbols: 逗号分隔品种, 如 EURUSD,GBPUSD (空=所有)
    """
    if not await _ws_accept(ws, auth):
        return

    sym_set = set(s.strip() for s in symbols.split(",") if s.strip()) if symbols else None

    await _send_json(ws, {
        "type": "welcome",
        "message": "Quote stream connected",
        "symbols": list(sym_set) if sym_set else "all",
        "timestamp": _ts(),
    })

    loop  = asyncio.get_running_loop()
    # 行情队列刻意浅：tick 只有最新价有价值，积压=陈旧延迟。
    # 满时 _enqueue_threadsafe 丢最旧保最新；256 ≈ 88 品种 × 3 个 50ms flush 窗口
    queue: asyncio.Queue = asyncio.Queue(maxsize=256)

    QUOTE_TYPES = ["tick"]
    t, stop = _make_dispatcher_thread(ws.app.state.pumping, QUOTE_TYPES, loop, queue, symbols=sym_set)
    t.start()

    try:
        await _run_ws_loop(ws, queue)
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        logger.info("WS /quotes disconnected")


# ---------------------------------------------------------------------------
# /api/v1/ws/config-notifications  — SubscribeConfigNotifications
# ---------------------------------------------------------------------------

@router.websocket("/config-notifications")
async def ws_config_notifications(
    ws: WebSocket,
    auth: Optional[str] = None,
):
    """
    配置变更通知流 (用户创建/修改/删除 等配置事件)。
    """
    if not await _ws_accept(ws, auth):
        return

    await _send_json(ws, {"type": "welcome", "message": "Config notification stream", "timestamp": _ts()})

    loop  = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=256)

    CONFIG_TYPES = ["user.add", "user.update", "user.delete"]
    t, stop = _make_dispatcher_thread(ws.app.state.pumping, CONFIG_TYPES, loop, queue)
    t.start()

    try:
        await _run_ws_loop(ws, queue)
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        logger.info("WS /config-notifications disconnected")
