import fnmatch
import logging
import os
import time
import threading

import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from mt5_utils import SUCCESS, ERROR_GENERIC, get_current_timestamp, get_mt5_error_message, mt5_error

logger = logging.getLogger(__name__)


def _read_process_memory_mb() -> float:
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / (1024.0 * 1024.0), 2)
    except Exception:
        pass
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024.0, 2)
    except Exception:
        pass
    try:
        import resource
        import sys
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        divisor = (1024.0 * 1024.0) if sys.platform == "darwin" else 1024.0
        if rss > 0:
            return round(rss / divisor, 2)
    except Exception:
        pass
    try:
        import ctypes

        class _PMC(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_uint32),
                ("PageFaultCount", ctypes.c_uint32),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = _PMC()
        pmc.cb = ctypes.sizeof(pmc)
        hproc = ctypes.windll.kernel32.GetCurrentProcess()
        fn = getattr(ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None) or getattr(
            ctypes.windll.psapi, "GetProcessMemoryInfo", None
        )
        if fn and fn(hproc, ctypes.byref(pmc), pmc.cb) and pmc.WorkingSetSize > 0:
            return round(pmc.WorkingSetSize / (1024.0 * 1024.0), 2)
    except Exception:
        pass
    return 0.0


class MonitoringService(BaseService, rpc.MT5ManagerServicer):
    
    METHODS = [
        "GetOnlineUsers",
        "GetSystemMetrics",
        "GetConnectionPoolStats",
        "GetSubscriberStats",
        "HealthCheck",
        "GetServerTime",
        "GetServerInfo",
    ]
    
    def __init__(
        self, 
        pool: MT5ConnectionPool,
        pumping_manager=None,
        notification_service=None,
        quotes_service=None,
        batch_trade_service=None,
    ):
        super().__init__(pool)
        self.pumping_manager = pumping_manager
        self.notification_service = notification_service
        self.quotes_service = quotes_service
        self.batch_trade_service = batch_trade_service
        
        self._metrics = {
            'requests_total': 0,
            'requests_success': 0,
            'requests_error': 0,
            'start_time': time.time(),
            'last_cpu_time': time.process_time(),
            'last_wall_time': time.monotonic(),
        }
        self._metrics_lock = threading.Lock()
        
        self._timezone_cache = None
        self._timezone_cache_time = 0
        self._timezone_cache_lock = threading.Lock()
        self._TIMEZONE_CACHE_DURATION = 300
        self._activity_worker = None
        self._activity_lock = threading.Lock()
        
        logger.info("MonitoringService initialized with %d methods", len(self.METHODS))

    def shutdown(self):
        with self._activity_lock:
            if self._activity_worker is not None:
                try:
                    self._activity_worker.close()
                except Exception as e:
                    logger.debug("MonitoringService activity worker close failed: %s", e)
                self._activity_worker = None
        super().shutdown()

    def _fetch_online_via_activity_worker(self):
        host = getattr(self._pool, "host", None)
        port = getattr(self._pool, "port", None)
        login = getattr(self._pool, "login", None)
        password = getattr(self._pool, "password", None)
        if not (isinstance(host, str) and host and isinstance(port, int) and isinstance(login, int) and login > 0):
            return None
        from mt5_worker import WorkerConnection

        with self._activity_lock:
            fresh = False
            if self._activity_worker is None or not self._activity_worker.is_alive():
                self._activity_worker = WorkerConnection(
                    host=host,
                    port=port,
                    login=login,
                    password=str(password or ""),
                    pump_mode=0x00000002,  # PUMP_MODE_ACTIVITY
                    timeout_ms=30000,
                    connect_timeout=15.0,
                )
                fresh = True
            if fresh:
                time.sleep(0.35)
            try:
                return self._activity_worker.call("online_users_rows", timeout=10.0)
            except Exception:
                try:
                    self._activity_worker.close()
                except Exception:
                    pass
                self._activity_worker = None
                raise
    
    def _update_timezone_cache(self, api):
        try:
            time_config = mt5_call_with_timeout(
                lambda: api.TimeGet(), timeout=5, operation="TimeGet"
            )
            if time_config and time_config is not False:
                timezone_offset = 0
                timezone_name = "UTC"
                daylight_offset = 0
                daylight_active = False
                
                if hasattr(time_config, 'TimeZone'):
                    tz_minutes = int(time_config.TimeZone)
                    timezone_offset = tz_minutes // 60
                    if timezone_offset > 0:
                        timezone_name = f"UTC+{timezone_offset}"
                    elif timezone_offset < 0:
                        timezone_name = f"UTC{timezone_offset}"
                    else:
                        timezone_name = "UTC"
                if hasattr(time_config, 'Daylight'):
                    daylight_minutes = int(time_config.Daylight)
                    daylight_offset = daylight_minutes // 60
                if hasattr(time_config, 'DaylightState'):
                    daylight_active = bool(time_config.DaylightState)
                
                with self._timezone_cache_lock:
                    self._timezone_cache = {
                        'timezone_offset': timezone_offset,
                        'timezone_name': timezone_name,
                        'daylight_offset': daylight_offset,
                        'daylight_active': daylight_active,
                    }
                    self._timezone_cache_time = time.time()
                logger.debug("GetServerTime: timezone cache updated, offset=%d, name=%s",
                            timezone_offset, timezone_name)
                effective_offset = timezone_offset + (daylight_offset if daylight_active else 0)
                try:
                    from mt5_utils import set_mt5_timezone
                    set_mt5_timezone(effective_offset)
                except Exception as tz_err:
                    logger.warning("set_mt5_timezone failed: %s", tz_err)
        except MT5TimeoutError:
            raise
        except Exception as e:
            logger.warning("TimeGet() failed: %s", e)
    
    def _timeout_error_response(self, method_name: str, error_msg: str):
        from mt5_utils import ERROR_TIMEOUT, get_current_timestamp
        if method_name == "GetOnlineUsers":
            return pb.GetOnlineUsersResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetSystemMetrics":
            return pb.GetSystemMetricsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetConnectionPoolStats":
            return pb.GetConnectionPoolStatsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetSubscriberStats":
            return pb.GetSubscriberStatsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "HealthCheck":
            return pb.HealthCheckResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetServerTime":
            return pb.GetServerTimeResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetServerInfo":
            return pb.GetServerInfoResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        raise ValueError(f"Unknown method: {method_name}")

    def _unknown_error_response(self, method_name: str, error_msg: str):
        from mt5_utils import ERROR_GENERIC, get_current_timestamp
        if method_name == "GetOnlineUsers":
            return pb.GetOnlineUsersResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetSystemMetrics":
            return pb.GetSystemMetricsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetConnectionPoolStats":
            return pb.GetConnectionPoolStatsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetSubscriberStats":
            return pb.GetSubscriberStatsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "HealthCheck":
            return pb.HealthCheckResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetServerTime":
            return pb.GetServerTimeResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "GetServerInfo":
            return pb.GetServerInfoResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        raise ValueError(f"Unknown method: {method_name}")

    @with_pool_connection
    def GetServerInfo(self, request, context):
        api = self.api
        result = pb.GetServerInfoResponse.Result()
        try:
            for field, operation in (
                ("server_name", "NetworkServer"),
                ("server_address", "NetworkAddress"),
            ):
                value = mt5_call_with_timeout(
                    getattr(api, operation), timeout=5, operation=operation
                )
                if not isinstance(value, str):
                    raise ValueError(f"{operation} returned invalid server information")
                if value.strip():
                    setattr(result, field, value)
        except TimeoutError:
            self._mark_conn_poisoned("GetServerInfo")
            raise

        return pb.GetServerInfoResponse(
            ret_code=SUCCESS,
            ret_msg="Server information retrieved",
            time_now=get_current_timestamp(),
            result=result,
        )

    def GetOnlineUsers(self, request, context):
        group_filter = str(getattr(request, "group", "") or "").strip()

        def _extract_user(user) -> dict:
            return {
                'login': int(getattr(user, 'Login', 0)),
                'group': str(getattr(user, 'Group', '')),
                'ip': str(getattr(user, 'Address', '')),
                'connected_at': int(getattr(user, 'Time', 0)),
            }

        try:
            raw_users = None
            if self.pumping_manager and hasattr(self.pumping_manager, "get_online_users"):
                raw_users = self.pumping_manager.get_online_users()

            if raw_users is None and not (isinstance(getattr(self._pool, "pump_mode", 0), int) and (getattr(self._pool, "pump_mode", 0) & 0x2)):
                raw_users = self._fetch_online_via_activity_worker()

            if raw_users is None:
                with self._pool.get_connection() as _conn_wrapper:
                    conn = _conn_wrapper.api
                    try:
                        if conn.has_real_method('OnlineGetArray'):
                            users = mt5_call_with_timeout(
                                lambda: conn.OnlineGetArray(), timeout=10, operation="OnlineGetArray"
                            )
                            raw_users = list(users) if users else []
                        elif conn.has_real_method('OnlineTotal') and conn.has_real_method('OnlineNext'):
                            total = mt5_call_with_timeout(
                                lambda: conn.OnlineTotal(), timeout=10, operation="OnlineTotal"
                            )
                            raw_users = []
                            for i in range(total or 0):
                                user = mt5_call_with_timeout(
                                    lambda idx=i: conn.OnlineNext(idx), timeout=10, operation="OnlineNext"
                                )
                                if user:
                                    raw_users.append(user)
                        else:
                            raw_users = []
                    except MT5TimeoutError as e:
                        _conn_wrapper._poisoned = True
                        raise e

            online_users = []
            for user in raw_users or []:
                item = _extract_user(user)
                if group_filter and group_filter != "*":
                    if not fnmatch.fnmatch(item['group'], group_filter) and item['group'] != group_filter:
                        continue
                online_users.append(item)

            logger.info("GetOnlineUsers: found %d online users", len(online_users))
            
            result = pb.GetOnlineUsersResponse.Result(
                users=[pb.GetOnlineUsersResponse.OnlineUser(
                    login=u['login'],
                    group=u['group'],
                    ip=u['ip'],
                    connected_at=u['connected_at'],
                ) for u in online_users],
                total=len(online_users),
            )
            
            return pb.GetOnlineUsersResponse(
                ret_code=SUCCESS,
                ret_msg=f"查询成功: {len(online_users)} 个在线用户",
                time_now=get_current_timestamp(),
                result=result,
            )
            
        except MT5TimeoutError as e:
            logger.error("GetOnlineUsers MT5 call timeout: %s", e)
            return pb.GetOnlineUsersResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"查询超时: {e}",
                time_now=get_current_timestamp(),
            )
        except Exception as e:
            error_msg = get_mt5_error_message(mt5_error()) or str(e)
            logger.error("GetOnlineUsers failed: %s", error_msg, exc_info=True)
            return pb.GetOnlineUsersResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"查询失败: {error_msg}",
                time_now=get_current_timestamp(),
            )
    
    def GetSystemMetrics(self, request, context):
        try:
            from metrics import get_request_count
            global_requests = get_request_count()
        except Exception:
            global_requests = 0

        with self._metrics_lock:
            now_wall = time.monotonic()
            now_cpu = time.process_time()
            uptime = max(0, int(time.time() - self._metrics['start_time']))
            requests_total = max(self._metrics['requests_total'], global_requests)

            delta_wall = now_wall - self._metrics['last_wall_time']
            delta_cpu = now_cpu - self._metrics['last_cpu_time']
            cpu_count = os.cpu_count() or 1
            if delta_wall >= 0.05 and delta_cpu >= 0:
                cpu_usage = round(min(100.0, (delta_cpu / (delta_wall * cpu_count)) * 100.0), 2)
                self._metrics['last_wall_time'] = now_wall
                self._metrics['last_cpu_time'] = now_cpu
            elif uptime > 0:
                cpu_usage = round(min(100.0, (now_cpu / (uptime * cpu_count)) * 100.0), 2)
            else:
                cpu_usage = 0.0

            metrics = {
                'uptime_seconds': uptime,
                'requests_total': requests_total,
                'requests_success': self._metrics['requests_success'],
                'requests_error': self._metrics['requests_error'],
                'success_rate': (
                    self._metrics['requests_success'] / requests_total
                    if requests_total > 0 else 0.0
                ),
            }
        
        pending_orders = 0
        if self.pumping_manager:
            metrics['pumping_connected'] = self.pumping_manager.is_connected
            metrics['pumping_subscribers'] = self.pumping_manager.dispatcher.subscriber_count()
            subscriber_stats = self.pumping_manager.dispatcher.get_stats()
            metrics['pumping_subscriber_details'] = subscriber_stats.get('subscribers', {})
            zombie_count = sum(1 for s in subscriber_stats.get('subscribers', {}).values() if s.get('is_zombie'))
            metrics['pumping_zombie_subscribers'] = zombie_count
            try:
                lock = getattr(self.pumping_manager, "_snapshot_lock", None)
                last_orders = getattr(self.pumping_manager, "_last_orders", None)
                if lock is not None and isinstance(last_orders, dict):
                    with lock:
                        pending_orders = len(last_orders)
            except Exception:
                pass
        
        if self.notification_service:
            metrics['active_streams'] = self.notification_service.get_active_stream_count()
        
        if self.quotes_service:
            acquired = self.quotes_service._lock.acquire(timeout=0.5)
            if acquired:
                try:
                    metrics['cached_quotes'] = len(self.quotes_service.latest_quotes)
                    metrics['chart_bar_symbols'] = sum(
                        len(agg.bars) for agg in self.quotes_service.aggregators.values()
                    )
                finally:
                    self.quotes_service._lock.release()
            else:
                metrics['cached_quotes'] = -1
                metrics['chart_bar_symbols'] = -1
                logger.warning("GetSystemMetrics: failed to acquire quotes_service lock within 0.5s")
        
        memory_mb = _read_process_memory_mb()
        logger.info("GetSystemMetrics: uptime=%ds requests=%d cpu=%.2f%% mem=%.2fMB",
                    uptime, requests_total, cpu_usage, memory_mb)
        
        result = pb.GetSystemMetricsResponse.Result(
            cpu_usage=cpu_usage,
            memory_usage=memory_mb,
            active_connections=self._pool.stats().get('total_connections', 0),
            pending_orders=pending_orders,
            orders_per_second=round(requests_total / uptime, 4) if uptime > 0 else 0.0,
            uptime_seconds=uptime,
        )
        
        return pb.GetSystemMetricsResponse(
            ret_code=SUCCESS,
            ret_msg="指标查询成功",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def GetConnectionPoolStats(self, request, context):
        stats = self._pool.stats()
        
        result = pb.GetConnectionPoolStatsResponse.Result(
            pool_size=self._pool.max_connections,
            active=stats.get('total_connections', 0) - stats.get('available_connections', 0),
            idle=stats.get('available_connections', 0),
            timeout_count=stats.get('acquire_timeout_count', 0),
            avg_wait_time_ms=0.0,
            pending=stats.get('waiting_count', 0),
        )
        
        return pb.GetConnectionPoolStatsResponse(
            ret_code=SUCCESS,
            ret_msg="连接池统计",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def GetSubscriberStats(self, request, context):
        subscriber_count = 0
        zombie_count = 0
        max_queue_size = 0
        active_streams = 0
        pumping_connected = False
        subscribers = []
        
        if self.pumping_manager:
            pumping_connected = self.pumping_manager.is_connected
            stats = self.pumping_manager.dispatcher.get_stats()
            subscriber_count = stats.get('subscriber_count', 0)
            max_queue_size = stats.get('max_queue_size', 0)
            
            from pumping import EventDispatcher
            zombie_threshold = EventDispatcher.ZOMBIE_IDLE_THRESHOLD
            
            for sub_id, sub_info in stats.get('subscribers', {}).items():
                idle_time = sub_info.get('idle_time', 0)
                is_zombie = idle_time > zombie_threshold
                if is_zombie:
                    zombie_count += 1
                    
                subscribers.append(pb.GetSubscriberStatsResponse.SubscriberInfo(
                    subscriber_id=sub_id,
                    queue_size=sub_info.get('queue_size', 0),
                    dropped_count=sub_info.get('dropped_count', 0),
                    idle_time=idle_time,
                    get_count=sub_info.get('get_count', 0),
                    is_zombie=is_zombie,
                ))
        
        if self.notification_service:
            active_streams = self.notification_service.get_active_stream_count()
        
        result = pb.GetSubscriberStatsResponse.Result(
            subscriber_count=subscriber_count,
            zombie_count=zombie_count,
            max_queue_size=max_queue_size,
            active_streams=active_streams,
            pumping_connected=pumping_connected,
            subscribers=subscribers,
        )
        
        logger.info("GetSubscriberStats: count=%d zombies=%d streams=%d pumping=%s",
                    subscriber_count, zombie_count, active_streams, pumping_connected)
        
        return pb.GetSubscriberStatsResponse(
            ret_code=SUCCESS,
            ret_msg="订阅者统计",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def HealthCheck(self, request, context):
        checks = {}
        overall_healthy = True
        
        try:
            conn_wrapper = self._pool.acquire(timeout=1.0)
            self._pool.release(conn_wrapper)
            checks['connection_pool'] = 'healthy'
        except Exception as e:
            checks['connection_pool'] = f'unhealthy: {e}'
            overall_healthy = False
        
        if self.pumping_manager:
            checks['pumping'] = 'connected' if self.pumping_manager.is_connected else 'disconnected'
            if not self.pumping_manager.is_connected:
                overall_healthy = False
        
        if self.quotes_service and self.quotes_service.redis_cache:
            if self.quotes_service.redis_cache.enabled:
                try:
                    self.quotes_service.redis_cache._client.ping()
                    checks['redis'] = 'healthy'
                except Exception as e:
                    checks['redis'] = f'unhealthy: {e}'
        
        status = 'healthy' if overall_healthy else 'unhealthy'
        
        logger.info("HealthCheck: status=%s checks=%s", status, checks)
        
        components = [
            pb.HealthCheckResponse.ComponentStatus(
                name=name,
                status='healthy' if 'healthy' in value or 'connected' in value else 'unhealthy',
                message=value,
            )
            for name, value in checks.items()
        ]
        
        result = pb.HealthCheckResponse.Result(
            status=status,
            components=components,
        )
        
        return pb.HealthCheckResponse(
            ret_code=SUCCESS if overall_healthy else ERROR_GENERIC,
            ret_msg=status,
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def record_request(self, success: bool = True):
        with self._metrics_lock:
            self._metrics['requests_total'] += 1
            if success:
                self._metrics['requests_success'] += 1
            else:
                self._metrics['requests_error'] += 1

    def GetServerTime(self, request, context):
        try:
            server_time = None
            timezone_name = "UTC"
            
            use_cache = False
            with self._timezone_cache_lock:
                if self._timezone_cache and (time.time() - self._timezone_cache_time) < self._TIMEZONE_CACHE_DURATION:
                    timezone_name = self._timezone_cache['timezone_name']
                    use_cache = True
            
            with self._pool.get_connection(timeout=5.0) as pool_conn:
                api = pool_conn.api
                try:
                    if api.has_real_method('TimeServer'):
                        server_time = mt5_call_with_timeout(
                            lambda: api.TimeServer(), timeout=5, operation="TimeServer"
                        )

                    if not use_cache and api.has_real_method('TimeGet'):
                        self._update_timezone_cache(api)
                        with self._timezone_cache_lock:
                            if self._timezone_cache:
                                timezone_name = self._timezone_cache['timezone_name']
                except TimeoutError:
                    pool_conn.mark_poisoned("TimeServer")
                    raise

            if not server_time:
                raise RuntimeError("MT5 server time is unavailable")
            
            if hasattr(server_time, 'timestamp'):
                server_time = int(server_time.timestamp())
            else:
                server_time = int(server_time)
            
            utc_now = int(time.time())
            actual_offset_hours = round((server_time - utc_now) / 3600)

            if timezone_name == "UTC" and actual_offset_hours != 0:
                if actual_offset_hours > 0:
                    timezone_name = f"UTC+{actual_offset_hours}"
                else:
                    timezone_name = f"UTC{actual_offset_hours}"

            logger.debug("GetServerTime: server_time=%d, utc_now=%d, actual_offset=%d, cached=%s",
                        server_time, utc_now, actual_offset_hours, use_cache)

            result = pb.GetServerTimeResponse.Result(
                server_time=server_time,
                timezone_offset=actual_offset_hours,
                timezone_name=timezone_name,
            )
            
            return pb.GetServerTimeResponse(
                ret_code=SUCCESS,
                ret_msg="服务器时间查询成功",
                time_now=get_current_timestamp(),
                result=result,
            )
            
        except Exception as e:
            logger.error("GetServerTime failed: %s", str(e), exc_info=True)
            return pb.GetServerTimeResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"查询失败: {str(e)}",
                time_now=get_current_timestamp(),
            )
