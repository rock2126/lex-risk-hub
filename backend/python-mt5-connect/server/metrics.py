import logging
import os
import threading
import time

import grpc

logger = logging.getLogger(__name__)

_request_count_lock = threading.Lock()
_request_count_total = 0


def record_request() -> None:
    global _request_count_total
    with _request_count_lock:
        _request_count_total += 1


def get_request_count() -> int:
    with _request_count_lock:
        return _request_count_total

try:
    from prometheus_client import Counter, Gauge, Histogram
    METRICS_AVAILABLE = True
except ImportError:
    METRICS_AVAILABLE = False
    logger.warning("prometheus_client not installed, request metrics disabled")

_SLOW_GRPC_MS = int(os.environ.get("MT5_SLOW_GRPC_MS", "1000"))

_DURATION_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30)

if METRICS_AVAILABLE:
    GRPC_REQUESTS = Counter(
        "mt5_grpc_requests_total", "gRPC requests by method and status code",
        ["method", "code"])
    GRPC_DURATION = Histogram(
        "mt5_grpc_request_duration_seconds", "gRPC request duration",
        ["method"], buckets=_DURATION_BUCKETS)
    GRPC_INFLIGHT = Gauge(
        "mt5_grpc_inflight_requests", "In-flight gRPC requests", ["method"])
    WORKER_CALLS = Counter(
        "mt5_worker_calls_total", "MT5 worker subprocess calls by status",
        ["method", "status"])
    WORKER_CALL_DURATION = Histogram(
        "mt5_worker_call_duration_seconds", "MT5 worker call duration",
        ["method"], buckets=_DURATION_BUCKETS)
    WORKER_KILLS = Counter(
        "mt5_worker_kills_total", "MT5 workers killed (hung/broken pipe)")
    MT5_TIMEOUTS = Counter(
        "mt5_call_timeouts_total", "mt5_call_with_timeout timeouts", ["operation"])
    STUCK_THREADS = Gauge(
        "mt5_stuck_threads", "Threads stuck inside MT5 DLL calls")


def _short_method(full_method: str) -> str:
    parts = full_method.rsplit("/", 2)
    if len(parts) == 3:
        return f"{parts[1].rsplit('.', 1)[-1]}/{parts[2]}"
    return full_method


def observe_worker_call(method: str, status: str, duration: float) -> None:
    if not METRICS_AVAILABLE:
        return
    WORKER_CALLS.labels(method=method, status=status).inc()
    WORKER_CALL_DURATION.labels(method=method).observe(duration)


def observe_worker_kill() -> None:
    if METRICS_AVAILABLE:
        WORKER_KILLS.inc()


def observe_mt5_timeout(operation: str) -> None:
    if METRICS_AVAILABLE:
        MT5_TIMEOUTS.labels(operation=operation).inc()


def bind_stuck_thread_gauge(fn) -> None:
    if METRICS_AVAILABLE:
        STUCK_THREADS.set_function(fn)


class MetricsInterceptor(grpc.ServerInterceptor):

    def intercept_service(self, continuation, handler_call_details):
        handler = continuation(handler_call_details)
        if handler is None or not METRICS_AVAILABLE:
            return handler
        method = _short_method(handler_call_details.method)

        if handler.unary_unary is not None:
            inner = handler.unary_unary

            def _wrapper(request, context, _inner=inner, _method=method):
                record_request()
                GRPC_INFLIGHT.labels(method=_method).inc()
                start = time.monotonic()
                code = "OK"
                try:
                    response = _inner(request, context)
                    ctx_code = context.code()
                    if ctx_code is not None:
                        code = ctx_code.name
                    return response
                except BaseException as exc:
                    ctx_code = context.code()
                    code = ctx_code.name if ctx_code is not None else type(exc).__name__
                    raise
                finally:
                    duration = time.monotonic() - start
                    GRPC_INFLIGHT.labels(method=_method).dec()
                    GRPC_REQUESTS.labels(method=_method, code=code).inc()
                    GRPC_DURATION.labels(method=_method).observe(duration)
                    if _SLOW_GRPC_MS > 0 and duration * 1000 >= _SLOW_GRPC_MS:
                        logger.warning(
                            "[SLOW-GRPC] method=%s duration_ms=%.0f code=%s",
                            _method, duration * 1000, code)

            return grpc.unary_unary_rpc_method_handler(
                _wrapper,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer)

        GRPC_REQUESTS.labels(method=method, code="STREAM_OPEN").inc()
        return handler
