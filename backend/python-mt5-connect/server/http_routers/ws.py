import asyncio
from collections import deque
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
        last_hb = time.monotonic()
        while True:
            timeout = _HEARTBEAT_INTERVAL - (time.monotonic() - last_hb)
            if timeout <= 0:
                if not await _send_json(ws, {"type": "heartbeat", "timestamp": _ts()}):
                    return
                last_hb = time.monotonic()
                continue
            try:
                item = queue.get_nowait()
            except asyncio.QueueEmpty:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=timeout)
                except asyncio.TimeoutError:
                    if not await _send_json(ws, {"type": "heartbeat", "timestamp": _ts()}):
                        return
                    last_hb = time.monotonic()
                    continue
            if isinstance(item, dict) and item.get("type") == "__close__":
                await _send_json(ws, {"type": "error", "message": item.get("reason", "Slow consumer")})
                try:
                    await ws.close(code=int(item.get("code", 4008)), reason=item.get("reason", "Slow consumer"))
                except Exception:
                    pass
                return
            if not await _send_json(ws, item):
                return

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


_QUOTE_ONLY_TYPES = frozenset({"tick", "tick.stat"})
_WS_SLOW_CLOSE = {
    "type": "__close__",
    "code": 4008,
    "reason": "Slow consumer queue overflow; reconnect to resync",
}


def _enqueue_threadsafe(
    loop,
    queue: asyncio.Queue,
    payload,
    *,
    drop_oldest: bool = True,
    on_overflow=None,
) -> None:
    def _put():
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            if drop_oldest:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(payload)
                except asyncio.QueueFull:
                    pass
            else:
                while not queue.empty():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                try:
                    queue.put_nowait(_WS_SLOW_CLOSE)
                except asyncio.QueueFull:
                    pass
                if on_overflow is not None:
                    on_overflow()

    try:
        loop.call_soon_threadsafe(_put)
    except RuntimeError:
        pass


class _DirectStopHandle:
    """Stop handle matching threading.Event interface for zero-thread callback WS streams."""

    def __init__(self, on_stop):
        import threading

        self._ev = threading.Event()
        self._on_stop = on_stop

    def set(self) -> None:
        if not self._ev.is_set():
            self._ev.set()
            self._on_stop()

    def is_set(self) -> bool:
        return self._ev.is_set()


class _DirectSubscriptionHandle:
    """Thread-compatible lifecycle handle (start/join) for direct callback WS delivery."""

    def __init__(self, on_start):
        self._on_start = on_start

    def start(self) -> None:
        self._on_start()

    def join(self, timeout: Optional[float] = None) -> None:
        return None


def _make_dispatcher_thread(pumping, event_types, loop, queue, login=0, symbols=None,
                            *, invalidations_only=False):
    import threading

    drop_oldest = bool(event_types) and all(et in _QUOTE_ONLY_TYPES for et in event_types)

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

    # Fast zero-thread, coalesced direct-push path for real EventDispatcher instances.
    # Producer (MT5 Pumping thread) only appends matched events and triggers at most ONE
    # loop.call_soon_threadsafe(_drain) per burst, avoiding Wine socketpair syscall storms
    # and keeping snapshot/payload assembly off the MT5 callback thread.
    if callable(getattr(type(pumping.dispatcher), "subscribe_callback", None)):
        max_pending = queue.maxsize if queue.maxsize > 0 else _WS_QUEUE_SIZE
        pending = deque()
        pending_lock = threading.Lock()
        state = {
            "sub_id": None,
            "dropped": 0,
            "delivered": 0,
            "closed": False,
            "scheduled": False,
            "overflow": False,
        }

        def _unsubscribe():
            sub_id = state["sub_id"]
            if sub_id is not None:
                state["sub_id"] = None
                try:
                    pumping.dispatcher.unsubscribe(sub_id)
                except Exception:
                    pass

        stop_handle = _DirectStopHandle(_unsubscribe)

        def _signal_slow_close():
            while not queue.empty():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            try:
                queue.put_nowait(_WS_SLOW_CLOSE)
            except asyncio.QueueFull:
                pass

        def _on_overflow():
            if not state["closed"]:
                state["closed"] = True
                state["dropped"] += 1
                logger.warning(
                    "WS trade consumer overflow (login=%d, events=%s), closing stream for resync",
                    login, event_types or "all",
                )
                stop_handle.set()

        def _drain():
            with pending_lock:
                if state["overflow"]:
                    pending.clear()
                    state["scheduled"] = False
                    overflowed = True
                    batch = ()
                elif not pending:
                    state["scheduled"] = False
                    return
                else:
                    overflowed = False
                    batch = list(pending)
                    pending.clear()
                    state["scheduled"] = False

            if overflowed:
                _signal_slow_close()
                _on_overflow()
                return

            if stop_handle.is_set() or state["closed"]:
                return

            try:
                for event in batch:
                    payload, unsub = _build_payload(event)
                    if unsub:
                        stop_handle.set()
                        return
                    if payload is None:
                        continue
                    try:
                        queue.put_nowait(payload)
                        state["delivered"] += 1
                    except asyncio.QueueFull:
                        if drop_oldest:
                            try:
                                queue.get_nowait()
                                state["dropped"] += 1
                            except asyncio.QueueEmpty:
                                pass
                            try:
                                queue.put_nowait(payload)
                                state["delivered"] += 1
                            except asyncio.QueueFull:
                                state["dropped"] += 1
                        else:
                            _signal_slow_close()
                            _on_overflow()
                            return
            except Exception as e:
                reason = "Event stream unavailable" if invalidations_only else str(e)
                _enqueue_control(queue, {"type": "error", "message": reason})

        def _on_events(events):
            if stop_handle.is_set() or state["closed"]:
                return
            matched = []
            for event in events:
                et = getattr(event, "event_type", "")
                if not et or et == _ET_HEARTBEAT:
                    continue
                if not invalidations_only and et != _ET_UNSUBSCRIBED and (login or symbols):
                    ed = event.data if isinstance(event.data, dict) else None
                    if ed is not None:
                        if login and ed.get("login") and ed["login"] != login:
                            continue
                        if symbols and ed.get("symbol") and ed["symbol"] not in symbols:
                            continue
                matched.append(event)
            if not matched:
                return

            need_schedule = False
            overflow_now = False
            with pending_lock:
                if state["closed"] or state["overflow"]:
                    return
                if drop_oldest:
                    for ev in matched:
                        if len(pending) >= max_pending:
                            pending.popleft()
                            state["dropped"] += 1
                        pending.append(ev)
                else:
                    if len(pending) + len(matched) > max_pending:
                        pending.clear()
                        state["overflow"] = True
                        overflow_now = True
                    else:
                        pending.extend(matched)
                if not state["scheduled"]:
                    state["scheduled"] = True
                    need_schedule = True

            if overflow_now:
                _on_overflow()
            if need_schedule:
                try:
                    loop.call_soon_threadsafe(_drain)
                except RuntimeError:
                    with pending_lock:
                        state["scheduled"] = False

        def _stats():
            return {
                "queue_size": queue.qsize() + len(pending),
                "dropped_count": state["dropped"],
                "idle_time": 0.0,
                "get_count": state["delivered"],
            }

        def _start():
            state["sub_id"] = pumping.dispatcher.subscribe_callback(
                _on_events, event_types=event_types, stats_fn=_stats
            )

        return _DirectSubscriptionHandle(_start), stop_handle

    # Fallback thread path for test doubles / mock dispatchers without subscribe_callback.
    stop = threading.Event()

    def _run():
        subscriber_id = None
        try:
            subscriber_id = pumping.dispatcher.subscribe(event_types=event_types)
            while not stop.is_set():
                _should_exit = False
                for event in pumping.dispatcher.get_events(subscriber_id, timeout=5.0):
                    if stop.is_set():
                        _should_exit = True
                        break
                    payload, unsub = _build_payload(event)
                    if unsub:
                        _should_exit = True
                        break
                    if payload is not None:
                        _enqueue_threadsafe(loop, queue, payload, drop_oldest=drop_oldest)

                if _should_exit:
                    break
        except Exception as e:
            reason = "Event stream unavailable" if invalidations_only else str(e)
            _enqueue_threadsafe(loop, queue, {"type": "error", "message": reason}, drop_oldest=True)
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
