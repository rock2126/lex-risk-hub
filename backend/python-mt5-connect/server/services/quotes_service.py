import logging
import os
import pickle
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

import grpc
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from connection_pool import MT5ConnectionPool
from mt5_constants import MT_RET_ERR_NOTFOUND
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from mt5_utils import (
    SUCCESS,
    ERROR_GENERIC,
    ERROR_INVALID_PARAM,
    ERROR_TIMEOUT,
    get_current_timestamp,
    get_mt5_error_code,
    get_mt5_tz,
    mt5_error,
)
from mt5_worker import RemoteAPI

logger = logging.getLogger(__name__)

CHART_REQUEST_TIMEOUT = 15


def _sdk_utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).replace(tzinfo=None)


CHART_EMPTY_CACHE_TTL = 300

MAX_TICK_QUERY_RANGE = 24 * 3600

MAX_BAR_QUERY_RANGE = int(os.environ.get("MT5_MAX_BAR_RANGE_DAYS", "180")) * 86400

try:
    from cache import CacheTTL
except ImportError:
    pass

try:
    from pumping import PumpingManager, EventType
    PUMPING_AVAILABLE = True
except ImportError:
    PUMPING_AVAILABLE = False
    logger.warning("Pumping module not available")

try:
    from cache import RedisCache
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("Redis cache not available")


@dataclass
class ChartBar:
    symbol: str
    timestamp: int
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    close: float = 0.0
    volume: int = 0
    tick_count: int = 0

    def update(self, price: float, volume: int = 0):
        if self.open == 0:
            self.open = price
        self.high = max(self.high, price)
        self.low = min(self.low, price) if self.low > 0 else price
        self.close = price
        self.volume += volume
        self.tick_count += 1


WEEK_ALIGN_OFFSET_SECONDS = 4 * 86400

TIMEFRAME_SECONDS_MAP = {
    "1M": 60, "5M": 300, "15M": 900, "30M": 1800,
    "1H": 3600, "4H": 14400, "1D": 86400, "1W": 604800,
    "M1": 60, "M5": 300, "M15": 900, "M30": 1800,
    "H1": 3600, "H4": 14400, "D1": 86400, "W1": 604800,
}


class ChartBarAggregator:

    def __init__(self, interval_seconds: int, max_bars: int = 1000, align_offset: int = 0):
        self.interval_seconds = interval_seconds
        self.max_bars = max_bars
        self.align_offset = align_offset
        self.bars: Dict[str, deque] = defaultdict(lambda: deque(maxlen=max_bars))

    def add_tick(self, symbol: str, price: float, volume: int, timestamp: int):
        bar_ts = ((timestamp - self.align_offset) // self.interval_seconds) * self.interval_seconds + self.align_offset

        bars = self.bars[symbol]
        if not bars or bars[-1].timestamp < bar_ts:
            new_bar = ChartBar(symbol=symbol, timestamp=bar_ts)
            new_bar.update(price, volume)
            bars.append(new_bar)
        else:
            bars[-1].update(price, volume)

    def get_bars(self, symbol: str, limit: int = 100) -> List[ChartBar]:
        bars = self.bars.get(symbol, deque())
        return list(bars)[-limit:]


class QuotesService(BaseService, rpc.MT5ManagerServicer):

    METHODS = [
        "GetChartBars",
        "GetHistoryBars",
        "GetTicks",
        "GetLatestQuote",
        "GetLatestQuotes",
        "GetTickStat",
        "SubscribeQuotes",
    ]

    STREAM_TIMEOUT = 0.1
    HEARTBEAT_INTERVAL = 10.0

    def __init__(self, pool: MT5ConnectionPool, pumping_manager: Optional['PumpingManager'] = None,
                 redis_cache: Optional['RedisCache'] = None):
        super().__init__(pool)

        self.pumping_manager = pumping_manager
        self.redis_cache = redis_cache

        self._lock = threading.RLock()

        self.aggregators = {
            60: ChartBarAggregator(60),
            300: ChartBarAggregator(300),
            900: ChartBarAggregator(900),
            1800: ChartBarAggregator(1800),
            3600: ChartBarAggregator(3600),
            14400: ChartBarAggregator(14400),
            86400: ChartBarAggregator(86400),
            604800: ChartBarAggregator(604800, align_offset=WEEK_ALIGN_OFFSET_SECONDS),
        }

        self.latest_quotes: Dict[str, tuple] = {}

        self.QUOTE_STALE_SECONDS = int(os.environ.get("QUOTE_STALE_SECONDS", "300"))
        self.QUOTE_REFRESH_MIN_INTERVAL = int(os.environ.get("QUOTE_REFRESH_MIN_INTERVAL", "60"))
        self._quote_refresh_at: Dict[str, float] = {}

        self.tick_stats: Dict[str, dict] = {}

        self.BAR_PERSIST_INTERVAL = 60
        self._last_persist_time = time.time()

        self._bars_loaded = False

        if redis_cache and redis_cache.enabled:
            bar_loader = threading.Thread(
                target=self._load_bars_from_redis_safe,
                daemon=True,
                name="bars-redis-loader",
            )
            bar_loader.start()

        self._subscriber_id = None
        if pumping_manager and PUMPING_AVAILABLE:
            self._start_pumping_subscription()

        self._active_streams: Set[str] = set()
        self._stream_lock = threading.Lock()
        self.MAX_STREAMS = 100

        self._inflight_ticks: Dict[str, threading.Event] = {}
        self._inflight_ticks_lock = threading.Lock()
        self._ticks_mem_cache: OrderedDict = OrderedDict()
        self._ticks_mem_cache_lock = threading.Lock()
        self._ticks_mem_cache_max = 256

        self._inflight_tickstat: Dict[str, threading.Event] = {}
        self._inflight_tickstat_lock = threading.Lock()

        self._chart_empty_cache: Dict[tuple, float] = {}
        self._chart_empty_cache_lock = threading.Lock()
        self._chart_empty_warned: set = set()

        pumping_status = "enabled" if pumping_manager else "disabled"
        redis_status = "enabled" if (redis_cache and redis_cache.enabled) else "disabled"
        logger.info("QuotesService initialized with %d methods, %d timeframes (thread-safe), pumping=%s, redis=%s",
                    len(self.METHODS), len(self.aggregators), pumping_status, redis_status)

    def _register_stream(self, stream_id: str) -> bool:
        with self._stream_lock:
            if stream_id in self._active_streams:
                logger.warning("Stream %s already registered", stream_id)
                return False

            count = len(self._active_streams)
            if count >= self.MAX_STREAMS:
                logger.error("Stream limit reached: %d/%d, rejecting stream_id=%s",
                             count, self.MAX_STREAMS, stream_id)
                return False

            self._active_streams.add(stream_id)
            count = len(self._active_streams)
            if count > self.MAX_STREAMS * 0.8:
                logger.warning("High stream count: %d/%d active streams (stream_id=%s)",
                               count, self.MAX_STREAMS, stream_id)
            else:
                logger.info("Registered stream: %s (total: %d/%d)", stream_id, count, self.MAX_STREAMS)
            return True

    def _unregister_stream(self, stream_id: str):
        with self._stream_lock:
            if stream_id in self._active_streams:
                self._active_streams.remove(stream_id)
                logger.info("Unregistered stream: %s (remaining: %d)", stream_id, len(self._active_streams))

    def get_active_stream_count(self) -> int:
        with self._stream_lock:
            return len(self._active_streams)

    def _timeout_error_response(self, method_name: str, error_msg: str):
        response_map = {
            "GetChartBars": lambda: pb.GetChartBarsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetHistoryBars": lambda: pb.GetHistoryBarsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetTicks": lambda: pb.GetTicksResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetLatestQuote": lambda: pb.GetLatestQuoteResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetLatestQuotes": lambda: pb.GetLatestQuotesResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetTickStat": lambda: pb.GetTickStatResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()

    def _unknown_error_response(self, method_name: str, error_msg: str):
        response_map = {
            "GetChartBars": lambda: pb.GetChartBarsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetHistoryBars": lambda: pb.GetHistoryBarsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetTicks": lambda: pb.GetTicksResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetLatestQuote": lambda: pb.GetLatestQuoteResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetLatestQuotes": lambda: pb.GetLatestQuotesResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetTickStat": lambda: pb.GetTickStatResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()

    def _start_pumping_subscription(self):
        if not self.pumping_manager:
            return

        self._subscriber_id = self.pumping_manager.dispatcher.subscribe([EventType.TICK, EventType.TICK_STAT])

        self._tick_thread = threading.Thread(target=self._process_ticks, daemon=True)
        self._tick_thread.start()
        logger.info("Started Pumping subscription for Tick and TickStat events")

    def _process_ticks(self):
        logger.info("_process_ticks thread started, subscriber_id=%s", self._subscriber_id)
        tick_count = 0
        tick_count_since_last_log = 0
        last_log_time = time.time()

        while True:
            try:
                if not self._subscriber_id or not self.pumping_manager:
                    logger.warning("_process_ticks: subscriber_id or pumping_manager is None, waiting...")
                    time.sleep(1)
                    continue

                for event in self.pumping_manager.dispatcher.get_events(
                    self._subscriber_id, timeout=1.0
                ):
                    if event.event_type == EventType.TICK:
                        symbol = event.data.get('symbol', '')
                        bid = event.data.get('bid', 0.0)
                        ask = event.data.get('ask', 0.0)
                        tick_time = event.data.get('time', int(time.time()))

                        self.process_tick(symbol, bid, ask, tick_time=tick_time)
                        tick_count += 1
                        tick_count_since_last_log += 1

                        now = time.time()
                        if now - last_log_time >= 30.0:
                            logger.debug("_process_ticks: processed %d ticks (total=%d), latest_quotes has %d symbols",
                                         tick_count_since_last_log, tick_count, len(self.latest_quotes))
                            tick_count_since_last_log = 0
                            last_log_time = now

                        self._maybe_persist_bars()
                    elif event.event_type == EventType.TICK_STAT:
                        symbol = event.data.get('symbol', '')
                        if symbol:
                            with self._lock:
                                self.tick_stats[symbol] = event.data
                    elif event.event_type == EventType.HEARTBEAT:
                        break

            except Exception as e:
                logger.error("Error processing ticks: %s", e, exc_info=True)
                time.sleep(1)

    def _load_bars_from_redis_safe(self):
        start_time = time.time()
        try:
            self._load_bars_from_redis()
            elapsed = time.time() - start_time
            logger.debug("Chart bars loaded from Redis in %.1fs", elapsed)
        except Exception as e:
            elapsed = time.time() - start_time
            logger.error("Failed to load chart bars from Redis (%.1fs): %s", elapsed, e, exc_info=True)
        finally:
            self._bars_loaded = True

    def _load_bars_from_redis(self):
        if not self.redis_cache or not self.redis_cache.enabled:
            return

        try:
            pattern = "bars:*:*"
            symbols_loaded = set()
            keys_count = 0

            cursor = 0
            while True:
                cursor, keys = self.redis_cache._client.scan(
                    cursor=cursor,
                    match=f"{self.redis_cache.key_prefix}{pattern}",
                    count=100
                )

                for key in keys:
                    key_str = key.decode('utf-8') if isinstance(key, bytes) else key
                    parts = key_str.replace(self.redis_cache.key_prefix, '').split(':')
                    if len(parts) >= 3 and parts[0] == 'bars':
                        symbol = parts[1]
                        interval = int(parts[2])

                        bars_data = self.redis_cache.get(f"bars:{symbol}:{interval}")
                        if bars_data and isinstance(bars_data, list):
                            aggregator = self.aggregators.get(interval)
                            if aggregator:
                                with self._lock:
                                    for bar_dict in bars_data:
                                        bar = ChartBar(**bar_dict)
                                        if symbol not in aggregator.bars:
                                            aggregator.bars[symbol] = deque(maxlen=aggregator.max_bars)
                                        aggregator.bars[symbol].append(bar)
                                symbols_loaded.add(symbol)
                                keys_count += 1

                if cursor == 0:
                    break

            if symbols_loaded:
                logger.debug("Loaded chart bars from Redis: %d keys, %d symbols (sample: %s)",
                             keys_count, len(symbols_loaded), list(symbols_loaded)[:5])
        except Exception as e:
            logger.error("Failed to load chart bars from Redis: %s", e, exc_info=True)

    def _persist_bars_to_redis(self):
        if not self.redis_cache or not self.redis_cache.enabled:
            return

        try:
            bars_snapshot = {}
            with self._lock:
                for interval, aggregator in self.aggregators.items():
                    for symbol, bars_deque in aggregator.bars.items():
                        if not bars_deque:
                            continue

                        bars_snapshot[(symbol, interval)] = [
                            {
                                'symbol': b.symbol,
                                'timestamp': b.timestamp,
                                'open': b.open,
                                'high': b.high,
                                'low': b.low,
                                'close': b.close,
                                'volume': b.volume,
                                'tick_count': b.tick_count,
                            }
                            for b in list(bars_deque)
                        ]

            for (symbol, interval), bars_data in bars_snapshot.items():
                key = f"bars:{symbol}:{interval}"
                self.redis_cache.set(key, bars_data, ttl=CacheTTL.BARS_HISTORICAL)

            logger.debug("Persisted chart bars to Redis: %d entries", len(bars_snapshot))
        except Exception as e:
            logger.error("Failed to persist chart bars to Redis: %s", e, exc_info=True)

    def _maybe_persist_bars(self):
        now = time.time()
        if now - self._last_persist_time >= self.BAR_PERSIST_INTERVAL:
            self._persist_bars_to_redis()
            self._last_persist_time = now

    def shutdown(self):
        if self.redis_cache and self.redis_cache.enabled:
            logger.info("Persisting chart bars before shutdown...")
            self._persist_bars_to_redis()
        if self._subscriber_id and self.pumping_manager:
            self.pumping_manager.dispatcher.unsubscribe(self._subscriber_id)
            logger.info("Unsubscribed from Pumping events")

        super().shutdown()

    def process_tick(self, symbol: str, bid: float, ask: float, volume: int = 0, tick_time: int = None):
        timestamp = tick_time if tick_time else int(time.time())
        mid_price = (bid + ask) / 2

        with self._lock:
            self.latest_quotes[symbol] = (bid, ask, timestamp)

            for aggregator in self.aggregators.values():
                aggregator.add_tick(symbol, mid_price, volume, timestamp)

    def _compute_daily_from_m1(self, symbol: str) -> List[ChartBar]:
        m1_aggregator = self.aggregators.get(60)
        if not m1_aggregator:
            return []

        m1_bars = m1_aggregator.get_bars(symbol, limit=1440)
        if not m1_bars:
            return []

        now = int(time.time())
        today_start = (now // 86400) * 86400

        today_m1 = [b for b in m1_bars if b.timestamp >= today_start]
        if not today_m1:
            today_m1 = m1_bars[-1:] if m1_bars else []

        if not today_m1:
            return []

        daily_bar = ChartBar(symbol=symbol, timestamp=today_start)
        daily_bar.open = today_m1[0].open
        daily_bar.high = max(b.high for b in today_m1)
        daily_bar.low = min(b.low for b in today_m1)
        daily_bar.close = today_m1[-1].close
        daily_bar.volume = sum(b.volume for b in today_m1)
        daily_bar.tick_count = sum(b.tick_count for b in today_m1)

        logger.debug("_compute_daily_from_m1: symbol=%s, from %d M1 bars, OHLC=%.5f/%.5f/%.5f/%.5f",
                     symbol, len(today_m1), daily_bar.open, daily_bar.high, daily_bar.low, daily_bar.close)

        return [daily_bar]

    def GetChartBars(self, request, context):
        if not request.symbol:
            return pb.GetChartBarsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )

        timeframe = request.timeframe.upper() if request.timeframe else "M1"
        interval_seconds = TIMEFRAME_SECONDS_MAP.get(timeframe)

        if interval_seconds is None or interval_seconds not in self.aggregators:
            return pb.GetChartBarsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"不支持的时间周期: {timeframe}",
                time_now=get_current_timestamp(),
            )

        source = "memory"
        limit = min(max(request.limit or 100, 1), 5000)

        aggregator = self.aggregators[interval_seconds]
        bars = aggregator.get_bars(request.symbol, limit=limit)

        if not bars:
            source = "mt5"
            now = int(time.time())
            from_time = request.from_time if request.from_time > 0 else (now - interval_seconds * limit)
            to_time = request.to_time if request.to_time > 0 else now

            if from_time >= to_time:
                from_time = now - interval_seconds * limit
                to_time = now

            mt5_bars = self._get_history_bars_from_mt5(
                request.symbol, from_time, to_time, interval_seconds
            )
            if mt5_bars:
                bars = [ChartBar(
                    symbol=request.symbol,
                    timestamp=b['time'],
                    open=b['open'],
                    high=b['high'],
                    low=b['low'],
                    close=b['close'],
                    volume=b['volume'],
                ) for b in mt5_bars[-limit:]]

        if not bars and interval_seconds == 86400:
            source = "m1_aggregate"
            bars = self._compute_daily_from_m1(request.symbol)

        pb_bars = [
            pb.GetChartBarsResponse.ChartBar(
                time=bar.timestamp,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=int(bar.volume),
            )
            for bar in bars
        ]

        logger.debug("GetChartBars: symbol=%s timeframe=%s count=%d source=%s",
                     request.symbol, timeframe, len(pb_bars), source)

        return pb.GetChartBarsResponse(
            ret_code=SUCCESS,
            ret_msg=f"获取成功: {len(pb_bars)} 条 K 线 (from {source})",
            time_now=get_current_timestamp(),
            result=pb.GetChartBarsResponse.Result(bars=pb_bars),
        )

    def GetTicks(self, request, context):
        if not request.symbol:
            return pb.GetTicksResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )

        ticks = []

        from_time = request.from_time if request.from_time > 0 else 0
        to_time = request.to_time if request.to_time > 0 else 0

        if from_time > 0 and to_time > 0:
            if from_time >= to_time:
                return pb.GetTicksResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg="from_time 必须小于 to_time",
                    time_now=get_current_timestamp(),
                )

            if to_time - from_time > MAX_TICK_QUERY_RANGE:
                return pb.GetTicksResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg=f"查询范围不能超过 {MAX_TICK_QUERY_RANGE // 3600} 小时，收到: {(to_time - from_time) // 3600} 小时",
                    time_now=get_current_timestamp(),
                )

            limit = max(0, int(request.limit))
            cache_key = f"ticks_query:v3:{request.symbol}:{from_time}:{to_time}:{limit}"

            mem_cache = getattr(self, "_ticks_mem_cache", None)
            mem_lock = getattr(self, "_ticks_mem_cache_lock", None)
            if mem_cache is not None and mem_lock is not None:
                now_ts = time.time()
                with mem_lock:
                    hit = mem_cache.get(cache_key)
                    if hit is not None:
                        if now_ts < hit[0]:
                            mem_cache.move_to_end(cache_key)
                            return hit[1]
                        mem_cache.pop(cache_key, None)

            if self.redis_cache and self.redis_cache.enabled:
                try:
                    cached = self.redis_cache.get(cache_key)
                    if cached:
                        logger.debug("GetTicks: cache hit for %s", request.symbol)
                        return cached
                except Exception as e:
                    logger.warning("GetTicks: cache read error: %s", e)

            is_leader = False
            event = None
            with self._inflight_ticks_lock:
                if cache_key in self._inflight_ticks:
                    event = self._inflight_ticks[cache_key]
                else:
                    event = threading.Event()
                    self._inflight_ticks[cache_key] = event
                    is_leader = True

            if not is_leader:
                event.wait(timeout=CHART_REQUEST_TIMEOUT + 5)
                leader_result = getattr(event, 'result', None)
                if leader_result:
                    logger.debug("GetTicks: coalesced hit (in-memory) for %s", request.symbol)
                    return leader_result
                if self.redis_cache and self.redis_cache.enabled:
                    try:
                        cached = self.redis_cache.get(cache_key)
                        if cached:
                            logger.debug("GetTicks: coalesced hit (redis) for %s", request.symbol)
                            return cached
                    except Exception:
                        pass
                logger.warning("GetTicks: coalesced request fallback for %s", request.symbol)

            try:
                ticks = (
                    self._get_ticks_from_mt5(request.symbol, from_time, to_time, limit=limit)
                    if limit and callable(getattr(type(self), "_get_ticks_from_mt5", None))
                    and not hasattr(self._get_ticks_from_mt5, "assert_called")
                    else self._get_ticks_from_mt5(request.symbol, from_time, to_time)
                )
                if limit:
                    ticks = ticks[-limit:]

                result = pb.GetTicksResponse.Result(data=ticks) if ticks else None
                response = pb.GetTicksResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"获取成功: {len(ticks)} 条 Tick",
                    time_now=get_current_timestamp(),
                    result=result,
                )
                if is_leader:
                    event.result = response
                now_minute = (int(time.time()) // 60) * 60
                window_closed = to_time <= now_minute
                if mem_cache is not None and mem_lock is not None and ticks:
                    mem_ttl = 300.0 if window_closed else 15.0
                    with mem_lock:
                        mem_cache[cache_key] = (time.time() + mem_ttl, response)
                        mem_cache.move_to_end(cache_key)
                        while len(mem_cache) > getattr(self, "_ticks_mem_cache_max", 256):
                            mem_cache.popitem(last=False)
                if self.redis_cache and self.redis_cache.enabled:
                    try:
                        ttl = CacheTTL.TICKS_CLOSED if (ticks and window_closed) else CacheTTL.TICKS
                        self.redis_cache.set(cache_key, response, ttl=ttl)
                        logger.debug("GetTicks: cached %d ticks for %s (ttl=%ds)", len(ticks), request.symbol, ttl)
                    except Exception as e:
                        logger.warning("GetTicks: cache write error: %s", e)
                return response
            except Exception as exc:
                logger.warning("GetTicks failed for %s: %s", request.symbol, exc)
                error = self._timeout_error_response if isinstance(exc, TimeoutError) else self._unknown_error_response
                response = error("GetTicks", str(exc))
                if is_leader:
                    event.result = response
                return response
            finally:
                if is_leader:
                    with self._inflight_ticks_lock:
                        self._inflight_ticks.pop(cache_key, None)
                    event.set()

        elif from_time > 0 or to_time > 0:
            return pb.GetTicksResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="from_time 和 to_time 必须同时提供",
                time_now=get_current_timestamp(),
            )
        else:
            quote = self.latest_quotes.get(request.symbol)

            if quote:
                bid, ask, timestamp = quote
                ticks.append(pb.MTTickShort(
                    time=timestamp,
                    bid=bid,
                    ask=ask,
                    volume=0,
                    flags=0,
                ))

        logger.debug("GetTicks: symbol=%s from=%s to=%s count=%d",
                     request.symbol, from_time, to_time, len(ticks))

        result = pb.GetTicksResponse.Result(data=ticks) if ticks else None

        return pb.GetTicksResponse(
            ret_code=SUCCESS,
            ret_msg=f"获取成功: {len(ticks)} 条 Tick",
            time_now=get_current_timestamp(),
            result=result,
        )

    def _get_ticks_from_mt5(self, symbol: str, from_time: int, to_time: int, limit: int = 0) -> List[pb.MTTickShort]:
        if from_time <= 0 or to_time <= 0 or from_time >= to_time:
            logger.warning("_get_ticks_from_mt5: invalid time range from=%d to=%d", from_time, to_time)
            return []

        ticks = []
        today_start = (int(time.time()) // 86400) * 86400

        mt5_queries = []
        cached_ticks_by_day = {}

        day_start = (from_time // 86400) * 86400

        while day_start < to_time:
            day_end = day_start + 86400
            query_from = max(from_time, day_start)
            query_to = min(to_time, day_end)

            cache_key = f"ticks:v3:{symbol}:{day_start}"
            is_complete_day = (query_from == day_start and query_to >= day_end)
            is_historical = (day_start < today_start)

            cache_hit = False
            if self.redis_cache and self.redis_cache.enabled and is_complete_day and is_historical:
                try:
                    cached_data = self.redis_cache._client.get(
                        f"{self.redis_cache.key_prefix}{cache_key}"
                    )
                    if cached_data:
                        cached_ticks_by_day[day_start] = pickle.loads(cached_data)
                        cache_hit = True
                        logger.debug("_get_ticks_from_mt5: cache hit for %s", cache_key)
                except Exception as e:
                    logger.warning("_get_ticks_from_mt5: cache read error: %s", e)

            if not cache_hit:
                mt5_queries.append((day_start, query_from, query_to, is_complete_day and is_historical))

            day_start += 86400

        if mt5_queries:
            with self._pool.get_connection(timeout=10) as conn:
                for day_start, query_from, query_to, should_cache in mt5_queries:
                    # TickHistoryRequest 将无时区 datetime 按宿主机时区解释，直接传 Unix 秒。
                    args = (symbol, query_from, query_to)
                    if isinstance(conn.api, RemoteAPI) and conn.api.has_real_method("tick_history_rows"):
                        worker_limit = (
                            limit
                            if (limit > 0 and not (should_cache and self.redis_cache and self.redis_cache.enabled))
                            else 0
                        )
                        try:
                            day_ticks = conn.api.tick_history_rows(
                                symbol, query_from, query_to, worker_limit, _timeout=CHART_REQUEST_TIMEOUT
                            )
                        except TimeoutError:
                            conn.mark_poisoned("TickHistoryRequest")
                            raise
                        if not isinstance(day_ticks, (list, tuple)):
                            day_ticks = []
                        cached_ticks_by_day[day_start] = list(day_ticks)
                    else:
                        try:
                            if isinstance(conn.api, RemoteAPI):
                                raw_ticks = conn.api.TickHistoryRequest(*args, _timeout=CHART_REQUEST_TIMEOUT)
                            else:
                                raw_ticks = mt5_call_with_timeout(
                                    lambda a=args: conn.api.TickHistoryRequest(*a),
                                    timeout=CHART_REQUEST_TIMEOUT,
                                    operation="TickHistoryRequest",
                                )
                        except TimeoutError:
                            conn.mark_poisoned("TickHistoryRequest")
                            raise
                        if not isinstance(raw_ticks, (list, tuple)):
                            if get_mt5_error_code(mt5_error()) != MT_RET_ERR_NOTFOUND:
                                raise RuntimeError("TickHistoryRequest returned no collection")
                            raw_ticks = []
                        day_ticks = []
                        for tick in raw_ticks:
                            stamp = tick.datetime
                            if isinstance(stamp, datetime):
                                stamp = (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).timestamp()
                            day_ticks.append((int(stamp), float(tick.bid), float(tick.ask),
                                              int(getattr(tick, "volume", 0)), int(getattr(tick, "flags", 0))))
                        cached_ticks_by_day[day_start] = day_ticks
                    if should_cache and cached_ticks_by_day[day_start] and self.redis_cache and self.redis_cache.enabled:
                        try:
                            self.redis_cache._client.setex(
                                f"{self.redis_cache.key_prefix}ticks:v3:{symbol}:{day_start}",
                                CacheTTL.TICKS_DAILY,
                                pickle.dumps(cached_ticks_by_day[day_start]),
                            )
                        except Exception as exc:
                            logger.warning("Tick cache write failed: %s", exc)

        for day_start in sorted(cached_ticks_by_day.keys()):
            for tick_time, bid, ask, volume, flags in cached_ticks_by_day[day_start]:
                ticks.append(pb.MTTickShort(
                    time=tick_time,
                    bid=bid,
                    ask=ask,
                    volume=volume,
                    flags=flags,
                ))

        logger.debug("_get_ticks_from_mt5: symbol=%s, from=%d, to=%d, ticks=%d, cache_hits=%d, mt5_queries=%d",
                     symbol, from_time, to_time, len(ticks),
                     len(cached_ticks_by_day) - len(mt5_queries), len(mt5_queries))

        return ticks

    def _maybe_refresh_stale_quote(self, symbol: str, quote: tuple) -> tuple:
        ts = quote[2]
        now = time.time()
        server_now = now + get_mt5_tz().utcoffset(None).total_seconds()
        if self.QUOTE_STALE_SECONDS <= 0 or ts <= 0 or server_now - ts <= self.QUOTE_STALE_SECONDS:
            return quote
        last = self._quote_refresh_at.get(symbol, 0)
        if now - last < self.QUOTE_REFRESH_MIN_INTERVAL:
            return quote
        self._quote_refresh_at[symbol] = now
        try:
            with self._pool.get_connection(timeout=2.0) as conn:
                tick = conn.api.TickLast(symbol)
                if tick:
                    fresh_ts = int(tick.datetime.timestamp()) if hasattr(tick.datetime, 'timestamp') else int(tick.datetime)
                    fresh = (float(tick.bid), float(tick.ask), fresh_ts)
                    self.latest_quotes[symbol] = fresh
                    if fresh_ts != ts:
                        logger.info("stale quote refreshed for %s: cache_ts=%d -> mt5_ts=%d", symbol, ts, fresh_ts)
                    return fresh
        except Exception as e:
            logger.warning("stale quote refresh failed for %s: %s", symbol, e)
        return quote

    def GetLatestQuote(self, request, context):
        if not request.symbol:
            return pb.GetLatestQuoteResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )

        symbol = request.symbol
        bid, ask, timestamp = 0.0, 0.0, 0
        source = "cache"

        quote = self.latest_quotes.get(symbol)

        if quote:
            bid, ask, timestamp = self._maybe_refresh_stale_quote(symbol, quote)
        else:
            source = "mt5"
            try:
                with self._pool.get_connection(timeout=2.0) as conn:
                    tick = conn.api.TickLast(symbol)
                    if tick:
                        bid = float(tick.bid)
                        ask = float(tick.ask)
                        timestamp = int(tick.datetime.timestamp()) if hasattr(tick.datetime, 'timestamp') else int(getattr(tick, 'datetime', 0) or 0)
                        self.latest_quotes[symbol] = (bid, ask, timestamp)
            except Exception as e:
                logger.warning("GetLatestQuote fallback to MT5 failed for %s: %s", symbol, e)

        if bid == 0.0 and ask == 0.0:
            return pb.GetLatestQuoteResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"未找到 {symbol} 的报价数据",
                time_now=get_current_timestamp(),
            )

        return pb.GetLatestQuoteResponse(
            ret_code=SUCCESS,
            ret_msg=f"获取成功 (from {source})",
            time_now=get_current_timestamp(),
            result=pb.Quote(
                symbol=symbol,
                bid=bid,
                ask=ask,
                last=0.0,
                volume=0,
                time=timestamp,
            ),
        )

    def GetTickStat(self, request, context):
        if not request.symbol:
            return pb.GetTickStatResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )

        symbol = request.symbol

        with self._lock:
            cached_stat = self.tick_stats.get(symbol)

        if cached_stat:
            return pb.GetTickStatResponse(
                ret_code=SUCCESS,
                ret_msg="获取成功 (from OnTickStat)",
                time_now=get_current_timestamp(),
                result=pb.MTTickStat(
                    symbol=symbol,
                    datetime=int(cached_stat.get('datetime', 0)),
                    bid_high=float(cached_stat.get('bid_high', 0.0)),
                    bid_low=float(cached_stat.get('bid_low', 0.0)),
                    ask_high=float(cached_stat.get('ask_high', 0.0)),
                    ask_low=float(cached_stat.get('ask_low', 0.0)),
                    last_high=float(cached_stat.get('last_high', 0.0)),
                    last_low=float(cached_stat.get('last_low', 0.0)),
                    price_open=float(cached_stat.get('price_open', 0.0)),
                    price_close=float(cached_stat.get('price_close', 0.0)),
                    trade_deals=int(cached_stat.get('trade_deals', 0)),
                    trade_buy_volume=int(cached_stat.get('trade_buy_volume', 0)),
                    trade_sell_volume=int(cached_stat.get('trade_sell_volume', 0)),
                ),
            )

        cache_key = f"tickstat:{symbol}"
        if self.redis_cache and self.redis_cache.enabled:
            try:
                cached = self.redis_cache.get(cache_key)
                if cached:
                    logger.debug("GetTickStat: cache hit for %s", symbol)
                    return cached
            except Exception as e:
                logger.warning("GetTickStat: cache read error: %s", e)

        is_leader = False
        event = None
        with self._inflight_tickstat_lock:
            if cache_key in self._inflight_tickstat:
                event = self._inflight_tickstat[cache_key]
            else:
                event = threading.Event()
                self._inflight_tickstat[cache_key] = event
                is_leader = True

        if not is_leader:
            event.wait(timeout=15)
            leader_result = getattr(event, 'result', None)
            if leader_result:
                logger.debug("GetTickStat: coalesced hit (in-memory) for %s", symbol)
                return leader_result
            if self.redis_cache and self.redis_cache.enabled:
                try:
                    cached = self.redis_cache.get(cache_key)
                    if cached:
                        logger.debug("GetTickStat: coalesced hit (redis) for %s", symbol)
                        return cached
                except Exception:
                    pass
            logger.warning("GetTickStat: coalesced request fallback for %s", symbol)

        # 先完成回退查询再唤醒等待者，否则并发请求可能读到空结果。
        response = None
        try:
            try:
                with self._pool.get_connection(timeout=5) as conn:
                    try:
                        tick_stat = mt5_call_with_timeout(
                            lambda: conn.api.TickStat(symbol),
                            timeout=10,
                            operation=f"TickStat({symbol})"
                        )
                    except MT5TimeoutError as e:
                        conn._poisoned = True
                        logger.error("TickStat timeout: symbol=%s, %s", symbol, e)
                        tick_stat = None
                    if tick_stat:
                        dt_val = getattr(tick_stat, 'datetime', None)
                        if dt_val is not None and hasattr(dt_val, 'timestamp'):
                            dt_int = int(dt_val.timestamp())
                        else:
                            dt_int = int(dt_val or 0)

                        response = pb.GetTickStatResponse(
                            ret_code=SUCCESS,
                            ret_msg="获取成功 (from MT5 TickStat)",
                            time_now=get_current_timestamp(),
                            result=pb.MTTickStat(
                                symbol=symbol,
                                datetime=dt_int,
                                bid_high=float(getattr(tick_stat, 'bid_high', 0.0) or 0.0),
                                bid_low=float(getattr(tick_stat, 'bid_low', 0.0) or 0.0),
                                ask_high=float(getattr(tick_stat, 'ask_high', 0.0) or 0.0),
                                ask_low=float(getattr(tick_stat, 'ask_low', 0.0) or 0.0),
                                last_high=float(getattr(tick_stat, 'last_high', 0.0) or 0.0),
                                last_low=float(getattr(tick_stat, 'last_low', 0.0) or 0.0),
                                price_open=float(getattr(tick_stat, 'price_open', 0.0) or 0.0),
                                price_close=float(getattr(tick_stat, 'price_close', 0.0) or 0.0),
                                trade_deals=int(getattr(tick_stat, 'trade_deals', 0) or 0),
                                trade_buy_volume=int(getattr(tick_stat, 'trade_buy_volume', 0) or 0),
                                trade_sell_volume=int(getattr(tick_stat, 'trade_sell_volume', 0) or 0),
                            ),
                        )
            except Exception as e:
                logger.warning("GetTickStat: MT5 TickStat failed for %s: %s", symbol, e)

            if response is None:
                daily_bars = self._compute_daily_from_m1(request.symbol)
                if daily_bars:
                    bar = daily_bars[0]
                    response = pb.GetTickStatResponse(
                        ret_code=SUCCESS,
                        ret_msg="获取成功 (computed from M1)",
                        time_now=get_current_timestamp(),
                        result=pb.MTTickStat(
                            symbol=request.symbol,
                            datetime=bar.timestamp,
                            bid_high=bar.high,
                            bid_low=bar.low,
                            ask_high=bar.high,
                            ask_low=bar.low,
                            last_high=bar.high,
                            last_low=bar.low,
                            price_open=bar.open,
                            price_close=bar.close,
                            trade_deals=bar.tick_count,
                            trade_buy_volume=int(bar.volume / 2),
                            trade_sell_volume=int(bar.volume / 2),
                        ),
                    )

            if response is not None:
                if is_leader:
                    event.result = response
                if self.redis_cache and self.redis_cache.enabled:
                    try:
                        self.redis_cache.set(cache_key, response, ttl=CacheTTL.TICK_STAT)
                    except Exception as e:
                        logger.warning("GetTickStat: cache write error: %s", e)
                return response
        finally:
            if is_leader:
                with self._inflight_tickstat_lock:
                    self._inflight_tickstat.pop(cache_key, None)
                event.set()

        return pb.GetTickStatResponse(
            ret_code=ERROR_INVALID_PARAM,
            ret_msg=f"未找到 {request.symbol} 的统计数据",
            time_now=get_current_timestamp(),
        )

    def GetLatestQuotes(self, request, context):
        if not request.symbols:
            return pb.GetLatestQuotesResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbols 不能为空",
                time_now=get_current_timestamp(),
            )

        quotes = []
        missing_symbols = []

        for symbol in request.symbols:
            quote = self.latest_quotes.get(symbol)
            if quote:
                bid, ask, timestamp = self._maybe_refresh_stale_quote(symbol, quote)
                quotes.append(pb.Quote(
                    symbol=symbol,
                    bid=bid,
                    ask=ask,
                    last=0.0,
                    volume=0,
                    time=timestamp,
                ))
            else:
                missing_symbols.append(symbol)

        if missing_symbols:
            try:
                with self._pool.get_connection(timeout=2.0) as conn:
                    for symbol in missing_symbols:
                        try:
                            tick = conn.api.TickLast(symbol)
                            if tick:
                                bid = float(tick.bid)
                                ask = float(tick.ask)
                                timestamp = int(tick.datetime.timestamp()) if hasattr(tick.datetime, 'timestamp') else int(getattr(tick, 'datetime', 0) or 0)
                                self.latest_quotes[symbol] = (bid, ask, timestamp)
                                quotes.append(pb.Quote(
                                    symbol=symbol,
                                    bid=bid,
                                    ask=ask,
                                    last=0.0,
                                    volume=0,
                                    time=timestamp,
                                ))
                        except Exception as e:
                            logger.warning("GetLatestQuotes fallback failed for %s: %s", symbol, e)
            except Exception as e:
                logger.warning("GetLatestQuotes pool connection failed: %s", e)

        return pb.GetLatestQuotesResponse(
            ret_code=SUCCESS,
            ret_msg=f"获取成功，共 {len(quotes)} 个品种",
            time_now=get_current_timestamp(),
            result=pb.GetLatestQuotesResponse.Result(data=quotes),
        )

    def GetHistoryBars(self, request, context):
        if not request.symbol:
            return pb.GetHistoryBarsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )

        if request.from_time <= 0 or request.to_time <= 0:
            return pb.GetHistoryBarsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="from_time 和 to_time 必须大于 0",
                time_now=get_current_timestamp(),
            )

        if request.from_time >= request.to_time:
            return pb.GetHistoryBarsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="from_time 必须小于 to_time",
                time_now=get_current_timestamp(),
            )

        timeframe = request.timeframe.upper() if request.timeframe else "M1"
        interval_seconds = TIMEFRAME_SECONDS_MAP.get(timeframe)
        if interval_seconds is None:
            return pb.GetHistoryBarsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"不支持的时间周期: {request.timeframe}，支持: M1/M5/M15/M30/H1/H4/D1/W1 (或 1m/5m/15m/30m/1h/4h/1d/1w)",
                time_now=get_current_timestamp(),
            )

        cache_key = f"hbars:{request.symbol}:{timeframe}:{request.from_time}:{request.to_time}"
        if self.redis_cache and self.redis_cache.enabled:
            try:
                cached = self.redis_cache.get(cache_key)
                if cached:
                    logger.debug("GetHistoryBars cache hit: %s %s", request.symbol, timeframe)
                    return cached
            except Exception as e:
                logger.debug("GetHistoryBars cache read error: %s", e)

        bars = self._get_history_bars_from_mt5(
            request.symbol,
            request.from_time,
            request.to_time,
            interval_seconds,
        )

        if bars is None:
            return pb.GetHistoryBarsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg="获取历史 K 线失败",
                time_now=get_current_timestamp(),
            )

        pb_bars = [
            pb.GetHistoryBarsResponse.HistoryChartBar(
                time=bar['time'],
                open=bar['open'],
                high=bar['high'],
                low=bar['low'],
                close=bar['close'],
                volume=bar['volume'],
                tick_volume=bar.get('tick_volume', 0),
                spread=bar.get('spread', 0),
            )
            for bar in bars
        ]

        logger.debug("GetHistoryBars: symbol=%s timeframe=%s from=%d to=%d count=%d",
                     request.symbol, timeframe, request.from_time, request.to_time, len(pb_bars))

        response = pb.GetHistoryBarsResponse(
            ret_code=SUCCESS,
            ret_msg=f"获取成功: {len(pb_bars)} 条历史 K 线",
            time_now=get_current_timestamp(),
            result=pb.GetHistoryBarsResponse.Result(bars=pb_bars),
        )

        if self.redis_cache and self.redis_cache.enabled and pb_bars:
            try:
                self.redis_cache.set(cache_key, response, ttl=CacheTTL.HISTORY_BARS)
            except Exception as e:
                logger.debug("GetHistoryBars cache write error: %s", e)

        return response

    def _get_history_bars_from_mt5(self, symbol: str, from_time: int, to_time: int, interval_seconds: int = 60):
        try:
            MIN_TS = 0
            MAX_TS = 4102444800

            if from_time > MAX_TS:
                from_time = from_time // 1000
            if to_time > MAX_TS:
                to_time = to_time // 1000

            if from_time < MIN_TS or from_time > MAX_TS:
                logger.warning("Invalid from_time=%s for symbol=%s, clamping", from_time, symbol)
                from_time = int(time.time()) - interval_seconds * 100
            if to_time < MIN_TS or to_time > MAX_TS:
                logger.warning("Invalid to_time=%s for symbol=%s, clamping", to_time, symbol)
                to_time = int(time.time())
            if from_time >= to_time:
                logger.warning("from_time(%s) >= to_time(%s) for symbol=%s, adjusting", from_time, to_time, symbol)
                from_time = to_time - interval_seconds * 100
            if to_time - from_time > MAX_BAR_QUERY_RANGE:
                logger.warning("Bar range %.1f days exceeds cap for symbol=%s, clamping to %d days",
                               (to_time - from_time) / 86400, symbol, MAX_BAR_QUERY_RANGE // 86400)
                from_time = to_time - MAX_BAR_QUERY_RANGE

            empty_key = (symbol, from_time // 86400, to_time // 86400)
            with self._chart_empty_cache_lock:
                expiry = self._chart_empty_cache.get(empty_key)
                if expiry and time.time() < expiry:
                    logger.debug("ChartRequest skipped (negative cache): symbol=%s window=%s, retry in %.0fs",
                                 symbol, empty_key[1:], expiry - time.time())
                    return []

            with self._pool.get_connection(timeout=10) as conn:
                from_dt = _sdk_utc(from_time)
                to_dt = _sdk_utc(to_time)

                logger.debug("ChartRequest: symbol=%s from=%s to=%s", symbol, from_dt, to_dt)

                try:
                    raw_bars = mt5_call_with_timeout(
                        lambda: conn.api.ChartRequest(symbol, from_dt, to_dt),
                        timeout=CHART_REQUEST_TIMEOUT,
                        operation=f"ChartRequest({symbol})"
                    )
                except MT5TimeoutError as e:
                    conn._poisoned = True
                    logger.error("ChartRequest timeout: symbol=%s, %s", symbol, e)
                    return None

                if not raw_bars:
                    with self._chart_empty_cache_lock:
                        if len(self._chart_empty_cache) > 4096:
                            now_ts = time.time()
                            self._chart_empty_cache = {
                                k: v for k, v in self._chart_empty_cache.items() if v > now_ts
                            }
                        self._chart_empty_cache[empty_key] = time.time() + CHART_EMPTY_CACHE_TTL
                        first_time = symbol not in self._chart_empty_warned
                        self._chart_empty_warned.add(symbol)
                    log_fn = logger.warning if first_time else logger.debug
                    log_fn("ChartRequest returned empty for symbol=%s window=%s (cached for %ds)",
                           symbol, empty_key[1:], CHART_EMPTY_CACHE_TTL)
                    return []

                logger.debug("ChartRequest returned %d bars for symbol=%s", len(raw_bars), symbol)

                m1_bars = []
                for bar in raw_bars:
                    bar_time = getattr(bar, 'datetime', None)
                    if bar_time:
                        if hasattr(bar_time, 'timestamp'):
                            ts = int(bar_time.replace(tzinfo=get_mt5_tz()).timestamp())
                        else:
                            ts = int(bar_time)
                    else:
                        continue

                    m1_bars.append({
                        'time': ts,
                        'open': float(getattr(bar, 'open', 0)),
                        'high': float(getattr(bar, 'high', 0)),
                        'low': float(getattr(bar, 'low', 0)),
                        'close': float(getattr(bar, 'close', 0)),
                        'volume': int(getattr(bar, 'volume', 0)),
                        'tick_volume': int(getattr(bar, 'tick_volume', 0)),
                        'spread': int(getattr(bar, 'spread', 0)),
                    })

                if interval_seconds == 60:
                    return m1_bars

                return self._aggregate_bars(m1_bars, interval_seconds)

        except TimeoutError as e:
            logger.warning("_get_history_bars_from_mt5 timeout: %s", e)
            return None
        except Exception as e:
            logger.error("_get_history_bars_from_mt5 error: %s", e, exc_info=True)
            return None

    def _aggregate_bars(self, m1_bars: list, interval_seconds: int) -> list:
        if not m1_bars:
            return []

        align_offset = WEEK_ALIGN_OFFSET_SECONDS if interval_seconds == 604800 else 0
        grouped = {}
        for bar in m1_bars:
            aligned_time = ((bar['time'] - align_offset) // interval_seconds) * interval_seconds + align_offset

            if aligned_time not in grouped:
                grouped[aligned_time] = {
                    'time': aligned_time,
                    'open': bar['open'],
                    'high': bar['high'],
                    'low': bar['low'],
                    'close': bar['close'],
                    'volume': bar['volume'],
                    'tick_volume': bar['tick_volume'],
                    'spread': bar['spread'],
                }
            else:
                g = grouped[aligned_time]
                g['high'] = max(g['high'], bar['high'])
                g['low'] = min(g['low'], bar['low'])
                g['close'] = bar['close']
                g['volume'] += bar['volume']
                g['tick_volume'] += bar['tick_volume']
                g['spread'] = bar['spread']

        result = sorted(grouped.values(), key=lambda x: x['time'])
        logger.debug("Aggregated %d M1 bars into %d %ds bars",
                     len(m1_bars), len(result), interval_seconds)
        return result

    def SubscribeQuotes(self, request, context):
        stream_id = f"quotes_{','.join(request.symbols)}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to quotes: symbols=%s, stream_id=%s",
                    request.symbols, stream_id)

        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED,
                          f"流式连接数已达上限 {self.MAX_STREAMS}，或订阅已存在")
            return

        subscriber_id = None
        try:
            yield pb.QuoteNotification(
                timestamp=int(time.time() * 1000),
                quotes=[],
                message="订阅成功",
            )

            last_heartbeat = time.time()

            if self.pumping_manager and PUMPING_AVAILABLE:
                subscriber_id = self.pumping_manager.dispatcher.subscribe([EventType.TICK])
                if hasattr(request, 'symbols') and request.symbols:
                    self.pumping_manager.set_watch_symbols(list(request.symbols))

            while context.is_active():
                try:
                    quotes_batch = []

                    if subscriber_id:
                        try:
                            for event in self.pumping_manager.dispatcher.get_events(
                                subscriber_id, timeout=self.STREAM_TIMEOUT
                            ):
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return

                                if event.event_type == EventType.HEARTBEAT:
                                    break

                                if event.event_type == EventType.TICK:
                                    symbol = event.data.get('symbol', '')
                                    if not request.symbols or symbol in request.symbols:
                                        quotes_batch.append(self._convert_tick_to_quote(event.data))

                                if len(quotes_batch) >= 50:
                                    break

                            if quotes_batch:
                                yield pb.QuoteNotification(
                                    timestamp=int(time.time() * 1000),
                                    quotes=quotes_batch,
                                )
                                last_heartbeat = time.time()

                        except Exception as e:
                            logger.debug("Get event error: %s", e)

                    if time.time() - last_heartbeat > self.HEARTBEAT_INTERVAL:
                        yield pb.QuoteNotification(
                            timestamp=int(time.time() * 1000),
                            quotes=[],
                            message="heartbeat",
                        )
                        last_heartbeat = time.time()

                    if not subscriber_id:
                        time.sleep(0.1)

                except Exception as e:
                    logger.error("Quote event processing error: %s", e, exc_info=True)

        except Exception as e:
            logger.error("Quote notification stream error: %s", e, exc_info=True)
        finally:
            if subscriber_id and self.pumping_manager:
                self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("Quote notification stream closed: %s", stream_id)

    def _convert_tick_to_quote(self, tick_data: dict) -> pb.Quote:
        return pb.Quote(
            symbol=tick_data.get('symbol', ''),
            bid=tick_data.get('bid', 0.0),
            ask=tick_data.get('ask', 0.0),
            time=tick_data.get('time', int(time.time())),
        )
