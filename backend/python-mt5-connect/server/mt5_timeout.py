import logging
import os
import threading
import time
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, Optional, TypeVar

logger = logging.getLogger(__name__)

DEFAULT_MT5_API_TIMEOUT = float(os.getenv("MT5_API_CALL_TIMEOUT", "10"))

_stuck_thread_count = 0
_stuck_thread_lock = threading.Lock()
_STUCK_THREAD_WARN_THRESHOLD = int(os.getenv("MT5_STUCK_THREAD_WARN", "20"))


def get_stuck_thread_count() -> int:
    return _stuck_thread_count


class MT5TimeoutError(TimeoutError):
    
    def __init__(self, operation: str, timeout: float, elapsed: float = None):
        self.operation = operation
        self.timeout = timeout
        self.elapsed = elapsed or timeout
        message = f"MT5 API call '{operation}' timed out after {self.elapsed:.1f}s (limit={timeout}s)"
        super().__init__(message)


T = TypeVar('T')


def mt5_call_with_timeout(
    func: Callable[[], T],
    timeout: float = None,
    operation: str = "MT5 API call",
    singleflight_key: str = None,
    **kwargs,
) -> T:
    global _stuck_thread_count
    
    if timeout is None:
        timeout = DEFAULT_MT5_API_TIMEOUT
    
    if singleflight_key:
        global _singleflight
        if _singleflight is not None:
            result = _singleflight.do(
                singleflight_key,
                lambda: _mt5_call_raw(func, timeout, operation),
                timeout=timeout + 5
            )
            return result
    
    return _mt5_call_raw(func, timeout, operation)


def _mt5_call_raw(
    func: Callable[[], T],
    timeout: float,
    operation: str,
) -> T:
    global _stuck_thread_count
    
    result_holder = [None]
    error_holder = [None]
    done_event = threading.Event()

    try:
        from mt5_worker import _current_worker_conn as _worker_conn_tls
        _inherited_conn = getattr(_worker_conn_tls, 'conn', None)
    except ImportError:
        _worker_conn_tls = None
        _inherited_conn = None

    def _worker():
        global _stuck_thread_count
        if _worker_conn_tls is not None:
            _worker_conn_tls.conn = _inherited_conn
        try:
            result_holder[0] = func()
        except Exception as e:
            error_holder[0] = e
        finally:
            done_event.set()
    
    start_time = time.time()
    
    worker_thread = threading.Thread(
        target=_worker,
        name=f"MT5Call-{operation}",
        daemon=True,
    )
    worker_thread.start()
    
    completed = done_event.wait(timeout=timeout)
    elapsed = time.time() - start_time
    
    if completed:
        if error_holder[0] is not None:
            raise error_holder[0]
        
        if elapsed > timeout * 0.5:
            logger.warning("[MT5-SLOW] %s took %.2fs (threshold=%.1fs)", 
                          operation, elapsed, timeout)
        else:
            logger.debug("[MT5-OK] %s completed in %.3fs", operation, elapsed)
        
        return result_holder[0]
    else:
        with _stuck_thread_lock:
            _stuck_thread_count += 1
            current_stuck = _stuck_thread_count
        
        if current_stuck >= _STUCK_THREAD_WARN_THRESHOLD:
            logger.critical(
                "[MT5-TIMEOUT] %s timed out after %.1fs (limit=%.1fs). "
                "CRITICAL: %d threads stuck in DLL calls! MT5 server may be unresponsive.",
                operation, elapsed, timeout, current_stuck
            )
        else:
            logger.error(
                "[MT5-TIMEOUT] %s timed out after %.1fs (limit=%.1fs), stuck_threads=%d",
                operation, elapsed, timeout, current_stuck
            )
        
        def _reaper():
            global _stuck_thread_count
            worker_thread.join(timeout=300)
            with _stuck_thread_lock:
                _stuck_thread_count = max(0, _stuck_thread_count - 1)
            if worker_thread.is_alive():
                logger.warning("[MT5-ZOMBIE] %s thread still alive after 300s reaper wait", operation)
            else:
                logger.info("[MT5-RECOVERED] %s thread finally completed after timeout", operation)
        
        reaper = threading.Thread(target=_reaper, name=f"MT5Reaper-{operation}", daemon=True)
        reaper.start()

        try:
            from metrics import observe_mt5_timeout
            observe_mt5_timeout(operation)
        except Exception:
            pass
        raise MT5TimeoutError(operation, timeout, elapsed)


def with_mt5_timeout(timeout: float = None, operation: str = None):
    def decorator(method):
        @wraps(method)
        def wrapper(*args, **kwargs):
            op_name = operation or method.__name__
            return mt5_call_with_timeout(
                lambda: method(*args, **kwargs),
                timeout=timeout,
                operation=op_name
            )
        return wrapper
    return decorator


@contextmanager
def mt5_timeout_context(timeout: float = None, operation: str = "MT5 API call"):
    if timeout is None:
        timeout = DEFAULT_MT5_API_TIMEOUT
        
    start_time = time.time()
    try:
        yield
    finally:
        elapsed = time.time() - start_time
        if elapsed > timeout:
            logger.error("[MT5-SLOW] %s took %.2fs (exceeded %.1fs threshold!)", 
                        operation, elapsed, timeout)
        elif elapsed > timeout * 0.5:
            logger.warning("[MT5-SLOW] %s took %.2fs (threshold=%.1fs)", 
                          operation, elapsed, timeout)


def shutdown_executor():
    stuck = get_stuck_thread_count()
    if stuck > 0:
        logger.warning("Shutdown: %d MT5 API threads still stuck in DLL calls, "
                       "they will be killed on process exit", stuck)
    else:
        logger.info("Shutdown: no stuck MT5 API threads, clean exit")


try:
    from mt5_singleflight import Singleflight
    _singleflight = Singleflight()
    logger.info("Singleflight initialized for MT5 API call deduplication")
except ImportError:
    _singleflight = None
    logger.info("mt5_singleflight not available, singleflight disabled")
