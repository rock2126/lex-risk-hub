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

_HEARTBEAT_INTERVAL = 15
_WS_QUEUE_SIZE = int(os.getenv("MT5_WS_QUEUE_SIZE", "8192"))
_WS_MARGIN_QUEUE_SIZE = int(os.getenv("MT5_WS_MARGIN_QUEUE_SIZE", "2048"))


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


async def _send_json(ws: WebSocket, data) -> bool:
    try:
        if ws.client_state == WebSocketState.CONNECTED:
            text = data if isinstance(data, str) else json.dumps(data, separators=(",", ":"))
            await ws.send_text(text)
            return True
    except Exception as e:
        logger.debug("WS send failed: %s", e)
    return False


def _enqueue_control(queue: asyncio.Queue, item: dict) -> None:
    try:
        queue.put_nowait(item)
    except asyncio.QueueFull:
        pass


async def _run_ws_loop(ws: WebSocket, queue: asyncio.Queue) -> None:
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
            raw = await ws.receive_text()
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


_TRADE_SNAPSHOT_TYPES = {
    "order.add", "order.update", "order.delete",
    "position.add", "position.update", "position.delete",
    "deal.add",
}
_ET_UNSUBSCRIBED = "system.unsubscribed"
_ET_HEARTBEAT    = "system.heartbeat"


def _enqueue_threadsafe(loop, queue: asyncio.Queue, payload) -> None:
    def _put():
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    try:
        loop.call_soon_threadsafe(_put)
    except RuntimeError:
        pass


def _enqueue_batch_threadsafe(loop, queue: asyncio.Queue, payloads: list) -> None:
    if not payloads:
        return

    def _put_batch():
        for payload in payloads:
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(payload)
                except asyncio.QueueFull:
                    pass

    try:
        loop.call_soon_threadsafe(_put_batch)
    except RuntimeError:
        pass


def _make_dispatcher_thread(pumping, event_types, loop, queue, login=0, symbols=None,
                            *, invalidations_only=False):
    import threading

    stop = threading.Event()

    def _build_payload(event):
        et = getattr(event, "event_type", "")
        if et == _ET_UNSUBSCRIBED:
            return None, True
        if et == _ET_HEARTBEAT or not et:
            return None, False
        # 只读采集器收到变更通知后会重新查询，无需向它推送完整账户数据。
        if invalidations_only:
            return {
                "type": "event",
                "event_type": et,
                "timestamp": getattr(event, "timestamp", _ts()),
            }, False

        data = dict(event.data) if isinstance(event.data, dict) else {}

        if login and data.get("login") and data["login"] != login:
            return None, False

        if symbols and data.get("symbol") and data["symbol"] not in symbols:
            return None, False

        if et in _TRADE_SNAPSHOT_TYPES:
            login_id = data.get("login", 0)
            if login_id:
                try:
                    if callable(getattr(type(pumping), "get_login_snapshot", None)):
                        positions, orders, acc = pumping.get_login_snapshot(login_id)
                    else:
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

        return {
            "type": "event",
            "event_type": et,
            "data": data,
            "timestamp": getattr(event, "timestamp", _ts()),
        }, False

    def _run():
        subscriber_id = None
        try:
            subscriber_id = pumping.dispatcher.subscribe(event_types=event_types)
            has_batches = callable(getattr(type(pumping.dispatcher), "get_event_batches", None))
            while not stop.is_set():
                _should_exit = False
                if has_batches:
                    for batch in pumping.dispatcher.get_event_batches(
                        subscriber_id, timeout=5.0, max_batch=64, max_batches=32
                    ):
                        if stop.is_set():
                            _should_exit = True
                            break
                        out = []
                        for event in batch:
                            payload, unsub = _build_payload(event)
                            if unsub:
                                _should_exit = True
                                break
                            if payload is not None:
                                out.append(payload)
                        if out:
                            _enqueue_batch_threadsafe(loop, queue, out)
                        if _should_exit:
                            break
                else:
                    for event in pumping.dispatcher.get_events(subscriber_id, timeout=5.0, max_events=500):
                        if stop.is_set():
                            _should_exit = True
                            break
                        payload, unsub = _build_payload(event)
                        if unsub:
                            _should_exit = True
                            break
                        if payload is not None:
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
    queue: asyncio.Queue = asyncio.Queue(maxsize=_WS_QUEUE_SIZE)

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
    queue: asyncio.Queue = asyncio.Queue(maxsize=_WS_QUEUE_SIZE)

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
    queue: asyncio.Queue = asyncio.Queue(maxsize=_WS_QUEUE_SIZE)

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
    queue: asyncio.Queue = asyncio.Queue(maxsize=_WS_QUEUE_SIZE)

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
    queue: asyncio.Queue = asyncio.Queue(maxsize=_WS_MARGIN_QUEUE_SIZE)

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
    queue: asyncio.Queue = asyncio.Queue(maxsize=_WS_QUEUE_SIZE)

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


@router.websocket("/users")
async def ws_users(
    ws: WebSocket,
    auth: Optional[str] = None,
):
    """
    用户变更通知流 (user.add / user.update / user.delete)。
    """
    if not await _ws_accept(ws, auth):
        return

    await _send_json(ws, {"type": "welcome", "message": "User notification stream", "timestamp": _ts()})

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=_WS_QUEUE_SIZE)

    USER_TYPES = ["user.add", "user.update", "user.delete"]
    t, stop = _make_dispatcher_thread(ws.app.state.pumping, USER_TYPES, loop, queue)
    t.start()

    try:
        await _run_ws_loop(ws, queue)
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()
        logger.info("WS /users disconnected")
