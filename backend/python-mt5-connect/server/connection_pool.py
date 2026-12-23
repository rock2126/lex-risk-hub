import logging
import os
import random
import threading
import time
from queue import LifoQueue, Empty
from contextlib import contextmanager
from typing import Optional, Generator

from mt5_worker import (
    WorkerConnection, RemoteAPI,
    set_current_worker_conn, clear_current_worker_conn, install_last_error_shim,
)

install_last_error_shim()

try:
    from prometheus_client import Counter, Gauge, Histogram, Info
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False

logger = logging.getLogger(__name__)


class _MetricsSingleton:
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def init(self):
        if self._initialized or not PROMETHEUS_AVAILABLE:
            return
        
        labels = ["pool"]
        
        self.connections_total = Gauge(
            "mt5_pool_connections_total", "Total connections in pool", labels)
        self.connections_available = Gauge(
            "mt5_pool_connections_available", "Available connections", labels)
        self.connections_min = Gauge(
            "mt5_pool_connections_min", "Min connections configured", labels)
        self.connections_max = Gauge(
            "mt5_pool_connections_max", "Max connections configured", labels)
        self.connections_created = Counter(
            "mt5_pool_connections_created_total", "Connections created", labels)
        self.connections_closed = Counter(
            "mt5_pool_connections_closed_total", "Connections closed", labels)
        self.acquire_total = Counter(
            "mt5_pool_acquire_total", "Acquire attempts", labels)
        self.acquire_timeout = Counter(
            "mt5_pool_acquire_timeout_total", "Acquire timeouts", labels)
        self.acquire_duration = Histogram(
            "mt5_pool_acquire_duration_seconds", "Acquire duration", labels,
            buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
        self.health_check_total = Counter(
            "mt5_pool_health_check_total", "Health checks", labels)
        self.health_check_failures = Counter(
            "mt5_pool_health_check_failures_total", "Health check failures", labels)
        self.connection_create_duration = Histogram(
            "mt5_pool_connection_create_duration_seconds", "Connection create duration", labels,
            buckets=(0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60))
        self.pool_info = Info("mt5_pool", "Pool information")
        
        self._initialized = True
        logger.info("Prometheus metrics initialized (singleton)")


_metrics = _MetricsSingleton()


class PoolMetrics:
    
    def __init__(self, pool_name: str = "default"):
        self.pool_name = pool_name
        self.enabled = PROMETHEUS_AVAILABLE and os.environ.get(
            "MT5_POOL_METRICS_ENABLED", "true").lower() in ("true", "1", "yes")
        
        if self.enabled:
            _metrics.init()
            logger.info("Metrics enabled for pool: %s", pool_name)
    
    def _label(self):
        return {"pool": self.pool_name}
    
    def set_pool_info(self, host: str, pump_mode: int):
        if self.enabled and hasattr(_metrics, 'pool_info'):
            _metrics.pool_info.info({"pool": self.pool_name, "host": host, "pump_mode": str(pump_mode)})
    
    def update_connection_counts(self, total: int, available: int, min_conn: int, max_conn: int):
        if not self.enabled:
            return
        m = _metrics
        if hasattr(m, 'connections_total'):
            m.connections_total.labels(**self._label()).set(total)
            m.connections_available.labels(**self._label()).set(available)
            m.connections_min.labels(**self._label()).set(min_conn)
            m.connections_max.labels(**self._label()).set(max_conn)
    
    def inc_connections_created(self):
        if self.enabled and hasattr(_metrics, 'connections_created'):
            _metrics.connections_created.labels(**self._label()).inc()
    
    def inc_connections_closed(self):
        if self.enabled and hasattr(_metrics, 'connections_closed'):
            _metrics.connections_closed.labels(**self._label()).inc()
    
    def inc_acquire(self):
        if self.enabled and hasattr(_metrics, 'acquire_total'):
            _metrics.acquire_total.labels(**self._label()).inc()
    
    def inc_acquire_timeout(self):
        if self.enabled and hasattr(_metrics, 'acquire_timeout'):
            _metrics.acquire_timeout.labels(**self._label()).inc()
    
    def observe_acquire_duration(self, duration: float):
        if self.enabled and hasattr(_metrics, 'acquire_duration'):
            _metrics.acquire_duration.labels(**self._label()).observe(duration)
    
    def observe_connection_create_duration(self, duration: float):
        if self.enabled and hasattr(_metrics, 'connection_create_duration'):
            _metrics.connection_create_duration.labels(**self._label()).observe(duration)
    
    def inc_health_check(self):
        if self.enabled and hasattr(_metrics, 'health_check_total'):
            _metrics.health_check_total.labels(**self._label()).inc()
    
    def inc_health_check_failure(self):
        if self.enabled and hasattr(_metrics, 'health_check_failures'):
            _metrics.health_check_failures.labels(**self._label()).inc()


class MT5Connection:

    HEALTH_CHECK_TIMEOUT = 5.0

    def __init__(self, worker_conn: WorkerConnection, pool: 'MT5ConnectionPool'):
        self._worker_conn = worker_conn
        self.api = RemoteAPI(worker_conn)
        self.pool = pool
        self.created_at = time.time()
        self.last_used_at = time.time()
        self.use_count = 0
        self._lock = threading.Lock()
        self._poisoned = False

    def mark_poisoned(self, reason: str = ""):
        self._poisoned = True
        logger.warning("Connection marked as poisoned: %s %s", self, reason)

    def is_healthy(self) -> bool:
        if not self._worker_conn.is_alive():
            return False
        try:
            self._worker_conn.call("UserTotal", timeout=self.HEALTH_CHECK_TIMEOUT)
            return True
        except Exception as e:
            logger.warning("Connection health check failed: %s", e)
            return False
    
    def is_expired(self, max_age: float) -> bool:
        return (time.time() - self.created_at) > max_age
    
    def is_idle_too_long(self, max_idle: float) -> bool:
        return (time.time() - self.last_used_at) > max_idle
    
    def touch(self):
        self.last_used_at = time.time()
        self.use_count += 1
    
    def __repr__(self) -> str:
        age = time.time() - self.created_at
        idle = time.time() - self.last_used_at
        return f"<MT5Connection age={age:.1f}s idle={idle:.1f}s uses={self.use_count}>"


class MT5ConnectionPool:
    
    def __init__(
        self,
        host: str,
        port: int,
        login: int,
        password: str,
        pump_mode: int = 0,
        timeout_ms: int = 120000,
        min_connections: int = 10,
        max_connections: int = 20,
        max_connection_age: float = 3600,
        max_idle_time: float = 300,
        health_check_interval: float = 30,
        acquire_timeout: float = 30.0,
        pool_name: str = "default",
        api_type: str = "manager",
    ):
        self.host = host
        self.port = port
        self.login = login
        self.password = password
        self.pump_mode = pump_mode
        self.timeout_ms = timeout_ms
        self.min_connections = min_connections
        self.max_connections = max_connections
        self.max_connection_age = max_connection_age
        self.max_idle_time = max_idle_time
        self.health_check_interval = health_check_interval
        self.acquire_timeout = acquire_timeout
        self.pool_name = pool_name
        self.api_type = api_type
        
        self._pool: LifoQueue[MT5Connection] = LifoQueue()
        self._all_connections: list[MT5Connection] = []
        self._lock = threading.Lock()
        self._connection_count = 0
        self._shutdown = False
        
        self._stats = {
            "connections_created": 0,
            "connections_closed": 0,
            "acquire_count": 0,
            "acquire_timeout_count": 0,
            "health_check_failures": 0,
            "waiting_count": 0,
        }
        self._stats_lock = threading.Lock()
        
        self._metrics = PoolMetrics(pool_name)
        self._metrics.set_pool_info(host, pump_mode)
        self._metrics.update_connection_counts(0, 0, min_connections, max_connections)
        
        self._health_check_thread: Optional[threading.Thread] = None
        
        self._initialize_pool()
        
        self._start_health_check()
        
        logger.info(
            "MT5ConnectionPool initialized: host=%s min=%d max=%d pump_mode=%s",
            host, min_connections, max_connections, pump_mode
        )
    
    def _create_connection(self) -> MT5Connection:
        start_time = time.time()
        server_address = f"{self.host}:{self.port}"
        logger.debug(
            "Creating %s worker connection to %s with pump_mode=%s",
            self.api_type.upper(), server_address, self.pump_mode,
        )

        worker_conn = WorkerConnection(
            host=self.host,
            port=self.port,
            login=self.login,
            password=self.password,
            pump_mode=self.pump_mode,
            timeout_ms=self.timeout_ms,
            api_type=self.api_type,
        )

        elapsed = time.time() - start_time
        conn = MT5Connection(worker_conn, self)

        with self._stats_lock:
            self._stats["connections_created"] += 1

        self._metrics.inc_connections_created()
        self._metrics.observe_connection_create_duration(elapsed)

        logger.info(
            "Created new %s connection (worker pid=%s) in %.3fs (total: %d)",
            self.api_type.upper(),
            worker_conn._process.pid if worker_conn._process else None,
            elapsed,
            self._connection_count + 1
        )
        return conn
    
    def _initialize_pool(self):
        requested = int(os.getenv("MT5_POOL_WARM_CONNECTIONS", str(self.min_connections)))
        target = max(self.min_connections, min(requested, self.max_connections))
        logger.info("Initializing connection pool with %d connections", target)

        from concurrent.futures import ThreadPoolExecutor, as_completed

        parallelism = max(1, min(target, int(os.getenv("MT5_POOL_STARTUP_PARALLELISM", "4"))))
        with ThreadPoolExecutor(max_workers=parallelism, thread_name_prefix="mt5-init") as executor:
            futures = [executor.submit(self._create_connection) for _ in range(target)]
            for future in as_completed(futures):
                try:
                    conn = future.result()
                except Exception as exc:
                    logger.warning("Initial MT5 connection failed: %s", exc)
                    continue
                with self._lock:
                    self._all_connections.append(conn)
                    self._connection_count += 1
                self._pool.put(conn)
                logger.info("Created initial connection %d/%d", self._connection_count, target)

        self._update_metrics()
        
        if self._connection_count == 0:
            logger.warning(
                "Connection pool initialized with 0 connections! "
                "Will create connections on demand."
            )
        else:
            logger.info(
                "Connection pool initialized with %d/%d connections", 
                self._connection_count, target
            )
    
    def _start_health_check(self):
        self._health_check_thread = threading.Thread(
            target=self._health_check_loop,
            daemon=True,
            name="MT5PoolHealthCheck"
        )
        self._health_check_thread.start()
        logger.debug("Health check thread started")
    
    @contextmanager
    def get_connection(self, timeout: Optional[float] = None) -> Generator[MT5Connection, None, None]:
        if timeout is None:
            timeout = self.acquire_timeout
            
        conn = None
        _poisoned = False
        try:
            conn = self.acquire(timeout)
            yield conn
        except Exception as e:
            from mt5_timeout import MT5TimeoutError
            if isinstance(e, MT5TimeoutError):
                _poisoned = True
                logger.warning(
                    "Connection poisoned by MT5 timeout (%s), will destroy instead of release",
                    e.operation
                )
            raise
        finally:
            if conn:
                if _poisoned or conn._poisoned:
                    logger.info("Destroying poisoned connection after MT5 timeout: %s (local=%s, conn=%s)", 
                               conn, _poisoned, conn._poisoned)
                    self._close_connection(conn)
                else:
                    self.release(conn)
    
    def acquire(self, timeout: Optional[float] = None) -> MT5Connection:
        if self._shutdown:
            raise RuntimeError("Connection pool is shutdown")
        
        if timeout is None:
            timeout = self.acquire_timeout
            
        start_time = time.time()
        
        with self._stats_lock:
            self._stats["acquire_count"] += 1
            self._stats["waiting_count"] += 1
        
        self._metrics.inc_acquire()
        
        while True:
            elapsed = time.time() - start_time
            remaining = timeout - elapsed
            
            if remaining <= 0:
                with self._stats_lock:
                    self._stats["acquire_timeout_count"] += 1
                    self._stats["waiting_count"] -= 1
                self._metrics.inc_acquire_timeout()
                raise TimeoutError(
                    f"Failed to acquire connection within {timeout}s "
                    f"(pool: {self._connection_count}/{self.max_connections})"
                )
            
            try:
                conn = self._pool.get(timeout=min(1.0, remaining))
                conn.touch()
                
                waiting = self._stats.get("waiting_count", 0)
                if conn.is_expired(self.max_connection_age) and waiting <= 1:
                    logger.info("Connection expired (age=%.0fs), closing", 
                               time.time() - conn.created_at)
                    self._close_connection(conn)
                    continue
                elif conn.is_expired(self.max_connection_age):
                    logger.debug("Connection expired but reusing due to pool pressure (waiting=%d)", waiting)
                
                if not conn.is_healthy():
                    logger.warning("Connection unhealthy, closing")
                    with self._stats_lock:
                        self._stats["health_check_failures"] += 1
                    self._metrics.inc_health_check_failure()
                    self._close_connection(conn)
                    continue
                
                acquire_duration = time.time() - start_time
                self._metrics.observe_acquire_duration(acquire_duration)
                self._update_metrics()
                
                logger.debug("Acquired connection: %s", conn)
                with self._stats_lock:
                    self._stats["waiting_count"] -= 1
                set_current_worker_conn(conn._worker_conn)
                return conn

            except Empty:
                with self._lock:
                    pool_size = self._pool.qsize()
                    logger.info(
                        "Pool empty, trying to create new connection "
                        "(current=%d, max=%d, pool_queue=%d)",
                        self._connection_count, self.max_connections, pool_size
                    )
                    if self._connection_count < self.max_connections:
                        try:
                            conn = self._create_connection()
                            self._all_connections.append(conn)
                            self._connection_count += 1
                            conn.touch()
                            
                            acquire_duration = time.time() - start_time
                            self._metrics.observe_acquire_duration(acquire_duration)
                            self._update_metrics()
                            
                            logger.info("Created and acquired new connection: %s (total=%d)",
                                       conn, self._connection_count)
                            with self._stats_lock:
                                self._stats["waiting_count"] -= 1
                            set_current_worker_conn(conn._worker_conn)
                            return conn
                        except Exception as e:
                            logger.error("Failed to create new connection: %s", e)
                            time.sleep(random.uniform(0.8, 1.6))
                    else:
                        logger.warning("Max connections reached (%d), waiting for release...", 
                                    self.max_connections)
                
                continue
    
    def release(self, conn: MT5Connection):
        clear_current_worker_conn()

        if self._shutdown:
            self._close_connection(conn)
            return

        if conn not in self._all_connections:
            logger.warning("Releasing unknown connection, ignoring")
            return

        if conn._poisoned or not conn._worker_conn.is_alive():
            logger.warning("Discarding an unhealthy worker: %s", conn)
            self._close_connection(conn)
            return

        self._pool.put(conn)
        self._update_metrics()
        logger.debug("Released connection: %s", conn)

    def _close_connection(self, conn: MT5Connection):
        clear_current_worker_conn()
        try:
            conn._worker_conn.close()
        except Exception as e:
            logger.warning("Error closing worker connection: %s", e)

        with self._lock:
            if conn in self._all_connections:
                self._all_connections.remove(conn)
            self._connection_count = max(0, self._connection_count - 1)
        
        with self._stats_lock:
            self._stats["connections_closed"] += 1
        
        self._metrics.inc_connections_closed()
        self._update_metrics()
        
        logger.debug("Closed connection (remaining: %d)", self._connection_count)
    
    def _health_check_loop(self):
        logger.info("Health check loop started (interval=%ds)", 
                    self.health_check_interval)
        
        stats_counter = 0
        STATS_LOG_EVERY_N = max(1, 300 // max(1, self.health_check_interval))
        
        while not self._shutdown:
            time.sleep(self.health_check_interval * random.uniform(0.8, 1.2))
            
            if self._shutdown:
                break
            
            try:
                self._perform_health_check()
                
                stats_counter += 1
                if stats_counter % STATS_LOG_EVERY_N == 0:
                    pool_stats = self.stats()
                    logger.info(
                        "[POOL-STATS] %s: total=%d available=%d max=%d "
                        "acquired=%d timeouts=%d created=%d closed=%d poisoned=%d",
                        self.pool_name,
                        pool_stats.get("total_connections", 0),
                        pool_stats.get("available_connections", 0),
                        pool_stats.get("max_connections", 0),
                        pool_stats.get("acquire_count", 0),
                        pool_stats.get("acquire_timeout_count", 0),
                        pool_stats.get("connections_created", 0),
                        pool_stats.get("connections_closed", 0),
                        pool_stats.get("connections_poisoned", 0),
                    )
            except Exception as e:
                logger.error("Health check error: %s", e)
    
    def _perform_health_check(self):
        try:
            from mt5_timeout import get_stuck_thread_count
            stuck = get_stuck_thread_count()
            if stuck > 10:
                logger.critical(
                    "Pool[%s] health check: %d MT5 API threads stuck in DLL calls! "
                    "MT5 server may be unresponsive. pool=%d/%d available=%d",
                    self.pool_name, stuck, self._connection_count, 
                    self.max_connections, self._pool.qsize()
                )
            elif stuck > 0:
                logger.warning(
                    "Pool[%s] health check: %d MT5 API threads stuck in DLL calls",
                    self.pool_name, stuck
                )
        except ImportError:
            pass
        
        to_close = []
        
        temp_connections = []
        
        while True:
            try:
                conn = self._pool.get_nowait()
                temp_connections.append(conn)
            except Empty:
                break
        
        in_use_count = self._connection_count - len(temp_connections)
        high_utilization = (
            self._connection_count > 0 and 
            in_use_count >= self._connection_count * 0.7
        )
        if high_utilization:
            logger.info(
                "Health check: high utilization detected (in_use=%d, idle=%d, total=%d/%d), "
                "skipping expiration to avoid pool starvation",
                in_use_count, len(temp_connections), self._connection_count, self.max_connections
            )
        
        for conn in temp_connections:
            should_close = False
            
            if conn._poisoned:
                logger.warning("Health check: closing poisoned connection %s", conn)
                should_close = True
            elif conn.is_expired(self.max_connection_age):
                if high_utilization:
                    logger.debug("Connection expired but skipping due to high utilization")
                else:
                    logger.debug("Connection expired, marking for closure")
                    should_close = True
            elif conn.is_idle_too_long(self.max_idle_time):
                if self._connection_count > self.min_connections:
                    logger.debug("Connection idle too long, marking for closure")
                    should_close = True
            
            if should_close:
                to_close.append(conn)
            else:
                self._pool.put(conn)
        
        for conn in to_close:
            self._close_connection(conn)
        
        connections_needed = self.min_connections - self._connection_count
        if connections_needed > 0:
            logger.info("Replenishing %d connections", connections_needed)
            failed_count = 0
            for i in range(connections_needed):
                try:
                    conn = self._create_connection()
                    with self._lock:
                        self._all_connections.append(conn)
                        self._connection_count += 1
                    self._pool.put(conn)
                except Exception as e:
                    failed_count += 1
                    logger.warning("Failed to replenish connection %d: %s", i + 1, e)
                    if failed_count >= 3:
                        logger.error(
                            "Too many consecutive failures (%d), stopping replenishment. "
                            "Last error: %s. server=%s:%s login=%s",
                            failed_count, e, self.host, self.port, self.login
                        )
                        break
                    time.sleep(random.uniform(0.8, 1.6))
        
        self._metrics.inc_health_check()
        self._update_metrics()
        
        if to_close:
            logger.info(
                "Health check: closed=%d (poisoned=%d), current=%d/%d, available=%d",
                len(to_close), 
                sum(1 for c in to_close if c._poisoned),
                self._connection_count, self.max_connections,
                self._pool.qsize()
            )
    
    def _update_metrics(self):
        self._metrics.update_connection_counts(
            total=self._connection_count,
            available=self._pool.qsize(),
            min_conn=self.min_connections,
            max_conn=self.max_connections
        )
    
    def shutdown(self):
        logger.info("Shutting down connection pool...")
        self._shutdown = True
        
        if self._health_check_thread and self._health_check_thread.is_alive():
            self._health_check_thread.join(timeout=5)
        
        closed_count = 0
        with self._lock:
            for conn in self._all_connections:
                try:
                    conn._worker_conn.close()
                    closed_count += 1
                except Exception as e:
                    logger.warning("Error closing connection: %s", e)
            self._all_connections.clear()
            self._connection_count = 0
        
        while True:
            try:
                self._pool.get_nowait()
            except Empty:
                break
        
        logger.info("Connection pool shutdown complete (closed %d connections)", 
                    closed_count)
    
    def stats(self) -> dict:
        with self._stats_lock:
            stats = self._stats.copy()
        
        stats.update({
            "total_connections": self._connection_count,
            "available_connections": self._pool.qsize(),
            "min_connections": self.min_connections,
            "max_connections": self.max_connections,
            "shutdown": self._shutdown,
        })
        return stats
    
    def __repr__(self) -> str:
        return (
            f"<MT5ConnectionPool host={self.host} "
            f"connections={self._connection_count}/{self.max_connections} "
            f"available={self._pool.qsize()}>"
        )
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.shutdown()
        return False


def create_pool_from_env(
    host: str,
    port: int,
    login: int,
    password: str,
    pump_mode: int = 0,
    timeout_ms: int = 120000,
    pool_name: str = "default",
    api_type: str = "manager",
) -> MT5ConnectionPool:
    min_connections = int(os.environ.get("MT5_POOL_MIN_CONNECTIONS", 10))
    max_connections = int(os.environ.get("MT5_POOL_MAX_CONNECTIONS", 20))
    max_connection_age = float(os.environ.get("MT5_POOL_MAX_AGE", 3600))
    max_idle_time = float(os.environ.get("MT5_POOL_MAX_IDLE", 300))
    health_check_interval = float(os.environ.get("MT5_POOL_HEALTH_CHECK_INTERVAL", 30))
    acquire_timeout = float(os.environ.get("MT5_POOL_ACQUIRE_TIMEOUT", 30))
    
    logger.info("Creating %s pool from env: host=%s:%s login=%s min=%d max=%d acquire_timeout=%.1fs",
                api_type.upper(), host, port, login, min_connections, max_connections, acquire_timeout)
    
    return MT5ConnectionPool(
        host=host,
        port=port,
        login=login,
        password=password,
        pump_mode=pump_mode,
        timeout_ms=timeout_ms,
        min_connections=min_connections,
        max_connections=max_connections,
        max_connection_age=max_connection_age,
        max_idle_time=max_idle_time,
        health_check_interval=health_check_interval,
        acquire_timeout=acquire_timeout,
        pool_name=pool_name,
        api_type=api_type,
    )


def start_metrics_server(port: int = 9090):
    if not PROMETHEUS_AVAILABLE:
        logger.warning("prometheus_client not installed, metrics server not started")
        return
    
    from prometheus_client import start_http_server
    start_http_server(port)
    logger.info("Prometheus metrics server started on port %d", port)
