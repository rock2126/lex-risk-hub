import logging
import os
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
    from opentelemetry.sdk.resources import Resource, SERVICE_NAME
    from opentelemetry.trace import Status, StatusCode, Span
    from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
    from opentelemetry.propagate import set_global_textmap
    
    try:
        from opentelemetry.instrumentation.grpc import (
            GrpcInstrumentorServer,
            GrpcInstrumentorClient,
        )
        GRPC_INSTRUMENTATION_AVAILABLE = True
    except ImportError:
        GRPC_INSTRUMENTATION_AVAILABLE = False
        logger.warning("opentelemetry-instrumentation-grpc not available")
    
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
    
    def __init__(
        self,
        service_name: str = "python-mt5-connect",
        enabled: bool = True,
        otlp_endpoint: Optional[str] = None,
        traces_exporter: str = "none",
        console_export: bool = False,
    ):
        self.service_name = service_name
        self.enabled = enabled and OTEL_AVAILABLE
        self._tracer: Optional[trace.Tracer] = None
        self._provider: Optional[TracerProvider] = None
        
        if not self.enabled:
            logger.info("OpenTelemetry disabled")
            return
        
        resource = Resource.create({
            SERVICE_NAME: service_name,
            "service.version": os.environ.get("SERVICE_VERSION", "1.0.0"),
            "deployment.environment": os.environ.get("DEPLOYMENT_ENV", "development"),
        })
        
        self._provider = TracerProvider(resource=resource)
        
        if traces_exporter == "otlp" and OTLP_AVAILABLE and otlp_endpoint:
            exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
            self._provider.add_span_processor(BatchSpanProcessor(exporter))
            logger.info("OTLP exporter configured: %s", otlp_endpoint)
        
        if console_export:
            self._provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
            logger.info("Console exporter enabled")
        
        trace.set_tracer_provider(self._provider)
        
        set_global_textmap(TraceContextTextMapPropagator())
        
        self._tracer = trace.get_tracer(service_name)
        
        logger.info("OpenTelemetry initialized: service=%s", service_name)
    
    @classmethod
    def from_env(cls) -> "TelemetryManager":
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
        if not self.enabled or not GRPC_INSTRUMENTATION_AVAILABLE:
            return
        
        try:
            GrpcInstrumentorServer().instrument()
            logger.info("gRPC server instrumentation enabled")
        except Exception as e:
            logger.warning("Failed to instrument gRPC server: %s", e)
    
    def instrument_grpc_client(self):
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
        if not self.enabled:
            return ""
        
        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx.is_valid:
            return format(ctx.trace_id, '032x')
        return ""
    
    def current_span_id(self) -> str:
        if not self.enabled:
            return ""
        
        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx.is_valid:
            return format(ctx.span_id, '016x')
        return ""
    
    def add_event(self, name: str, attributes: Optional[Dict[str, Any]] = None):
        if not self.enabled:
            return
        
        span = trace.get_current_span()
        span.add_event(name, attributes or {})
    
    def set_attribute(self, key: str, value: Any):
        if not self.enabled:
            return
        
        span = trace.get_current_span()
        span.set_attribute(key, value)
    
    def record_exception(self, exception: Exception):
        if not self.enabled:
            return
        
        span = trace.get_current_span()
        span.record_exception(exception)
        span.set_status(Status(StatusCode.ERROR, str(exception)))
    
    def shutdown(self):
        if self._provider:
            self._provider.shutdown()
            logger.info("OpenTelemetry shutdown")


def traced(
    name: Optional[str] = None,
    attributes: Optional[Dict[str, Any]] = None,
    record_args: bool = False,
):
    def decorator(func: Callable) -> Callable:
        span_name = name or func.__name__
        
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not OTEL_AVAILABLE:
                return func(*args, **kwargs)
            
            tracer = trace.get_tracer(__name__)
            span_attrs = dict(attributes or {})
            
            if record_args and len(args) > 1:
                request = args[1]
                if hasattr(request, "login"):
                    span_attrs["mt5.login"] = request.login
                if hasattr(request, "symbol"):
                    span_attrs["mt5.symbol"] = request.symbol
            
            with tracer.start_as_current_span(span_name, attributes=span_attrs) as span:
                try:
                    result = func(*args, **kwargs)
                    
                    if hasattr(result, "ret_code"):
                        span.set_attribute("mt5.ret_code", result.ret_code)
                    
                    return result
                except Exception as e:
                    span.record_exception(e)
                    span.set_status(Status(StatusCode.ERROR, str(e)))
                    raise
        
        return wrapper
    return decorator


class TraceLogFilter(logging.Filter):
    
    def filter(self, record):
        if not hasattr(record, 'trace_id'):
            record.trace_id = ""
        if not hasattr(record, 'span_id'):
            record.span_id = ""

        record.pod = os.environ.get("HOSTNAME", "unknown")
        record.pid = os.getpid()

        if OTEL_AVAILABLE:
            span = trace.get_current_span()
            ctx = span.get_span_context()
            if ctx.is_valid:
                record.trace_id = format(ctx.trace_id, '032x')
                record.span_id = format(ctx.span_id, '016x')

        return True


def configure_trace_logging():
    root_logger = logging.getLogger()

    has_trace_filter = any(isinstance(f, TraceLogFilter) for f in root_logger.filters) or any(
        isinstance(f, TraceLogFilter)
        for handler in root_logger.handlers
        for f in handler.filters
    )

    if not has_trace_filter:
        root_logger.addFilter(TraceLogFilter())
        logger.info("TraceLogFilter added to root logger")
    
    log_format = (
        "%(asctime)s [%(levelname)s] "
        "[pod=%(pod)s pid=%(pid)s] "
        "[trace_id=%(trace_id)s span_id=%(span_id)s] "
        "%(name)s: %(message)s"
    )
    
    for handler in root_logger.handlers:
        handler.setFormatter(logging.Formatter(log_format))
    
    logger.info("Trace logging configured")


_telemetry: Optional[TelemetryManager] = None


def get_telemetry() -> Optional[TelemetryManager]:
    return _telemetry


def init_telemetry() -> TelemetryManager:
    global _telemetry
    if _telemetry is None:
        _telemetry = TelemetryManager.from_env()
    return _telemetry
