"""Singleflight 请求合并

当多个并发请求查询同一个 login 的相同数据时，只有第一个请求
实际执行 MT5 DLL 调用，后续请求等待并共享第一个请求的结果。

这大幅减少了 MT5 服务器压力和连接池消耗：
- 10 个并发 GetPositions(login=12345) → 只执行 1 次 PositionRequest
- 避免连接池因重复请求耗尽

灵感来自 Go 的 golang.org/x/sync/singleflight

使用方式:
    flight = Singleflight()
    
    def _do_work():
        return api.PositionRequest(login)
    
    result = flight.do(f"position:{login}", _do_work)

环境变量:
    MT5_SINGLEFLIGHT_ENABLED: 是否启用 (默认 true)
    MT5_SINGLEFLIGHT_MAX_WAITERS: 每个 key 最多等待者数量 (默认 50)
"""
import logging
import os
import threading
import time
from typing import Any, Callable, Optional, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar('T')

_ENABLED = os.getenv("MT5_SINGLEFLIGHT_ENABLED", "true").lower() in ("true", "1", "yes")
_MAX_WAITERS = int(os.getenv("MT5_SINGLEFLIGHT_MAX_WAITERS", "50"))


class _Call:
    """一个正在进行中的调用"""
    __slots__ = ('done', 'result', 'error', 'waiters', 'is_executing')
    
    def __init__(self):
        self.done = threading.Event()
        self.result: Any = None
        self.error: Optional[Exception] = None
        self.waiters = 0  # 等待此结果的请求数（含执行者）
        self.is_executing = False  # 是否已有线程在执行


class TooManyWaitersError(Exception):
    """等待同一个 key 的请求过多"""
    pass


class Singleflight:
    """请求合并器
    
    确保对同一个 key 的并发调用只执行一次，其余调用共享结果。
    
    线程安全。
    """
    
    def __init__(self, max_waiters: int = None):
        self._lock = threading.Lock()
        self._calls: dict[str, _Call] = {}
        self._max_waiters = max_waiters or _MAX_WAITERS
        
        # 统计
        self._stats = {
            "total_calls": 0,
            "shared_results": 0,
            "actual_executions": 0,
            "errors": 0,
            "rejected": 0,
        }
        self._last_stats_snapshot = self._stats.copy()
        
        # 启动周期性统计日志
        self._stats_thread = threading.Thread(
            target=self._log_stats_periodically,
            daemon=True,
            name="singleflight-stats-logger",
        )
        self._stats_thread.start()
    
    def _log_stats_periodically(self):
        """每 5 分钟输出 singleflight 统计（增量）"""
        interval = 300  # 5 分钟
        event = threading.Event()
        while not event.wait(interval):
            try:
                with self._lock:
                    current = self._stats.copy()
                    current["in_flight"] = len(self._calls)
                prev = self._last_stats_snapshot
                
                delta_total = current["total_calls"] - prev["total_calls"]
                delta_shared = current["shared_results"] - prev["shared_results"]
                delta_exec = current["actual_executions"] - prev["actual_executions"]
                delta_errors = current["errors"] - prev["errors"]
                delta_rejected = current["rejected"] - prev["rejected"]
                
                # 只在有活动时打 INFO，否则跳过避免刷日志
                if delta_total > 0:
                    dedup_rate = delta_shared / delta_total * 100 if delta_total > 0 else 0
                    logger.info(
                        "[SINGLEFLIGHT-STATS] last 5min: total=%d actual_exec=%d shared=%d dedup_rate=%.1f%% "
                        "errors=%d rejected=%d in_flight=%d",
                        delta_total, delta_exec, delta_shared, dedup_rate,
                        delta_errors, delta_rejected, current["in_flight"]
                    )
                
                self._last_stats_snapshot = current
            except Exception as e:
                logger.warning("Singleflight stats logging error: %s", e)
    
    def do(self, key: str, func: Callable[[], T], timeout: float = 60) -> T:
        """执行或等待共享结果
        
        如果 key 没有正在进行的调用，执行 func 并缓存结果。
        如果 key 已有正在进行的调用，等待并共享其结果。
        
        Args:
            key: 唯一标识（如 "position:12345"）
            func: 要执行的函数
            timeout: 最长等待时间（秒）
            
        Returns:
            func 的返回值
            
        Raises:
            Exception: func 抛出的异常（所有等待者都会收到）
            TooManyWaitersError: 等待者过多
            TimeoutError: 等待超时
        """
        if not _ENABLED:
            return func()
        
        is_executor = False
        
        with self._lock:
            self._stats["total_calls"] += 1
            
            if key in self._calls:
                call = self._calls[key]
                if call.waiters >= self._max_waiters:
                    self._stats["rejected"] += 1
                    raise TooManyWaitersError(
                        f"Too many waiters for key '{key}': {call.waiters}/{self._max_waiters}"
                    )
                call.waiters += 1
                self._stats["shared_results"] += 1
                logger.debug("Singleflight sharing: key=%s waiters=%d", key, call.waiters)
            else:
                # 创建新 call，当前线程是执行者
                call = _Call()
                call.waiters = 1
                call.is_executing = True
                is_executor = True
                self._calls[key] = call
                self._stats["actual_executions"] += 1
        
        if is_executor:
            # 当前线程负责执行
            try:
                result = func()
                call.result = result
            except Exception as e:
                call.error = e
                self._stats["errors"] += 1
            finally:
                call.done.set()
                # 清理 key
                with self._lock:
                    if key in self._calls and self._calls[key] is call:
                        del self._calls[key]
            
            if call.error is not None:
                raise call.error
            return call.result
        
        # 我们是等待者，等待执行者完成
        if not call.done.wait(timeout=timeout):
            logger.warning("Singleflight wait timeout: key=%s timeout=%.1fs", key, timeout)
            raise TimeoutError(f"Singleflight wait timeout for '{key}' after {timeout}s")
        
        if call.error is not None:
            raise call.error
        return call.result
    
    def stats(self) -> dict:
        """获取统计信息"""
        with self._lock:
            stats = self._stats.copy()
            stats["in_flight"] = len(self._calls)
            stats["in_flight_keys"] = list(self._calls.keys())[:10]  # 最多显示 10 个
        return stats
    
    def __repr__(self):
        return f"<Singleflight in_flight={len(self._calls)}>"
