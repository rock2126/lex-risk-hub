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
    __slots__ = ('done', 'result', 'error', 'waiters', 'is_executing')
    
    def __init__(self):
        self.done = threading.Event()
        self.result: Any = None
        self.error: Optional[Exception] = None
        self.waiters = 0
        self.is_executing = False


class TooManyWaitersError(Exception):
    pass


class Singleflight:
    
    def __init__(self, max_waiters: int = None):
        self._lock = threading.Lock()
        self._calls: dict[str, _Call] = {}
        self._max_waiters = max_waiters or _MAX_WAITERS
        
        self._stats = {
            "total_calls": 0,
            "shared_results": 0,
            "actual_executions": 0,
            "errors": 0,
            "rejected": 0,
        }
        self._last_stats_snapshot = self._stats.copy()
        
        self._stats_thread = threading.Thread(
            target=self._log_stats_periodically,
            daemon=True,
            name="singleflight-stats-logger",
        )
        self._stats_thread.start()
    
    def _log_stats_periodically(self):
        interval = 300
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
                call = _Call()
                call.waiters = 1
                call.is_executing = True
                is_executor = True
                self._calls[key] = call
                self._stats["actual_executions"] += 1
        
        if is_executor:
            try:
                result = func()
                call.result = result
            except Exception as e:
                call.error = e
                self._stats["errors"] += 1
            finally:
                call.done.set()
                with self._lock:
                    if key in self._calls and self._calls[key] is call:
                        del self._calls[key]
            
            if call.error is not None:
                raise call.error
            return call.result
        
        if not call.done.wait(timeout=timeout):
            logger.warning("Singleflight wait timeout: key=%s timeout=%.1fs", key, timeout)
            raise TimeoutError(f"Singleflight wait timeout for '{key}' after {timeout}s")
        
        if call.error is not None:
            raise call.error
        return call.result
    
    def stats(self) -> dict:
        with self._lock:
            stats = self._stats.copy()
            stats["in_flight"] = len(self._calls)
            stats["in_flight_keys"] = list(self._calls.keys())[:10]
        return stats
    
    def __repr__(self):
        return f"<Singleflight in_flight={len(self._calls)}>"
