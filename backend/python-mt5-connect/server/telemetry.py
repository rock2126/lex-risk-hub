"""OpenTelemetry 链路追踪

集成 OpenTelemetry 到 gRPC 服务，提供：
1. 自动 gRPC 请求追踪
2. 自定义 Span 创建
3. TraceId/SpanId 注入日志
4. Prometheus 指标导出

环境变量:
    OTEL_ENABLED: 是否启用 (default: true)
    OTEL_SERVICE_NAME: 服务名称 (default: python-mt5-connect)
    OTEL_EXPORTER_OTLP_ENDPOINT: OTLP 导出端点 (可选)
    OTEL_TRACES_EXPORTER: 追踪导出器 (default: none, 可选: otlp, jaeger)
    OTEL_METRICS_EXPORTER: 指标导出器 (default: prometheus)
"""
import logging
import os
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

# 尝试导入 OpenTelemetry
try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
    from opentelemetry.sdk.resources import Resource, SERVICE_NAME
    from opentelemetry.trace import Status, StatusCode, Span
    from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
    from opentelemetry.propagate import set_global_textmap
    
    # gRPC 集成
    try:
        from opentelemetry.instrumentation.grpc import (
            GrpcInstrumentorServer,
            GrpcInstrumentorClient,
        )
        GRPC_INSTRUMENTATION_AVAILABLE = True
    except ImportError:
        GRPC_INSTRUMENTATION_AVAILABLE = False
        logger.warning("opentelemetry-instrumentation-grpc not available")
    
    # OTLP 导出器
    try:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        OTLP_AVAILABLE = True
    except ImportError:
        OTLP_AVAILABLE = False
    
    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False
    GRPC_INSTRUMENTATION_AVAILABLE = False
    OTLP_AVAILABLE = False
    logger.warning("OpenTelemetry not available, tracing disabled")


class TelemetryManager:
    """OpenTelemetry 管理器"""
    
    def __init__(
        self,
        service_name: str = "python-mt5-connect",
        enabled: bool = True,
        otlp_endpoint: Optional[str] = None,
        traces_exporter: str = "none",
        console_export: bool = False,
    ):
        """初始化追踪
        
        Args:
            service_name: 服务名称
            enabled: 是否启用
            otlp_endpoint: OTLP 导出端点
            traces_exporter: 追踪导出器类型
            console_export: 是否输出到控制台（调试用）
        """
        self.service_name = service_name
        self.enabled = enabled and OTEL_AVAILABLE
        self._tracer: Optional[trace.Tracer] = None
        self._provider: Optional[TracerProvider] = None
        
        if not self.enabled:
            logger.info("OpenTelemetry disabled")
            return
        
        # 创建资源
        resource = Resource.create({
            SERVICE_NAME: service_name,
            "service.version": os.environ.get("SERVICE_VERSION", "1.0.0"),
            "deployment.environment": os.environ.get("DEPLOYMENT_ENV", "development"),
        })
        
        # 创建 TracerProvider
        self._provider = TracerProvider(resource=resource)
        
        # 添加导出器
        if traces_exporter == "otlp" and OTLP_AVAILABLE and otlp_endpoint:
            exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
            self._provider.add_span_processor(BatchSpanProcessor(exporter))
            logger.info("OTLP exporter configured: %s", otlp_endpoint)
        
        if console_export:
            self._provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
            logger.info("Console exporter enabled")
        
        # 设置全局 Provider
        trace.set_tracer_provider(self._provider)
        
        # 设置传播器
        set_global_textmap(TraceContextTextMapPropagator())
        
        # 获取 Tracer
        self._tracer = trace.get_tracer(service_name)
        
        logger.info("OpenTelemetry initialized: service=%s", service_name)
    
    @classmethod
    def from_env(cls) -> "TelemetryManager":
        """从环境变量创建"""
        return cls(
            service_name=os.environ.get("OTEL_SERVICE_NAME", "python-mt5-connect"),
            enabled=os.environ.get("OTEL_ENABLED", "true").lower() in ("true", "1", "yes"),
            otlp_endpoint=os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"),
            traces_exporter=os.environ.get("OTEL_TRACES_EXPORTER", "none"),
            console_export=os.environ.get("OTEL_CONSOLE_EXPORT", "false").lower() in ("true", "1"),
        )
    
    @property
    def tracer(self) -> Optional[trace.Tracer]:
        return self._tracer
    
    def instrument_grpc_server(self):
        """自动装配 gRPC 服务端"""
        if not self.enabled or not GRPC_INSTRUMENTATION_AVAILABLE:
            return
        
        try:
            GrpcInstrumentorServer().instrument()
            logger.info("gRPC server instrumentation enabled")
        except Exception as e:
            logger.warning("Failed to instrument gRPC server: %s", e)
    
    def instrument_grpc_client(self):
        """自动装配 gRPC 客户端"""
        if not self.enabled or not GRPC_INSTRUMENTATION_AVAILABLE:
            return
        
        try:
            GrpcInstrumentorClient().instrument()
            logger.info("gRPC client instrumentation enabled")
        except Exception as e:
            logger.warning("Failed to instrument gRPC client: %s", e)
    
    @contextmanager
    def start_span(
        self, 
        name: str, 
        attributes: Optional[Dict[str, Any]] = None,
        kind: trace.SpanKind = trace.SpanKind.INTERNAL,
    ):
        """创建 Span 上下文管理器
        
        使用示例:
            with telemetry.start_span("process_order", {"order_id": 123}):
                # 业务逻辑
                pass
        """
        if not self.enabled or not self._tracer:
            yield None
            return
        
        with self._tracer.start_as_current_span(
            name, 
            kind=kind,
            attributes=attributes or {},
        ) as span:
            yield span
    
    def current_trace_id(self) -> str:
        """获取当前 TraceId"""
        if not self.enabled:
            return ""
        
        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx.is_valid:
            return format(ctx.trace_id, '032x')
        return ""
    
    def current_span_id(self) -> str:
        """获取当前 SpanId"""
        if not self.enabled:
            return ""
        
        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx.is_valid:
            return format(ctx.span_id, '016x')
        return ""
    
    def add_event(self, name: str, attributes: Optional[Dict[str, Any]] = None):
        """添加事件到当前 Span"""
        if not self.enabled:
            return
        
        span = trace.get_current_span()
        span.add_event(name, attributes or {})
    
    def set_attribute(self, key: str, value: Any):
        """设置当前 Span 属性"""
        if not self.enabled:
            return
        
        span = trace.get_current_span()
        span.set_attribute(key, value)
    
    def record_exception(self, exception: Exception):
        """记录异常"""
        if not self.enabled:
            return
        
        span = trace.get_current_span()
        span.record_exception(exception)
        span.set_status(Status(StatusCode.ERROR, str(exception)))
    
    def shutdown(self):
        """关闭追踪"""
        if self._provider:
            self._provider.shutdown()
            logger.info("OpenTelemetry shutdown")


def traced(
    name: Optional[str] = None,
    attributes: Optional[Dict[str, Any]] = None,
    record_args: bool = False,
):
    """追踪装饰器
    
    使用示例:
        @traced(name="send_order", attributes={"component": "trade"})
        def SendOrder(self, request, context):
            pass
    """
    def decorator(func: Callable) -> Callable:
        span_name = name or func.__name__
        
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not OTEL_AVAILABLE:
                return func(*args, **kwargs)
            
            tracer = trace.get_tracer(__name__)
            span_attrs = dict(attributes or {})
            
            if record_args and len(args) > 1:
                # 记录 gRPC request 参数
                request = args[1]
                if hasattr(request, "login"):
                    span_attrs["mt5.login"] = request.login
                if hasattr(request, "symbol"):
                    span_attrs["mt5.symbol"] = request.symbol
            
            with tracer.start_as_current_span(span_name, attributes=span_attrs) as span:
                try:
                    result = func(*args, **kwargs)
                    
                    # 记录响应码
                    if hasattr(result, "ret_code"):
                        span.set_attribute("mt5.ret_code", result.ret_code)
                    
                    return result
                except Exception as e:
                    span.record_exception(e)
                    span.set_status(Status(StatusCode.ERROR, str(e)))
                    raise
        
        return wrapper
    return decorator


# ============== 日志集成 ==============

class TraceLogFilter(logging.Filter):
    """日志过滤器：注入 TraceId/SpanId"""
    
    def filter(self, record):
        # 先确保字段存在（避免格式化错误）
        if not hasattr(record, 'trace_id'):
            record.trace_id = ""
        if not hasattr(record, 'span_id'):
            record.span_id = ""

        # 进程标识：k8s 下 HOSTNAME 默认就是 pod name，同 pod 内再用 pid 区分线程/进程
        record.pod = os.environ.get("HOSTNAME", "unknown")
        record.pid = os.getpid()

        # 如果 OpenTelemetry 可用，尝试获取 trace 信息
        if OTEL_AVAILABLE:
            span = trace.get_current_span()
            ctx = span.get_span_context()
            if ctx.is_valid:
                record.trace_id = format(ctx.trace_id, '032x')
                record.span_id = format(ctx.span_id, '016x')

        return True


def configure_trace_logging():
    """配置日志格式包含 TraceId

    幂等检测同时覆盖 root_logger.filters 和它所有 handler 的 filters——
    server.py 是把 TraceLogFilter 加到 StreamHandler 的 filter 列表
    （handler.addFilter）而不是 root_logger.filters，只查 root_logger.filters
    会检测不到 server.py 已做的配置，从而重复添加一个 no-op 的 TraceLogFilter。
    """
    root_logger = logging.getLogger()

    # 检查是否已经添加了 TraceLogFilter（root_logger 自身 + 所有 handler）
    has_trace_filter = any(isinstance(f, TraceLogFilter) for f in root_logger.filters) or any(
        isinstance(f, TraceLogFilter)
        for handler in root_logger.handlers
        for f in handler.filters
    )

    if not has_trace_filter:
        # 添加过滤器（这样后续的日志都有 trace_id 和 span_id）
        root_logger.addFilter(TraceLogFilter())
        logger.info("TraceLogFilter added to root logger")
    
    log_format = (
        "%(asctime)s [%(levelname)s] "
        "[pod=%(pod)s pid=%(pid)s] "
        "[trace_id=%(trace_id)s span_id=%(span_id)s] "
        "%(name)s: %(message)s"
    )
    
    # 更新格式
    for handler in root_logger.handlers:
        handler.setFormatter(logging.Formatter(log_format))
    
    logger.info("Trace logging configured")


# 全局实例
_telemetry: Optional[TelemetryManager] = None


def get_telemetry() -> Optional[TelemetryManager]:
    """获取全局 TelemetryManager"""
    return _telemetry


def init_telemetry() -> TelemetryManager:
    """初始化全局 TelemetryManager"""
    global _telemetry
    if _telemetry is None:
        _telemetry = TelemetryManager.from_env()
    return _telemetry
