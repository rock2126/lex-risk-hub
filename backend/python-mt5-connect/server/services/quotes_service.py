"""MT5 行情 K 线服务

通过 Pumping 实时接收行情数据并生成 K 线:
- 实时 Tick 数据接收
- K 线聚合（1分钟、5分钟、15分钟等）
- 历史 K 线查询

特点:
- 使用 Pumping PUMP_MODE_FULL 接收所有行情数据
- 共用连接池（多个 MT5 连接，用于 Tick/K 线兜底查询）
- 内存中聚合 K 线数据
- 线程安全：RLock 保护共享数据
"""
import logging
import os
import time
import uuid
import threading
from collections import defaultdict, deque
from typing import Dict, List, Optional, Set
from dataclasses import dataclass, field
from datetime import datetime, timezone

import grpc
import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from mt5_utils import SUCCESS, ERROR_INVALID_PARAM, ERROR_TIMEOUT, get_current_timestamp
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from mt5_utils import get_mt5_tz, set_mt5_timezone  # MT5 服务器时区（DST 自动判断 + 运行时动态更新）

logger = logging.getLogger(__name__)

# ChartRequest 超时配置
CHART_REQUEST_TIMEOUT = 15  # 秒


def _sdk_utc(timestamp):
    """MT5 expects the UTC clock reading without tzinfo."""
    return datetime.fromtimestamp(timestamp, timezone.utc).replace(tzinfo=None)

# ChartRequest 空结果负缓存时间（秒）
# 某些品种（如 COPPER, HOIL）在 MT5 没有 M1 K 线数据，
# 每次 ChartRequest 都返回空但仍占用连接池。
# 负缓存避免反复打 MT5，5分钟后重试。
CHART_EMPTY_CACHE_TTL = 300

# GetTicks 最大查询范围（秒）: 24 小时
# 超过此范围的请求将被拒绝，避免按天遍历 TickHistoryRequest 导致连接池耗尽
MAX_TICK_QUERY_RANGE = 24 * 3600

# K 线最大查询范围（秒）。ChartRequest 永远按 M1 明细返回，
# MT5 负载正比于绝对时间跨度，与目标周期无关；
# 不设上限时一次请求可让 MT5 扫几十年 M1。超范围时钳制而非拒绝。
MAX_KLINE_QUERY_RANGE = int(os.environ.get("MT5_MAX_KLINE_RANGE_DAYS", "180")) * 86400

# 导入缓存 TTL 配置
try:
    from cache import CacheTTL
except ImportError:
    pass

# 导入 Pumping 事件类型
try:
    from pumping import PumpingManager, EventType
    PUMPING_AVAILABLE = True
except ImportError:
    PUMPING_AVAILABLE = False
    logger.warning("Pumping module not available")

# 导入 Redis 缓存
try:
    from cache import RedisCache
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("Redis cache not available")


@dataclass
class Kline:
    """K 线数据结构"""
    symbol: str
    timestamp: int  # K 线开始时间戳（秒）
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    close: float = 0.0
    volume: int = 0
    tick_count: int = 0
    
    def update(self, price: float, volume: int = 0):
        """更新 K 线数据"""
        if self.open == 0:
            self.open = price
        self.high = max(self.high, price)
        self.low = min(self.low, price) if self.low > 0 else price
        self.close = price
        self.volume += volume
        self.tick_count += 1


# 周线对齐偏移: epoch 1970-01-01 是周四, 直接按 604800 整除会对齐到周四,
# 加 4 天偏移使周线对齐到周一 00:00
WEEK_ALIGN_OFFSET_SECONDS = 4 * 86400


class KlineAggregator:
    """K 线聚合器"""

    def __init__(self, interval_seconds: int, max_klines: int = 1000, align_offset: int = 0):
        self.interval_seconds = interval_seconds
        self.max_klines = max_klines
        self.align_offset = align_offset
        # symbol -> deque of Kline
        self.klines: Dict[str, deque] = defaultdict(lambda: deque(maxlen=max_klines))

    def add_tick(self, symbol: str, price: float, volume: int, timestamp: int):
        """添加 Tick 数据并更新 K 线"""
        # 计算 K 线时间戳（对齐到 interval, 周线带周一对齐偏移）
        kline_ts = ((timestamp - self.align_offset) // self.interval_seconds) * self.interval_seconds + self.align_offset
        
        # 获取当前 K 线
        klines = self.klines[symbol]
        if not klines or klines[-1].timestamp < kline_ts:
            # 创建新 K 线
            new_kline = Kline(symbol=symbol, timestamp=kline_ts)
            new_kline.update(price, volume)
            klines.append(new_kline)
        else:
            # 更新当前 K 线
            klines[-1].update(price, volume)
    
    def get_klines(self, symbol: str, limit: int = 100) -> List[Kline]:
        """获取最近的 K 线数据"""
        klines = self.klines.get(symbol, deque())
        return list(klines)[-limit:]


class QuotesService(BaseService, rpc.MT5ManagerServicer):
    """MT5 行情 K 线服务
    
    包含的方法:
    - GetKlines: 获取 K 线数据
    - GetHistoryKlines: 获取历史 K 线数据
    - GetTicks: 获取 Tick 数据
    - GetLatestQuote: 获取最新报价(单品种)
    - GetLatestQuotes: 获取最新报价(批量)
    - GetTickStat: Tick 统计(日K)
    - SubscribeQuotes: 实时报价推送(流式)
    """
    
    METHODS = [
        "GetKlines",
        "GetHistoryKlines",
        "GetTicks",
        "GetLatestQuote",
        "GetLatestQuotes",
        "GetTickStat",
        "SubscribeQuotes",
    ]
    
    # 流式连接超时配置
    STREAM_TIMEOUT = 0.1  # 队列获取超时（秒）- 短超时确保部分批次快速发送
    HEARTBEAT_INTERVAL = 10.0  # 心跳间隔（秒），用于保活 gRPC stream
    
    def __init__(self, pool: MT5ConnectionPool, pumping_manager: Optional['PumpingManager'] = None, 
                 redis_cache: Optional['RedisCache'] = None):
        super().__init__(pool)
        
        self.pumping_manager = pumping_manager
        self.redis_cache = redis_cache
        
        # 线程锁保护共享数据
        self._lock = threading.RLock()
        
        # 创建不同周期的 K 线聚合器
        self.aggregators = {
            60: KlineAggregator(60),          # 1分钟
            300: KlineAggregator(300),        # 5分钟
            900: KlineAggregator(900),        # 15分钟
            1800: KlineAggregator(1800),      # 30分钟
            3600: KlineAggregator(3600),      # 1小时
            14400: KlineAggregator(14400),    # 4小时
            86400: KlineAggregator(86400),    # 1天
            604800: KlineAggregator(604800, align_offset=WEEK_ALIGN_OFFSET_SECONDS),  # 1周(对齐周一)
        }
        
        # 最新报价缓存 symbol -> (bid, ask, timestamp)
        self.latest_quotes: Dict[str, tuple] = {}

        # 陈旧报价自愈: 缓存时间戳超过阈值时经节流用 TickLast 重拉,
        # 行情推送断流后不再无限期吐旧值; 休市时 TickLast 返回同一根收盘 tick, 语义不变。
        # QUOTE_STALE_SECONDS<=0 关闭该行为。
        self.QUOTE_STALE_SECONDS = int(os.environ.get("QUOTE_STALE_SECONDS", "300"))
        self.QUOTE_REFRESH_MIN_INTERVAL = int(os.environ.get("QUOTE_REFRESH_MIN_INTERVAL", "60"))
        self._quote_refresh_at: Dict[str, float] = {}
        
        # Tick 统计缓存 (日内 OHLC) symbol -> MTTickStat dict
        # 来自 OnTickStat 推送，包含 bid_high, bid_low, ask_high, ask_low, price_open 等
        self.tick_stats: Dict[str, dict] = {}
        
        # K 线持久化配置
        self.KLINE_PERSIST_INTERVAL = 60  # 每60秒持久化一次
        self._last_persist_time = time.time()
        
        # K 线加载状态标记
        self._klines_loaded = False
        
        # 从 Redis 异步加载历史 K 线（后台线程，不阻塞 gRPC 启动）
        # 原因：312 symbols × 7 intervals = 2184 keys，同步加载可能需要数十秒，
        # 导致 liveness probe 超时 → k8s 杀 Pod → 重启死循环
        if redis_cache and redis_cache.enabled:
            kline_loader = threading.Thread(
                target=self._load_klines_from_redis_safe,
                daemon=True,
                name="kline-redis-loader",
            )
            kline_loader.start()
        
        # 启动 Pumping 订阅
        self._subscriber_id = None
        if pumping_manager and PUMPING_AVAILABLE:
            self._start_pumping_subscription()
        
        # 流式连接管理
        self._active_streams: Set[str] = set()
        self._stream_lock = threading.Lock()
        self.MAX_STREAMS = 100  # 超过此数量拒绝新流式连接，保护 gRPC 线程池
        
        # GetTicks 请求合并：防止缓存击穿 (cache stampede)
        # key -> threading.Event, 同一 key 的并发请求只有第一个查 MT5，其余等结果
        self._inflight_ticks: Dict[str, threading.Event] = {}
        self._inflight_ticks_lock = threading.Lock()
        
        # GetTickStat 请求合并：同理，按 symbol 合并
        self._inflight_tickstat: Dict[str, threading.Event] = {}
        self._inflight_tickstat_lock = threading.Lock()
        
        # ChartRequest 空结果负缓存: (symbol, from_day, to_day) -> expiry_timestamp
        # 避免 COPPER, HOIL 等无数据品种反复打 MT5 连接池。
        # key 带请求窗口(按天对齐): 只拦"同一窗口"的重复请求——
        # 若按 symbol 全局拦, 历史回扫碰到一个空窗口(如数据起点之前)
        # 会把该品种后续所有窗口的请求都毒成空
        self._chart_empty_cache: Dict[tuple, float] = {}
        self._chart_empty_cache_lock = threading.Lock()
        # 已经 warning 过"无 K 线数据"的品种：dev 行情源没有股票类品种的
        # K 线，每个负缓存 TTL 周期都重复 warning 纯属噪音——首次 warning，
        # 之后降为 debug
        self._chart_empty_warned: set = set()
        
        pumping_status = "enabled" if pumping_manager else "disabled"
        redis_status = "enabled" if (redis_cache and redis_cache.enabled) else "disabled"
        logger.info("QuotesService initialized with %d methods, %d intervals (thread-safe), pumping=%s, redis=%s",
                    len(self.METHODS), len(self.aggregators), pumping_status, redis_status)
    
    def _register_stream(self, stream_id: str) -> bool:
        """注册流式连接
        
        ⚠️ 注意：每个流式连接占用 1 个 gRPC worker 线程
        超过 MAX_STREAMS 时拒绝新连接，避免线程池耗尽导致服务卡死。
        
        Returns:
            True: 注册成功
            False: 流已存在或达到上限
        """
        with self._stream_lock:
            if stream_id in self._active_streams:
                logger.warning("Stream %s already registered", stream_id)
                return False
            
            count = len(self._active_streams)
            if count >= self.MAX_STREAMS:
                logger.error("⚠️ Stream limit reached: %d/%d, rejecting stream_id=%s", 
                            count, self.MAX_STREAMS, stream_id)
                return False
            
            self._active_streams.add(stream_id)
            count = len(self._active_streams)
            if count > self.MAX_STREAMS * 0.8:
                logger.warning("⚠️ High stream count: %d/%d active streams (stream_id=%s)", 
                              count, self.MAX_STREAMS, stream_id)
            else:
                logger.info("Registered stream: %s (total: %d/%d)", stream_id, count, self.MAX_STREAMS)
            return True
    
    def _unregister_stream(self, stream_id: str):
        """注销流式连接"""
        with self._stream_lock:
            if stream_id in self._active_streams:
                self._active_streams.remove(stream_id)
                logger.info("Unregistered stream: %s (remaining: %d)", stream_id, len(self._active_streams))
    
    def get_active_stream_count(self) -> int:
        """获取活跃流数量"""
        with self._stream_lock:
            return len(self._active_streams)
    
    def _timeout_error_response(self, method_name: str, error_msg: str):
        """生成超时错误响应"""
        from mt5_utils import ERROR_TIMEOUT
        response_map = {
            "GetKlines": lambda: pb.GetKlinesResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetHistoryKlines": lambda: pb.GetHistoryKlinesResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetTicks": lambda: pb.GetTicksResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetLatestQuote": lambda: pb.GetLatestQuoteResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetLatestQuotes": lambda: pb.GetLatestQuotesResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "GetTickStat": lambda: pb.GetTickStatResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()
    
    def _unknown_error_response(self, method_name: str, error_msg: str):
        """生成未知错误响应"""
        from mt5_utils import ERROR_GENERIC
        response_map = {
            "GetKlines": lambda: pb.GetKlinesResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetHistoryKlines": lambda: pb.GetHistoryKlinesResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetTicks": lambda: pb.GetTicksResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetLatestQuote": lambda: pb.GetLatestQuoteResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetLatestQuotes": lambda: pb.GetLatestQuotesResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "GetTickStat": lambda: pb.GetTickStatResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()
    
    def _start_pumping_subscription(self):
        """启动 Pumping 订阅，后台接收 Tick 和 TickStat 数据"""
        if not self.pumping_manager:
            return
        
        # 订阅 TICK 和 TICK_STAT 事件
        self._subscriber_id = self.pumping_manager.dispatcher.subscribe([EventType.TICK, EventType.TICK_STAT])
        
        # 启动后台线程处理 Tick
        self._tick_thread = threading.Thread(target=self._process_ticks, daemon=True)
        self._tick_thread.start()
        logger.info("Started Pumping subscription for Tick and TickStat events")
    
    def _process_ticks(self):
        """后台线程：处理 Pumping 推送的 Tick 数据"""
        logger.info("_process_ticks thread started, subscriber_id=%s", self._subscriber_id)
        tick_count = 0
        tick_count_since_last_log = 0  # 每次日志打印后重置的计数器
        last_log_time = time.time()
        
        while True:
            try:
                if not self._subscriber_id or not self.pumping_manager:
                    logger.warning("_process_ticks: subscriber_id or pumping_manager is None, waiting...")
                    time.sleep(1)
                    continue
                
                # 获取事件（带超时）
                for event in self.pumping_manager.dispatcher.get_events(
                    self._subscriber_id, timeout=1.0
                ):
                    if event.event_type == EventType.TICK:
                        symbol = event.data.get('symbol', '')
                        bid = event.data.get('bid', 0.0)
                        ask = event.data.get('ask', 0.0)
                        tick_time = event.data.get('time', int(time.time()))
                        
                        # 处理 tick 并更新 K 线
                        self.process_tick(symbol, bid, ask, tick_time=tick_time)
                        tick_count += 1
                        tick_count_since_last_log += 1
                        
                        # 每 30 秒打印一次统计（降低日志频率）
                        now = time.time()
                        if now - last_log_time >= 30.0:
                            logger.debug("_process_ticks: processed %d ticks (total=%d), latest_quotes has %d symbols", 
                                       tick_count_since_last_log, tick_count, len(self.latest_quotes))
                            tick_count_since_last_log = 0  # 重置增量计数
                            last_log_time = now
                        
                        # 定期持久化K线
                        self._maybe_persist_klines()
                    elif event.event_type == EventType.TICK_STAT:
                        # 处理 TickStat 数据 (日内 OHLC 统计)
                        symbol = event.data.get('symbol', '')
                        if symbol:
                            with self._lock:
                                self.tick_stats[symbol] = event.data
                    elif event.event_type == EventType.HEARTBEAT:
                        break  # 超时，继续循环
                        
            except Exception as e:
                logger.error("Error processing ticks: %s", e, exc_info=True)
                time.sleep(1)
    
    def _load_klines_from_redis_safe(self):
        """后台线程入口：安全地从 Redis 加载 K 线数据
        
        在后台线程中运行，不阻塞 gRPC 服务启动。
        加载期间新到的 tick 仍会正常处理（写入 aggregator），
        已有的 kline 数据不冲突（deque append 是线程安全的，且 key 不同）。
        """
        start_time = time.time()
        try:
            self._load_klines_from_redis()
            elapsed = time.time() - start_time
            logger.debug("K-lines loaded from Redis in %.1fs", elapsed)
        except Exception as e:
            elapsed = time.time() - start_time
            logger.error("Failed to load K-lines from Redis (%.1fs): %s", elapsed, e, exc_info=True)
        finally:
            self._klines_loaded = True
    
    def _load_klines_from_redis(self):
        """从 Redis 加载历史 K 线数据"""
        if not self.redis_cache or not self.redis_cache.enabled:
            return
        
        try:
            # 获取所有已保存的交易品种
            pattern = "klines:*:*"
            symbols_loaded = set()
            keys_count = 0
            
            # 扫描所有K线键
            cursor = 0
            while True:
                cursor, keys = self.redis_cache._client.scan(
                    cursor=cursor, 
                    match=f"{self.redis_cache.key_prefix}{pattern}",
                    count=100
                )
                
                for key in keys:
                    key_str = key.decode('utf-8') if isinstance(key, bytes) else key
                    # 解析键: mt5:klines:{symbol}:{interval}
                    parts = key_str.replace(self.redis_cache.key_prefix, '').split(':')
                    if len(parts) >= 3 and parts[0] == 'klines':
                        symbol = parts[1]
                        interval = int(parts[2])
                        
                        # 加载该交易品种和周期的K线
                        klines_data = self.redis_cache.get(f"klines:{symbol}:{interval}")
                        if klines_data and isinstance(klines_data, list):
                            aggregator = self.aggregators.get(interval)
                            if aggregator:
                                # 使用锁保护 aggregator 写入（与 process_tick 互斥）
                                with self._lock:
                                    for kline_dict in klines_data:
                                        kline = Kline(**kline_dict)
                                        if symbol not in aggregator.klines:
                                            aggregator.klines[symbol] = deque(maxlen=aggregator.max_klines)
                                        aggregator.klines[symbol].append(kline)
                                symbols_loaded.add(symbol)
                                keys_count += 1
                
                if cursor == 0:
                    break
            
            if symbols_loaded:
                logger.debug("Loaded K-lines from Redis: %d keys, %d symbols (sample: %s)", 
                           keys_count, len(symbols_loaded), list(symbols_loaded)[:5])
        except Exception as e:
            logger.error("Failed to load K-lines from Redis: %s", e, exc_info=True)
    
    def _persist_klines_to_redis(self):
        """持久化 K 线数据到 Redis
        
        重要优化：在锁内仅 copy 数据，在锁外执行 Redis IO。
        避免 Redis 慢/不可达时长时间持有 self._lock，阻塞 process_tick 和 GetTickStat。
        """
        if not self.redis_cache or not self.redis_cache.enabled:
            return
        
        try:
            # 1. 锁内快速 copy 数据
            klines_snapshot = {}  # (symbol, interval) -> klines_data list
            with self._lock:
                for interval, aggregator in self.aggregators.items():
                    for symbol, klines_deque in aggregator.klines.items():
                        if not klines_deque:
                            continue
                        
                        klines_snapshot[(symbol, interval)] = [
                            {
                                'symbol': k.symbol,
                                'timestamp': k.timestamp,
                                'open': k.open,
                                'high': k.high,
                                'low': k.low,
                                'close': k.close,
                                'volume': k.volume,
                                'tick_count': k.tick_count,
                            }
                            for k in list(klines_deque)
                        ]
            
            # 2. 锁外写 Redis（IO 操作不持锁）
            for (symbol, interval), klines_data in klines_snapshot.items():
                key = f"klines:{symbol}:{interval}"
                self.redis_cache.set(key, klines_data, ttl=CacheTTL.KLINES_HISTORICAL)
            
            logger.debug("Persisted K-lines to Redis: %d entries", len(klines_snapshot))
        except Exception as e:
            logger.error("Failed to persist K-lines to Redis: %s", e, exc_info=True)
    
    def _maybe_persist_klines(self):
        """检查是否需要持久化K线（每隔一段时间）"""
        now = time.time()
        if now - self._last_persist_time >= self.KLINE_PERSIST_INTERVAL:
            self._persist_klines_to_redis()
            self._last_persist_time = now
    
    def shutdown(self):
        """关闭服务"""
        # 最后一次持久化
        if self.redis_cache and self.redis_cache.enabled:
            logger.info("Persisting K-lines before shutdown...")
            self._persist_klines_to_redis()
        if self._subscriber_id and self.pumping_manager:
            self.pumping_manager.dispatcher.unsubscribe(self._subscriber_id)
            logger.info("Unsubscribed from Pumping events")
        
        super().shutdown()
    
    def process_tick(self, symbol: str, bid: float, ask: float, volume: int = 0, tick_time: int = None):
        """处理 Tick 数据（由 PumpingManager 调用）
        
        线程安全：使用 RLock 保护共享数据
        """
        timestamp = tick_time if tick_time else int(time.time())
        mid_price = (bid + ask) / 2
        
        with self._lock:
            # 更新最新报价
            self.latest_quotes[symbol] = (bid, ask, timestamp)
            
            # 更新所有周期的 K 线
            for aggregator in self.aggregators.values():
                aggregator.add_tick(symbol, mid_price, volume, timestamp)
    
    def _compute_daily_from_m1(self, symbol: str) -> List[Kline]:
        """从 M1 K线聚合计算当日 OHLC
        
        当日线聚合器还没有数据时，从 M1 K线计算当日 OHLC
        """
        m1_aggregator = self.aggregators.get(60)
        if not m1_aggregator:
            return []
        
        m1_klines = m1_aggregator.get_klines(symbol, limit=1440)  # 一天最多 1440 个 M1 K线
        if not m1_klines:
            return []
        
        # 计算当日开始时间戳 (UTC 00:00)
        now = int(time.time())
        today_start = (now // 86400) * 86400
        
        # 筛选当日的 M1 K线
        today_m1 = [k for k in m1_klines if k.timestamp >= today_start]
        if not today_m1:
            # 如果当日没有 M1 数据，使用最新的 M1 作为当日数据
            today_m1 = m1_klines[-1:] if m1_klines else []
        
        if not today_m1:
            return []
        
        # 聚合成日K
        daily_kline = Kline(symbol=symbol, timestamp=today_start)
        daily_kline.open = today_m1[0].open
        daily_kline.high = max(k.high for k in today_m1)
        daily_kline.low = min(k.low for k in today_m1)
        daily_kline.close = today_m1[-1].close
        daily_kline.volume = sum(k.volume for k in today_m1)
        daily_kline.tick_count = sum(k.tick_count for k in today_m1)
        
        logger.debug("_compute_daily_from_m1: symbol=%s, from %d M1 klines, OHLC=%.5f/%.5f/%.5f/%.5f",
                    symbol, len(today_m1), daily_kline.open, daily_kline.high, daily_kline.low, daily_kline.close)
        
        return [daily_kline]

    def GetKlines(self, request, context):
        """获取 K 线数据
        
        策略:
        1. 优先从内存聚合器读取（Pumping 推送的实时数据）
        2. 内存没有数据时，fallback 到 MT5 ChartRequest
        
        支持多种时间周期: M1, M5, M15, M30, H1, H4, D1
        """
        if not request.symbol:
            return pb.GetKlinesResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )
        
        # 解析时间周期 - 支持多种格式
        interval_map = {
            # 新格式 (1m, 5m, 15m...)
            "1M": 60, "5M": 300, "15M": 900, "30M": 1800,
            "1H": 3600, "4H": 14400, "1D": 86400, "1W": 604800,
            # 旧格式 (M1, M5, M15...)
            "M1": 60, "M5": 300, "M15": 900, "M30": 1800,
            "H1": 3600, "H4": 14400, "D1": 86400, "W1": 604800,
        }
        
        interval = request.interval.upper() if request.interval else "1M"
        interval_seconds = interval_map.get(interval, 60)
        
        if interval_seconds not in self.aggregators:
            return pb.GetKlinesResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"不支持的时间周期: {interval}",
                time_now=get_current_timestamp(),
            )
        
        source = "memory"
        # limit 钳制上限：默认 from_time = now - interval*limit，
        # 无上限时超大 limit 会转化为对 MT5 的超大时间范围请求
        limit = min(max(request.limit or 100, 1), 5000)
        
        # 1. 优先从内存聚合器读取（无锁，get_klines 返回 list 副本）
        aggregator = self.aggregators[interval_seconds]
        klines = aggregator.get_klines(request.symbol, limit=limit)
        
        # 2. 内存没有数据时，fallback 到 MT5 ChartRequest
        if not klines:
            source = "mt5"
            # 计算时间范围：默认查最近 limit 个周期
            now = int(time.time())
            from_time = request.from_timestamp if request.from_timestamp > 0 else (now - interval_seconds * limit)
            to_time = request.to_timestamp if request.to_timestamp > 0 else now
            
            # 参数校验
            if from_time >= to_time:
                from_time = now - interval_seconds * limit
                to_time = now
            
            mt5_klines = self._get_history_klines_from_mt5(
                request.symbol, from_time, to_time, interval_seconds
            )
            if mt5_klines:
                klines = [Kline(
                    symbol=request.symbol,
                    timestamp=k['time'],
                    open=k['open'],
                    high=k['high'],
                    low=k['low'],
                    close=k['close'],
                    volume=k['volume'],
                ) for k in mt5_klines[-limit:]]
        
        # 3. 日线特殊处理：MT5 也没数据时，从 M1 聚合计算当日 OHLC
        if not klines and interval_seconds == 86400:
            source = "m1_aggregate"
            klines = self._compute_daily_from_m1(request.symbol)
        
        # 转换为 protobuf 格式
        pb_klines = []
        for kline in klines:
            pb_klines.append(pb.GetKlinesResponse.Kline(
                time=kline.timestamp,
                open=kline.open,
                high=kline.high,
                low=kline.low,
                close=kline.close,
                volume=int(kline.volume),
            ))
        
        logger.debug("GetKlines: symbol=%s interval=%s count=%d source=%s",
                    request.symbol, interval, len(pb_klines), source)
        
        result = pb.GetKlinesResponse.Result(
            klines=pb_klines,
        )
        
        return pb.GetKlinesResponse(
            ret_code=SUCCESS,
            ret_msg=f"获取成功: {len(pb_klines)} 条 K 线 (from {source})",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def GetTicks(self, request, context):
        """获取 Tick 数据
        
        策略:
        1. 如果请求包含时间范围 (from_timestamp, to_timestamp)，使用连接池 ManagerAPI.TickHistoryRequest
        2. 否则从内存缓存返回最新 Tick
        
        缓存策略:
        - 历史天数据：按天缓存，TTL 7 天
        - 当天数据：按分钟对齐查询缓存 + 请求合并防击穿，TTL 10 秒
        """
        if not request.symbol:
            return pb.GetTicksResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )
        
        ticks = []
        
        # 检查是否有时间范围参数（proto 字段名是 from_timestamp/to_timestamp）
        from_time = request.from_timestamp if request.from_timestamp > 0 else 0
        to_time = request.to_timestamp if request.to_timestamp > 0 else 0
        
        if from_time > 0 and to_time > 0:
            # 有完整时间范围，从 MT5 获取历史 Tick
            if from_time >= to_time:
                return pb.GetTicksResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg="from_timestamp 必须小于 to_timestamp",
                    time_now=get_current_timestamp(),
                )
            
            # 限制查询范围，避免大量按天遍历 TickHistoryRequest
            if to_time - from_time > MAX_TICK_QUERY_RANGE:
                return pb.GetTicksResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg=f"查询范围不能超过 {MAX_TICK_QUERY_RANGE // 3600} 小时，收到: {(to_time - from_time) // 3600} 小时",
                    time_now=get_current_timestamp(),
                )
            
            # 对齐到分钟边界，提高缓存命中率
            # 不同秒数的请求（如 :03 和 :07）会命中同一个缓存
            aligned_from = (from_time // 60) * 60
            aligned_to = ((to_time + 59) // 60) * 60  # 向上取整
            cache_key = f"ticks_query:{request.symbol}:{aligned_from}:{aligned_to}"
            
            # 1. 尝试 Redis 缓存
            if self.redis_cache and self.redis_cache.enabled:
                try:
                    cached = self.redis_cache.get(cache_key)
                    if cached:
                        logger.debug("GetTicks: cache hit for %s", request.symbol)
                        return cached
                except Exception as e:
                    logger.warning("GetTicks: cache read error: %s", e)
            
            # 2. 请求合并：同一 cache_key 的并发请求只有第一个查 MT5
            is_leader = False
            event = None
            with self._inflight_ticks_lock:
                if cache_key in self._inflight_ticks:
                    # 已有请求在执行，等它完成
                    event = self._inflight_ticks[cache_key]
                else:
                    # 我是第一个，注册 Event
                    event = threading.Event()
                    self._inflight_ticks[cache_key] = event
                    is_leader = True
            
            if not is_leader:
                # 等待 leader 完成（最多等 CHART_REQUEST_TIMEOUT + 5s）
                event.wait(timeout=CHART_REQUEST_TIMEOUT + 5)
                # 优先从 leader 的内存结果读取（不依赖 Redis）
                leader_result = getattr(event, 'result', None)
                if leader_result:
                    logger.debug("GetTicks: coalesced hit (in-memory) for %s", request.symbol)
                    return leader_result
                # Redis fallback
                if self.redis_cache and self.redis_cache.enabled:
                    try:
                        cached = self.redis_cache.get(cache_key)
                        if cached:
                            logger.debug("GetTicks: coalesced hit (redis) for %s", request.symbol)
                            return cached
                    except Exception:
                        pass
                # leader 失败，fallback 到自己查
                logger.warning("GetTicks: coalesced request fallback for %s", request.symbol)
            
            try:
                ticks = self._get_ticks_from_mt5(request.symbol, from_time, to_time)
                
                # 构建响应
                result = pb.GetTicksResponse.Result(data=ticks) if ticks else None
                response = pb.GetTicksResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"获取成功: {len(ticks)} 条 Tick",
                    time_now=get_current_timestamp(),
                    result=result,
                )
                # Leader：存内存结果供 follower 直接读取
                if is_leader:
                    event.result = response
                # 写 Redis 缓存（供后续非并发请求使用）
                # - 空结果也缓存（短 TTL）：无 tick 的品种（如 dev 上外汇源禁用）
                #   反复穿透缓存直打 MT5，压测实测是 GetTicks 慢的主因之一
                # - 已封闭时间窗（不含当前分钟）数据不可变，可长缓存
                if self.redis_cache and self.redis_cache.enabled:
                    try:
                        now_minute = (int(time.time()) // 60) * 60
                        window_closed = aligned_to <= now_minute
                        ttl = CacheTTL.TICKS_CLOSED if (ticks and window_closed) else CacheTTL.TICKS
                        self.redis_cache.set(cache_key, response, ttl=ttl)
                        logger.debug("GetTicks: cached %d ticks for %s (ttl=%ds)", len(ticks), request.symbol, ttl)
                    except Exception as e:
                        logger.warning("GetTicks: cache write error: %s", e)
                return response
            finally:
                if is_leader:
                    # 通知所有等待者
                    with self._inflight_ticks_lock:
                        self._inflight_ticks.pop(cache_key, None)
                    event.set()
                
        elif from_time > 0 or to_time > 0:
            # 只传了一个时间参数，参数不完整
            return pb.GetTicksResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="from_timestamp 和 to_timestamp 必须同时提供",
                time_now=get_current_timestamp(),
            )
        else:
            # 无时间范围，从内存缓存返回最新报价（无锁，dict.get 在 GIL 下是原子的）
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
    
    def _get_ticks_from_mt5(self, symbol: str, from_time: int, to_time: int) -> List[pb.MTTickShort]:
        """从 MT5 获取历史 Tick 数据（支持 Redis 按天缓存）
        
        缓存策略:
        - 按天+symbol 缓存完整天的 Tick 数据
        - 当天数据不缓存（实时变化）
        - 缓存 TTL 7 天（168 小时）
        
        优化:
        - 复用单个连接查询多天数据
        - 按天分割，便于缓存命中
        """
        import pickle
        
        # 参数校验
        if from_time <= 0 or to_time <= 0 or from_time >= to_time:
            logger.warning("_get_ticks_from_mt5: invalid time range from=%d to=%d", from_time, to_time)
            return []
        
        ticks = []
        today_start = (int(time.time()) // 86400) * 86400
        
        # 收集需要从 MT5 查询的时间段
        mt5_queries = []  # [(day_start, query_from, query_to, should_cache), ...]
        cached_ticks_by_day = {}  # day_start -> [(time, bid, ask, volume, flags), ...]
        
        # 按天分割时间范围
        day_start = (from_time // 86400) * 86400
        
        while day_start < to_time:
            day_end = day_start + 86400
            query_from = max(from_time, day_start)
            query_to = min(to_time, day_end)
            
            cache_key = f"ticks:{symbol}:{day_start}"
            is_complete_day = (query_from == day_start and query_to >= day_end)
            is_historical = (day_start < today_start)  # 不是今天
            
            # 1. 尝试从 Redis 读取（仅完整历史天）
            cache_hit = False
            if self.redis_cache and self.redis_cache.enabled and is_complete_day and is_historical:
                try:
                    cached_data = self.redis_cache._client.get(
                        f"{self.redis_cache.key_prefix}{cache_key}"
                    )
                    if cached_data:
                        # 缓存存储的是 tuple list: [(time, bid, ask, volume, flags), ...]
                        cached_ticks_by_day[day_start] = pickle.loads(cached_data)
                        cache_hit = True
                        logger.debug("_get_ticks_from_mt5: cache hit for %s", cache_key)
                except Exception as e:
                    logger.warning("_get_ticks_from_mt5: cache read error: %s", e)
            
            # 2. 缓存未命中，加入查询队列
            if not cache_hit:
                mt5_queries.append((day_start, query_from, query_to, is_complete_day and is_historical))
            
            day_start += 86400
        
        # 3. 批量从 MT5 查询（复用单个连接）
        if mt5_queries:
            try:
                with self._pool.get_connection(timeout=10) as conn:
                    for day_start, query_from, query_to, should_cache in mt5_queries:
                        day_ticks = []  # [(time, bid, ask, volume, flags), ...]
                        try:
                            # TickHistoryRequest 参数用 datetime 对象（与 ChartRequest 保持一致）
                            from_dt = _sdk_utc(query_from)
                            to_dt = _sdk_utc(query_to)
                            
                            try:
                                raw_ticks = mt5_call_with_timeout(
                                    lambda f=from_dt, t=to_dt: conn.api.TickHistoryRequest(symbol, f, t),
                                    timeout=CHART_REQUEST_TIMEOUT,
                                    operation=f"TickHistoryRequest({symbol})"
                                )
                            except MT5TimeoutError as e:
                                conn._poisoned = True
                                logger.error("TickHistoryRequest timeout: symbol=%s, %s", symbol, e)
                                break  # 连接已污染，不再继续查询
                            if raw_ticks:
                                for t in raw_ticks:
                                    # datetime 是 datetime 对象，需要转成 timestamp
                                    tick_time = 0
                                    if hasattr(t, 'datetime') and t.datetime:
                                        tick_time = int(t.datetime.timestamp()) if hasattr(t.datetime, 'timestamp') else int(t.datetime)
                                    
                                    day_ticks.append((
                                        tick_time,
                                        float(getattr(t, 'bid', 0.0)),
                                        float(getattr(t, 'ask', 0.0)),
                                        int(getattr(t, 'volume', 0)),
                                        int(getattr(t, 'flags', 0)),
                                    ))
                            
                            # 写入 Redis 缓存（仅完整历史天）- 存储 tuple list
                            if should_cache and day_ticks and self.redis_cache and self.redis_cache.enabled:
                                cache_key = f"ticks:{symbol}:{day_start}"
                                try:
                                    self.redis_cache._client.setex(
                                        f"{self.redis_cache.key_prefix}{cache_key}",
                                        CacheTTL.TICKS_DAILY,
                                        pickle.dumps(day_ticks)
                                    )
                                    logger.debug("_get_ticks_from_mt5: cached %d ticks for %s", len(day_ticks), cache_key)
                                except Exception as e:
                                    logger.warning("_get_ticks_from_mt5: cache write error: %s", e)
                            
                            cached_ticks_by_day[day_start] = day_ticks
                            
                        except Exception as e:
                            logger.warning("_get_ticks_from_mt5 query error for day %d: %s", day_start, e)
                            cached_ticks_by_day[day_start] = []
                            
            except TimeoutError as e:
                logger.error("_get_ticks_from_mt5: connection pool timeout: %s", e)
            except Exception as e:
                logger.warning("_get_ticks_from_mt5 connection error: %s", e)
        
        # 4. 按时间顺序合并结果，转换为 pb.MTTickShort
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
        """缓存报价超过陈旧阈值时, 经节流用 TickLast 重拉一次并回写缓存。

        推送断流时用 MT5 侧最新 tick 自愈; MT5 本身没有更新的 tick(休市/上游断流)
        则拿回同一根 tick, 值不变但时间戳如实反映数据新鲜度。
        节流(每 symbol 最短间隔)保证不会把陈旧流量放大成对 MT5 的高频调用。
        """
        ts = quote[2]
        now = time.time()
        # tick 时间戳是"服务器本地时间当 epoch"(约定如此), 陈旧判断须与服务器侧"现在"比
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
        """获取最新报价

        1. 优先从 Pumping 推送的缓存读取（高性能）
        2. 缓存未命中时 fallback 到 TickLast API（保证可用性）
        """
        if not request.symbol:
            return pb.GetLatestQuoteResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )
        
        symbol = request.symbol
        bid, ask, timestamp = 0.0, 0.0, 0
        source = "cache"
        
        # 1. 优先从缓存读取（无锁，dict.get 在 GIL 下是原子的）
        quote = self.latest_quotes.get(symbol)

        if quote:
            bid, ask, timestamp = self._maybe_refresh_stale_quote(symbol, quote)
        else:
            # 2. 缓存未命中，fallback 到 MT5 TickLast API
            source = "mt5"
            try:
                with self._pool.get_connection(timeout=2.0) as conn:
                    tick = conn.api.TickLast(symbol)
                    if tick:
                        bid = float(tick.bid)
                        ask = float(tick.ask)
                        timestamp = int(tick.datetime.timestamp()) if hasattr(tick.datetime, 'timestamp') else int(getattr(tick, 'datetime', 0) or 0)
                        # 更新缓存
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
        """获取 Tick 统计数据 (日内 OHLC)
        
        数据来源优先级:
        1. 从 OnTickStat 回调推送的缓存读取 (实时数据)
        2. 从 MT5 TickStat API 获取 (带短 TTL 缓存)
        3. Fallback: 从 M1 K 线计算日内 OHLC
        
        返回日内高低价、开盘价、收盘价等统计信息
        """
        if not request.symbol:
            return pb.GetTickStatResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )
        
        symbol = request.symbol
        
        # 1. 首先检查从 OnTickStat 推送的缓存
        with self._lock:
            cached_stat = self.tick_stats.get(symbol)
        
        if cached_stat:
            # 使用推送的 TickStat 数据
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
        
        # 2. 尝试从 Redis 缓存获取 (短 TTL)
        cache_key = f"tickstat:{symbol}"
        if self.redis_cache and self.redis_cache.enabled:
            try:
                cached = self.redis_cache.get(cache_key)
                if cached:
                    logger.debug("GetTickStat: cache hit for %s", symbol)
                    return cached
            except Exception as e:
                logger.warning("GetTickStat: cache read error: %s", e)
        
        # 3. 请求合并：同一 symbol 的并发请求只有第一个查 MT5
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
            # 等待 leader 完成
            event.wait(timeout=15)
            # 优先从 leader 的内存结果读取
            leader_result = getattr(event, 'result', None)
            if leader_result:
                logger.debug("GetTickStat: coalesced hit (in-memory) for %s", symbol)
                return leader_result
            # Redis fallback
            if self.redis_cache and self.redis_cache.enabled:
                try:
                    cached = self.redis_cache.get(cache_key)
                    if cached:
                        logger.debug("GetTickStat: coalesced hit (redis) for %s", symbol)
                        return cached
                except Exception:
                    pass
            logger.warning("GetTickStat: coalesced request fallback for %s", symbol)
        
        # 4. 从 MT5 TickStat API 获取
        # 注意：Fallback 逻辑必须在 event.set() 之前执行，
        # 否则 followers 会在 leader 还未计算 fallback 时就拿到空结果。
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
                        # 处理 datetime：可能是 datetime 对象或整数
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
            
            # 5. Fallback: 从 M1 K 线计算日内 OHLC（在 event.set 之前，确保 followers 拿到完整结果）
            if response is None:
                daily_klines = self._compute_daily_from_m1(request.symbol)
                if daily_klines:
                    kline = daily_klines[0]
                    response = pb.GetTickStatResponse(
                        ret_code=SUCCESS,
                        ret_msg="获取成功 (computed from M1)",
                        time_now=get_current_timestamp(),
                        result=pb.MTTickStat(
                            symbol=request.symbol,
                            datetime=kline.timestamp,
                            bid_high=kline.high,
                            bid_low=kline.low,
                            ask_high=kline.high,  # 使用 bid 作为估算
                            ask_low=kline.low,
                            last_high=kline.high,
                            last_low=kline.low,
                            price_open=kline.open,
                            price_close=kline.close,
                            trade_deals=kline.tick_count,
                            trade_buy_volume=int(kline.volume / 2),  # 估算
                            trade_sell_volume=int(kline.volume / 2),
                        ),
                    )
            
            # 设置结果供 followers 读取 & 写 Redis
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
            # 确保 leader 无论如何都通知 followers（在 fallback 之后）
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
        """批量获取最新报价（线程安全从缓存读取）
        
        用于替代 Brokeree 的 /ticks/last API
        支持一次请求多个品种的最新行情
        """
        if not request.symbols:
            return pb.GetLatestQuotesResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbols 不能为空",
                time_now=get_current_timestamp(),
            )
        
        quotes = []
        missing_symbols = []
        
        # 1. 从缓存读取（无锁，dict.get 在 GIL 下是原子的）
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
        
        # 2. 对缓存未命中的 symbol，fallback 到 MT5 TickLast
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
                                # 更新缓存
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
            quotes=quotes,
        )

    def GetHistoryKlines(self, request, context):
        """获取历史 K 线数据（从 MT5 ChartRequest 读取）
        
        调用 ManagerAPI.ChartRequest 获取历史 M1 K 线数据，
        支持全部 7 个时间周期 (1m/5m/15m/30m/1h/4h/1d)，非 1m 周期通过在 M1 数据基础上聚合得到。

        注意:
        - MT5 ChartRequest 只返回 M1 分钟线，其他周期均由本方法聚合
        - 返回的 datetime 是 Python datetime 对象
        """
        from mt5_utils import ERROR_GENERIC
        
        if not request.symbol:
            return pb.GetHistoryKlinesResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空",
                time_now=get_current_timestamp(),
            )
        
        if request.from_timestamp <= 0 or request.to_timestamp <= 0:
            return pb.GetHistoryKlinesResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="from_timestamp 和 to_timestamp 必须大于 0",
                time_now=get_current_timestamp(),
            )
        
        if request.from_timestamp >= request.to_timestamp:
            return pb.GetHistoryKlinesResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="from_timestamp 必须小于 to_timestamp",
                time_now=get_current_timestamp(),
            )
        
        # 支持全部 8 个时间周期，通过 MT5 ChartRequest (M1) 聚合
        _INTERVAL_SECONDS_MAP = {
            "1m": 60,   "m1": 60,
            "5m": 300,  "m5": 300,
            "15m": 900, "m15": 900,
            "30m": 1800, "m30": 1800,
            "1h": 3600, "h1": 3600,
            "4h": 14400, "h4": 14400,
            "1d": 86400, "d1": 86400,
            "1w": 604800, "w1": 604800,
        }
        interval = request.interval.lower() if request.interval else "1m"
        interval_seconds = _INTERVAL_SECONDS_MAP.get(interval)
        if interval_seconds is None:
            return pb.GetHistoryKlinesResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"不支持的时间周期: {request.interval}，支持: 1m/5m/15m/30m/1h/4h/1d/1w",
                time_now=get_current_timestamp(),
            )

        # 优先从 Redis 缓存读取（避免高频请求打爆 MT5）
        cache_key = f"hklines:{request.symbol}:{interval}:{request.from_timestamp}:{request.to_timestamp}"
        if self.redis_cache and self.redis_cache.enabled:
            try:
                cached = self.redis_cache.get(cache_key)
                if cached:
                    logger.debug("GetHistoryKlines cache hit: %s %s", request.symbol, interval)
                    return cached
            except Exception as e:
                logger.debug("GetHistoryKlines cache read error: %s", e)

        # 调用 MT5 获取历史数据（M1 原始数据 + 按目标周期聚合）
        klines = self._get_history_klines_from_mt5(
            request.symbol,
            request.from_timestamp,
            request.to_timestamp,
            interval_seconds,
        )
        
        if klines is None:
            return pb.GetHistoryKlinesResponse(
                ret_code=ERROR_GENERIC,
                ret_msg="获取历史 K 线失败",
                time_now=get_current_timestamp(),
            )
        
        # 转换为 protobuf 格式
        pb_klines = []
        for kline in klines:
            pb_klines.append(pb.GetHistoryKlinesResponse.Kline(
                time=kline['time'],
                open=kline['open'],
                high=kline['high'],
                low=kline['low'],
                close=kline['close'],
                volume=kline['volume'],
                tick_volume=kline.get('tick_volume', 0),
                spread=kline.get('spread', 0),
            ))
        
        logger.debug("GetHistoryKlines: symbol=%s interval=%s from=%d to=%d count=%d",
                    request.symbol, interval, request.from_timestamp, request.to_timestamp, len(pb_klines))
        
        result = pb.GetHistoryKlinesResponse.Result(klines=pb_klines)
        
        response = pb.GetHistoryKlinesResponse(
            ret_code=SUCCESS,
            ret_msg=f"获取成功: {len(pb_klines)} 条历史 K 线",
            time_now=get_current_timestamp(),
            result=result,
        )
        
        # 缓存结果 30 秒 (避免短时间内重复请求打 MT5)
        if self.redis_cache and self.redis_cache.enabled and pb_klines:
            try:
                self.redis_cache.set(cache_key, response, ttl=CacheTTL.HISTORY_KLINES)
            except Exception as e:
                logger.debug("GetHistoryKlines cache write error: %s", e)
        
        return response
    
    def _get_history_klines_from_mt5(self, symbol: str, from_time: int, to_time: int, interval_seconds: int = 60):
        """从 MT5 获取历史 K 线数据
        
        使用连接池获取 M1 K 线数据，然后聚合成目标周期。
        
        包含负缓存机制：对于返回空结果的品种（如 COPPER, HOIL），
        缓存空结果 5 分钟，避免反复占用连接池。
        
        Args:
            symbol: 交易品种
            from_time: 开始时间戳（秒）
            to_time: 结束时间戳（秒）
            interval_seconds: K 线周期（秒），如 60=1分钟, 300=5分钟, 3600=1小时, 86400=1天
            
        Returns:
            List[dict]: K 线列表，每个元素包含 time, open, high, low, close, volume, tick_volume, spread
        """
        try:
            # 时间戳合法性校验（在获取连接之前，避免浪费连接池资源）：
            # 1. 毫秒 → 秒自动转换（客户端可能传毫秒级时间戳）
            # 2. 范围检查：1970-01-01 ~ 2100-01-01
            MIN_TS = 0
            MAX_TS = 4102444800  # 2100-01-01 00:00:00 UTC
            
            if from_time > MAX_TS:
                from_time = from_time // 1000  # 毫秒 → 秒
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
            if to_time - from_time > MAX_KLINE_QUERY_RANGE:
                logger.warning("Kline range %.1f days exceeds cap for symbol=%s, clamping to %d days",
                              (to_time - from_time) / 86400, symbol, MAX_KLINE_QUERY_RANGE // 86400)
                from_time = to_time - MAX_KLINE_QUERY_RANGE

            # 检查负缓存（时间戳归一化之后算 key）：同一窗口最近返回过空结果则跳过 MT5 请求
            empty_key = (symbol, from_time // 86400, to_time // 86400)
            with self._chart_empty_cache_lock:
                expiry = self._chart_empty_cache.get(empty_key)
                if expiry and time.time() < expiry:
                    logger.debug("ChartRequest skipped (negative cache): symbol=%s window=%s, retry in %.0fs",
                                symbol, empty_key[1:], expiry - time.time())
                    return []

            # 使用连接池上下文管理器，自动获取和释放连接
            with self._pool.get_connection(timeout=10) as conn:
                # 将时间戳转换为 datetime 对象
                from_dt = _sdk_utc(from_time)
                to_dt = _sdk_utc(to_time)
                
                logger.debug("ChartRequest: symbol=%s from=%s to=%s", symbol, from_dt, to_dt)
                
                # 调用 ChartRequest 获取 K 线 (带超时保护)
                try:
                    raw_bars = mt5_call_with_timeout(
                        lambda: conn.api.ChartRequest(symbol, from_dt, to_dt),
                        timeout=CHART_REQUEST_TIMEOUT,
                        operation=f"ChartRequest({symbol})"
                    )
                except MT5TimeoutError as e:
                    conn._poisoned = True  # 标记连接为污染状态
                    logger.error("ChartRequest timeout: symbol=%s, %s", symbol, e)
                    return None
                
                if not raw_bars:
                    # 写入负缓存（按窗口），避免短时间内重复请求同一段无数据区间
                    with self._chart_empty_cache_lock:
                        # key 带窗口会随时间累积, 超过阈值时清一次过期项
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
                
                # 转换为标准格式
                m1_klines = []
                for bar in raw_bars:
                    bar_time = getattr(bar, 'datetime', None)
                    if bar_time:
                        if hasattr(bar_time, 'timestamp'):
                            # bar.datetime 是 MT5 服务器本地时间的 naive datetime（UTC+2/+3）
                            # 必须附加时区信息再转 UTC timestamp，否则被当成 UTC → 时间戳偏晚 2/3h
                            ts = int(bar_time.replace(tzinfo=get_mt5_tz()).timestamp())
                        else:
                            # 已经是 Unix 整数秒，直接使用
                            ts = int(bar_time)
                    else:
                        continue
                    
                    m1_klines.append({
                        'time': ts,
                        'open': float(getattr(bar, 'open', 0)),
                        'high': float(getattr(bar, 'high', 0)),
                        'low': float(getattr(bar, 'low', 0)),
                        'close': float(getattr(bar, 'close', 0)),
                        'volume': int(getattr(bar, 'volume', 0)),
                        'tick_volume': int(getattr(bar, 'tick_volume', 0)),
                        'spread': int(getattr(bar, 'spread', 0)),
                    })
                
                # 如果目标周期就是 M1，直接返回
                if interval_seconds == 60:
                    return m1_klines
                
                # 否则聚合成目标周期
                return self._aggregate_klines(m1_klines, interval_seconds)
                
        except TimeoutError as e:
            logger.warning("_get_history_klines_from_mt5 timeout: %s", e)
            return None
        except Exception as e:
            logger.error("_get_history_klines_from_mt5 error: %s", e, exc_info=True)
            return None
    
    def _aggregate_klines(self, m1_klines: list, interval_seconds: int) -> list:
        """将 M1 K 线聚合成更大周期
        
        Args:
            m1_klines: M1 K 线列表
            interval_seconds: 目标周期（秒）
            
        Returns:
            聚合后的 K 线列表
        """
        if not m1_klines:
            return []
        
        # 按目标周期分组（周线带周一对齐偏移）
        align_offset = WEEK_ALIGN_OFFSET_SECONDS if interval_seconds == 604800 else 0
        grouped = {}
        for kline in m1_klines:
            # 对齐到目标周期的开始时间
            aligned_time = ((kline['time'] - align_offset) // interval_seconds) * interval_seconds + align_offset
            
            if aligned_time not in grouped:
                grouped[aligned_time] = {
                    'time': aligned_time,
                    'open': kline['open'],
                    'high': kline['high'],
                    'low': kline['low'],
                    'close': kline['close'],
                    'volume': kline['volume'],
                    'tick_volume': kline['tick_volume'],
                    'spread': kline['spread'],
                }
            else:
                g = grouped[aligned_time]
                g['high'] = max(g['high'], kline['high'])
                g['low'] = min(g['low'], kline['low'])
                g['close'] = kline['close']  # 最后一个 close
                g['volume'] += kline['volume']
                g['tick_volume'] += kline['tick_volume']
                # spread 取最后一个
                g['spread'] = kline['spread']
        
        # 按时间排序返回
        result = sorted(grouped.values(), key=lambda x: x['time'])
        logger.debug("Aggregated %d M1 klines into %d %ds klines", 
                    len(m1_klines), len(result), interval_seconds)
        return result

    def SubscribeQuotes(self, request, context):
        """订阅行情通知（流式响应）
        
        实时推送交易品种的报价数据:
        - Bid/Ask 价格

        注意: 最新成交价/成交量字段当前未填充（_convert_tick_to_quote 未设置，默认为 0）
        """
        stream_id = f"quotes_{','.join(request.symbols)}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to quotes: symbols=%s, stream_id=%s", 
                    request.symbols, stream_id)
        
        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, 
                         f"流式连接数已达上限 {self.MAX_STREAMS}，或订阅已存在")
            return
        
        try:
            yield pb.QuoteNotification(
                timestamp=int(time.time() * 1000),
                quotes=[],
                message="订阅成功",
            )
            
            last_heartbeat = time.time()
            
            # 订阅行情事件
            subscriber_id = None
            if self.pumping_manager and PUMPING_AVAILABLE:
                subscriber_id = self.pumping_manager.dispatcher.subscribe([EventType.TICK])
                # 设置要监控的交易品种
                if hasattr(request, 'symbols') and request.symbols:
                    self.pumping_manager.set_watch_symbols(list(request.symbols))
            
            # 断连由 context.is_active() 检测，gRPC 自动感知客户端断开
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
                    
                    # 发送心跳保活 gRPC stream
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
        """转换 Tick 数据为报价消息"""
        return pb.Quote(
            symbol=tick_data.get('symbol', ''),
            bid=tick_data.get('bid', 0.0),
            ask=tick_data.get('ask', 0.0),
            time=tick_data.get('time', int(time.time())),
        )
