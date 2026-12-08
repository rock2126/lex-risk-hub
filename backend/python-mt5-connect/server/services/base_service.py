"""基础服务类

提供所有 MT5 服务的公共功能:
- 连接池管理
- 错误处理
- 日志记录
"""
import logging
import os
import threading
import time
from functools import wraps
from typing import Optional

import MT5Manager as mt5manager
import pb2 as pb

from connection_pool import MT5ConnectionPool
from mt5_utils import (
    SUCCESS, ERROR_INVALID_PARAM, ERROR_USER_NOT_FOUND, ERROR_USER_EXISTS,
    ERROR_INSUFFICIENT_BALANCE, ERROR_TIMEOUT, ERROR_GENERIC,
    get_current_timestamp, get_mt5_error_code, get_mt5_error_message,
    mt5_error
)

logger = logging.getLogger(__name__)


def with_pool_connection(method):
    """装饰器：自动管理连接池连接的获取和释放
    
    使用连接池的上下文管理器，在方法执行前获取连接，执行后自动释放。
    
    支持两种方法签名:
    1. def method(self, request, context) - 通过 self.api 获取连接
    2. def method(self, request, context, _conn_wrapper) - 通过参数获取连接
    
    装饰器会检测方法签名，自动选择调用方式。
    
    日志策略（避免刷屏）:
    - 正常完成: DEBUG（不增加日志量）
    - 慢调用 (>3s): WARNING（需关注）
    - 超时/异常: ERROR（必须关注）
    """
    import inspect
    sig = inspect.signature(method)
    params = list(sig.parameters.keys())
    # 检查是否有 _conn_wrapper 参数
    has_conn_wrapper = '_conn_wrapper' in params or len(params) > 3
    
    # 慢调用阈值（秒）
    _SLOW_THRESHOLD = 3.0
    
    @wraps(method)
    def wrapper(self, request, context):
        method_name = method.__name__
        start_time = time.time()
        try:
            with self._pool.get_connection() as conn_wrapper:
                self._thread_local.current_conn = conn_wrapper
                # 根据方法签名决定调用方式
                if has_conn_wrapper:
                    result = method(self, request, context, conn_wrapper)
                else:
                    result = method(self, request, context)
                
                elapsed = time.time() - start_time
                if elapsed >= _SLOW_THRESHOLD:
                    # 提取关键请求参数用于诊断
                    login = getattr(request, 'login', '')
                    symbol = getattr(request, 'symbol', '')
                    logger.warning("[SLOW-RPC] %s took %.2fs (threshold=%.1fs) login=%s symbol=%s",
                                  method_name, elapsed, _SLOW_THRESHOLD, login, symbol)
                else:
                    logger.debug("[RPC] %s completed in %.3fs", method_name, elapsed)
                
                return result
        except TimeoutError as e:
            elapsed = time.time() - start_time
            logger.error("[RPC-TIMEOUT] %s connection pool timeout after %.2fs: %s", 
                        method_name, elapsed, e)
            # 返回通用错误响应
            return self._timeout_error_response(method.__name__, str(e))
        except Exception as e:
            elapsed = time.time() - start_time
            logger.exception("[RPC-ERROR] %s exception after %.2fs: %s", method_name, elapsed, e)
            return self._unknown_error_response(method.__name__, str(e))
        finally:
            self._thread_local.current_conn = None
    return wrapper


class BaseService:
    """MT5 服务基类

    提供:
    - 连接池管理
    - 辅助方法

    错误码统一从 mt5_utils 导入使用
    """
    
    def __init__(self, pool: MT5ConnectionPool):
        """初始化服务
        
        Args:
            pool: MT5 连接池实例
        """
        self._pool = pool
        # 使用 thread-local 存储当前线程的连接，解决并发竞争问题
        self._thread_local = threading.local()
        
        logger.info("%s initialized with pool: %s", 
                   self.__class__.__name__, pool.stats())
    
    @property
    def api(self) -> mt5manager.ManagerAPI:
        """获取当前连接的 API 对象
        
        必须在 @with_pool_connection 装饰的方法内调用
        """
        current_conn = getattr(self._thread_local, 'current_conn', None)
        if current_conn is None:
            raise RuntimeError("No active connection. Use @with_pool_connection decorator.")
        return current_conn.api
    
    def _mark_conn_poisoned(self, reason: str = ""):
        """标记当前线程的连接为已污染
        
        当服务方法内部捕获 MT5TimeoutError 后调用此方法，
        确保连接在归还时被销毁而非复用。
        
        这解决了一个关键问题：服务方法内部 catch MT5TimeoutError 
        并返回错误响应时，异常不会传播到 get_connection() 的 except 块，
        导致 poisoned 连接被归还到池中继续使用。
        
        Args:
            reason: 污染原因，用于日志
        """
        current_conn = getattr(self._thread_local, 'current_conn', None)
        if current_conn:
            current_conn.mark_poisoned(reason)
        else:
            logger.warning("_mark_conn_poisoned called but no active connection (reason: %s)", reason)
    
    def _timeout_error_response(self, method_name: str, error_msg: str):
        """生成超时错误响应（子类可重写）"""
        raise NotImplementedError("Subclass must implement _timeout_error_response")
    
    def _unknown_error_response(self, method_name: str, error_msg: str):
        """生成未知错误响应（子类可重写）"""
        raise NotImplementedError("Subclass must implement _unknown_error_response")
    
    def get_pool_stats(self) -> dict:
        """获取连接池统计信息"""
        return self._pool.stats()
    
    def shutdown(self):
        """关闭服务
        
        注意：连接池通常由多个服务共享，不在这里关闭
        """
        logger.info("%s shutdown", self.__class__.__name__)
