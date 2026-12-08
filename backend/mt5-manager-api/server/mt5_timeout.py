"""MT5 API 调用超时保护

MT5 DLL 调用本身没有超时机制，当 MT5 服务器无响应时会导致线程永久阻塞。
本模块提供超时保护机制，防止单个卡住的 API 调用影响整个服务——但这个
"另起线程 + Event.wait" 机制对"原生 DLL 调用卡住且不释放 GIL"的场景无效，
此时会拖死整个进程；这种情况需要 mt5_worker.py 的子进程隔离方案兜底。

设计原则:
- 每次 API 调用创建独立的 daemon 线程（不使用 ThreadPoolExecutor）
- 超时后调用方立即返回，daemon 线程留在 DLL 内不影响新请求
- 使用 _stuck_thread_count 追踪卡死线程数量，触发报警
- 集成 Singleflight: 相同 key 的并发请求合并为一次 DLL 调用

为什么不用 ThreadPoolExecutor:
- DLL 调用超时后 worker 线程永久阻塞，无法释放
- max_workers 耗尽后所有新提交的任务排队，造成全局死锁
- 独立 daemon 线程超时后自然被进程退出回收，不阻塞其他调用

使用方式:
    from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
    
    result = mt5_call_with_timeout(
        lambda: api.DealerBalance(login, amount, action, comment),
        timeout=30,
        operation="DealerBalance"
    )
    
    # 带 Singleflight:
    result = mt5_call_with_timeout(
        lambda: api.PositionRequest(login),
        timeout=30,
        operation="PositionRequest",
        singleflight_key=f"position:{login}"
    )
"""
import logging
import os
import threading
import time
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, Optional, TypeVar

logger = logging.getLogger(__name__)

# 默认 API 调用超时（秒）
DEFAULT_MT5_API_TIMEOUT = float(os.getenv("MT5_API_CALL_TIMEOUT", "10"))

# 追踪卡在 DLL 调用里的僵尸线程数量
_stuck_thread_count = 0
_stuck_thread_lock = threading.Lock()
# 卡死线程数超过此阈值时，每次超时都打 CRITICAL 日志
_STUCK_THREAD_WARN_THRESHOLD = int(os.getenv("MT5_STUCK_THREAD_WARN", "20"))


def get_stuck_thread_count() -> int:
    """获取当前卡在 DLL 调用里的僵尸线程数量"""
    return _stuck_thread_count


class MT5TimeoutError(TimeoutError):
    """MT5 API 调用超时异常
    
    Attributes:
        operation: 超时的操作名称
        timeout: 超时时间（秒）
        elapsed: 实际等待时间（秒）
    """
    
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
    """执行 MT5 API 调用并设置超时保护
    
    使用独立 daemon 线程执行 DLL 调用:
    - 正常完成: 线程结束，返回结果
    - 超时: 调用方立即返回 MT5TimeoutError，daemon 线程留在 DLL 里
    - 异常: 线程结束，异常传回调用方
    
    可选集成:
    - singleflight_key: 请求合并 key，相同 key 的并发请求共享结果
    
    daemon 线程不占用任何线程池 slot，超时不会导致全局资源耗尽。
    
    Args:
        func: 要执行的函数（通常是 lambda 包装的 API 调用）
        timeout: 超时时间（秒），None 使用默认值
        operation: 操作名称，用于日志和错误消息
        singleflight_key: Singleflight key (如 "position:12345")，None 不合并
        **kwargs: 兼容旧调用（忽略 circuit_breaker 等已废弃参数）
        
    Returns:
        API 调用的返回值
        
    Raises:
        MT5TimeoutError: 调用超时
        Exception: API 调用本身的异常
    """
    global _stuck_thread_count
    
    if timeout is None:
        timeout = DEFAULT_MT5_API_TIMEOUT
    
    # ---- Singleflight 合并 ----
    if singleflight_key:
        global _singleflight
        if _singleflight is not None:
            result = _singleflight.do(
                singleflight_key,
                lambda: _mt5_call_raw(func, timeout, operation),
                timeout=timeout + 5  # 等待时间略长于实际超时
            )
            return result
    
    # ---- 直接调用 ----
    return _mt5_call_raw(func, timeout, operation)


def _mt5_call_raw(
    func: Callable[[], T],
    timeout: float,
    operation: str,
) -> T:
    """实际执行 MT5 DLL 调用（内部方法）"""
    global _stuck_thread_count
    
    result_holder = [None]   # [0] = return value
    error_holder = [None]    # [0] = exception
    done_event = threading.Event()

    # 把"当前线程从连接池取出的 worker 连接"传给这个新起的 daemon 线程。
    # mt5_worker.install_last_error_shim() 靠一个 threading.local() 记录这个
    # 关联来转发 mt5manager.LastError()——func() 内部如果直接调用
    # mt5manager.LastError()（例如 Deposit/Withdraw 在 DealerBalance 返回
    # False 后立即取错误详情），发生在这个新线程里，不会自动继承调用方线程的
    # thread-local，得手动传一份过去。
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
            # 如果线程曾被标记为 stuck（调用方已超时返回），现在它终于完成了
            # 通过检查 elapsed > timeout 来判断
    
    start_time = time.time()
    
    worker_thread = threading.Thread(
        target=_worker,
        name=f"MT5Call-{operation}",
        daemon=True,  # 进程退出时自动回收
    )
    worker_thread.start()
    
    # 等待完成或超时
    completed = done_event.wait(timeout=timeout)
    elapsed = time.time() - start_time
    
    if completed:
        # 正常完成
        if error_holder[0] is not None:
            raise error_holder[0]
        
        if elapsed > timeout * 0.5:
            logger.warning("[MT5-SLOW] %s took %.2fs (threshold=%.1fs)", 
                          operation, elapsed, timeout)
        else:
            logger.debug("[MT5-OK] %s completed in %.3fs", operation, elapsed)
        
        return result_holder[0]
    else:
        # 超时 — daemon 线程仍卡在 DLL 调用里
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
        
        # 启动一个小线程等待 worker 结束后更新计数器
        def _reaper():
            global _stuck_thread_count
            worker_thread.join(timeout=300)  # 最多等 5 分钟
            with _stuck_thread_lock:
                _stuck_thread_count = max(0, _stuck_thread_count - 1)
            if worker_thread.is_alive():
                logger.warning("[MT5-ZOMBIE] %s thread still alive after 300s reaper wait", operation)
            else:
                logger.info("[MT5-RECOVERED] %s thread finally completed after timeout", operation)
        
        reaper = threading.Thread(target=_reaper, name=f"MT5Reaper-{operation}", daemon=True)
        reaper.start()

        try:  # 压测观测: 超时计数(指标不可用时静默)
            from metrics import observe_mt5_timeout
            observe_mt5_timeout(operation)
        except Exception:
            pass
        raise MT5TimeoutError(operation, timeout, elapsed)


def with_mt5_timeout(timeout: float = None, operation: str = None):
    """装饰器：为方法中的 MT5 API 调用添加超时保护
    
    注意：这个装饰器会包装整个方法，不是单个 API 调用。
    如果方法内有多个 API 调用，建议使用 mt5_call_with_timeout 单独包装。
    
    Args:
        timeout: 超时时间（秒）
        operation: 操作名称，默认使用方法名
        
    Example:
        @with_mt5_timeout(timeout=30)
        def my_method(self, request, context):
            return self.api.SomeCall()
    """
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
    """上下文管理器：记录 API 调用耗时并在超时时发出警告
    
    注意：这个上下文管理器不能真正中断 DLL 调用，只是记录时间。
    如果需要真正的超时中断，请使用 mt5_call_with_timeout。
    
    Args:
        timeout: 预期超时阈值（秒），超过会记录警告
        operation: 操作名称
        
    Example:
        with mt5_timeout_context(30, "DealerBalance"):
            result = api.DealerBalance(...)
    """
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
    """服务关闭时调用（兼容旧接口）
    
    新的 daemon 线程模式不需要显式清理——进程退出时自动回收。
    保留此函数供 server.py 等调用方兼容。
    """
    stuck = get_stuck_thread_count()
    if stuck > 0:
        logger.warning("Shutdown: %d MT5 API threads still stuck in DLL calls, "
                       "they will be killed on process exit", stuck)
    else:
        logger.info("Shutdown: no stuck MT5 API threads, clean exit")


# ============== 全局 Singleflight 实例 ==============
try:
    from mt5_singleflight import Singleflight
    _singleflight = Singleflight()
    logger.info("Singleflight initialized for MT5 API call deduplication")
except ImportError:
    _singleflight = None
    logger.info("mt5_singleflight not available, singleflight disabled")
