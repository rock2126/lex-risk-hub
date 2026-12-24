import itertools
import json
import logging
import os
import queue
import random
import secrets
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, Iterator, List, Optional, Set

from mt5_constants import (
    MARKET_ORDER_TYPES,
    MT5_VOLUME_EXT_RATIO,
    MT5_VOLUME_EXT_SCALE,
    MT5_VOLUME_SCALE,
)

_EVENT_ID_PREFIX = secrets.token_hex(2)
_EVENT_ID_SEQ = itertools.count(1)


def _next_event_id() -> str:
    return f"{_EVENT_ID_PREFIX}{next(_EVENT_ID_SEQ) & 0xFFFF:04x}"

DEFAULT_QUEUE_SIZE = int(os.getenv("MT5_PUMPING_QUEUE_SIZE", "16384"))

PUMP_STATE_LOG_EVERY = max(2, int(float(os.getenv("MT5_PUMP_STATE_INTERVAL", "300")) * 2))

logger = logging.getLogger(__name__)

try:
    import MT5Manager as mt5manager
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False
    logger.warning("MT5Manager not available")


def _process_rss_mb() -> float:
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    try:
        import resource
        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return usage / 1024.0 if os.uname().sysname == "Linux" else usage / (1024.0 * 1024.0)
    except Exception:
        return -1.0


def _cgroup_mem_mb() -> float:
    for path in ("/sys/fs/cgroup/memory.current",
                 "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        try:
            with open(path) as f:
                return int(f.read().strip()) / (1024.0 * 1024.0)
        except (OSError, ValueError):
            continue
    return -1.0


def _children_rss_mb() -> float:
    total = 0.0
    try:
        my_pid = str(os.getpid())
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/status") as f:
                    ppid, rss = None, 0
                    for line in f:
                        if line.startswith("PPid:"):
                            ppid = line.split()[1]
                        elif line.startswith("VmRSS:"):
                            rss = int(line.split()[1])
                    if ppid == my_pid:
                        total += rss / 1024.0
            except (OSError, ValueError):
                continue
    except OSError:
        return -1.0
    return total


class EventType(str, Enum):
    USER_ADD = "user.add"
    USER_UPDATE = "user.update"
    USER_DELETE = "user.delete"
    
    ORDER_ADD = "order.add"
    ORDER_UPDATE = "order.update"
    ORDER_DELETE = "order.delete"
    
    POSITION_ADD = "position.add"
    POSITION_UPDATE = "position.update"
    POSITION_DELETE = "position.delete"
    
    DEAL_ADD = "deal.add"
    
    MARGIN_CALL = "margin.call"
    STOP_OUT = "margin.stopout"
    
    TICK = "tick"
    TICK_STAT = "tick.stat"
    
    CONNECTED = "system.connected"
    DISCONNECTED = "system.disconnected"
    ERROR = "system.error"
    HEARTBEAT = "system.heartbeat"
    UNSUBSCRIBED = "system.unsubscribed"


@dataclass
class PumpingEvent:
    event_type: str
    timestamp: int
    data: Dict[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=_next_event_id)
    
    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "timestamp": self.timestamp,
            "data": self.data,
        }
    
    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)
    
    @classmethod
    def now(cls, event_type: str, data: dict = None) -> "PumpingEvent":
        return cls(
            event_type=event_type,
            timestamp=int(time.time() * 1000),
            data=data or {},
        )


_QUOTE_ONLY_EVENTS = frozenset({
    EventType.TICK,
    EventType.TICK_STAT,
    EventType.TICK.value,
    EventType.TICK_STAT.value,
})


def _default_overflow_policy(event_types: Optional[List[str]]) -> str:
    if event_types and all(et in _QUOTE_ONLY_EVENTS for et in event_types):
        return "drop_oldest"
    return "disconnect"


class _SubscriberQueue:
    """Bounded stdlib queue.Queue wrapper with stats and explicit overflow policy.

    - overflow_policy="disconnect" (default for trade/state streams): never silently drops
      events; marks the slow subscriber evicted so the stream closes and the client resyncs.
    - overflow_policy="drop_oldest" (for tick/quote streams): drops oldest frame to keep latest.
    """

    def __init__(self, maxsize: int = DEFAULT_QUEUE_SIZE, overflow_policy: str = "disconnect"):
        self._queue: queue.Queue = queue.Queue(maxsize=max(1, maxsize))
        self._maxsize = max(1, maxsize)
        self.overflow_policy = overflow_policy
        self.evicted = False
        self.evict_reason = ""
        self._dropped_count = 0
        self._last_get_time = time.time()
        self._last_put_time = time.time()
        self._get_count = 0

    def put(self, item) -> bool:
        """Returns False if this subscriber was evicted due to overflow."""
        if self.evicted:
            return False
        try:
            self._queue.put_nowait(item)
            self._last_put_time = time.time()
            return True
        except queue.Full:
            if self.overflow_policy == "drop_oldest":
                try:
                    self._queue.get_nowait()
                    self._dropped_count += 1
                except queue.Empty:
                    pass
                try:
                    self._queue.put_nowait(item)
                except queue.Full:
                    self._dropped_count += 1
                self._last_put_time = time.time()
                return True
            self.evicted = True
            self.evict_reason = "slow_consumer_overflow"
            self._dropped_count += 1
            return False

    def put_batch(self, items: List) -> bool:
        for item in items:
            if not self.put(item):
                return False
        return True

    def get(self, timeout: float = None):
        item = self._queue.get(timeout=timeout)
        self._last_get_time = time.time()
        self._get_count += 1
        return item

    def get_batch(self, timeout: float = None, max_items: int = 64) -> List:
        first = self._queue.get(timeout=timeout)
        batch = [first]
        limit = max(1, max_items)
        while len(batch) < limit:
            try:
                batch.append(self._queue.get_nowait())
            except queue.Empty:
                break
        self._last_get_time = time.time()
        self._get_count += len(batch)
        return batch

    def qsize(self) -> int:
        return self._queue.qsize()

    def empty(self) -> bool:
        return self._queue.empty()

    def get_nowait(self):
        item = self._queue.get_nowait()
        self._last_get_time = time.time()
        self._get_count += 1
        return item

    @property
    def dropped_count(self) -> int:
        return self._dropped_count

    @property
    def idle_time(self) -> float:
        return time.time() - self._last_get_time

    def touch(self):
        self._last_get_time = time.time()

    @property
    def get_count(self) -> int:
        return self._get_count


class _CallbackSubscriber:
    """Zero-queue, zero-thread direct callback subscriber (e.g., WebSocket direct push)."""

    def __init__(self, callback: Callable[[List[PumpingEvent]], None], stats_fn: Optional[Callable[[], dict]] = None):
        self.callback = callback
        self.stats_fn = stats_fn
        self.created_at = time.time()
        self.last_dispatch_time = self.created_at
        self.dispatch_count = 0

    def stats(self) -> dict:
        if self.stats_fn is not None:
            try:
                s = self.stats_fn()
                if isinstance(s, dict):
                    return s
            except Exception:
                pass
        return {
            "queue_size": 0,
            "dropped_count": 0,
            "idle_time": 0.0,
            "get_count": self.dispatch_count,
        }


class EventDispatcher:
    
    ZOMBIE_IDLE_THRESHOLD = 120
    ZOMBIE_CLEANUP_INTERVAL = 30
    
    def __init__(self, max_queue_size: int = None):
        self._subscribers: Dict[str, _SubscriberQueue] = {}
        self._callbacks: Dict[str, _CallbackSubscriber] = {}
        self._filters: Dict[str, Set[str]] = {}
        self._dispatch_snapshot: tuple = ()
        self._callback_snapshot: tuple = ()
        self._lock = threading.Lock()
        self._max_queue_size = max_queue_size or DEFAULT_QUEUE_SIZE
        
        self._cleanup_thread: Optional[threading.Thread] = None
        self._cleanup_stop_event = threading.Event()
        self._start_cleanup_thread()
        
        logger.info("EventDispatcher initialized, max_queue_size=%d (bounded queue), zombie_threshold=%ds",
                    self._max_queue_size, self.ZOMBIE_IDLE_THRESHOLD)

    def _rebuild_dispatch_snapshot(self):
        # Called under self._lock; immutable tuples allow lock-free reads on MT5 C++ callback threads.
        self._dispatch_snapshot = tuple(
            (sub_id, q, frozenset(self._filters.get(sub_id, ())))
            for sub_id, q in self._subscribers.items()
            if not q.evicted
        )
        self._callback_snapshot = tuple(
            (sub_id, cb, frozenset(self._filters.get(sub_id, ())))
            for sub_id, cb in self._callbacks.items()
        )
    
    def _start_cleanup_thread(self):
        self._cleanup_stop_event.clear()
        self._cleanup_thread = threading.Thread(
            target=self._cleanup_zombies_loop,
            name="ZombieCleanup",
            daemon=True
        )
        self._cleanup_thread.start()
        logger.info("Zombie cleanup thread started, interval=%ds", self.ZOMBIE_CLEANUP_INTERVAL)
    
    def _cleanup_zombies_loop(self):
        while not self._cleanup_stop_event.is_set():
            try:
                self._cleanup_zombies()
            except Exception as e:
                logger.error("Zombie cleanup error: %s", e, exc_info=True)
            
            self._cleanup_stop_event.wait(self.ZOMBIE_CLEANUP_INTERVAL)
    
    def _cleanup_zombies(self):
        zombies = []
        
        with self._lock:
            for sub_id, q in list(self._subscribers.items()):
                if q.idle_time > self.ZOMBIE_IDLE_THRESHOLD:
                    zombies.append((sub_id, q.idle_time, q.get_count, q.dropped_count))
        
        if not zombies:
            return
        
        for sub_id, idle_time, get_count, dropped_count in zombies:
            logger.warning("Cleaning zombie subscriber: id=%s idle=%.1fs get_count=%d dropped=%d", 
                          sub_id, idle_time, get_count, dropped_count)
            self.unsubscribe(sub_id)
        
        logger.info("Zombie cleanup completed: removed %d subscribers, remaining=%d", 
                    len(zombies), self.subscriber_count())
    
    def stop(self):
        self._cleanup_stop_event.set()
        if self._cleanup_thread and self._cleanup_thread.is_alive():
            self._cleanup_thread.join(timeout=5)
            logger.info("Zombie cleanup thread stopped")

    def subscribe(
        self, 
        event_types: Optional[List[str]] = None,
        subscriber_id: Optional[str] = None,
        overflow_policy: Optional[str] = None,
    ) -> str:
        import traceback
        raw_stack = ''.join(traceback.format_stack()[-4:-1])
        caller_info = ' | '.join(part.strip() for part in raw_stack.replace('\n', ' | ').split(' | ') if part.strip())
        policy = overflow_policy or _default_overflow_policy(event_types)
        
        with self._lock:
            sub_id = subscriber_id or str(uuid.uuid4())[:8]
            
            if sub_id in self._subscribers or sub_id in self._callbacks:
                logger.warning("[!] Subscriber ID conflict: %s already exists, generating new ID", sub_id)
                sub_id = str(uuid.uuid4())
            
            self._subscribers[sub_id] = _SubscriberQueue(maxsize=self._max_queue_size, overflow_policy=policy)
            self._filters[sub_id] = set(event_types) if event_types else set()
            self._rebuild_dispatch_snapshot()
            
            logger.info("[+] New subscriber: %s, filters=%s, policy=%s, queue_size=%d, total=%d, caller=%s",
                        sub_id, event_types or "all", policy, self._max_queue_size,
                        len(self._subscribers) + len(self._callbacks), caller_info)
            return sub_id

    def subscribe_callback(
        self,
        callback: Callable[[List[PumpingEvent]], None],
        event_types: Optional[List[str]] = None,
        subscriber_id: Optional[str] = None,
        stats_fn: Optional[Callable[[], dict]] = None,
    ) -> str:
        with self._lock:
            sub_id = subscriber_id or str(uuid.uuid4())[:8]
            if sub_id in self._subscribers or sub_id in self._callbacks:
                sub_id = str(uuid.uuid4())
            self._callbacks[sub_id] = _CallbackSubscriber(callback, stats_fn=stats_fn)
            self._filters[sub_id] = set(event_types) if event_types else set()
            self._rebuild_dispatch_snapshot()
            logger.info("[+] New callback subscriber: %s, filters=%s, total=%d",
                        sub_id, event_types or "all", len(self._subscribers) + len(self._callbacks))
            return sub_id
    
    def unsubscribe(self, subscriber_id: str):
        import traceback
        raw_stack = ''.join(traceback.format_stack()[-4:-1])
        caller_info = ' | '.join(part.strip() for part in raw_stack.replace('\n', ' | ').split(' | ') if part.strip())
        
        with self._lock:
            q = self._subscribers.pop(subscriber_id, None)
            cb = self._callbacks.pop(subscriber_id, None)
            self._filters.pop(subscriber_id, None)
            self._rebuild_dispatch_snapshot()
            remaining = len(self._subscribers) + len(self._callbacks)
            
            if q is not None:
                logger.info("[-] Unsubscribed: %s (get_count=%d, dropped=%d, idle=%.1fs), remaining=%d, caller=%s",
                            subscriber_id, q.get_count, q.dropped_count, q.idle_time, remaining, caller_info)
            elif cb is not None:
                logger.info("[-] Unsubscribed callback: %s (dispatched=%d), remaining=%d",
                            subscriber_id, cb.dispatch_count, remaining)
            else:
                logger.warning("[!] Unsubscribe called for non-existent subscriber: %s, caller=%s",
                              subscriber_id, caller_info)
    
    def dispatch(self, event: PumpingEvent):
        q_snap = self._dispatch_snapshot
        cb_snap = self._callback_snapshot
        if not q_snap and not cb_snap:
            return

        et = event.event_type
        evicted_any = False
        log_messages = None

        for sub_id, q, filters in q_snap:
            if not filters or et in filters:
                old_dropped = q.dropped_count
                if not q.put(event):
                    evicted_any = True
                    if log_messages is None:
                        log_messages = []
                    log_messages.append((
                        "Evicting slow subscriber %s (queue full at maxsize=%d, policy=%s, idle=%.0fs)",
                        sub_id, self._max_queue_size, q.overflow_policy, q.idle_time,
                    ))
                elif q.dropped_count > old_dropped and q.dropped_count % 1000 == 0:
                    if log_messages is None:
                        log_messages = []
                    log_messages.append((
                        "Quote subscriber %s dropped %d oldest ticks (keeping newest), idle=%.0fs",
                        sub_id, q.dropped_count, q.idle_time,
                    ))

        if evicted_any:
            with self._lock:
                self._rebuild_dispatch_snapshot()

        if cb_snap:
            single = [event]
            for sub_id, cb, filters in cb_snap:
                if not filters or et in filters:
                    try:
                        cb.dispatch_count += 1
                        cb.last_dispatch_time = time.time()
                        cb.callback(single)
                    except Exception as e:
                        logger.warning("Callback subscriber %s error: %s", sub_id, e)

        if log_messages:
            for fmt, *args in log_messages:
                logger.warning(fmt, *args)
    
    def dispatch_batch(self, events: List[PumpingEvent]):
        if not events:
            return

        q_snap = self._dispatch_snapshot
        cb_snap = self._callback_snapshot
        if not q_snap and not cb_snap:
            return

        evicted_any = False
        log_messages = None

        for sub_id, q, filters in q_snap:
            matched_events = events if not filters else [e for e in events if e.event_type in filters]
            if matched_events:
                old_dropped = q.dropped_count
                if not q.put_batch(matched_events):
                    evicted_any = True
                    if log_messages is None:
                        log_messages = []
                    log_messages.append((
                        "Evicting slow subscriber %s (queue full at maxsize=%d, policy=%s, idle=%.0fs)",
                        sub_id, self._max_queue_size, q.overflow_policy, q.idle_time,
                    ))
                elif q.dropped_count > old_dropped and q.dropped_count % 1000 == 0:
                    if log_messages is None:
                        log_messages = []
                    log_messages.append((
                        "Quote subscriber %s dropped %d oldest ticks (keeping newest), idle=%.0fs",
                        sub_id, q.dropped_count, q.idle_time,
                    ))

        if evicted_any:
            with self._lock:
                self._rebuild_dispatch_snapshot()

        for sub_id, cb, filters in cb_snap:
            matched_events = events if not filters else [e for e in events if e.event_type in filters]
            if matched_events:
                try:
                    cb.dispatch_count += len(matched_events)
                    cb.last_dispatch_time = time.time()
                    cb.callback(matched_events)
                except Exception as e:
                    logger.warning("Callback subscriber %s batch error: %s", sub_id, e)

        if log_messages:
            for fmt, *args in log_messages:
                logger.warning(fmt, *args)
    
    def get_events(
        self, 
        subscriber_id: str, 
        timeout: float = 1.0,
        max_events: int = 100,
    ) -> Iterator[PumpingEvent]:
        q = self._subscribers.get(subscriber_id)
        if q is None:
            yield PumpingEvent.now(EventType.UNSUBSCRIBED, {"reason": "subscriber_removed"})
            return
        
        event_count = 0
        while event_count < max_events:
            if subscriber_id not in self._subscribers:
                yield PumpingEvent.now(EventType.UNSUBSCRIBED, {"reason": "zombie_cleanup"})
                return
            if q.evicted:
                yield PumpingEvent.now(EventType.UNSUBSCRIBED, {"reason": q.evict_reason or "slow_consumer_overflow"})
                return
            
            try:
                event = q.get(timeout=timeout)
                yield event
                event_count += 1
            except queue.Empty:
                q.touch()
                yield PumpingEvent.now(EventType.HEARTBEAT)
                return

    def get_event_batches(
        self,
        subscriber_id: str,
        timeout: float = 1.0,
        max_batch: int = 64,
        max_batches: int = 32,
    ) -> Iterator[List[PumpingEvent]]:
        q = self._subscribers.get(subscriber_id)
        if q is None:
            yield [PumpingEvent.now(EventType.UNSUBSCRIBED, {"reason": "subscriber_removed"})]
            return

        batch_count = 0
        while batch_count < max_batches:
            if subscriber_id not in self._subscribers:
                yield [PumpingEvent.now(EventType.UNSUBSCRIBED, {"reason": "zombie_cleanup"})]
                return
            if q.evicted:
                yield [PumpingEvent.now(EventType.UNSUBSCRIBED, {"reason": q.evict_reason or "slow_consumer_overflow"})]
                return

            try:
                batch = q.get_batch(timeout=timeout, max_items=max_batch)
                yield batch
                batch_count += 1
            except queue.Empty:
                q.touch()
                yield [PumpingEvent.now(EventType.HEARTBEAT)]
                return
    
    def subscriber_count(self) -> int:
        return len(self._subscribers) + len(self._callbacks)
    
    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            stats = {
                "subscriber_count": len(self._subscribers) + len(self._callbacks),
                "max_queue_size": self._max_queue_size,
                "subscribers": {}
            }
            for sub_id, q in self._subscribers.items():
                stats["subscribers"][sub_id] = {
                    "queue_size": q.qsize(),
                    "dropped_count": q.dropped_count,
                    "idle_time": round(q.idle_time, 1),
                    "get_count": q.get_count,
                }
            for sub_id, cb in self._callbacks.items():
                stats["subscribers"][sub_id] = cb.stats()
            return stats


class PumpingManager:

    PUMP_MODE_USERS = 0x00000001
    PUMP_MODE_ACTIVITY = 0x00000002
    PUMP_MODE_MAIL = 0x00000004
    PUMP_MODE_ORDERS = 0x00000008
    PUMP_MODE_NEWS = 0x00000020
    PUMP_MODE_POSITIONS = 0x00000080
    PUMP_MODE_GROUPS = 0x00000100
    PUMP_MODE_SYMBOLS = 0x00000200
    PUMP_MODE_HOLIDAYS = 0x00000800
    PUMP_MODE_TIME = 0x00001000
    PUMP_MODE_GATEWAYS = 0x00002000
    PUMP_MODE_REQUESTS = 0x00004000
    PUMP_MODE_PLUGINS = 0x00008000
    PUMP_MODE_CLIENTS = 0x00010000
    PUMP_MODE_SUBSCRIPTIONS = 0x00020000
    PUMP_MODE_FULL = 0xffffffff
    
    PUMP_MODES = {
        "none": 0,
        "full": PUMP_MODE_FULL,
        "all": PUMP_MODE_FULL,
        "users": PUMP_MODE_USERS,
        "orders": PUMP_MODE_ORDERS | PUMP_MODE_POSITIONS,
        "positions": PUMP_MODE_POSITIONS,
        "symbols": PUMP_MODE_SYMBOLS,
        "quotes": PUMP_MODE_SYMBOLS,
        "groups": PUMP_MODE_GROUPS,
        "orders_groups": PUMP_MODE_ORDERS | PUMP_MODE_GROUPS | PUMP_MODE_USERS,
        "trades": PUMP_MODE_ORDERS | PUMP_MODE_POSITIONS | PUMP_MODE_USERS,
        "standard": (
            PUMP_MODE_USERS
            | PUMP_MODE_ACTIVITY
            | PUMP_MODE_ORDERS
            | PUMP_MODE_POSITIONS
            | PUMP_MODE_GROUPS
            | PUMP_MODE_SYMBOLS
        ),
    }
    
    def __init__(
        self,
        server: str,
        login: int,
        password: str,
        pump_mode: str = "orders",
        reconnect_interval: float = 5.0,
        dispatcher: Optional[EventDispatcher] = None,
    ):
        self.server = server
        self.login = login
        self.password = password
        self.pump_mode = self.PUMP_MODES.get(pump_mode, self.PUMP_MODE_ORDERS)
        self.reconnect_interval = reconnect_interval
        
        self._dispatcher = dispatcher or EventDispatcher()
        self._api: Optional[mt5manager.ManagerAPI] = None
        self._running = False
        self._connected = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        self._tick_sink: Optional["TickSink"] = None
        self._user_sink: Optional["UserSink"] = None
        self._order_sink: Optional["OrderSink"] = None
        self._position_sink: Optional["PositionSink"] = None
        self._deal_sink: Optional["DealSink"] = None
        
        self._last_orders: Dict[int, dict] = {}
        self._last_positions: Dict[int, dict] = {}
        self._orders_by_login: Dict[int, Dict[int, dict]] = {}
        self._positions_by_login: Dict[int, Dict[int, dict]] = {}
        self._dirty_orders: Dict[int, float] = {}
        self._dirty_login_orders: Dict[int, float] = {}
        self._last_account: Dict[int, dict] = {}
        self._snapshot_lock = threading.RLock()
        self._last_account_refresh_ts: Dict[int, float] = {}
        self._account_refresh_interval = float(os.getenv("MT5_ACCOUNT_REFRESH_INTERVAL", "1.0"))
        self._watch_symbols: List[str] = ['EURUSD', 'GBPUSD', 'USDJPY']
        self._auto_load_symbols = False
        
        self._last_ticks: Dict[str, tuple] = {}
        self._quote_throttle_interval = float(os.getenv("MT5_QUOTE_THROTTLE_MS", "1000")) / 1000
        self._quote_poll_batch = int(os.getenv("MT5_QUOTE_POLL_BATCH", "30"))
        self._quote_poll_cursor = 0
        self._last_quote_dispatch = 0.0

        self._fallback_poll_interval = float(os.getenv("MT5_FALLBACK_POLL_INTERVAL", "5"))
        self._last_order_poll = 0.0
        self._last_position_poll = 0.0
        self._sink_fallback_warned = False
        
        self._margin_call_level = float(os.getenv("MT5_MARGIN_CALL_LEVEL", "50"))
        self._stop_out_level = float(os.getenv("MT5_STOP_OUT_LEVEL", "30"))
        self._last_margin_status: Dict[int, str] = {}
        self._margin_check_interval = float(os.getenv("MT5_MARGIN_CHECK_INTERVAL", "30"))
        self._margin_poll_batch = int(os.getenv("MT5_MARGIN_POLL_BATCH", "10"))
        self._margin_poll_cursor = 0
        self._last_margin_check = 0.0

        self._query_pool = None
        self._pool_acquire_timeout = float(os.getenv("MT5_PUMP_POOL_ACQUIRE_TIMEOUT", "5"))
        self._pool_call_warned = 0.0

        self._recent_deals: OrderedDict[int, dict] = OrderedDict()
        self._deal_waiters: Dict[int, List[threading.Event]] = {}
        self._deal_callbacks: Dict[int, List[Callable[[dict], None]]] = {}
        self._deal_lock = threading.Lock()
        self._max_recent_deals = 20000
        self._trade_orders: Dict[int, dict] = {}
        self._trade_positions: Dict[int, dict] = {}
        self._trade_pos_index: Dict[tuple[int, str], Set[int]] = {}
        self._trade_state_lock = threading.Lock()

        logger.info(
            "PumpingManager initialized: server=%s, login=%d, mode=%s",
            server, login, pump_mode
        )

    def set_query_pool(self, pool) -> None:
        self._query_pool = pool
        logger.info("PumpingManager: query pool attached, server-roundtrip calls now subprocess-isolated")
    
    @classmethod
    def from_env(cls, dispatcher: Optional[EventDispatcher] = None) -> "PumpingManager":
        server = os.environ.get("MT5_ACCESS_SERVER", "")
        
        if server and ":" not in server:
            port = int(os.environ.get("MT5_PORT", 443))
            server = f"{server}:{port}"
        
        login = int(os.environ.get("MANAGER_LOGIN") or 0)
        password = os.environ.get("MANAGER_PASSWORD", "")
        
        watch_symbols_env = os.environ.get("MT5_WATCH_SYMBOLS", "all")
        
        instance = cls(
            server=server,
            login=login,
            password=password,
            pump_mode=os.environ.get("MT5_PUMPING_MODE", "orders"),
            reconnect_interval=float(os.environ.get("MT5_PUMPING_RECONNECT_INTERVAL", "5")),
            dispatcher=dispatcher,
        )
        
        if watch_symbols_env.lower() == "all":
            instance._auto_load_symbols = True
            logger.info("MT5_WATCH_SYMBOLS=all, will auto-load all symbols on connect")
        else:
            symbols = [s.strip() for s in watch_symbols_env.split(",") if s.strip()]
            if symbols:
                instance._watch_symbols = symbols
                logger.info("MT5_WATCH_SYMBOLS set to %d symbols: %s", len(symbols), symbols[:10])
        
        return instance
    
    @property
    def dispatcher(self) -> EventDispatcher:
        return self._dispatcher
    
    @property
    def is_running(self) -> bool:
        return self._running
    
    @property
    def is_connected(self) -> bool:
        return self._connected
    
    @property
    def api(self) -> Optional[mt5manager.ManagerAPI]:
        if self._connected and self._api:
            return self._api
        return None

    def get_positions(self, login: int):
        if not self._connected or not self._api:
            logger.debug("get_positions: pump not connected")
            return None
        
        if not (self.pump_mode & self.PUMP_MODE_POSITIONS):
            logger.debug("get_positions: PUMP_MODE_POSITIONS not enabled (mode=0x%x)", self.pump_mode)
            return None
        
        try:
            result = self._api.PositionGet(login)
            if result is False or result is None:
                logger.debug("get_positions: PositionGet returned %s for login=%s", result, login)
                return []
            return result
        except Exception as e:
            logger.warning("get_positions: PositionGet failed for login=%s: %s", login, e)
            return None

    def get_user(self, login: int):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_USERS):
            return None
        try:
            user = self._api.UserGet(login)
            return user if user else None
        except Exception as e:
            logger.warning("get_user: UserGet failed for login=%s: %s", login, e)
            return None

    def get_account_local(self, login: int):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_USERS):
            return None
        try:
            account = self._api.UserAccountGet(login)
            return account if account else None
        except Exception as e:
            logger.warning("get_account_local: UserAccountGet failed for login=%s: %s", login, e)
            return None

    def get_users_total(self) -> Optional[int]:
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_USERS):
            return None
        try:
            if hasattr(self._api, "UserTotal"):
                total = self._api.UserTotal()
                if isinstance(total, int) and total >= 0:
                    return total
            if hasattr(self._api, "UserLogins"):
                entries = self._api.UserLogins("*")
                if isinstance(entries, (list, tuple)):
                    return len(entries)
            return None
        except Exception as e:
            logger.warning("get_users_total failed: %s", e)
            return None

    def get_online_users(self):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_ACTIVITY):
            return None
        try:
            if hasattr(self._api, "OnlineGetArray"):
                result = self._api.OnlineGetArray()
                if result is False or result is None:
                    return []
                return list(result)
            if hasattr(self._api, "OnlineTotal") and hasattr(self._api, "OnlineNext"):
                total = self._api.OnlineTotal() or 0
                users = []
                for i in range(total):
                    u = self._api.OnlineNext(i)
                    if u:
                        users.append(u)
                return users
            return None
        except Exception as e:
            logger.warning("get_online_users failed: %s", e)
            return None

    def _is_order_dirty(self, order_ticket: int) -> bool:
        with self._snapshot_lock:
            ts = self._dirty_orders.get(order_ticket)
            if ts is None:
                return False
            if time.monotonic() - ts > 1.5:
                self._dirty_orders.pop(order_ticket, None)
                return False
            return True

    def _is_login_orders_dirty(self, login: int) -> bool:
        with self._snapshot_lock:
            ts = self._dirty_login_orders.get(login)
            if ts is None:
                return False
            if time.monotonic() - ts > 1.5:
                self._dirty_login_orders.pop(login, None)
                return False
            return True

    def _mark_order_dirty(self, order_ticket: int = 0, login: int = 0) -> None:
        now = time.monotonic()
        with self._snapshot_lock:
            if order_ticket > 0:
                self._dirty_orders[order_ticket] = now
            if login > 0:
                self._dirty_login_orders[login] = now

    def _clear_order_dirty(self, order_ticket: int = 0, login: int = 0) -> None:
        with self._snapshot_lock:
            if order_ticket > 0:
                self._dirty_orders.pop(order_ticket, None)
            if login > 0:
                self._dirty_login_orders.pop(login, None)

    def get_open_orders(self, login: int):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_ORDERS):
            return None
        if self._is_login_orders_dirty(login):
            return None
        try:
            if not hasattr(self._api, "OrderGetOpen"):
                return None
            result = self._api.OrderGetOpen(login)
            if result is False or result is None:
                return []
            return list(result)
        except Exception as e:
            logger.warning("get_open_orders failed for login=%s: %s", login, e)
            return None

    def get_order(self, order_ticket: int):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_ORDERS):
            return None
        if self._is_order_dirty(order_ticket):
            return None
        try:
            if not hasattr(self._api, "OrderGet"):
                return None
            order = self._api.OrderGet(order_ticket)
            return order if order else None
        except Exception as e:
            logger.warning("get_order failed for order_ticket=%s: %s", order_ticket, e)
            return None

    def get_users_by_group(self, group: str = "*"):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_USERS):
            return None
        try:
            if not hasattr(self._api, "UserGetByGroup"):
                return None
            result = self._api.UserGetByGroup(group or "*")
            if result is False or result is None:
                return None
            return list(result)
        except Exception as e:
            logger.warning("get_users_by_group failed for group=%s: %s", group, e)
            return None

    def get_accounts_by_group(self, group: str = "*"):
        if not self._connected or not self._api:
            return None
        # Real-time floating Profit/Equity in local cache requires USERS + POSITIONS + SYMBOLS.
        required = self.PUMP_MODE_USERS | self.PUMP_MODE_POSITIONS | self.PUMP_MODE_SYMBOLS
        if (self.pump_mode & required) != required:
            return None
        try:
            if not hasattr(self._api, "UserAccountGetByGroup"):
                return None
            result = self._api.UserAccountGetByGroup(group or "*")
            if result is False or result is None:
                return None
            return list(result)
        except Exception as e:
            logger.warning("get_accounts_by_group failed for group=%s: %s", group, e)
            return None

    def get_all_symbols(self):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_SYMBOLS):
            return None
        try:
            if not hasattr(self._api, "SymbolGetArray"):
                return None
            result = self._api.SymbolGetArray()
            if not isinstance(result, (list, tuple)) or not result:
                return None
            return list(result)
        except Exception as e:
            logger.warning("get_all_symbols failed: %s", e)
            return None

    def get_all_groups(self):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_GROUPS):
            return None
        try:
            if not (hasattr(self._api, "GroupTotal") and hasattr(self._api, "GroupNext")):
                return None
            total = self._api.GroupTotal() or 0
            if total <= 0:
                return None
            from types import SimpleNamespace

            entries = []
            for i in range(total):
                g = self._api.GroupNext(i)
                if not g:
                    continue
                syms = []
                if hasattr(g, "SymbolTotal") and hasattr(g, "SymbolNext"):
                    st = g.SymbolTotal() or 0
                    for j in range(st):
                        s = g.SymbolNext(j)
                        if s:
                            syms.append(s)
                entries.append(SimpleNamespace(group=g, symbols=syms))
            return entries if entries else None
        except Exception as e:
            logger.warning("get_all_groups failed: %s", e)
            return None

    def get_positions_by_group(self, group: str = "*"):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_POSITIONS):
            return None
        try:
            if not hasattr(self._api, "PositionGetByGroup"):
                return None
            result = self._api.PositionGetByGroup(group or "*")
            if result is False or result is None:
                return []
            return list(result)
        except Exception as e:
            logger.warning("get_positions_by_group failed for group=%s: %s", group, e)
            return None

    def get_orders_by_group(self, group: str = "*"):
        if not self._connected or not self._api:
            return None
        if not (self.pump_mode & self.PUMP_MODE_ORDERS):
            return None
        try:
            if not hasattr(self._api, "OrderGetByGroup"):
                return None
            result = self._api.OrderGetByGroup(group or "*")
            if result is False or result is None:
                return []
            return list(result)
        except Exception as e:
            logger.warning("get_orders_by_group failed for group=%s: %s", group, e)
            return None

    def get_server_name(self) -> Optional[str]:
        if not self._connected or not self._api:
            return None
        try:
            if not hasattr(self._api, "NetworkServer"):
                return None
            name = self._api.NetworkServer()
            return name if isinstance(name, str) and name.strip() else None
        except Exception:
            return None

    def _update_order_snapshot_from_sink(self, event_type: str, order_data: dict):
        order_ticket = int(order_data.get("order_ticket") or 0)
        if order_ticket <= 0:
            return

        with self._snapshot_lock:
            if event_type == EventType.ORDER_DELETE:
                old = self._last_orders.pop(order_ticket, None)
                login_id = int((old or order_data).get("login") or 0)
                if login_id > 0:
                    bucket = self._orders_by_login.get(login_id)
                    if bucket is not None:
                        bucket.pop(order_ticket, None)
                        if not bucket:
                            self._orders_by_login.pop(login_id, None)
            else:
                old = self._last_orders.get(order_ticket)
                if old is not None:
                    old_login = int(old.get("login") or 0)
                    new_login = int(order_data.get("login") or 0)
                    if old_login > 0 and old_login != new_login:
                        old_bucket = self._orders_by_login.get(old_login)
                        if old_bucket is not None:
                            old_bucket.pop(order_ticket, None)
                            if not old_bucket:
                                self._orders_by_login.pop(old_login, None)
                self._last_orders[order_ticket] = order_data
                login_id = int(order_data.get("login") or 0)
                if login_id > 0:
                    self._orders_by_login.setdefault(login_id, {})[order_ticket] = order_data

    def _update_position_snapshot_from_sink(self, event_type: str, pos_data: dict):
        position_ticket = int(pos_data.get("position_ticket") or 0)
        if position_ticket <= 0:
            return

        with self._snapshot_lock:
            if event_type == EventType.POSITION_DELETE:
                old = self._last_positions.pop(position_ticket, None)
                login_id = int((old or pos_data).get("login") or 0)
                if login_id > 0:
                    bucket = self._positions_by_login.get(login_id)
                    if bucket is not None:
                        bucket.pop(position_ticket, None)
                        if not bucket:
                            self._positions_by_login.pop(login_id, None)
            else:
                old = self._last_positions.get(position_ticket)
                if old is not None:
                    old_login = int(old.get("login") or 0)
                    new_login = int(pos_data.get("login") or 0)
                    if old_login > 0 and old_login != new_login:
                        old_bucket = self._positions_by_login.get(old_login)
                        if old_bucket is not None:
                            old_bucket.pop(position_ticket, None)
                            if not old_bucket:
                                self._positions_by_login.pop(old_login, None)
                self._last_positions[position_ticket] = pos_data
                login_id = int(pos_data.get("login") or 0)
                if login_id > 0:
                    self._positions_by_login.setdefault(login_id, {})[position_ticket] = pos_data

    def get_login_snapshot(self, login: int):
        with self._snapshot_lock:
            pos_bucket = self._positions_by_login.get(login)
            ord_bucket = self._orders_by_login.get(login)
            positions = list(pos_bucket.values()) if pos_bucket else []
            orders = list(ord_bucket.values()) if ord_bucket else []
            acc = self._last_account.get(login)
        return positions, orders, acc

    def get_open_orders_snapshot(self, login: int) -> Optional[List[dict]]:
        if not self._connected or not (self.pump_mode & self.PUMP_MODE_ORDERS) or self._order_sink is None:
            return None
        with self._snapshot_lock:
            bucket = self._orders_by_login.get(login)
            return list(bucket.values()) if bucket else []

    def get_order_snapshot(self, order_ticket: int) -> Optional[dict]:
        if not self._connected or not (self.pump_mode & self.PUMP_MODE_ORDERS) or self._order_sink is None:
            return None
        with self._snapshot_lock:
            row = self._last_orders.get(order_ticket)
            return dict(row) if row is not None else None

    def _cache_order_raw(self, order, *, delete: bool = False) -> None:
        order_ticket = int(getattr(order, "Order", 0) or 0)
        if order_ticket <= 0:
            return
        if delete:
            with self._trade_state_lock:
                self._trade_orders.pop(order_ticket, None)
            return
        order_type = int(order.Type)
        # Market orders (OP_BUY, OP_SELL) are transient and cannot be modified/canceled as pending orders.
        if order_type in MARKET_ORDER_TYPES:
            with self._trade_state_lock:
                self._trade_orders.pop(order_ticket, None)
            return
        row = {
            "Login": int(order.Login),
            "Symbol": str(order.Symbol),
            "Order": order_ticket,
            "Type": order_type,
            "PriceOrder": float(order.PriceOrder),
            "PriceTrigger": float(order.PriceTrigger),
            "PriceSL": float(order.PriceSL),
            "PriceTP": float(order.PriceTP),
            "TypeTime": int(order.TypeTime),
            "TimeExpiration": int(order.TimeExpiration),
            "VolumeCurrent": int(order.VolumeCurrent),
            "Comment": str(order.Comment),
        }
        with self._trade_state_lock:
            self._trade_orders[order_ticket] = row

    def _cache_position_raw(self, pos, *, delete: bool = False) -> None:
        position_ticket = int(getattr(pos, "Position", 0) or 0)
        if position_ticket <= 0:
            return
        if delete:
            with self._trade_state_lock:
                old = self._trade_positions.pop(position_ticket, None)
                if old is not None:
                    key = (old["Login"], old["Symbol"])
                    bucket = self._trade_pos_index.get(key)
                    if bucket:
                        bucket.discard(position_ticket)
                        if not bucket:
                            self._trade_pos_index.pop(key, None)
            return
        vol = int(pos.Volume)
        login = int(pos.Login)
        symbol = str(pos.Symbol)
        row = {
            "Login": login,
            "Symbol": symbol,
            "Position": position_ticket,
            "Action": int(pos.Action),
            "Volume": vol,
            "VolumeExt": int(getattr(pos, "VolumeExt", 0) or vol * MT5_VOLUME_EXT_RATIO),
            "PriceOpen": float(pos.PriceOpen),
            "PriceSL": float(pos.PriceSL),
            "PriceTP": float(pos.PriceTP),
        }
        with self._trade_state_lock:
            self._trade_orders.pop(position_ticket, None)
            self._trade_positions[position_ticket] = row
            self._trade_pos_index.setdefault((login, symbol), set()).add(position_ticket)

    def seed_order_fields(self, order_ticket: int, fields: dict) -> None:
        if order_ticket <= 0 or int(fields.get("Type", 0)) in MARKET_ORDER_TYPES:
            return
        with self._trade_state_lock:
            self._trade_orders.setdefault(order_ticket, fields)
        with self._snapshot_lock:
            already_synced = order_ticket in self._last_orders
        if not already_synced:
            self._mark_order_dirty(order_ticket=order_ticket, login=int(fields.get("Login", 0)))

    def seed_position_fields(self, position_ticket: int, fields: dict) -> None:
        if position_ticket <= 0:
            return
        login = int(fields.get("Login", 0))
        symbol = str(fields.get("Symbol", ""))
        key = (login, symbol)
        with self._trade_state_lock:
            self._trade_orders.pop(position_ticket, None)
            if position_ticket in self._trade_positions:
                return
            # Netting safety: do not speculatively seed if another position for (login, symbol) is already open.
            if self._trade_pos_index.get(key):
                return
            self._trade_positions[position_ticket] = fields
            self._trade_pos_index.setdefault(key, set()).add(position_ticket)

    def update_cached_trade_fields(self, cmd: dict) -> None:
        op = cmd.get("op")
        login = int(cmd.get("login", 0))
        if op == "ModifyOrder":
            order_ticket = int(cmd.get("order_ticket") or 0)
            if order_ticket <= 0:
                return
            with self._trade_state_lock:
                order = self._trade_orders.get(order_ticket)
                if order is not None and int(order.get("Login", 0)) == login:
                    updated = dict(order)
                    if "price_order" in cmd:
                        updated["PriceOrder"] = float(cmd["price_order"])
                    if "price_trigger" in cmd:
                        updated["PriceTrigger"] = float(cmd["price_trigger"])
                    if "price_sl" in cmd:
                        updated["PriceSL"] = float(cmd["price_sl"])
                    if "price_tp" in cmd:
                        updated["PriceTP"] = float(cmd["price_tp"])
                    if "time_expiration" in cmd:
                        updated["TimeExpiration"] = int(cmd["time_expiration"])
                    if "type_time" in cmd:
                        updated["TypeTime"] = int(cmd["type_time"])
                    if "comment" in cmd:
                        updated["Comment"] = str(cmd["comment"])
                    self._trade_orders[order_ticket] = updated
            need_dirty = True
            with self._snapshot_lock:
                snap = self._last_orders.get(order_ticket)
                if snap is not None and int(snap.get("login", 0)) == login:
                    already_synced = True
                    for ck, sk in (("price_order", "price_order"), ("price_sl", "price_sl"), ("price_tp", "price_tp")):
                        if ck in cmd and abs(float(snap.get(sk, 0.0)) - float(cmd[ck])) > 1e-8:
                            already_synced = False
                            break
                    need_dirty = not already_synced
                    snap_upd = dict(snap)
                    if "price_order" in cmd:
                        snap_upd["price_order"] = float(cmd["price_order"])
                    if "price_trigger" in cmd:
                        snap_upd["price_trigger"] = float(cmd["price_trigger"])
                    if "price_sl" in cmd:
                        snap_upd["price_sl"] = float(cmd["price_sl"])
                    if "price_tp" in cmd:
                        snap_upd["price_tp"] = float(cmd["price_tp"])
                    if "time_expiration" in cmd:
                        snap_upd["time_expiration"] = int(cmd["time_expiration"])
                    if "type_time" in cmd:
                        snap_upd["type_time"] = int(cmd["type_time"])
                    if "comment" in cmd:
                        snap_upd["comment"] = str(cmd["comment"])
                    self._last_orders[order_ticket] = snap_upd
                    self._orders_by_login.setdefault(login, {})[order_ticket] = snap_upd
            if need_dirty:
                self._mark_order_dirty(order_ticket=order_ticket, login=login)
        elif op == "CancelOrder":
            order_ticket = int(cmd.get("order_ticket") or 0)
            if order_ticket > 0:
                with self._trade_state_lock:
                    self._trade_orders.pop(order_ticket, None)
                with self._snapshot_lock:
                    still_present = order_ticket in self._last_orders
                if still_present:
                    self._mark_order_dirty(order_ticket=order_ticket, login=login)
        elif op == "ModifyPosition":
            position_ticket = int(cmd.get("position_ticket") or 0)
            if position_ticket <= 0:
                return
            with self._trade_state_lock:
                pos = self._trade_positions.get(position_ticket)
                if pos is not None and int(pos.get("Login", 0)) == login:
                    updated = dict(pos)
                    if "price_sl" in cmd:
                        updated["PriceSL"] = float(cmd["price_sl"])
                    if "price_tp" in cmd:
                        updated["PriceTP"] = float(cmd["price_tp"])
                    self._trade_positions[position_ticket] = updated
            with self._snapshot_lock:
                snap = self._last_positions.get(position_ticket)
                if snap is not None and int(snap.get("login", 0)) == login:
                    snap_upd = dict(snap)
                    if "price_sl" in cmd:
                        snap_upd["price_sl"] = float(cmd["price_sl"])
                    if "price_tp" in cmd:
                        snap_upd["price_tp"] = float(cmd["price_tp"])
                    self._last_positions[position_ticket] = snap_upd
                    self._positions_by_login.setdefault(login, {})[position_ticket] = snap_upd

    def get_order_fields(self, order_ticket: int) -> Optional[dict]:
        if not self._connected or not self._api or not (self.pump_mode & self.PUMP_MODE_ORDERS):
            return None
        with self._trade_state_lock:
            cached = self._trade_orders.get(order_ticket)
            if cached is not None:
                return cached
            # Never hit the MT5 C++ Pumping API when sinks are live;
            # rare misses are resolved asynchronously in an isolated RPC worker off the hot path.
            if self._order_sink is not None:
                return None
        try:
            order = self._api.OrderGet(order_ticket)
            if not order:
                return None
            self._cache_order_raw(order)
            with self._trade_state_lock:
                return self._trade_orders.get(order_ticket)
        except Exception as e:
            logger.debug("get_order_fields failed for order_ticket=%s: %s", order_ticket, e)
            return None

    def get_position_fields(self, position_ticket: int) -> Optional[dict]:
        if not self._connected or not self._api or not (self.pump_mode & self.PUMP_MODE_POSITIONS):
            return None
        with self._trade_state_lock:
            cached = self._trade_positions.get(position_ticket)
            if cached is not None:
                return cached
            if self._position_sink is not None:
                return None
        try:
            pos = self._api.PositionGetByTicket(position_ticket)
            if not pos:
                return None
            self._cache_position_raw(pos)
            with self._trade_state_lock:
                return self._trade_positions.get(position_ticket)
        except Exception as e:
            logger.debug("get_position_fields failed for position_ticket=%s: %s", position_ticket, e)
            return None

    def _record_deal_settlement(self, deal_data: dict) -> None:
        deal_ticket = int(deal_data.get("deal_ticket") or 0)
        if deal_ticket <= 0:
            return
        with self._deal_lock:
            self._recent_deals[deal_ticket] = deal_data
            if len(self._recent_deals) > self._max_recent_deals:
                self._recent_deals.popitem(last=False)
            waiters = self._deal_waiters.pop(deal_ticket, None)
            callbacks = self._deal_callbacks.pop(deal_ticket, None)
        if waiters:
            for ev in waiters:
                ev.set()
        if callbacks:
            for cb in callbacks:
                try:
                    cb(deal_data)
                except Exception as e:
                    logger.debug("Deal settlement callback error for deal=%s: %s", deal_ticket, e)

    def watch_deal(self, deal_ticket: int, callback: Callable[[dict], None]) -> Optional[dict]:
        """Return cached deal immediately, or register a one-shot callback for OnDealAdd arrival."""
        if deal_ticket <= 0:
            return None
        with self._deal_lock:
            found = self._recent_deals.get(deal_ticket)
            if found is not None:
                return found
            if self._connected and self._deal_sink is not None:
                self._deal_callbacks.setdefault(deal_ticket, []).append(callback)
        return None

    def unwatch_deal(self, deal_ticket: int, callback: Callable[[dict], None]) -> None:
        if deal_ticket <= 0:
            return
        with self._deal_lock:
            callbacks = self._deal_callbacks.get(deal_ticket)
            if callbacks:
                try:
                    callbacks.remove(callback)
                except ValueError:
                    pass
                if not callbacks:
                    self._deal_callbacks.pop(deal_ticket, None)

    def wait_deal(self, deal_ticket: int, timeout: float = 0.05) -> Optional[dict]:
        if deal_ticket <= 0:
            return None
        with self._deal_lock:
            found = self._recent_deals.get(deal_ticket)
            if found is not None or timeout <= 0 or not self._connected or self._deal_sink is None:
                return found
            ev = threading.Event()
            self._deal_waiters.setdefault(deal_ticket, []).append(ev)
        ev.wait(timeout)
        with self._deal_lock:
            waiters = self._deal_waiters.get(deal_ticket)
            if waiters:
                try:
                    waiters.remove(ev)
                except ValueError:
                    pass
                if not waiters:
                    self._deal_waiters.pop(deal_ticket, None)
            return self._recent_deals.get(deal_ticket)

    def _refresh_account_snapshot_for_login(self, login: int, force: bool = False):
        if not (self.pump_mode & self.PUMP_MODE_USERS):
            return
        if login <= 0 or not self._api or not hasattr(self._api, 'UserAccountGet'):
            return

        now = time.time()
        with self._snapshot_lock:
            last = self._last_account_refresh_ts.get(login, 0.0)
            if not force and now-last < self._account_refresh_interval:
                return
            self._last_account_refresh_ts[login] = now

        try:
            account = self._api.UserAccountGet(login)
            if not account:
                return

            account_data = {
                'login': login,
                'balance': float(getattr(account, 'Balance', 0.0)),
                'credit': float(getattr(account, 'Credit', 0.0)),
                'equity': float(getattr(account, 'Equity', 0.0)),
                'margin': float(getattr(account, 'Margin', 0.0)),
                'margin_free': float(getattr(account, 'MarginFree', 0.0)),
                'margin_level': float(getattr(account, 'MarginLevel', 0.0)),
                'profit': float(getattr(account, 'Profit', 0.0)),
            }

            with self._snapshot_lock:
                self._last_account[login] = account_data
        except Exception as e:
            logger.debug("Refresh account snapshot failed for login=%s: %s", login, e)

    def _handle_stop_out_deal(self, login: int, deal) -> None:
        if not MT5_AVAILABLE:
            return
        try:
            reason = getattr(deal, 'Reason', None)
            if reason is None:
                return
            if int(reason) != int(mt5manager.MTDeal.EnDealReason.DEAL_REASON_SO):
                return

            with self._snapshot_lock:
                account_snapshot = dict(self._last_account.get(login, {}))
                last_status = self._last_margin_status.get(login, 'normal')
                self._last_margin_status[login] = 'stop_out'

            margin_level = account_snapshot.get('margin_level', 0.0)
            event_data = {
                'login': login,
                'margin_level': margin_level,
                'equity': account_snapshot.get('equity', 0.0),
                'margin': account_snapshot.get('margin', 0.0),
                'margin_free': account_snapshot.get('margin_free', 0.0),
                'balance': account_snapshot.get('balance', 0.0),
                'credit': account_snapshot.get('credit', 0.0),
                'profit': account_snapshot.get('profit', 0.0),
                'last_status': last_status,
                'current_status': 'stop_out',
            }
            logger.warning(
                "STOP OUT (event-driven via DEAL_REASON_SO): login=%d margin_level=%.2f%%",
                login, margin_level
            )
            self._dispatcher.dispatch(PumpingEvent.now(EventType.STOP_OUT, event_data))
        except Exception as e:
            logger.warning("_handle_stop_out_deal error for login=%s: %s", login, e)

    def _warmup_trade_snapshots(self):
        try:
            self._poll_orders()
            self._poll_positions()
            self._poll_margin_calls()
            logger.info("Trade snapshots warmup completed: orders=%d, positions=%d, accounts=%d",
                        len(self._last_orders), len(self._last_positions), len(self._last_account))
        except Exception as e:
            logger.warning("Trade snapshots warmup failed: %s", e)
    
    def start(self, wait_for_connection: bool = True, timeout: float = 30.0):
        if self._running:
            logger.warning("PumpingManager already running")
            return
        
        if not MT5_AVAILABLE:
            logger.error("MT5Manager not available, cannot start pumping")
            return
        
        self._running = True
        self._stop_event.clear()
        
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="PumpingMain")
        self._thread.start()
        
        self._quote_thread = threading.Thread(target=self._run_quote_loop, daemon=True, name="PumpingQuotes")
        self._quote_thread.start()
        
        logger.info("PumpingManager started (main + quotes threads)")
        
        if wait_for_connection:
            start_time = time.time()
            while not self._connected and (time.time() - start_time) < timeout:
                time.sleep(0.5)
            
            if self._connected:
                logger.info("PumpingManager connected successfully")
            else:
                logger.warning("PumpingManager connection not ready after %.1fs (will retry in background)", timeout)
    
    def stop(self):
        if not self._running:
            return
        
        self._running = False
        self._stop_event.set()
        
        if self._thread:
            self._thread.join(timeout=5)
        
        if hasattr(self, '_quote_thread') and self._quote_thread:
            self._quote_thread.join(timeout=5)
        
        self._disconnect()
        logger.info("PumpingManager stopped")
    
    def _connect(self) -> bool:
        try:
            self._api = mt5manager.ManagerAPI()
            
            if not self._api.Connect(
                self.server,
                self.login,
                self.password,
                self.pump_mode,
                120000
            ):
                error_msg = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "Unknown error"
                logger.error("MT5 connect failed: %s (server=%s, login=%s)", 
                           error_msg, self.server, self.login)
                return False
            

            if self.pump_mode & self.PUMP_MODE_SYMBOLS:
                if self._auto_load_symbols:
                    self._load_all_symbols()
                logger.info("SelectedAdd: will add symbols for tick subscription (pump_mode=0x%x, symbols=%s)",
                            self.pump_mode, self._watch_symbols)
                self._add_symbols_to_selected()
            else:
                logger.info("SelectedAdd: skip, PUMP_MODE_SYMBOLS not set (pump_mode=0x%x)", self.pump_mode)
            
            self._subscribe_all()
            self._warmup_trade_snapshots()
            
            self._connected = True
            self._dispatcher.dispatch(PumpingEvent.now(
                EventType.CONNECTED,
                {"server": self.server, "login": self.login}
            ))
            logger.info("MT5 Pumping connected")
            return True
            
        except Exception as e:
            logger.exception("MT5 connect exception: %s", e)
            self._dispatcher.dispatch(PumpingEvent.now(
                EventType.ERROR,
                {"error": str(e)}
            ))
            return False
    
    def _add_symbols_to_selected(self):
        logger.info("_add_symbols_to_selected: starting, auto_load=%s, api=%s",
                    self._auto_load_symbols, self._api is not None)
        if not self._api:
            logger.warning("_add_symbols_to_selected: no API, returning")
            return
        
        symbols = self._watch_symbols
        added_count = 0
        failed_count = 0
        for symbol in symbols:
            try:
                if hasattr(self._api, 'SelectedAdd'):
                    if self._api.SelectedAdd(symbol):
                        added_count += 1
                    else:
                        failed_count += 1
                        if failed_count <= 5:
                            logger.warning("SelectedAdd(%s) failed", symbol)
                else:
                    logger.warning("SelectedAdd not available in API")
                    break
            except Exception as e:
                failed_count += 1
                if failed_count <= 5:
                    logger.warning("SelectedAdd error for %s: %s", symbol, e)
        if failed_count == 0:
            logger.info("SelectedAdd completed: all %d symbols added successfully", len(symbols))
        elif added_count == 0:
            logger.error("SelectedAdd completed: all %d symbols FAILED, tick data will not be received!", len(symbols))
        else:
            logger.warning("SelectedAdd completed: added=%d, failed=%d/%d (%.0f%% success)",
                           added_count, failed_count, len(symbols),
                           added_count / len(symbols) * 100)
    
    def _load_all_symbols(self):
        if not self._api:
            return

        all_symbols = [
            "EURUSD", "GBPUSD", "USDCHF", "USDJPY", "USDCAD", "AUDUSD",
            "NZDUSD",
            "AUDUSD.e", "EURUSD.e", "GBPUSD.e", "NZDUSD.e", "USDCAD.e", "USDCHF.e",
            "USDJPY.e",
            "AUDNZD", "AUDCAD", "AUDCHF", "AUDJPY", "CHFJPY", "EURGBP",
            "EURAUD", "EURCHF", "EURJPY", "EURNZD", "EURCAD", "GBPCHF",
            "GBPJPY", "CADCHF", "CADJPY", "GBPAUD", "GBPCAD", "GBPNZD",
            "NZDCAD", "NZDCHF", "NZDJPY",
            "AUDCAD.e", "AUDCHF.e", "AUDNZD.e", "AUDJPY.e", "CADCHF.e", "CADJPY.e",
            "CHFJPY.e", "EURAUD.e", "EURCAD.e", "EURCHF.e", "EURGBP.e", "EURJPY.e",
            "EURNZD.e", "GBPAUD.e", "GBPCAD.e", "GBPCHF.e", "GBPJPY.e", "GBPNZD.e",
            "NZDCAD.e", "NZDCHF.e", "NZDJPY.e",
            "AUDCNH", "USDCNH", "USDHKD", "USDTRY", "AUDSGD", "CADSGD",
            "EURNOK", "EURPLN", "EURSEK", "EURSGD", "EURZAR", "GBPNOK",
            "GBPSEK", "GBPSGD", "GBPZAR", "NOKSEK", "NZDSGD", "SEKJPY",
            "SGDJPY", "USDMXN", "USDNOK", "USDPLN", "USDSEK", "USDSGD",
            "USDZAR",
            "AUDCNH.e", "USDCNH.e", "USDHKD.e", "USDTRY.e", "AUDSGD.e", "CADSGD.e",
            "EURNOK.e", "EURPLN.e", "EURSEK.e", "EURSGD.e", "EURZAR.e", "GBPNOK.e",
            "GBPSEK.e", "GBPSGD.e", "GBPZAR.e", "NOKSEK.e", "NZDSGD.e", "SEKJPY.e",
            "SGDJPY.e", "USDMXN.e", "USDNOK.e", "USDPLN.e", "USDSEK.e", "USDSGD.e",
            "USDZAR.e",
            "XAUUSD", "XAGUSD", "XAGEUR", "XAUEUR", "XPTUSD",
            "XAUUSD.e", "XAGUSD.e", "XAGEUR.e", "XAUEUR.e", "XPTUSD.e",
            "BTCUSD", "ETHUSD",
            "BTCUSD.e", "ETHUSD.e",
            "BRENT", "WTI",
            "BRENT.e", "WTI.e",
            "AUS200", "CHI50", "HK50", "JP225", "ESP35", "EU50",
            "FRA40", "GER30", "UK100", "US30", "NAS100", "SPX500",
            "AUS200.e", "CHI50.e", "HK50.e", "JP225.e", "ESP35.e", "EU50.e",
            "FRA40.e", "GER30.e", "UK100.e", "US30.e", "NAS100.e", "SPX500.e",
            "0001.HK", "0005.HK", "0016.HK", "0700.HK", "0941.HK", "1088.HK",
            "1299.HK", "1398.HK", "1810.HK", "9618.HK",
            "AAPL", "AIG", "AMZN", "BA", "BABA", "BAC",
            "C", "CSCO", "CVX", "DIS", "F", "GM",
            "GOOGL", "GS", "HPQ", "IBM", "INTC", "JNJ",
            "JPM", "KO", "MA", "MCD", "META", "MMM",
            "MSFT", "NFLX", "NKE", "NVDA", "ORCL", "PEP",
            "PG", "T", "TSLA", "V", "WMT", "XOM",
        ]

        self._watch_symbols = all_symbols
        self._auto_load_symbols = False
        logger.info("Using complete symbols list: %d symbols", len(all_symbols))
    
    def _disconnect(self):
        self._unsubscribe_all()
        
        if self._api:
            try:
                self._api.Disconnect()
            except Exception:
                pass
            self._api = None
        
        old_orders = len(self._last_orders)
        old_positions = len(self._last_positions)
        old_margin = len(self._last_margin_status)
        old_ticks = len(self._last_ticks)
        with self._snapshot_lock:
            self._last_orders.clear()
            self._last_positions.clear()
            self._orders_by_login.clear()
            self._positions_by_login.clear()
            self._dirty_orders.clear()
            self._dirty_login_orders.clear()
            self._last_margin_status.clear()
            self._last_account.clear()
            self._last_ticks.clear()
            self._last_account_refresh_ts.clear()
        with self._trade_state_lock:
            self._trade_orders.clear()
            self._trade_positions.clear()
            self._trade_pos_index.clear()
        if old_orders or old_positions or old_margin or old_ticks:
            logger.info("Cleared state on disconnect: orders=%d, positions=%d, margin_status=%d, ticks=%d",
                       old_orders, old_positions, old_margin, old_ticks)
        
        if self._connected:
            self._connected = False
            self._dispatcher.dispatch(PumpingEvent.now(EventType.DISCONNECTED))
    
    def _subscribe_ticks(self):
        if not self._api:
            return
        
        if not hasattr(self._api, 'TickSubscribe'):
            logger.info("TickSubscribe not available, will use polling mode")
            return
        
        try:
            self._tick_sink = TickSink(self._dispatcher)
            if self._api.TickSubscribe(self._tick_sink):
                logger.info("TickSubscribe successful, will receive OnTick/OnTickStat callbacks")
            else:
                error = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "Unknown"
                logger.warning("TickSubscribe failed: %s", error)
                self._tick_sink = None
        except Exception as e:
            logger.warning("TickSubscribe error: %s", e)
            self._tick_sink = None
    
    def _subscribe_users(self):
        if not self._api:
            return
        
        if not hasattr(self._api, 'UserSubscribe'):
            logger.info("UserSubscribe not available")
            return
        
        try:
            self._user_sink = UserSink(self._dispatcher)
            if self._api.UserSubscribe(self._user_sink):
                logger.info("UserSubscribe successful")
            else:
                error = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "Unknown"
                logger.warning("UserSubscribe failed: %s", error)
                self._user_sink = None
        except Exception as e:
            logger.warning("UserSubscribe error: %s", e)
            self._user_sink = None
    
    def _subscribe_orders(self):
        if not self._api:
            logger.warning("_subscribe_orders: no API connection")
            return
        
        if not hasattr(self._api, 'OrderSubscribe'):
            logger.warning("OrderSubscribe not available in MT5Manager API, will use polling mode")
            return
        
        try:
            self._order_sink = OrderSink(self._dispatcher, self)
            logger.info("Calling OrderSubscribe with sink: %s", self._order_sink)
            result = self._api.OrderSubscribe(self._order_sink)
            logger.info("OrderSubscribe returned: %s (type=%s)", result, type(result).__name__)
            if result:
                logger.info("OrderSubscribe successful - order events will be pushed")
            else:
                error = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "Unknown"
                logger.warning("OrderSubscribe failed: %s", error)
                self._order_sink = None
        except Exception as e:
            logger.error("OrderSubscribe error: %s", e, exc_info=True)
            self._order_sink = None
    
    def _subscribe_positions(self):
        if not self._api:
            logger.warning("_subscribe_positions: no API connection")
            return
        
        if not hasattr(self._api, 'PositionSubscribe'):
            logger.warning("PositionSubscribe not available in MT5Manager API, will use polling mode")
            return
        
        try:
            self._position_sink = PositionSink(self._dispatcher, self)
            logger.info("Calling PositionSubscribe with sink: %s", self._position_sink)
            result = self._api.PositionSubscribe(self._position_sink)
            logger.info("PositionSubscribe returned: %s (type=%s)", result, type(result).__name__)
            if result:
                logger.info("PositionSubscribe successful - position events will be pushed")
            else:
                error = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "Unknown"
                logger.warning("PositionSubscribe failed: %s", error)
                self._position_sink = None
        except Exception as e:
            logger.error("PositionSubscribe error: %s", e, exc_info=True)
            self._position_sink = None
    
    def _subscribe_deals(self):
        if not self._api:
            logger.warning("_subscribe_deals: no API connection")
            return
        
        if not hasattr(self._api, 'DealSubscribe'):
            logger.warning("DealSubscribe not available in MT5Manager API")
            return
        
        try:
            self._deal_sink = DealSink(self._dispatcher, self)
            logger.info("Calling DealSubscribe with sink: %s", self._deal_sink)
            result = self._api.DealSubscribe(self._deal_sink)
            logger.info("DealSubscribe returned: %s (type=%s)", result, type(result).__name__)
            if result:
                logger.info("DealSubscribe successful - deal events will be pushed")
            else:
                error = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "Unknown"
                logger.warning("DealSubscribe failed: %s", error)
                self._deal_sink = None
        except Exception as e:
            logger.error("DealSubscribe error: %s", e, exc_info=True)
            self._deal_sink = None
    
    def _subscribe_all(self):
        logger.info("_subscribe_all: pump_mode=0x%x, PUMP_MODE_FULL=0x%x, is_full=%s",
                    self.pump_mode, self.PUMP_MODE_FULL, self.pump_mode == self.PUMP_MODE_FULL)
        
        self._subscribe_ticks()
        
        if self.pump_mode == self.PUMP_MODE_FULL:
            logger.info("Full mode: subscribing to all event types")
            self._subscribe_users()
            self._subscribe_orders()
            self._subscribe_positions()
            self._subscribe_deals()
        else:
            logger.info("Partial mode: USERS=%s, ORDERS=%s, POSITIONS=%s",
                       bool(self.pump_mode & self.PUMP_MODE_USERS),
                       bool(self.pump_mode & self.PUMP_MODE_ORDERS),
                       bool(self.pump_mode & self.PUMP_MODE_POSITIONS))
            if self.pump_mode & self.PUMP_MODE_USERS:
                self._subscribe_users()
            if self.pump_mode & self.PUMP_MODE_ORDERS:
                self._subscribe_orders()
                self._subscribe_deals()
            if self.pump_mode & self.PUMP_MODE_POSITIONS:
                self._subscribe_positions()
        
        logger.info("Subscriptions complete: tick=%s, user=%s, order=%s, position=%s, deal=%s",
                    self._tick_sink is not None,
                    self._user_sink is not None,
                    self._order_sink is not None,
                    self._position_sink is not None,
                    self._deal_sink is not None)
        
        logger.debug("[POLL] Polling mode enabled: ORDERS=%s, POSITIONS=%s (pump_mode=0x%x)",
                    bool(self.pump_mode == self.PUMP_MODE_FULL or (self.pump_mode & self.PUMP_MODE_ORDERS)),
                    bool(self.pump_mode == self.PUMP_MODE_FULL or (self.pump_mode & self.PUMP_MODE_POSITIONS)),
                    self.pump_mode)
    
    def _unsubscribe_all(self):
        if not self._api:
            return
        
        if self._tick_sink:
            try:
                self._tick_sink.stop()
                if hasattr(self._api, 'TickUnsubscribe'):
                    self._api.TickUnsubscribe(self._tick_sink)
            except Exception as e:
                logger.warning("TickUnsubscribe error: %s", e)
            self._tick_sink = None
        
        if self._user_sink:
            try:
                if hasattr(self._api, 'UserUnsubscribe'):
                    self._api.UserUnsubscribe(self._user_sink)
            except Exception as e:
                logger.warning("UserUnsubscribe error: %s", e)
            self._user_sink = None
        
        if self._order_sink:
            try:
                if hasattr(self._api, 'OrderUnsubscribe'):
                    self._api.OrderUnsubscribe(self._order_sink)
            except Exception as e:
                logger.warning("OrderUnsubscribe error: %s", e)
            self._order_sink = None
        
        if self._position_sink:
            try:
                if hasattr(self._api, 'PositionUnsubscribe'):
                    self._api.PositionUnsubscribe(self._position_sink)
            except Exception as e:
                logger.warning("PositionUnsubscribe error: %s", e)
            self._position_sink = None
        
        if self._deal_sink:
            try:
                if hasattr(self._api, 'DealUnsubscribe'):
                    self._api.DealUnsubscribe(self._deal_sink)
            except Exception as e:
                logger.warning("DealUnsubscribe error: %s", e)
            self._deal_sink = None
        
        logger.info("All subscriptions cancelled")

    def _run_loop(self):
        reconnect_attempts = 0
        while self._running and not self._stop_event.is_set():
            try:
                if not self._connected:
                    if not self._connect():
                        reconnect_attempts += 1
                        delay = min(self.reconnect_interval * (2 ** min(reconnect_attempts - 1, 5)), 120.0)
                        delay *= 0.8 + 0.4 * random.random()
                        logger.warning("MT5 connection failed, attempt=%d, retrying in %.1fs",
                                       reconnect_attempts, delay)
                        self._stop_event.wait(delay)
                        continue
                    if reconnect_attempts > 0:
                        logger.info("MT5 Pumping reconnected successfully after %d failed attempts", 
                                   reconnect_attempts)
                    reconnect_attempts = 0
                
                self._process_events()
                
            except Exception as e:
                logger.exception("Pumping loop error: %s", e)
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.ERROR,
                    {"error": str(e)}
                ))
                self._disconnect()
                self._stop_event.wait(self.reconnect_interval)
    
    def _process_events(self):
        time.sleep(0.5)
        
        if self._api and hasattr(self._api, 'IsConnected'):
            if not self._api.IsConnected():
                logger.warning("MT5 connection lost")
                self._disconnect()
                return
        
        if not self._api:
            return
        
        try:
            should_poll_orders = self.pump_mode == self.PUMP_MODE_FULL or (self.pump_mode & self.PUMP_MODE_ORDERS)
            should_poll_positions = self.pump_mode == self.PUMP_MODE_FULL or (self.pump_mode & self.PUMP_MODE_POSITIONS)

            now = time.time()
            in_fallback = ((should_poll_orders and self._order_sink is None) or
                           (should_poll_positions and self._position_sink is None))
            if in_fallback and not self._sink_fallback_warned:
                logger.warning("Sink subscription inactive, entering fallback polling "
                               "(interval=%.1fs, full-server scan per round)", self._fallback_poll_interval)
                self._sink_fallback_warned = True
            elif not in_fallback:
                self._sink_fallback_warned = False

            if should_poll_orders and self._order_sink is None:
                if now - self._last_order_poll >= self._fallback_poll_interval:
                    self._last_order_poll = now
                    self._poll_orders()

            if should_poll_positions and self._position_sink is None:
                if now - self._last_position_poll >= self._fallback_poll_interval:
                    self._last_position_poll = now
                    self._poll_positions()

            current_time = time.time()
            if current_time - self._last_margin_check >= self._margin_check_interval:
                self._poll_margin_calls()
                self._last_margin_check = current_time
            
            state_log_count = getattr(self, '_state_log_count', 0) + 1
            self._state_log_count = state_log_count
            if state_log_count % PUMP_STATE_LOG_EVERY == 1:
                rss_mb = _process_rss_mb()
                cgroup_mb = _cgroup_mem_mb()
                children_mb = _children_rss_mb()
                with self._snapshot_lock:
                    logger.info(
                        "[PUMP-STATE] Snapshot sizes: orders=%d, positions=%d, margin_status=%d, ticks=%d, "
                        "accounts=%d, account_refresh_ts=%d, subscribers=%d, "
                        "rss_mb=%.1f, children_mb=%.1f, cgroup_mb=%.1f",
                        len(self._last_orders), len(self._last_positions),
                        len(self._last_margin_status), len(self._last_ticks),
                        len(self._last_account), len(self._last_account_refresh_ts),
                        self._dispatcher.subscriber_count(), rss_mb, children_mb, cgroup_mb)
            
                
        except Exception as e:
            logger.warning("Error processing events: %s", e, exc_info=True)
    
    def _run_quote_loop(self):
        logger.info("Quote polling thread started")
        
        while self._running and not self._stop_event.is_set():
            try:
                if not self._connected or not self._api:
                    self._stop_event.wait(1.0)
                    continue
                
                if self._tick_sink is not None:
                    if not getattr(self, '_tick_sink_logged', False):
                        logger.debug("TickSink active, quote polling paused (callback mode)")
                        self._tick_sink_logged = True
                    self._stop_event.wait(5.0)
                    continue
                
                if getattr(self, '_tick_sink_logged', False):
                    logger.debug("TickSink inactive, quote polling resumed")
                    self._tick_sink_logged = False
                
                self._poll_quotes()
                
                self._stop_event.wait(self._quote_throttle_interval)
                
            except Exception as e:
                logger.warning("Quote loop error: %s", e)
                self._stop_event.wait(1.0)
        
        logger.info("Quote polling thread stopped")
    
    def _poll_orders(self):
        try:
            # None 表示读取失败，保留上次快照。只有空列表表示仓位已清空。
            orders = self._request_by_group((("OrderRequestOpenByGroup", "*"),
                                             ("OrderRequestOpen", 0)))
            if orders is None:
                return

            poll_count = getattr(self, '_poll_count', 0) + 1
            self._poll_count = poll_count
            if poll_count % 120 == 1:
                last_error = ""
                if hasattr(mt5manager, 'LastError'):
                    last_error = mt5manager.LastError()
                logger.debug("[POLL] Order polling active: orders=%s, last_orders=%d, api_connected=%s, last_error=%s",
                           len(orders) if orders else 0, len(self._last_orders),
                           self._connected, last_error)

            if not orders:
                with self._trade_state_lock:
                    self._trade_orders.clear()
                if self._last_orders:
                    logger.debug("[POLL] All orders cleared, pushing %d DELETE events", len(self._last_orders))
                    with self._snapshot_lock:
                        events = [PumpingEvent.now(EventType.ORDER_DELETE, {"order_ticket": oid, "login": data.get("login", 0)})
                                  for oid, data in self._last_orders.items()]
                        self._last_orders = {}
                        self._orders_by_login = {}
                    self._dispatcher.dispatch_batch(events)
                return
            
            current_orders = {}
            new_trade_orders = {}
            for order in orders:
                order_ticket = getattr(order, 'Order', 0)
                if order_ticket:
                    current_orders[order_ticket] = _order_to_dict(order)
                    try:
                        order_type = int(order.Type)
                        if order_type not in MARKET_ORDER_TYPES:
                            new_trade_orders[int(order_ticket)] = {
                                "Login": int(order.Login),
                                "Symbol": str(order.Symbol),
                                "Order": int(order_ticket),
                                "Type": order_type,
                                "PriceOrder": float(order.PriceOrder),
                                "PriceTrigger": float(getattr(order, "PriceTrigger", 0.0)),
                                "PriceSL": float(getattr(order, "PriceSL", 0.0)),
                                "PriceTP": float(getattr(order, "PriceTP", 0.0)),
                                "TypeTime": int(getattr(order, "TypeTime", 0)),
                                "TimeExpiration": int(getattr(order, "TimeExpiration", 0)),
                                "VolumeCurrent": int(getattr(order, "VolumeCurrent", 0)),
                                "Comment": str(getattr(order, "Comment", "")),
                            }
                    except Exception:
                        pass
            with self._trade_state_lock:
                self._trade_orders.update(new_trade_orders)
            
            with self._snapshot_lock:
                last_orders = dict(self._last_orders)

            if len(current_orders) != len(last_orders):
                logger.debug("[POLL] Order count changed: %d -> %d (tickets: %s)", 
                           len(last_orders), len(current_orders),
                           list(current_orders.keys())[-5:] if current_orders else [])
            
            batch_events = []
            for order_ticket, order_data in current_orders.items():
                if order_ticket not in last_orders:
                    logger.debug("[POLL] NEW ORDER detected by polling: order_ticket=%s, login=%s", 
                               order_ticket, order_data.get('login'))
                    batch_events.append(PumpingEvent.now(EventType.ORDER_ADD, order_data))
                elif last_orders[order_ticket] != order_data:
                    batch_events.append(PumpingEvent.now(EventType.ORDER_UPDATE, order_data))
            
            for order_ticket in last_orders:
                if order_ticket not in current_orders:
                    last = last_orders[order_ticket]
                    batch_events.append(PumpingEvent.now(EventType.ORDER_DELETE, {
                        "order_ticket": order_ticket,
                        "login": last.get("login", 0),
                    }))
            
            orders_by_login: Dict[int, Dict[int, dict]] = {}
            for order_ticket, order_data in current_orders.items():
                login_id = int(order_data.get("login") or 0)
                if login_id > 0:
                    orders_by_login.setdefault(login_id, {})[order_ticket] = order_data

            with self._snapshot_lock:
                self._last_orders = current_orders
                self._orders_by_login = orders_by_login

            if batch_events:
                self._dispatcher.dispatch_batch(batch_events)
        except Exception as e:
            logger.debug("Order polling error: %s", e)
    
    def _poll_positions(self):
        try:
            positions = self._request_by_group((("PositionRequestByGroup", "*"),
                                                ("PositionRequest", 0)))
            if positions is None:
                return

            if not positions:
                with self._trade_state_lock:
                    self._trade_positions.clear()
                    self._trade_pos_index.clear()
                if self._last_positions:
                    logger.debug("[POLL] All positions cleared, pushing %d DELETE events", len(self._last_positions))
                    with self._snapshot_lock:
                        events = [PumpingEvent.now(EventType.POSITION_DELETE, {"position_ticket": pid})
                                  for pid in self._last_positions]
                        self._last_positions = {}
                        self._positions_by_login = {}
                    self._dispatcher.dispatch_batch(events)
                return
            
            current_positions = {}
            new_trade_positions = {}
            for pos in positions:
                position_ticket = getattr(pos, 'Position', 0)
                if position_ticket:
                    current_positions[position_ticket] = _position_to_dict(pos)
                    try:
                        vol = int(pos.Volume)
                        new_trade_positions[int(position_ticket)] = {
                            "Login": int(pos.Login),
                            "Symbol": str(pos.Symbol),
                            "Position": int(position_ticket),
                            "Action": int(pos.Action),
                            "Volume": vol,
                            "VolumeExt": int(getattr(pos, "VolumeExt", 0) or vol * MT5_VOLUME_EXT_RATIO),
                            "PriceOpen": float(pos.PriceOpen),
                            "PriceSL": float(getattr(pos, "PriceSL", 0.0)),
                            "PriceTP": float(getattr(pos, "PriceTP", 0.0)),
                        }
                    except Exception:
                        pass
            with self._trade_state_lock:
                self._trade_positions.update(new_trade_positions)
                for pid, prow in new_trade_positions.items():
                    self._trade_pos_index.setdefault((prow["Login"], prow["Symbol"]), set()).add(pid)
            
            batch_events = []
            with self._snapshot_lock:
                last_positions = dict(self._last_positions)

            for position_ticket, pos_data in current_positions.items():
                if position_ticket not in last_positions:
                    batch_events.append(PumpingEvent.now(EventType.POSITION_ADD, pos_data))
                elif last_positions[position_ticket] != pos_data:
                    batch_events.append(PumpingEvent.now(EventType.POSITION_UPDATE, pos_data))
            
            for position_ticket in last_positions:
                if position_ticket not in current_positions:
                    last = last_positions[position_ticket]
                    batch_events.append(PumpingEvent.now(EventType.POSITION_DELETE, {
                        "position_ticket": position_ticket,
                        "login": last.get("login", 0),
                    }))
            
            positions_by_login: Dict[int, Dict[int, dict]] = {}
            for position_ticket, pos_data in current_positions.items():
                login_id = int(pos_data.get("login") or 0)
                if login_id > 0:
                    positions_by_login.setdefault(login_id, {})[position_ticket] = pos_data

            with self._snapshot_lock:
                self._last_positions = current_positions
                self._positions_by_login = positions_by_login

            if batch_events:
                self._dispatcher.dispatch_batch(batch_events)
        except Exception as e:
            logger.debug("Position polling error: %s", e)
    
    def _poll_quotes(self):
        try:
            symbols = self._watch_symbols
            if not symbols:
                return

            if not hasattr(self._api, 'TickLast'):
                return

            batch = self._quote_poll_batch
            if len(symbols) > batch:
                start = self._quote_poll_cursor % len(symbols)
                symbols = (list(symbols) + list(symbols))[start:start + batch]
                self._quote_poll_cursor = (start + batch) % len(self._watch_symbols)

            changed_ticks = []
            error_count = 0

            for symbol in symbols:
                try:
                    tick = self._api.TickLast(symbol)
                    
                    if tick and tick is not False:
                        bid = getattr(tick, 'bid', 0.0)
                        ask = getattr(tick, 'ask', 0.0)
                        
                        last = self._last_ticks.get(symbol)
                        if last is None or last[0] != bid or last[1] != ask:
                            self._last_ticks[symbol] = (bid, ask)
                            changed_ticks.append({
                                "symbol": symbol,
                                "bid": bid,
                                "ask": ask,
                                "time": getattr(tick, 'datetime', 0),
                            })
                except Exception as e:
                    error_count += 1
                    if error_count <= 3:
                        logger.debug("TickLast error for %s: %s", symbol, e)
            
            if changed_ticks:
                events = [PumpingEvent.now(EventType.TICK, td) for td in changed_ticks]
                self._dispatcher.dispatch_batch(events)
                
                now = time.time()
                if int(now) % 30 == 0:
                    logger.debug("Quotes: %d changed / %d total, %d errors, subscribers=%d", 
                                len(changed_ticks), len(symbols), error_count,
                                self._dispatcher.subscriber_count())
                    
        except Exception as e:
            logger.warning("Quote polling error: %s", e)
    
    def set_watch_symbols(self, symbols: List[str]):
        self._watch_symbols = symbols
        logger.debug("Watch symbols updated: %s", symbols)
    
    def _poll_margin_calls(self):
        if not self._api:
            return
        
        try:
            logins_with_positions = set()
            with self._snapshot_lock:
                current_positions = list(self._last_positions.values())
            for pos_data in current_positions:
                login = pos_data.get('login', 0)
                if login:
                    logins_with_positions.add(login)
            
            with self._snapshot_lock:
                stale_logins = [login for login in self._last_margin_status if login not in logins_with_positions]
                for login in stale_logins:
                    del self._last_margin_status[login]
            if stale_logins:
                logger.debug("Cleaned up %d stale margin status entries", len(stale_logins))
            
            if not logins_with_positions:
                return
            
            logins_list = sorted(logins_with_positions)

            batch = self._margin_poll_batch
            if len(logins_list) <= batch:
                selected = logins_list
            else:
                start = self._margin_poll_cursor % len(logins_list)
                selected = (logins_list + logins_list)[start:start + batch]
                self._margin_poll_cursor = (start + batch) % len(logins_list)

            if self._query_pool is not None:
                self._poll_margin_via_pool(selected)
            elif hasattr(self._api, 'UserAccountRequest'):
                for login in selected:
                    try:
                        account = self._api.UserAccountRequest(login)
                        if account:
                            self._check_margin_levels([account])
                    except Exception as e:
                        logger.debug("UserAccountRequest error for %d: %s", login, e)
            elif hasattr(self._api, 'UserAccountGetByLogins'):
                try:
                    accounts = self._api.UserAccountGetByLogins(logins_list)
                    if accounts:
                        self._check_margin_levels(accounts)
                except Exception as e:
                    logger.debug("UserAccountGetByLogins error: %s", e)
                        
        except Exception as e:
            logger.debug("Margin call polling error: %s", e)

    def _request_by_group(self, candidates) -> Optional[list]:
        pool = self._query_pool
        if pool is not None:
            try:
                conn = pool.acquire(timeout=self._pool_acquire_timeout)
            except Exception as e:
                now = time.time()
                if now - self._pool_call_warned > 60:
                    self._pool_call_warned = now
                    logger.warning("Group request: pool acquire failed, keeping snapshots: %s", e)
                return None
            try:
                for method, arg in candidates:
                    # RemoteAPI 的 hasattr 恒为 True，需用 has_real_method 探测。
                    if hasattr(conn.api, 'has_real_method') and not conn.api.has_real_method(method):
                        continue
                    try:
                        result = getattr(conn.api, method)(arg)
                    except Exception as e:
                        logger.warning("Group request %s failed via pool, aborting round: %s", method, e)
                        return None
                    if isinstance(result, (list, tuple)):
                        return list(result)
                return None
            finally:
                try:
                    pool.release(conn)
                except Exception:
                    pass

        if not self._api:
            return None
        for method, arg in candidates:
            if not hasattr(self._api, method):
                continue
            try:
                result = getattr(self._api, method)(arg)
            except Exception as e:
                logger.debug("Group request %s failed: %s", method, e)
                continue
            if isinstance(result, (list, tuple)):
                return list(result)
        return None

    def _poll_margin_via_pool(self, logins: list) -> None:
        try:
            conn = self._query_pool.acquire(timeout=self._pool_acquire_timeout)
        except Exception as e:
            now = time.time()
            if now - self._pool_call_warned > 60:
                self._pool_call_warned = now
                logger.warning("Margin poll: pool acquire failed, skipping this round: %s", e)
            return
        try:
            for login in logins:
                try:
                    account = conn.api.UserAccountRequest(login)
                except Exception as e:
                    logger.warning("Margin poll: worker call failed at login=%d, aborting round: %s", login, e)
                    break
                if account:
                    self._check_margin_levels([account])
        finally:
            try:
                self._query_pool.release(conn)
            except Exception:
                pass

    def _check_margin_levels(self, accounts):
        for account in accounts:
            login = getattr(account, 'Login', 0)
            if not login:
                continue
            
            margin_level = float(getattr(account, 'MarginLevel', 0.0))
            equity = float(getattr(account, 'Equity', 0.0))
            margin = float(getattr(account, 'Margin', 0.0))
            margin_free = float(getattr(account, 'MarginFree', 0.0))
            balance = float(getattr(account, 'Balance', 0.0))
            credit = float(getattr(account, 'Credit', 0.0))
            profit = float(getattr(account, 'Profit', 0.0))
            
            if margin <= 0:
                with self._snapshot_lock:
                    if login in self._last_margin_status:
                        del self._last_margin_status[login]
                continue

            with self._snapshot_lock:
                self._last_account[login] = {
                    'login': login,
                    'balance': balance,
                    'credit': credit,
                    'profit': profit,
                    'equity': equity,
                    'margin': margin,
                    'margin_free': margin_free,
                    'margin_level': margin_level,
                }
            
            if margin_level <= self._stop_out_level:
                current_status = 'stop_out'
            elif margin_level <= self._margin_call_level:
                current_status = 'margin_call'
            else:
                current_status = 'normal'
            
            with self._snapshot_lock:
                last_status = self._last_margin_status.get(login, 'normal')
            
            if current_status != last_status:
                event_data = {
                    'login': login,
                    'margin_level': margin_level,
                    'equity': equity,
                    'margin': margin,
                    'margin_free': margin_free,
                    'balance': balance,
                    'credit': credit,
                    'profit': profit,
                    'last_status': last_status,
                    'current_status': current_status,
                }
                
                if current_status == 'margin_call':
                    logger.warning("MARGIN CALL: login=%d, margin_level=%.2f%% (threshold=%.2f%%)",
                                  login, margin_level, self._margin_call_level)
                    self._dispatcher.dispatch(PumpingEvent.now(
                        EventType.MARGIN_CALL,
                        event_data
                    ))
                elif current_status == 'stop_out':
                    logger.warning("STOP OUT: login=%d, margin_level=%.2f%% (threshold=%.2f%%)",
                                  login, margin_level, self._stop_out_level)
                    self._dispatcher.dispatch(PumpingEvent.now(
                        EventType.STOP_OUT,
                        event_data
                    ))
                elif current_status == 'normal' and last_status != 'normal':
                    logger.info("Margin recovered: login=%d, margin_level=%.2f%%", login, margin_level)
                
                with self._snapshot_lock:
                    self._last_margin_status[login] = current_status


class PumpingEventCallback:
    
    def __init__(self, dispatcher: EventDispatcher):
        self._dispatcher = dispatcher
    
    def on_user_add(self, user: dict):
        self._dispatcher.dispatch(PumpingEvent.now(EventType.USER_ADD, user))
    
    def on_user_update(self, user: dict):
        self._dispatcher.dispatch(PumpingEvent.now(EventType.USER_UPDATE, user))
    
    def on_user_delete(self, login: int):
        self._dispatcher.dispatch(PumpingEvent.now(
            EventType.USER_DELETE, 
            {"login": login}
        ))
    
    def on_order_add(self, order: dict):
        self._dispatcher.dispatch(PumpingEvent.now(EventType.ORDER_ADD, order))
    
    def on_order_update(self, order: dict):
        self._dispatcher.dispatch(PumpingEvent.now(EventType.ORDER_UPDATE, order))
    
    def on_order_delete(self, order_ticket: int, login: int = 0):
        self._dispatcher.dispatch(PumpingEvent.now(
            EventType.ORDER_DELETE,
            {"order_ticket": order_ticket, "login": login}
        ))
    
    def on_position_add(self, position: dict):
        self._dispatcher.dispatch(PumpingEvent.now(EventType.POSITION_ADD, position))
    
    def on_position_update(self, position: dict):
        self._dispatcher.dispatch(PumpingEvent.now(EventType.POSITION_UPDATE, position))
    
    def on_position_delete(self, position_ticket: int, login: int = 0):
        self._dispatcher.dispatch(PumpingEvent.now(
            EventType.POSITION_DELETE,
            {"position_ticket": position_ticket, "login": login}
        ))
    
    def on_deal(self, deal: dict):
        self._dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, deal))
    
    def on_tick(self, symbol: str, bid: float, ask: float, time: int):
        self._dispatcher.dispatch(PumpingEvent.now(
            EventType.TICK,
            {"symbol": symbol, "bid": bid, "ask": ask, "time": time}
        ))
    
    def on_tick_stat(self, stat: dict):
        self._dispatcher.dispatch(PumpingEvent.now(
            EventType.TICK_STAT,
            stat
        ))


class TickSink:
    
    FLUSH_INTERVAL = 0.05
    
    def __init__(self, dispatcher: EventDispatcher):
        self._dispatcher = dispatcher
        self._tick_buffer: Dict[str, dict] = {}
        self._buffer_lock = threading.Lock()
        self._stat_buffer: Dict[str, dict] = {}
        self._stat_lock = threading.Lock()
        self._last_flush = time.time()
        
        self._running = True
        self._flush_thread = threading.Thread(
            target=self._flush_loop, daemon=True, name="TickFlush"
        )
        self._flush_thread.start()
        logger.info("TickSink created with batch flush, interval=%.1fs", self.FLUSH_INTERVAL)
    
    def stop(self):
        self._running = False
    
    def _flush_loop(self):
        while self._running:
            time.sleep(self.FLUSH_INTERVAL)
            try:
                self._flush()
            except Exception as e:
                logger.warning("TickSink flush error: %s", e)
    
    def _flush(self):
        if self._tick_buffer:
            with self._buffer_lock:
                ticks = list(self._tick_buffer.values())
                self._tick_buffer.clear()
            if ticks:
                events = [PumpingEvent.now(EventType.TICK, td) for td in ticks]
                self._dispatcher.dispatch_batch(events)
        
        if self._stat_buffer:
            with self._stat_lock:
                stats = list(self._stat_buffer.values())
                self._stat_buffer.clear()
            if stats:
                events = [PumpingEvent.now(EventType.TICK_STAT, sd) for sd in stats]
                self._dispatcher.dispatch_batch(events)
    
    def OnTick(self, symbol: str, tick):
        try:
            tick_data = {
                "symbol": symbol,
                "bid": float(getattr(tick, 'bid', 0.0)),
                "ask": float(getattr(tick, 'ask', 0.0)),
                "time": int(getattr(tick, 'datetime', 0)),
                "volume": int(getattr(tick, 'volume', 0)),
            }
            with self._buffer_lock:
                self._tick_buffer[symbol] = tick_data
        except Exception as e:
            logger.warning("OnTick error: %s", e)
    
    def OnTickStat(self, stat):
        try:
            symbol = str(getattr(stat, 'symbol', ''))
            stat_data = {
                "symbol": symbol,
                "datetime": int(getattr(stat, 'datetime', 0)),
                "bid_high": float(getattr(stat, 'bid_high', 0.0)),
                "bid_low": float(getattr(stat, 'bid_low', 0.0)),
                "ask_high": float(getattr(stat, 'ask_high', 0.0)),
                "ask_low": float(getattr(stat, 'ask_low', 0.0)),
                "last_high": float(getattr(stat, 'last_high', 0.0)),
                "last_low": float(getattr(stat, 'last_low', 0.0)),
                "price_open": float(getattr(stat, 'price_open', 0.0)),
                "price_close": float(getattr(stat, 'price_close', 0.0)),
                "trade_deals": int(getattr(stat, 'trade_deals', 0)),
                "trade_buy_volume": int(getattr(stat, 'trade_buy_volume', 0)),
                "trade_sell_volume": int(getattr(stat, 'trade_sell_volume', 0)),
            }
            with self._stat_lock:
                self._stat_buffer[symbol] = stat_data
        except Exception as e:
            logger.warning("OnTickStat error: %s", e)


class UserSink:
    
    def __init__(self, dispatcher: EventDispatcher):
        self._dispatcher = dispatcher
    
    def OnUserAdd(self, user):
        try:
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.USER_ADD,
                    _user_to_dict(user)
                ))
        except Exception as e:
            logger.warning("OnUserAdd error: %s", e)
    
    def OnUserUpdate(self, user):
        try:
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.USER_UPDATE,
                    _user_to_dict(user)
                ))
        except Exception as e:
            logger.warning("OnUserUpdate error: %s", e)
    
    def OnUserDelete(self, user):
        try:
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.USER_DELETE,
                    {"login": int(getattr(user, 'Login', 0))}
                ))
        except Exception as e:
            logger.warning("OnUserDelete error: %s", e)
    
    def OnUserClean(self, login: int):
        try:
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.USER_DELETE,
                    {"login": login, "clean": True}
                ))
        except Exception as e:
            logger.warning("OnUserClean error: %s", e)


class OrderSink:
    
    def __init__(self, dispatcher: EventDispatcher, manager: PumpingManager):
        self._dispatcher = dispatcher
        self._manager = manager
        logger.info("OrderSink created")
    
    def OnOrderAdd(self, order):
        try:
            self._manager._cache_order_raw(order)
            order_data = _order_to_dict(order)
            self._manager._clear_order_dirty(int(order_data.get('order_ticket', 0)), int(order_data.get('login', 0)))
            self._manager._update_order_snapshot_from_sink(EventType.ORDER_ADD, order_data)
            self._manager._refresh_account_snapshot_for_login(int(order_data.get('login', 0)))
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.ORDER_ADD,
                    order_data
                ))
        except Exception as e:
            logger.error("OnOrderAdd error: %s", e, exc_info=True)
    
    def OnOrderUpdate(self, order):
        try:
            self._manager._cache_order_raw(order)
            order_data = _order_to_dict(order)
            self._manager._clear_order_dirty(int(order_data.get('order_ticket', 0)), int(order_data.get('login', 0)))
            self._manager._update_order_snapshot_from_sink(EventType.ORDER_UPDATE, order_data)
            self._manager._refresh_account_snapshot_for_login(int(order_data.get('login', 0)))
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.ORDER_UPDATE,
                    order_data
                ))
        except Exception as e:
            logger.error("OnOrderUpdate error: %s", e, exc_info=True)
    
    def OnOrderDelete(self, order):
        try:
            self._manager._cache_order_raw(order, delete=True)
            order_data = _order_to_dict(order)
            self._manager._clear_order_dirty(int(order_data.get('order_ticket', 0)), int(order_data.get('login', 0)))
            self._manager._update_order_snapshot_from_sink(EventType.ORDER_DELETE, order_data)
            self._manager._refresh_account_snapshot_for_login(int(order_data.get('login', 0)))
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.ORDER_DELETE,
                    order_data
                ))
        except Exception as e:
            logger.warning("OnOrderDelete error: %s", e)


class PositionSink:
    
    def __init__(self, dispatcher: EventDispatcher, manager: PumpingManager):
        self._dispatcher = dispatcher
        self._manager = manager
    
    def OnPositionAdd(self, position):
        try:
            self._manager._cache_position_raw(position)
            pos_data = _position_to_dict(position)
            self._manager._update_position_snapshot_from_sink(EventType.POSITION_ADD, pos_data)
            self._manager._refresh_account_snapshot_for_login(int(pos_data.get('login', 0)))
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.POSITION_ADD,
                    pos_data
                ))
        except Exception as e:
            logger.warning("OnPositionAdd error: %s", e)
    
    def OnPositionUpdate(self, position):
        try:
            self._manager._cache_position_raw(position)
            pos_data = _position_to_dict(position)
            self._manager._update_position_snapshot_from_sink(EventType.POSITION_UPDATE, pos_data)
            self._manager._refresh_account_snapshot_for_login(int(pos_data.get('login', 0)))
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.POSITION_UPDATE,
                    pos_data
                ))
        except Exception as e:
            logger.warning("OnPositionUpdate error: %s", e)
    
    def OnPositionDelete(self, position):
        try:
            self._manager._cache_position_raw(position, delete=True)
            pos_data = _position_to_dict(position)
            self._manager._update_position_snapshot_from_sink(EventType.POSITION_DELETE, pos_data)
            self._manager._refresh_account_snapshot_for_login(int(pos_data.get('login', 0)))
            if self._dispatcher.subscriber_count():
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.POSITION_DELETE,
                    pos_data
                ))
        except Exception as e:
            logger.warning("OnPositionDelete error: %s", e)


class DealSink:
    
    def __init__(self, dispatcher: EventDispatcher, manager: PumpingManager):
        self._dispatcher = dispatcher
        self._manager = manager
    
    def OnDealAdd(self, deal):
        try:
            login = int(getattr(deal, "Login", 0))
            self._manager._record_deal_settlement(
                {
                    "deal_ticket": int(getattr(deal, "Deal", 0)),
                    "order_ticket": int(getattr(deal, "Order", 0)),
                    "login": login,
                    "entry": int(getattr(deal, "Entry", 0)),
                    "volume_ext": int(getattr(deal, "VolumeExt", 0)),
                    "profit": float(getattr(deal, "Profit", 0.0)),
                    "time": int(getattr(deal, "Time", 0)),
                }
            )
            self._manager._refresh_account_snapshot_for_login(login, force=True)
            if self._dispatcher.subscriber_count():
                deal_data = _deal_to_dict(deal)
                self._dispatcher.dispatch(PumpingEvent.now(
                    EventType.DEAL_ADD,
                    deal_data
                ))
            self._manager._handle_stop_out_deal(login, deal)
        except Exception as e:
            logger.warning("OnDealAdd error: %s", e)


def _user_to_dict(user) -> dict:
    return {
        "login": int(getattr(user, 'Login', 0)),
        "group": str(getattr(user, 'Group', '')),
        "name": str(getattr(user, 'Name', '')),
        "email": str(getattr(user, 'Email', '')),
        "balance": float(getattr(user, 'Balance', 0.0)),
        "credit": float(getattr(user, 'Credit', 0.0)),
        "leverage": int(getattr(user, 'Leverage', 0)),
        "rights": int(getattr(user, 'Rights', 0)),
        "registration": int(getattr(user, 'Registration', 0)),
        "last_access": int(getattr(user, 'LastAccess', 0)),
    }


def _order_to_dict(order) -> dict:
    time_setup = int(getattr(order, 'TimeSetup', 0))
    time_done = int(getattr(order, 'TimeDone', 0))
    vol_initial = int(getattr(order, 'VolumeInitial', 0))
    vol_current = int(getattr(order, 'VolumeCurrent', 0))
    vol_initial_ext = int(getattr(order, 'VolumeInitialExt', 0))
    vol_current_ext = int(getattr(order, 'VolumeCurrentExt', 0))
    return {
        "order_ticket": int(getattr(order, 'Order', 0)),
        "login": int(getattr(order, 'Login', 0)),
        "symbol": str(getattr(order, 'Symbol', '')),
        "type": int(getattr(order, 'Type', 0)),
        "type_fill": int(getattr(order, 'TypeFill', 0)),
        "type_time": int(getattr(order, 'TypeTime', 0)),
        "volume_initial": vol_initial,
        "volume_current": vol_current,
        "volume_initial_ext": vol_initial_ext,
        "volume_current_ext": vol_current_ext,
        "volume_initial_lots": (
            vol_initial_ext / float(MT5_VOLUME_EXT_SCALE) if vol_initial_ext else vol_initial / float(MT5_VOLUME_SCALE)
        ),
        "volume_current_lots": (
            vol_current_ext / float(MT5_VOLUME_EXT_SCALE) if vol_current_ext else vol_current / float(MT5_VOLUME_SCALE)
        ),
        "price_order": float(getattr(order, 'PriceOrder', 0.0)),
        "price_trigger": float(getattr(order, 'PriceTrigger', 0.0)),
        "price_current": float(getattr(order, 'PriceCurrent', 0.0)),
        "price_sl": float(getattr(order, 'PriceSL', 0.0)),
        "price_tp": float(getattr(order, 'PriceTP', 0.0)),
        "state": int(getattr(order, 'State', 0)),
        "time_setup": time_setup,
        "time_setup_msc": int(getattr(order, 'TimeSetupMsc', time_setup * 1000)),
        "time_expiration": int(getattr(order, 'TimeExpiration', 0)),
        "time_done": time_done,
        "time_done_msc": int(getattr(order, 'TimeDoneMsc', time_done * 1000)),
        "digits": int(getattr(order, 'Digits', 0)),
        "digits_currency": int(getattr(order, 'DigitsCurrency', 0)),
        "contract_size": float(getattr(order, 'ContractSize', 0.0)),
        "dealer": int(getattr(order, 'Dealer', 0)),
        "reason": int(getattr(order, 'Reason', 0)),
        "expert_id": int(getattr(order, 'ExpertID', 0)),
        "external_id": str(getattr(order, 'ExternalID', '')),
        "rate_margin": float(getattr(order, 'RateMargin', 0.0)),
        "comment": str(getattr(order, 'Comment', '')),
        "position_id": int(getattr(order, 'PositionID', 0)),
        "position_by_id": int(getattr(order, 'PositionByID', 0)),
    }


def _position_to_dict(position) -> dict:
    time_create = int(getattr(position, 'TimeCreate', 0))
    time_update = int(getattr(position, 'TimeUpdate', 0))
    vol_ext = int(getattr(position, 'VolumeExt', 0))
    vol_raw = int(getattr(position, 'Volume', 0))
    return {
        "position_ticket": int(getattr(position, 'Position', 0)),
        "login": int(getattr(position, 'Login', 0)),
        "symbol": str(getattr(position, 'Symbol', '')),
        "action": int(getattr(position, 'Action', 0)),
        "volume_lots": vol_ext / float(MT5_VOLUME_EXT_SCALE) if vol_ext else vol_raw / float(MT5_VOLUME_SCALE),
        "volume_ext": vol_ext or vol_raw * MT5_VOLUME_EXT_RATIO,
        "price_open": float(getattr(position, 'PriceOpen', 0.0)),
        "price_current": float(getattr(position, 'PriceCurrent', 0.0)),
        "price_sl": float(getattr(position, 'PriceSL', 0.0)),
        "price_tp": float(getattr(position, 'PriceTP', 0.0)),
        "profit": float(getattr(position, 'Profit', 0.0)),
        "storage": float(getattr(position, 'Storage', 0.0)),
        "time_create": time_create,
        "time_create_msc": int(getattr(position, 'TimeCreateMsc', time_create * 1000)),
        "time_update": time_update,
        "time_update_msc": int(getattr(position, 'TimeUpdateMsc', time_update * 1000)),
        "digits": int(getattr(position, 'Digits', 0)),
        "digits_currency": int(getattr(position, 'DigitsCurrency', 0)),
        "reason": int(getattr(position, 'Reason', 0)),
        "comment": str(getattr(position, 'Comment', '')),
    }


def _deal_to_dict(deal) -> dict:
    time_sec = int(getattr(deal, 'Time', 0))
    vol_ext = int(getattr(deal, 'VolumeExt', 0))
    vol_raw = int(getattr(deal, 'Volume', 0))
    vol_closed_ext = int(getattr(deal, 'VolumeClosedExt', 0))
    vol_closed_raw = int(getattr(deal, 'VolumeClosed', 0))
    return {
        "deal_ticket": int(getattr(deal, 'Deal', 0)),
        "order_ticket": int(getattr(deal, 'Order', 0)),
        "login": int(getattr(deal, 'Login', 0)),
        "symbol": str(getattr(deal, 'Symbol', '')),
        "action": int(getattr(deal, 'Action', 0)),
        "entry": int(getattr(deal, 'Entry', 0)),
        "volume": vol_raw,
        "volume_ext": vol_ext,
        "volume_closed_ext": vol_closed_ext,
        "volume_lots": (vol_ext / float(MT5_VOLUME_EXT_SCALE) if vol_ext else vol_raw / float(MT5_VOLUME_SCALE)),
        "volume_closed_lots": (
            vol_closed_ext / float(MT5_VOLUME_EXT_SCALE)
            if vol_closed_ext
            else vol_closed_raw / float(MT5_VOLUME_SCALE)
        ),
        "price": float(getattr(deal, 'Price', 0.0)),
        "profit": float(getattr(deal, 'Profit', 0.0)),
        "storage": float(getattr(deal, 'Storage', 0.0)),
        "commission": float(getattr(deal, 'Commission', 0.0)),
        "fee": float(getattr(deal, 'Fee', 0.0)),
        "time": time_sec,
        "time_msc": int(getattr(deal, 'TimeMsc', time_sec * 1000)),
        "position_id": int(getattr(deal, 'PositionID', 0)),
        "reason": int(getattr(deal, 'Reason', 0)),
        "comment": str(getattr(deal, 'Comment', '')),
    }
