"""MT5 Manager API 连接池

支持:
- ManagerAPI 和 AdminAPI 两种连接类型
- 连接复用
- 健康检查
- 自动重连
- 最大连接数限制
- 空闲连接回收
- Prometheus 监控指标

环境变量:
- MT5_POOL_MIN_CONNECTIONS: 最小连接数 (默认 10)
- MT5_POOL_MAX_CONNECTIONS: 最大连接数 (默认 20)
- MT5_POOL_MAX_AGE: 连接最大存活时间秒 (默认 3600)
- MT5_POOL_MAX_IDLE: 连接最大空闲时间秒 (默认 300)
- MT5_POOL_HEALTH_CHECK_INTERVAL: 健康检查间隔秒 (默认 30)
- MT5_POOL_METRICS_ENABLED: 是否启用 Prometheus 指标 (默认 true)
"""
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

# Prometheus 指标（可选）
try:
    from prometheus_client import Counter, Gauge, Histogram, Info
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False

logger = logging.getLogger(__name__)


# ============== Prometheus 指标定义 ==============

class _MetricsSingleton:
    """Prometheus 指标单例 - 避免重复注册"""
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
        """初始化指标（只执行一次）"""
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


# 全局单例
_metrics = _MetricsSingleton()


class PoolMetrics:
    """连接池指标代理 - 通过 pool_name 标签区分不同池"""
    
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
    """MT5 连接包装器

    每条连接对应一个独立的 worker 子进程（server/mt5_worker.py），持有真正
    的 MT5Manager.ManagerAPI/AdminAPI 实例。self.api 是一个 RemoteAPI 透明
    代理，把 api.SomeMethod(args) 转发成对 worker 子进程的一次 IPC 调用——
    这样调用方式跟改造前完全一样，不需要改任何调用点。

    worker 子进程和当前进程是两个独立 OS 进程、两把独立的
    GIL。原来"另起线程 + Event.wait 超时"的方案，一旦某次原生 DLL 调用卡住
    且不释放 GIL，同进程里所有线程（包括负责超时唤醒的线程）都会被拖死，
    保护形同虚设。子进程隔离下，worker 卡死只会卡死这一个子进程，主进程的
    超时判断（Connection.poll）不受影响，可以直接 kill 掉这个 worker 再重建，
    不影响池子里其它连接、也不影响其它请求。
    """

    # 健康检查超时（秒）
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
        """标记连接为已污染，归还时将被销毁而非复用

        当 MT5 API 调用超时时，worker 子进程已经被杀掉重建的可能性很高，
        连接状态不可预测。标记为 poisoned 后，get_connection() 的 finally
        块会销毁连接而不是归还到池中。

        Args:
            reason: 污染原因，用于日志
        """
        self._poisoned = True
        logger.warning("Connection marked as poisoned: %s %s", self, reason)

    def is_healthy(self) -> bool:
        """检查连接是否健康（带真超时保护）

        用 UserTotal() 做心跳，通过 worker 子进程的 Pipe 发起——这次的超时
        是真正有效的：worker 卡死时 poll(timeout) 依然会如期返回，不会被
        同进程 GIL 争抢拖住。
        """
        if not self._worker_conn.is_alive():
            return False
        try:
            self._worker_conn.call("UserTotal", timeout=self.HEALTH_CHECK_TIMEOUT)
            return True
        except Exception as e:
            logger.warning("Connection health check failed: %s", e)
            return False
    
    def is_expired(self, max_age: float) -> bool:
        """检查连接是否过期
        
        Args:
            max_age: 最大存活时间（秒）
        """
        return (time.time() - self.created_at) > max_age
    
    def is_idle_too_long(self, max_idle: float) -> bool:
        """检查连接是否空闲过久
        
        Args:
            max_idle: 最大空闲时间（秒）
        """
        return (time.time() - self.last_used_at) > max_idle
    
    def touch(self):
        """更新最后使用时间和使用计数"""
        self.last_used_at = time.time()
        self.use_count += 1
    
    def __repr__(self) -> str:
        age = time.time() - self.created_at
        idle = time.time() - self.last_used_at
        return f"<MT5Connection age={age:.1f}s idle={idle:.1f}s uses={self.use_count}>"


class MT5ConnectionPool:
    """MT5 连接池
    
    管理 MT5Manager.ManagerAPI 连接的生命周期，提供连接复用、
    健康检查、自动重连等功能。
    
    使用示例:
        pool = MT5ConnectionPool(
            host="mt5server.com",
            port=443,
            login=1000,
            password="password"
        )
        
        # 方式1: 上下文管理器（推荐）
        with pool.get_connection() as conn:
            user = conn.api.UserGet(login)
        
        # 方式2: 手动获取和释放
        conn = pool.acquire()
        try:
            user = conn.api.UserGet(login)
        finally:
            pool.release(conn)
        
        # 关闭连接池
        pool.shutdown()
    
    线程安全:
        所有方法都是线程安全的，可以在多线程环境中使用。
    """
    
    def __init__(
        self,
        host: str,
        port: int,
        login: int,
        password: str,
        pump_mode: int = 0,
        timeout_ms: int = 120000,
        min_connections: int = 5,
        max_connections: int = 20,
        max_connection_age: float = 3600,  # 1小时
        max_idle_time: float = 300,        # 5分钟
        health_check_interval: float = 30, # 30秒
        acquire_timeout: float = 30.0,     # 获取连接超时
        pool_name: str = "default",        # 连接池名称（用于指标区分）
        api_type: str = "manager",         # API 类型: "manager" 或 "admin"
    ):
        """初始化连接池
        
        Args:
            host: MT5 服务器地址
            port: MT5 服务器端口
            login: Manager/Admin 登录账号
            password: Manager/Admin 密码
            pump_mode: Pump 模式 (0=无同步, 仅 ManagerAPI 支持)
            timeout_ms: 连接超时毫秒
            min_connections: 最小连接数
            max_connections: 最大连接数
            max_connection_age: 连接最大存活时间（秒）
            max_idle_time: 连接最大空闲时间（秒）
            health_check_interval: 健康检查间隔（秒）
            acquire_timeout: 获取连接的默认超时（秒）
            pool_name: 连接池名称，用于 Prometheus 指标标签
            api_type: API 类型，"manager" 使用 ManagerAPI，"admin" 使用 AdminAPI
        """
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
        
        # 连接池——LIFO 栈而非 FIFO 队列：FIFO 会让轻量稳定流量（如 margin
        # 轮询每 10s 一次 acquire/release）轮转刷新每一条连接的活跃时间，
        # 突发扩容出来的连接永远"不空闲"、max_idle 回收失效，只能等 MAX_AGE
        # （实测：压测把池顶到 max=20 后 +2GB 高位驻留近 1 小时）。LIFO 让
        # 热连接始终从栈顶复用，真闲置的沉底自然老化，突发几分钟内即回收。
        self._pool: LifoQueue[MT5Connection] = LifoQueue()
        # 所有活跃连接列表
        self._all_connections: list[MT5Connection] = []
        # 保护 _all_connections 的锁
        self._lock = threading.Lock()
        # 当前连接总数
        self._connection_count = 0
        # 关闭标志
        self._shutdown = False
        
        # 统计信息
        self._stats = {
            "connections_created": 0,
            "connections_closed": 0,
            "acquire_count": 0,
            "acquire_timeout_count": 0,
            "health_check_failures": 0,
            "waiting_count": 0,  # 当前等待获取连接的请求数
        }
        self._stats_lock = threading.Lock()
        
        # Prometheus 指标
        self._metrics = PoolMetrics(pool_name)
        self._metrics.set_pool_info(host, pump_mode)
        self._metrics.update_connection_counts(0, 0, min_connections, max_connections)
        
        # 健康检查线程
        self._health_check_thread: Optional[threading.Thread] = None
        
        # 初始化连接池
        self._initialize_pool()
        
        # 启动健康检查线程
        self._start_health_check()
        
        logger.info(
            "MT5ConnectionPool initialized: host=%s min=%d max=%d pump_mode=%s",
            host, min_connections, max_connections, pump_mode
        )
    
    def _create_connection(self) -> MT5Connection:
        """创建新的 MT5 连接

        spawn 一个独立 worker 子进程去连接 MT5（ManagerAPI 或 AdminAPI，
        取决于 api_type），子进程连接失败会在 WorkerConnection 构造时直接
        抛出异常，语义与原来"api.Connect() 返回 False 就 raise"一致。

        Returns:
            MT5Connection: 新创建的连接

        Raises:
            Exception: 连接失败时抛出异常
        """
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

        # 更新 Prometheus 指标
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
        """初始化连接池，创建最小数量的连接
        
        不重试，失败则跳过，后续按需创建
        使用延迟避免 MT5 服务器拒绝快速连续的连接请求
        """
        logger.info("Initializing connection pool with %d connections...", 
                    self.min_connections)
        
        for i in range(self.min_connections):
            try:
                conn = self._create_connection()
                with self._lock:
                    self._all_connections.append(conn)
                    self._connection_count += 1
                self._pool.put(conn)
                logger.info("Created initial connection %d/%d", i + 1, self.min_connections)
                # 每创建一个连接后等待，避免 MT5 服务器因连续请求而拒绝；
                # 随机抖动而非固定值，防止多个服务/多个 pod 同时起来时
                # 各自的建连节拍对在一起，在同一瞬间叠加成一次连接洪泛
                if i < self.min_connections - 1:
                    time.sleep(random.uniform(0.5, 1.0))
            except Exception as e:
                logger.warning(
                    "Failed to create initial connection %d/%d: %s, will create on demand",
                    i + 1, self.min_connections, e
                )
                # 失败后等待更长时间再尝试下一个（同样加抖动）
                time.sleep(random.uniform(0.8, 1.6))
        
        # 更新 Prometheus 指标
        self._update_metrics()
        
        if self._connection_count == 0:
            logger.warning(
                "Connection pool initialized with 0 connections! "
                "Will create connections on demand."
            )
        else:
            logger.info(
                "Connection pool initialized with %d/%d connections", 
                self._connection_count, self.min_connections
            )
    
    def _start_health_check(self):
        """启动健康检查线程"""
        self._health_check_thread = threading.Thread(
            target=self._health_check_loop,
            daemon=True,
            name="MT5PoolHealthCheck"
        )
        self._health_check_thread.start()
        logger.debug("Health check thread started")
    
    @contextmanager
    def get_connection(self, timeout: Optional[float] = None) -> Generator[MT5Connection, None, None]:
        """获取连接（上下文管理器）
        
        Args:
            timeout: 等待连接的超时时间（秒），None 使用默认值
            
        Yields:
            MT5Connection: 可用的连接
            
        Raises:
            TimeoutError: 获取连接超时
            Exception: 连接创建失败
            
        Example:
            with pool.get_connection() as conn:
                user = conn.api.UserGet(login)
                
        Note:
            当 MT5 API 调用超时时，底层 DLL 调用仍在后台线程运行，
            连接状态不可预测。此时销毁连接而不是归还，避免污染池。
        """
        if timeout is None:
            timeout = self.acquire_timeout
            
        conn = None
        _poisoned = False
        try:
            conn = self.acquire(timeout)
            yield conn
        except Exception as e:
            # 检测 MT5 API 超时 - 连接可能被污染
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
                # 双重检查：本地变量 _poisoned（异常传播）或 conn._poisoned（服务层标记）
                if _poisoned or conn._poisoned:
                    logger.info("Destroying poisoned connection after MT5 timeout: %s (local=%s, conn=%s)", 
                               conn, _poisoned, conn._poisoned)
                    self._close_connection(conn)
                else:
                    self.release(conn)
    
    def acquire(self, timeout: Optional[float] = None) -> MT5Connection:
        """获取连接
        
        Args:
            timeout: 等待超时时间（秒）
            
        Returns:
            MT5Connection: 可用的连接
            
        Raises:
            TimeoutError: 获取连接超时
            RuntimeError: 连接池已关闭
        """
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
            
            # 尝试从池中获取
            try:
                conn = self._pool.get(timeout=min(1.0, remaining))
                conn.touch()
                
                # 检查连接是否过期
                # 高负载时 (waiting_count > 1，即除当前调用者外还有其他等待者)
                # 跳过过期检查, 避免在连接紧缺时销毁连接再重建, 增加不必要的延迟
                waiting = self._stats.get("waiting_count", 0)
                if conn.is_expired(self.max_connection_age) and waiting <= 1:
                    logger.info("Connection expired (age=%.0fs), closing", 
                               time.time() - conn.created_at)
                    self._close_connection(conn)
                    continue
                elif conn.is_expired(self.max_connection_age):
                    logger.debug("Connection expired but reusing due to pool pressure (waiting=%d)", waiting)
                
                # 检查连接是否健康
                if not conn.is_healthy():
                    logger.warning("Connection unhealthy, closing")
                    with self._stats_lock:
                        self._stats["health_check_failures"] += 1
                    self._metrics.inc_health_check_failure()
                    self._close_connection(conn)
                    continue
                
                # 记录获取耗时
                acquire_duration = time.time() - start_time
                self._metrics.observe_acquire_duration(acquire_duration)
                self._update_metrics()
                
                logger.debug("Acquired connection: %s", conn)
                with self._stats_lock:
                    self._stats["waiting_count"] -= 1
                set_current_worker_conn(conn._worker_conn)
                return conn

            except Empty:
                # 池为空，尝试创建新连接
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
                            
                            # 记录获取耗时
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
                            # 创建失败时等待再重试，避免快速循环；随机抖动，防止
                            # MT5 一卡顿时各服务/各 pod 在同一个节拍上反复对撞重试。
                            # 这条挂在实时请求路径后面，是 MT5 真出问题时触发最频繁
                            # 的一处，退避跟另外两处失败场景（_initialize_pool /
                            # 健康检查补连接）对齐，不能比背景任务更激进地重试。
                            time.sleep(random.uniform(0.8, 1.6))
                    else:
                        # 已达最大连接数，等待其他连接释放
                        logger.warning("Max connections reached (%d), waiting for release...", 
                                    self.max_connections)
                
                # 继续尝试
                continue
    
    def release(self, conn: MT5Connection):
        """归还连接到池中

        Args:
            conn: 要归还的连接
        """
        clear_current_worker_conn()

        if self._shutdown:
            self._close_connection(conn)
            return

        # 检查连接是否仍然有效
        if conn not in self._all_connections:
            logger.warning("Releasing unknown connection, ignoring")
            return

        # 兜底检查：worker 子进程可能在使用过程中已经被 WorkerConnection.call()
        # 自己的超时逻辑 kill 掉（比如调用方catch 到普通 TimeoutError/RuntimeError
        # 而不是下面 get_connection() 专门识别的 MT5TimeoutError，没有走到
        # mark_poisoned 那条路径）。这里不依赖具体抛出的异常类型，直接查
        # worker 进程是否还活着，避免把一个"僵尸连接"放回池子里。
        if not conn._worker_conn.is_alive():
            logger.warning("Worker died during use, discarding instead of releasing: %s", conn)
            self._close_connection(conn)
            return

        # 归还到池中
        self._pool.put(conn)
        self._update_metrics()
        logger.debug("Released connection: %s", conn)

    def _close_connection(self, conn: MT5Connection):
        """关闭连接

        Args:
            conn: 要关闭的连接
        """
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
        """健康检查循环
        
        定期检查和清理过期/空闲连接，并补充最小连接数
        """
        logger.info("Health check loop started (interval=%ds)", 
                    self.health_check_interval)
        
        # 每 N 次健康检查打印一次池统计汇总
        # health_check_interval 通常是 30s，10 次 ≈ 5 分钟
        stats_counter = 0
        STATS_LOG_EVERY_N = max(1, 300 // max(1, self.health_check_interval))
        
        while not self._shutdown:
            # 抖动 ±20%：固定周期会让同一时刻起来的多个 pod/服务的健康检查
            # 长期保持同频，一旦触发补连接就是全员同一瞬间一起发起
            time.sleep(self.health_check_interval * random.uniform(0.8, 1.2))
            
            if self._shutdown:
                break
            
            try:
                self._perform_health_check()
                
                # 周期性输出连接池摘要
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
        """执行一次健康检查
        
        增强：
        - 检测并清理 poisoned 连接
        - 监控 MT5 API 卡死线程数量
        - 当卡死线程过多时发出 CRITICAL 告警
        """
        # 监控 MT5 API 卡死线程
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
        
        # 收集需要关闭的连接
        to_close = []
        
        # 临时保存池中的连接
        temp_connections = []
        
        # 从池中取出所有连接进行检查
        while True:
            try:
                conn = self._pool.get_nowait()
                temp_connections.append(conn)
            except Empty:
                break
        
        # 判断连接池利用率: 如果空闲连接很少 (取出的连接数 < 总连接数的30%),
        # 说明大部分连接正在被使用, 此时不应淘汰过期连接避免雪崩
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
        
        # 检查每个连接
        for conn in temp_connections:
            should_close = False
            
            # 优先检查 poisoned 标记（被 MT5 超时污染的连接）- 始终清除
            if conn._poisoned:
                logger.warning("Health check: closing poisoned connection %s", conn)
                should_close = True
            elif conn.is_expired(self.max_connection_age):
                # 高利用率时不淘汰过期连接, 等负载降低后再清理
                if high_utilization:
                    logger.debug("Connection expired but skipping due to high utilization")
                else:
                    logger.debug("Connection expired, marking for closure")
                    should_close = True
            elif conn.is_idle_too_long(self.max_idle_time):
                # 只有在超过最小连接数时才关闭空闲连接
                if self._connection_count > self.min_connections:
                    logger.debug("Connection idle too long, marking for closure")
                    should_close = True
            
            if should_close:
                to_close.append(conn)
            else:
                self._pool.put(conn)
        
        # 关闭标记的连接
        for conn in to_close:
            self._close_connection(conn)
        
        # 补充最小连接数（带重试）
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
                    # e 已经包含 worker 子进程连接失败时的 mt5manager.LastError()
                    # 详情（见 mt5_worker.WorkerConnection._spawn），主进程自己的
                    # mt5manager 模块状态跟这次失败无关，不再重复查询。
                    logger.warning("Failed to replenish connection %d: %s", i + 1, e)
                    # 连续失败超过 3 次则停止
                    if failed_count >= 3:
                        logger.error(
                            "Too many consecutive failures (%d), stopping replenishment. "
                            "Last error: %s. server=%s:%s login=%s",
                            failed_count, e, self.host, self.port, self.login
                        )
                        break
                    # 稍微等待一下再重试（抖动，理由同上）
                    time.sleep(random.uniform(0.8, 1.6))
        
        # 更新指标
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
        """更新 Prometheus 连接数量指标"""
        self._metrics.update_connection_counts(
            total=self._connection_count,
            available=self._pool.qsize(),
            min_conn=self.min_connections,
            max_conn=self.max_connections
        )
    
    def shutdown(self):
        """关闭连接池
        
        关闭所有连接并停止健康检查线程
        """
        logger.info("Shutting down connection pool...")
        self._shutdown = True
        
        # 等待健康检查线程结束
        if self._health_check_thread and self._health_check_thread.is_alive():
            self._health_check_thread.join(timeout=5)
        
        # 关闭所有连接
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
        
        # 清空队列
        while True:
            try:
                self._pool.get_nowait()
            except Empty:
                break
        
        logger.info("Connection pool shutdown complete (closed %d connections)", 
                    closed_count)
    
    def stats(self) -> dict:
        """获取连接池统计信息
        
        Returns:
            dict: 统计信息字典
        """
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
    """从环境变量创建连接池
    
    读取以下环境变量:
    - MT5_POOL_MIN_CONNECTIONS: 最小连接数 (默认 10)
    - MT5_POOL_MAX_CONNECTIONS: 最大连接数 (默认 20)
    - MT5_POOL_MAX_AGE: 连接最大存活时间秒 (默认 3600)
    - MT5_POOL_MAX_IDLE: 连接最大空闲时间秒 (默认 300)
    - MT5_POOL_HEALTH_CHECK_INTERVAL: 健康检查间隔秒 (默认 30)
    - MT5_POOL_ACQUIRE_TIMEOUT: 获取连接超时秒 (默认 30)
    - MT5_POOL_METRICS_ENABLED: 是否启用 Prometheus 指标 (默认 true)
    
    Args:
        host: MT5 服务器地址
        port: MT5 服务器端口
        login: Manager/Admin 登录账号
        password: Manager/Admin 密码
        pump_mode: Pump 模式 (仅 ManagerAPI 支持)
        timeout_ms: 连接超时毫秒
        pool_name: 连接池名称，用于 Prometheus 指标标签
        api_type: API 类型，"manager" 或 "admin"
        
    Returns:
        MT5ConnectionPool: 配置好的连接池
    """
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
    """启动 Prometheus 指标 HTTP 服务器
    
    Args:
        port: HTTP 端口号
        
    Example:
        # 在 server.py 中调用
        from connection_pool import start_metrics_server
        start_metrics_server(9090)
        # 访问 http://localhost:9090/metrics 查看指标
    """
    if not PROMETHEUS_AVAILABLE:
        logger.warning("prometheus_client not installed, metrics server not started")
        return
    
    from prometheus_client import start_http_server
    start_http_server(port)
    logger.info("Prometheus metrics server started on port %d", port)
