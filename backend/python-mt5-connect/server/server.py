import os
import logging
import signal
import sys

from telemetry import TraceLogFilter

trace_filter = TraceLogFilter()
handler = logging.StreamHandler(sys.stdout)
handler.setLevel(logging.INFO)
handler.addFilter(trace_filter)
formatter = logging.Formatter(
    "%(asctime)s [%(levelname)s] [pod=%(pod)s pid=%(pid)s] [trace_id=%(trace_id)s span_id=%(span_id)s] %(name)s: %(message)s"
)
handler.setFormatter(formatter)

root_logger = logging.getLogger()
root_logger.setLevel(logging.INFO)
root_logger.addHandler(handler)

logger = logging.getLogger(__name__)
logger.info("Logging system initialized with TraceLogFilter")

import grpc
from concurrent import futures
from pb2 import mt5_service_pb2_grpc as rpc
import pb2 as pb
from grpc_reflection.v1alpha import reflection
from grpc_health.v1 import health_pb2_grpc, health_pb2
from grpc_health.v1.health import HealthServicer

from connection_pool import create_pool_from_env, start_metrics_server
from services import (
    TradeService, BalanceService, QueryService, AdminService,
    BatchTradeService, NotificationService, QuotesService,
    MonitoringService, ConfigService, ReportsService
)
from cache import RedisCache
from pumping import PumpingManager
from mq_manager import create_mq_manager_from_env

from telemetry import init_telemetry, configure_trace_logging, TelemetryManager
from auth import AuthInterceptor
from lark_notify import init_notifier, LarkLogHandler, LarkNotifier

HOST = os.environ.get("GRPC_HOST", "0.0.0.0")
PORT = int(os.environ.get("GRPC_PORT", 9001))


_mt5_server = os.environ.get("MT5_ACCESS_SERVER", "localhost")
if ":" in _mt5_server:
    MANAGER_HOST, _port_str = _mt5_server.rsplit(":", 1)
    MANAGER_PORT = int(_port_str)
else:
    MANAGER_HOST = _mt5_server
    MANAGER_PORT = int(os.environ.get("MT5_PORT", 443))
MANAGER_LOGIN = int(os.environ.get("MANAGER_LOGIN") or 0)
MANAGER_PASS = os.environ.get("MANAGER_PASSWORD", "")

ADMIN_LOGIN = int(os.environ.get("ADMIN_LOGIN") or MANAGER_LOGIN)
ADMIN_PASS = os.environ.get("ADMIN_PASSWORD", os.environ.get("MANAGER_PASSWORD", ""))

SERVICE_MODE = os.environ.get("MT5_SERVICE_MODE", "all")

_services = []
admin_service = None
_grpc_server = None
_http_server = None
_trade_bridge = None
_manager_pool = None
_reconciler = None
_redis_cache = None
_pumping_manager = None
_mq_manager = None
_telemetry: TelemetryManager = None
_notifier: LarkNotifier = None


def _shutdown_handler(signum, frame):
    logger.info("Received signal %s, shutting down gracefully...", signum)
    
    if _notifier:
        _notifier.service_stop(f"Signal {signum}")
    
    if _trade_bridge:
        try:
            _trade_bridge.shutdown()
        except Exception as e:
            logger.warning("Failed to stop trade bridge: %s", e)

    if _grpc_server:
        stopped = _grpc_server.stop(grace=10)
    if _http_server:
        server, thread = _http_server
        server.should_exit = True
        thread.join(timeout=12)
    if _grpc_server:
        stopped.wait(timeout=11)
    
    for svc in _services:
        try:
            svc.shutdown()
        except Exception as e:
            logger.warning("Failed to shutdown service: %s", e)
    
    if _pumping_manager:
        try:
            _pumping_manager.stop()
        except Exception as e:
            logger.warning("Failed to stop pumping manager: %s", e)
    
    if _mq_manager:
        try:
            _mq_manager.close()
        except Exception as e:
            logger.warning("Failed to close MQ manager: %s", e)
    
    if _reconciler:
        _reconciler.shutdown()
    if _manager_pool:
        _manager_pool.shutdown()
    
    if _redis_cache:
        _redis_cache.close()
    
    if _telemetry:
        _telemetry.shutdown()
    
    logger.info("Shutdown complete")
    sys.exit(0)


def serve():
    global _reconciler, _grpc_server, _http_server, _trade_bridge, _services, _manager_pool, _redis_cache, _pumping_manager, _telemetry, _notifier, _mq_manager, admin_service
    
    
    configure_trace_logging()
    
    _telemetry = init_telemetry()
    if _telemetry.enabled:
        _telemetry.instrument_grpc_server()
    
    _notifier = init_notifier()
    
    _redis_cache = RedisCache.from_env()
    
    pumping_env = os.environ.get("MT5_PUMPING_ENABLED", "").lower()
    pumping_enabled = pumping_env in ("true", "1", "yes")
    pumping_explicitly_disabled = pumping_env in ("false", "0", "no")
    if not pumping_enabled and not pumping_explicitly_disabled and SERVICE_MODE in ("all",):
        pumping_enabled = True
        logger.info("Auto-enabling PumpingManager for SERVICE_MODE=%s", SERVICE_MODE)
    
    _manager_pool = create_pool_from_env(
        host=MANAGER_HOST,
        port=MANAGER_PORT,
        login=MANAGER_LOGIN,
        password=MANAGER_PASS,
        pump_mode=PumpingManager.PUMP_MODE_SYMBOLS if os.getenv("MT5_POOL_SYNC_SYMBOLS") == "1" else 0,
        pool_name="manager",
        api_type="manager",
    )

    if os.getenv("MT5_JOURNAL_URL"):
        from execution_journal import Reconciler, configured_journal
        _reconciler = Reconciler(_manager_pool, configured_journal())
        _reconciler.thread.start()

    if pumping_enabled:
        try:
            _pumping_manager = PumpingManager.from_env()
            _pumping_manager.set_query_pool(_manager_pool)
            _pumping_manager.start()
            logger.info("PumpingManager started for real-time event streaming")
        except Exception as e:
            logger.error("Failed to start PumpingManager: %s", e)
            _pumping_manager = None
    
    _mq_manager = create_mq_manager_from_env()
    
    if _notifier and _notifier.enabled:
        lark_handler = LarkLogHandler(_notifier)
        logging.getLogger().addHandler(lark_handler)
    
    
    max_workers = int(os.environ.get("GRPC_MAX_WORKERS", 100))
    pump_mode = os.environ.get("MT5_PUMPING_MODE", "orders")
    use_pool = os.environ.get("USE_CONNECTION_POOL", "true").lower() in ("true", "1", "yes")
    
    pool_min = os.environ.get("MT5_POOL_MIN_CONNECTIONS", "10")
    pool_max = os.environ.get("MT5_POOL_MAX_CONNECTIONS", "20")
    
    auth_enabled = os.environ.get("AUTH_ENABLED", "false").lower() in ("true", "1", "yes")
    
    logger.info("=" * 60)
    logger.info("MT5 Manager gRPC Server Starting")
    logger.info("=" * 60)
    logger.info("Configuration:")
    logger.info("  - MT5 Server: %s:%s", MANAGER_HOST, MANAGER_PORT)
    logger.info("  - Manager Login: %s", MANAGER_LOGIN)
    logger.info("  - gRPC Port: %s", PORT)
    logger.info("  - Max Workers: %s", max_workers)
    logger.info("  - Pump Mode: %s", pump_mode)
    logger.info("  - Connection Pool: %s (min=%s, max=%s)", use_pool, pool_min, pool_max)
    logger.info("  - Service Mode: %s", SERVICE_MODE)
    logger.info("  - OpenTelemetry: %s", "enabled" if _telemetry.enabled else "disabled")
    logger.info("  - Auth: %s", "enabled" if auth_enabled else "disabled")
    logger.info("  - Lark Notify: %s", "enabled" if _notifier and _notifier.enabled else "disabled")
    logger.info("  - Redis Cache: %s", "enabled" if _redis_cache and _redis_cache.enabled else "disabled")
    logger.info("  - Pumping (Real-time): %s", "enabled" if _pumping_manager else "disabled")
    logger.info("  - MQ Push: %s", _mq_manager.mq_type.value if _mq_manager else "disabled")
    logger.info("=" * 60)
    
    signal.signal(signal.SIGTERM, _shutdown_handler)
    signal.signal(signal.SIGINT, _shutdown_handler)
    

    interceptors = []
    try:
        from metrics import MetricsInterceptor, bind_stuck_thread_gauge
        interceptors.append(MetricsInterceptor())
        from mt5_timeout import get_stuck_thread_count
        bind_stuck_thread_gauge(get_stuck_thread_count)
    except Exception as e:
        logger.warning("metrics interceptor disabled: %s", e)
    if auth_enabled:
        auth_interceptor = AuthInterceptor.from_env()
        interceptors.append(auth_interceptor)
    
    grpc_options = [
        ('grpc.keepalive_time_ms', 60000),
        ('grpc.keepalive_timeout_ms', 20000),
        ('grpc.http2.max_pings_without_data', 0),
        
        ('grpc.keepalive_permit_without_calls', 1),
        ('grpc.http2.min_time_between_pings_ms', 30000),
        ('grpc.http2.min_ping_interval_without_data_ms', 30000),
        
        ('grpc.max_connection_idle_ms', 300000),
        ('grpc.max_connection_age_ms', 28800000),
        ('grpc.max_connection_age_grace_ms', 30000),
        
        ('grpc.max_send_message_length', 100 * 1024 * 1024),
        ('grpc.max_receive_message_length', 100 * 1024 * 1024),
    ]
    
    _grpc_server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=max_workers),
        interceptors=interceptors,
        options=grpc_options,
    )
    
    logger.info("Starting in %s mode (Separated Services)", SERVICE_MODE.upper())
    
    pump_mode_str = os.environ.get("MT5_PUMPING_MODE", "full")
    pump_mode = PumpingManager.PUMP_MODES.get(pump_mode_str.lower(), PumpingManager.PUMP_MODE_FULL)
    logger.info("Using pump_mode: %s (0x%x)", pump_mode_str, pump_mode)
    
    
    batch_trade_service = None
    notification_service = None
    quotes_service = None
    
    if SERVICE_MODE in ("all", "trade"):
        trade_service = TradeService(
            _manager_pool,
            cache=_redis_cache,
            lanes=int(os.getenv("MT5_TRADE_LANES", "0")),
            pumping=_pumping_manager,
        )
        _services.append(trade_service)
        logger.info("  - TradeService created (%d methods, cache=%s)", 
                    len(TradeService.METHODS),
                    "enabled" if _redis_cache and _redis_cache.enabled else "disabled")

    if SERVICE_MODE in ("all", "balance"):
        balance_service = BalanceService(_manager_pool, cache=_redis_cache)
        _services.append(balance_service)
        logger.info("  - BalanceService created (%d methods, cache=%s)",
                    len(BalanceService.METHODS),
                    "enabled" if _redis_cache and _redis_cache.enabled else "disabled")
    
    if SERVICE_MODE in ("all", "query"):
        query_service = QueryService(
            _manager_pool,
            cache=_redis_cache,
            pumping_manager=_pumping_manager,
        )
        _services.append(query_service)
        logger.info("  - QueryService created (%d methods, cache=%s)", 
                    len(QueryService.METHODS), 
                    "enabled" if _redis_cache and _redis_cache.enabled else "disabled")
    
    if SERVICE_MODE in ("all", "admin"):
        admin_service = AdminService(
            pool=_manager_pool,
            admin_host=MANAGER_HOST,
            admin_port=MANAGER_PORT,
            admin_login=ADMIN_LOGIN,
            admin_password=ADMIN_PASS,
            cache=_redis_cache,
        )
        _services.append(admin_service)
        logger.info("  - AdminService created (%d methods, cache=%s)", 
                    len(AdminService.METHODS), "enabled" if _redis_cache and _redis_cache.enabled else "disabled")
        
    
    if SERVICE_MODE in ("all", "batch_trade"):
        batch_trade_service = BatchTradeService(_manager_pool, cache=_redis_cache)
        _services.append(batch_trade_service)
        logger.info("  - BatchTradeService created (%d methods)", len(BatchTradeService.METHODS))
    
    if SERVICE_MODE in ("all", "notification"):
        notification_service = NotificationService(
            _manager_pool,
            pumping_manager=_pumping_manager,
            mq_manager=_mq_manager,
        )
        _services.append(notification_service)
        logger.info("  - NotificationService created (%d methods, pumping=%s, mq=%s)",
                    len(NotificationService.METHODS),
                    "enabled" if _pumping_manager else "disabled",
                    _mq_manager.mq_type.value if _mq_manager else "disabled")
    
    if SERVICE_MODE in ("all", "quotes"):
        quotes_service = QuotesService(
            _manager_pool,
            pumping_manager=_pumping_manager,
            redis_cache=_redis_cache,
        )
        _services.append(quotes_service)
        logger.info("  - QuotesService created (%d methods, pumping=%s, redis=%s)", 
                    len(QuotesService.METHODS),
                    "enabled" if _pumping_manager else "disabled",
                    "enabled" if _redis_cache and _redis_cache.enabled else "disabled")
    
    if SERVICE_MODE in ("all", "monitoring"):
        monitoring_service = MonitoringService(
            _manager_pool,
            pumping_manager=_pumping_manager,
            notification_service=notification_service if SERVICE_MODE == "all" else None,
            quotes_service=quotes_service if SERVICE_MODE == "all" else None,
            batch_trade_service=batch_trade_service if SERVICE_MODE == "all" else None,
        )
        _services.append(monitoring_service)
        logger.info("  - MonitoringService created (%d methods)", len(MonitoringService.METHODS))
    
    if SERVICE_MODE in ("all", "config"):
        if admin_service is None:
            admin_service = AdminService(
                pool=_manager_pool,
                admin_host=MANAGER_HOST,
                admin_port=MANAGER_PORT,
                admin_login=ADMIN_LOGIN,
                admin_password=ADMIN_PASS,
                cache=_redis_cache,
            )
        config_service = ConfigService(_manager_pool, admin_service=admin_service, cache=_redis_cache)
        _services.append(config_service)
        logger.info("  - ConfigService created (%d methods, admin=enabled, cache=%s)",
                    len(ConfigService.METHODS), "enabled" if _redis_cache and _redis_cache.enabled else "disabled")
    
    if SERVICE_MODE in ("all", "reports"):
        reports_service = ReportsService(_manager_pool, pumping_manager=_pumping_manager)
        _services.append(reports_service)
        logger.info("  - ReportsService created (%d methods)", len(ReportsService.METHODS))
    
    methods_subset_str = os.environ.get("MT5_METHODS_SUBSET", "").strip()
    allowed_methods = None
    if methods_subset_str:
        allowed_methods = set(m.strip() for m in methods_subset_str.split(",") if m.strip())
        for svc in _services:
            original_count = len(svc.METHODS)
            svc.METHODS = [m for m in svc.METHODS if m in allowed_methods]
            if len(svc.METHODS) < original_count:
                logger.info("  - %s methods filtered: %d -> %d (subset: %s)", 
                           svc.__class__.__name__, original_count, len(svc.METHODS),
                           ",".join(svc.METHODS))
    
    if SERVICE_MODE == "all":
        combined_service = _create_combined_service(_services)
        rpc.add_MT5ManagerServicer_to_server(combined_service, _grpc_server)
        logger.info("  - CombinedService registered with %d total methods", 
                    sum(len(s.METHODS) for s in _services))
    elif len(_services) == 1:
        svc = _services[0]
        if methods_subset_str:
            guarded = _create_method_guarded_service(svc)
            rpc.add_MT5ManagerServicer_to_server(guarded, _grpc_server)
            logger.info("  - %s registered (guarded, %d methods)", 
                       svc.__class__.__name__, len(svc.METHODS))
        else:
            rpc.add_MT5ManagerServicer_to_server(svc, _grpc_server)
            logger.info("  - %s registered", svc.__class__.__name__)
    else:
        combined_service = _create_combined_service(_services)
        rpc.add_MT5ManagerServicer_to_server(combined_service, _grpc_server)
        logger.info("  - CombinedService registered with %d services, %d total methods",
                    len(_services), sum(len(s.METHODS) for s in _services))
    
    health = HealthServicer()
    health.set('', health_pb2.HealthCheckResponse.SERVING)
    health_pb2_grpc.add_HealthServicer_to_server(health, _grpc_server)

    metrics_port = int(os.environ.get("PROMETHEUS_METRICS_PORT", 9090))
    if os.environ.get("PROMETHEUS_METRICS_ENABLED", "true").lower() in ("true", "1", "yes"):
        start_metrics_server(metrics_port)
        logger.info("Prometheus metrics available at http://0.0.0.0:%d/metrics", metrics_port)

    SERVICE_NAMES = (
        pb.DESCRIPTOR.services_by_name['MT5Manager'].full_name,
        reflection.SERVICE_NAME
    )
    reflection.enable_server_reflection(SERVICE_NAMES, _grpc_server)
    if not _grpc_server.add_insecure_port(f"{HOST}:{PORT}"):
        raise RuntimeError(f"Cannot bind gRPC server to {HOST}:{PORT}")
    logger.info("MT5 Manager gRPC server listening on %s:%s", HOST, PORT)
    _grpc_server.start()
    
    if _notifier and _notifier.enabled:
        _notifier.service_start()

    http_enabled = os.environ.get("HTTP_ENABLED", "true").lower() in ("true", "1", "yes")
    if http_enabled:
        try:
            from http_server import start_http_server
            _http_server = start_http_server(
                _manager_pool, _redis_cache, _pumping_manager,
                admin_service=admin_service, quotes_service=quotes_service,
                services=_services, subset=allowed_methods,
            )
        except Exception as e:
            logger.error("Failed to start HTTP server: %s", e)

    trade_svc = next((s for s in _services if isinstance(s, TradeService)), None)
    if trade_svc is not None and trade_svc.dispatcher is not None:
        try:
            from trade_bridge import start_trade_bridge

            _trade_bridge = start_trade_bridge(trade_svc.dispatcher)
        except Exception as e:
            logger.error("Failed to start TradeBridgeServer: %s", e)
    
    try:
        _grpc_server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info("Interrupted, shutting down...")
        _shutdown_handler(signal.SIGINT, None)


def _create_method_guarded_service(service):
    allowed = set(service.METHODS)
    
    class MethodGuardedService(rpc.MT5ManagerServicer):
        def __init__(self, inner):
            self._inner = inner
            self._allowed = allowed
            for method_name in self._allowed:
                if hasattr(inner, method_name):
                    setattr(self, method_name, getattr(inner, method_name))
            logger.info("MethodGuardedService: %d methods allowed, %d blocked",
                       len(self._allowed),
                       len([m for m in dir(type(inner)) if not m.startswith('_') and callable(getattr(type(inner), m, None))]) - len(self._allowed))
        
        def shutdown(self):
            if hasattr(self._inner, 'shutdown'):
                self._inner.shutdown()
    
    return MethodGuardedService(service)


def _create_combined_service(services):
    class CombinedMT5Service(rpc.MT5ManagerServicer):
        
        def __init__(self, services):
            self._services = services
            self._method_map = {}
            
            for svc in services:
                for method in svc.METHODS:
                    if hasattr(svc, method):
                        self._method_map[method] = getattr(svc, method)
                        setattr(self, method, getattr(svc, method))
            
            logger.info("CombinedMT5Service created with %d methods", len(self._method_map))
        
        def shutdown(self):
            for svc in self._services:
                try:
                    svc.shutdown()
                except Exception as e:
                    logger.warning("Failed to shutdown service: %s", e)
    
    return CombinedMT5Service(services)


if __name__ == "__main__":
    serve()
