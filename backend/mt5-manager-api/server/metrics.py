"""压测/运行观测基础指标。

与 connection_pool.py 的池指标共用同一个 prometheus registry，
由 server.py 的 start_metrics_server(PROMETHEUS_METRICS_PORT, 默认 9090) 统一暴露 /metrics。

指标清单:
    mt5_grpc_requests_total{method,code}          gRPC 请求数(按方法+状态码)
    mt5_grpc_request_duration_seconds{method}     gRPC 请求时延分布
    mt5_grpc_inflight_requests{method}            进行中的 gRPC 请求数
    mt5_worker_calls_total{method,status}         worker 子进程调用数(ok/error/timeout/broken)
    mt5_worker_call_duration_seconds{method}      worker 调用时延分布
    mt5_worker_kills_total                        worker 被杀次数(卡死/管道断)
    mt5_call_timeouts_total{operation}            mt5_call_with_timeout 超时数
    mt5_stuck_threads                             卡在 MT5 DLL 里的僵尸线程数(实时)

环境变量:
    MT5_SLOW_GRPC_MS: 慢 gRPC 请求日志阈值毫秒 (默认 1000, 0=关闭慢日志)
"""
import logging
import os
import time

import grpc

logger = logging.getLogger(__name__)

try:
    from prometheus_client import Counter, Gauge, Histogram
    METRICS_AVAILABLE = True
except ImportError:
    METRICS_AVAILABLE = False
    logger.warning("prometheus_client not installed, request metrics disabled")

_SLOW_GRPC_MS = int(os.environ.get("MT5_SLOW_GRPC_MS", "1000"))

# MT5 调用普遍偏慢(跨进程+DLL), 桶上限拉到 30s 覆盖 UserAdd/GroupRequestArray 这类长尾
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
    """/mt5.MT5Manager/GetUser -> MT5Manager/GetUser (控制标签基数)"""
    parts = full_method.rsplit("/", 2)
    if len(parts) == 3:
        return f"{parts[1].rsplit('.', 1)[-1]}/{parts[2]}"
    return full_method


def observe_worker_call(method: str, status: str, duration: float) -> None:
    """mt5_worker.WorkerConnection.call 的插桩出口(指标不可用时为 no-op)。"""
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
    """把 mt5_timeout.get_stuck_thread_count 绑定为实时 gauge。"""
    if METRICS_AVAILABLE:
        STUCK_THREADS.set_function(fn)


class MetricsInterceptor(grpc.ServerInterceptor):
    """gRPC 请求级指标 + 慢请求日志。

    unary-unary 全量计时; 流式方法只计请求数(时长对流式无意义)。
    放在拦截器链最外层, 覆盖含鉴权拒绝在内的全部请求。
    """

    def intercept_service(self, continuation, handler_call_details):
        handler = continuation(handler_call_details)
        if handler is None or not METRICS_AVAILABLE:
            return handler
        method = _short_method(handler_call_details.method)

        if handler.unary_unary is not None:
            inner = handler.unary_unary

            def _wrapper(request, context, _inner=inner, _method=method):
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

        # 流式(订阅/事件流): 只记建立次数
        GRPC_REQUESTS.labels(method=method, code="STREAM_OPEN").inc()
        return handler
