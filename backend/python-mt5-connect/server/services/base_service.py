import logging
import threading
import time
from functools import wraps

import MT5Manager as mt5manager
import pb2 as pb

from connection_pool import MT5ConnectionPool
from mt5_utils import ERROR_TIMEOUT, ERROR_GENERIC, get_current_timestamp

logger = logging.getLogger(__name__)


def with_pool_connection(method):
    import inspect

    sig = inspect.signature(method)
    params = list(sig.parameters.keys())
    has_conn_wrapper = "_conn_wrapper" in params or len(params) > 3

    _SLOW_THRESHOLD = 3.0

    @wraps(method)
    def wrapper(self, request, context):
        method_name = method.__name__
        start_time = time.time()
        try:
            with self._pool.get_connection() as conn_wrapper:
                self._thread_local.current_conn = conn_wrapper
                if has_conn_wrapper:
                    result = method(self, request, context, conn_wrapper)
                else:
                    result = method(self, request, context)

                elapsed = time.time() - start_time
                if elapsed >= _SLOW_THRESHOLD:
                    login = getattr(request, "login", "")
                    symbol = getattr(request, "symbol", "")
                    logger.warning(
                        "[SLOW-RPC] %s took %.2fs (threshold=%.1fs) login=%s symbol=%s",
                        method_name,
                        elapsed,
                        _SLOW_THRESHOLD,
                        login,
                        symbol,
                    )
                else:
                    logger.debug("[RPC] %s completed in %.3fs", method_name, elapsed)

                return result
        except TimeoutError as e:
            elapsed = time.time() - start_time
            logger.error("[RPC-TIMEOUT] %s connection pool timeout after %.2fs: %s", method_name, elapsed, e)
            return self._timeout_error_response(method.__name__, str(e))
        except Exception as e:
            elapsed = time.time() - start_time
            logger.exception("[RPC-ERROR] %s exception after %.2fs: %s", method_name, elapsed, e)
            return self._unknown_error_response(method.__name__, str(e))
        finally:
            self._thread_local.current_conn = None

    return wrapper


class BaseService:
    def __init__(self, pool: MT5ConnectionPool):
        self._pool = pool
        self._thread_local = threading.local()

        logger.info("%s initialized with pool: %s", self.__class__.__name__, pool.stats())

    @property
    def api(self) -> mt5manager.ManagerAPI:
        current_conn = getattr(self._thread_local, "current_conn", None)
        if current_conn is None:
            raise RuntimeError("No active connection. Use @with_pool_connection decorator.")
        return current_conn.api

    def _mark_conn_poisoned(self, reason: str = ""):
        current_conn = getattr(self._thread_local, "current_conn", None)
        if current_conn:
            current_conn.mark_poisoned(reason)
        else:
            logger.warning("_mark_conn_poisoned called but no active connection (reason: %s)", reason)

    def _error_response(self, method_name: str, code: int, message: str):
        if method_name not in getattr(self, "METHODS", ()):
            raise NotImplementedError(method_name)
        method = pb.DESCRIPTOR.services_by_name["MT5Manager"].methods_by_name[method_name]
        response = getattr(pb, method.output_type.name)
        return response(ret_code=code, ret_msg=message, time_now=get_current_timestamp())

    def _timeout_error_response(self, method_name: str, error_msg: str):
        return self._error_response(method_name, ERROR_TIMEOUT, "连接池超时或执行超时，请先核对 MT5 状态")

    def _unknown_error_response(self, method_name: str, error_msg: str):
        return self._error_response(method_name, ERROR_GENERIC, "系统异常，请核对 MT5 状态和服务日志")

    def get_pool_stats(self) -> dict:
        return self._pool.stats()

    def shutdown(self):
        logger.info("%s shutdown", self.__class__.__name__)
