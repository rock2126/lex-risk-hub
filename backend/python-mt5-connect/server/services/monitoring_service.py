"""MT5 监控服务

提供系统监控和指标查询:
- 在线用户监控
- 连接池状态
- 服务健康检查
- 性能指标统计

特点:
- 实时系统状态
- Pumping 事件统计
- 批量操作性能追踪
"""
import logging
import time
import threading
from typing import Dict, Optional

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from mt5_utils import SUCCESS, ERROR_GENERIC, get_current_timestamp, get_mt5_error_message, mt5_error

logger = logging.getLogger(__name__)


class MonitoringService(BaseService, rpc.MT5ManagerServicer):
    """MT5 监控服务
    
    包含的方法:
    - GetOnlineUsers: 获取在线用户列表
    - GetSystemMetrics: 获取系统指标
    - GetConnectionPoolStats: 获取连接池统计
    - GetSubscriberStats: 获取 Pumping 订阅者统计
    - HealthCheck: 健康检查
    - GetServerTime: 获取服务器时间
    - GetServerInfo: 获取当前连接的服务器名称和地址
    
    注意: 在 standalone 模式 (SERVICE_MODE=monitoring) 下，
    notification_service/quotes_service/async_trade_service 为 None，
    相关跨服务指标将返回默认值。
    """
    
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
        async_trade_service=None,
    ):
        super().__init__(pool)
        self.pumping_manager = pumping_manager
        self.notification_service = notification_service
        self.quotes_service = quotes_service
        self.async_trade_service = async_trade_service
        
        # 指标收集
        self._metrics = {
            'requests_total': 0,
            'requests_success': 0,
            'requests_error': 0,
            'start_time': time.time(),
        }
        self._metrics_lock = threading.Lock()
        
        # 时区缓存 (5 分钟有效期)
        self._timezone_cache = None
        self._timezone_cache_time = 0
        self._timezone_cache_lock = threading.Lock()
        self._TIMEZONE_CACHE_DURATION = 300  # 5 分钟
        
        logger.info("MonitoringService initialized with %d methods", len(self.METHODS))
    
    def _update_timezone_cache(self, api):
        """从 MT5 API 更新时区缓存

        MT5TimeoutError 会向上传播（不在此吞掉），由调用方标记连接中毒。
        """
        try:
            time_config = mt5_call_with_timeout(
                lambda: api.TimeGet(), timeout=5, operation="TimeGet"
            )
            if time_config and time_config is not False:
                timezone_offset = 0
                timezone_name = "UTC"
                daylight_offset = 0
                daylight_active = False
                
                # MT5 TimeZone 单位是分钟，需要转换为小时
                if hasattr(time_config, 'TimeZone'):
                    tz_minutes = int(time_config.TimeZone)
                    timezone_offset = tz_minutes // 60
                    if timezone_offset > 0:
                        timezone_name = f"UTC+{timezone_offset}"
                    elif timezone_offset < 0:
                        timezone_name = f"UTC{timezone_offset}"
                    else:
                        timezone_name = "UTC"
                # 读取夏令时信息
                if hasattr(time_config, 'Daylight'):
                    daylight_minutes = int(time_config.Daylight)
                    daylight_offset = daylight_minutes // 60
                if hasattr(time_config, 'DaylightState'):
                    daylight_active = bool(time_config.DaylightState)
                
                # 更新缓存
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
                # 同步更新 quotes_service 的时区缓存，修正 ChartRequest bar.datetime 时区转换
                effective_offset = timezone_offset + (daylight_offset if daylight_active else 0)
                try:
                    from mt5_utils import set_mt5_timezone
                    set_mt5_timezone(effective_offset)
                except Exception as tz_err:
                    logger.warning("set_mt5_timezone failed: %s", tz_err)
        except MT5TimeoutError:
            raise  # 连接可能挂死，交由调用方标记中毒并销毁
        except Exception as e:
            logger.warning("TimeGet() failed: %s", e)
    
    def _timeout_error_response(self, method_name: str, error_msg: str):
        """生成超时错误响应"""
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
        """生成未知错误响应"""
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
        """从同一个 Manager 连接读取身份信息，不依赖 AdminAPI 或配置名称。"""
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

    @with_pool_connection
    def GetOnlineUsers(self, request, context, _conn_wrapper):
        """获取在线用户列表
        
        查询当前连接到 MT5 服务器的用户
        """
        conn = _conn_wrapper.api
        
        try:
            # 在线用户 API：_core.pyi 里没有 OnlineRequest，正确方法是
            # OnlineGetArray()（一次拿全部）/ OnlineTotal()+OnlineNext(pos)
            # （遍历）。MTOnline 字段是 Address/Time，不是 IP/ConnectTime。
            online_users = []

            if conn.has_real_method('OnlineGetArray'):
                users = mt5_call_with_timeout(
                    lambda: conn.OnlineGetArray(), timeout=10, operation="OnlineGetArray"
                )
                if users:
                    for user in users:
                        online_users.append({
                            'login': int(getattr(user, 'Login', 0)),
                            'group': str(getattr(user, 'Group', '')),
                            'ip': str(getattr(user, 'Address', '')),
                            'connected_at': int(getattr(user, 'Time', 0)),
                        })
            elif conn.has_real_method('OnlineTotal') and conn.has_real_method('OnlineNext'):
                total = mt5_call_with_timeout(
                    lambda: conn.OnlineTotal(), timeout=10, operation="OnlineTotal"
                )
                for i in range(total or 0):
                    user = mt5_call_with_timeout(
                        lambda idx=i: conn.OnlineNext(idx), timeout=10, operation="OnlineNext"
                    )
                    if user:
                        online_users.append({
                            'login': int(getattr(user, 'Login', 0)),
                            'group': str(getattr(user, 'Group', '')),
                            'ip': str(getattr(user, 'Address', '')),
                            'connected_at': int(getattr(user, 'Time', 0)),
                        })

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
            # 连接挂死：标记中毒（装饰器的 get_connection 会销毁而非归还），
            # 否则挂着僵死线程的连接回池后会逐个耗尽连接池
            _conn_wrapper._poisoned = True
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
        """获取系统指标
        
        返回服务运行时间、请求统计等
        注意: 避免长时间持有锁，防止高并发时阻塞
        """
        with self._metrics_lock:
            uptime = int(time.time() - self._metrics['start_time'])
            
            metrics = {
                'uptime_seconds': uptime,
                'requests_total': self._metrics['requests_total'],
                'requests_success': self._metrics['requests_success'],
                'requests_error': self._metrics['requests_error'],
                'success_rate': (
                    self._metrics['requests_success'] / self._metrics['requests_total']
                    if self._metrics['requests_total'] > 0 else 0.0
                ),
            }
        
        # 添加 Pumping 指标
        if self.pumping_manager:
            metrics['pumping_connected'] = self.pumping_manager.is_connected
            metrics['pumping_subscribers'] = self.pumping_manager.dispatcher.subscriber_count()
            # 添加详细订阅者统计（包含僵尸检测）
            subscriber_stats = self.pumping_manager.dispatcher.get_stats()
            metrics['pumping_subscriber_details'] = subscriber_stats.get('subscribers', {})
            # 统计僵尸数量
            zombie_count = sum(1 for s in subscriber_stats.get('subscribers', {}).values() if s.get('is_zombie'))
            metrics['pumping_zombie_subscribers'] = zombie_count
        
        # 添加 NotificationService 指标
        if self.notification_service:
            metrics['active_streams'] = self.notification_service.get_active_stream_count()
        
        # 添加 QuotesService 指标 - 使用非阻塞方式获取，避免长时间等待锁
        if self.quotes_service:
            # 尝试获取锁，最多等待 0.5 秒
            acquired = self.quotes_service._lock.acquire(timeout=0.5)
            if acquired:
                try:
                    metrics['cached_quotes'] = len(self.quotes_service.latest_quotes)
                    metrics['kline_symbols'] = sum(
                        len(agg.klines) for agg in self.quotes_service.aggregators.values()
                    )
                finally:
                    self.quotes_service._lock.release()
            else:
                # 无法获取锁，使用默认值
                metrics['cached_quotes'] = -1  # 表示无法获取
                metrics['kline_symbols'] = -1
                logger.warning("GetSystemMetrics: failed to acquire quotes_service lock within 0.5s")
        
        logger.info("GetSystemMetrics: uptime=%ds requests=%d",
                    uptime, self._metrics['requests_total'])
        
        result = pb.GetSystemMetricsResponse.Result(
            cpu_usage=0.0,  # TODO: 实际实现 CPU 监控
            memory_usage=0.0,  # TODO: 实际实现内存监控
            active_connections=self._pool.stats().get('total_connections', 0),
            pending_orders=0,
            orders_per_second=(
                self._metrics['requests_total'] / uptime if uptime > 0 else 0.0
            ),
            uptime_seconds=uptime,
        )
        
        return pb.GetSystemMetricsResponse(
            ret_code=SUCCESS,
            ret_msg="指标查询成功",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def GetConnectionPoolStats(self, request, context):
        """获取连接池统计"""
        stats = self._pool.stats()
        
        result = pb.GetConnectionPoolStatsResponse.Result(
            pool_size=self._pool.max_connections,
            active=stats.get('total_connections', 0) - stats.get('available_connections', 0),
            idle=stats.get('available_connections', 0),
            timeout_count=stats.get('acquire_timeout_count', 0),  # 历史超时次数
            avg_wait_time_ms=0.0,  # TODO: 实际跟踪等待时间
            pending=stats.get('waiting_count', 0),  # 当前等待的请求数
        )
        
        return pb.GetConnectionPoolStatsResponse(
            ret_code=SUCCESS,
            ret_msg="连接池统计",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def GetSubscriberStats(self, request, context):
        """获取 gRPC 订阅者统计
        
        返回 Pumping 订阅者详情，包括队列状态、丢弃数、空闲时间等
        """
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
            
            # 使用和清理相同的阈值 (120s)
            from pumping import EventDispatcher
            zombie_threshold = EventDispatcher.ZOMBIE_IDLE_THRESHOLD
            
            for sub_id, sub_info in stats.get('subscribers', {}).items():
                idle_time = sub_info.get('idle_time', 0)
                is_zombie = idle_time > zombie_threshold  # 使用清理阈值判断僵尸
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
        """健康检查
        
        检查所有关键组件状态
        """
        checks = {}
        overall_healthy = True
        
        # 检查连接池
        try:
            conn_wrapper = self._pool.acquire(timeout=1.0)
            self._pool.release(conn_wrapper)
            checks['connection_pool'] = 'healthy'
        except Exception as e:
            checks['connection_pool'] = f'unhealthy: {e}'
            overall_healthy = False
        
        # 检查 Pumping
        if self.pumping_manager:
            checks['pumping'] = 'connected' if self.pumping_manager.is_connected else 'disconnected'
            if not self.pumping_manager.is_connected:
                overall_healthy = False
        
        # 检查 Redis
        if self.quotes_service and self.quotes_service.redis_cache:
            if self.quotes_service.redis_cache.enabled:
                try:
                    self.quotes_service.redis_cache._client.ping()
                    checks['redis'] = 'healthy'
                except Exception as e:
                    checks['redis'] = f'unhealthy: {e}'
                    # Redis 不影响核心功能，不标记为 overall_unhealthy
        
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
        """记录请求统计"""
        with self._metrics_lock:
            self._metrics['requests_total'] += 1
            if success:
                self._metrics['requests_success'] += 1
            else:
                self._metrics['requests_error'] += 1

    def GetServerTime(self, request, context):
        """获取 MT5 服务器时间
        
        返回 MT5 服务器当前时间和时区信息
        时区信息缓存 5 分钟（时区很少变化）
        服务器时间每次都获取最新值
        """
        try:
            server_time = None
            timezone_offset = 0
            timezone_name = "UTC"
            daylight_offset = 0
            daylight_active = False
            
            # 检查时区缓存是否有效
            use_cache = False
            with self._timezone_cache_lock:
                if self._timezone_cache and (time.time() - self._timezone_cache_time) < self._TIMEZONE_CACHE_DURATION:
                    timezone_offset = self._timezone_cache['timezone_offset']
                    timezone_name = self._timezone_cache['timezone_name']
                    daylight_offset = self._timezone_cache['daylight_offset']
                    daylight_active = self._timezone_cache['daylight_active']
                    use_cache = True
            
            # 使用连接池获取时间。
            # 必须走 get_connection 上下文管理器 + mt5_call_with_timeout：
            # 裸调用 TimeServer/TimeGet 在 MT5 网络半死时会永久挂起，
            # 连接永不归还，池被逐个耗尽（live 曾出现 pool 5/5 全部挂死）。
            # 超时的连接标记中毒，由 get_connection 销毁而非归还。
            with self._pool.get_connection(timeout=5.0) as pool_conn:
                api = pool_conn.api
                try:
                    # 获取服务器时间
                    if api.has_real_method('TimeServer'):
                        server_time = mt5_call_with_timeout(
                            lambda: api.TimeServer(), timeout=5, operation="TimeServer"
                        )

                    # 如果缓存无效，获取时区信息
                    if not use_cache and api.has_real_method('TimeGet'):
                        self._update_timezone_cache(api)
                        with self._timezone_cache_lock:
                            if self._timezone_cache:
                                timezone_offset = self._timezone_cache['timezone_offset']
                                timezone_name = self._timezone_cache['timezone_name']
                                daylight_offset = self._timezone_cache['daylight_offset']
                                daylight_active = self._timezone_cache['daylight_active']
                except MT5TimeoutError as e:
                    pool_conn._poisoned = True  # 连接挂死，销毁不归还
                    logger.error("GetServerTime MT5 call timeout: %s", e)
                    # server_time 保持 None，下方回退为本机时间
            
            # 如果无法获取服务器时间，使用当前时间
            if server_time is None:
                server_time = int(time.time())
            
            # server_time 可能是 datetime 对象，转换为 Unix timestamp
            if hasattr(server_time, 'timestamp'):
                server_time = int(server_time.timestamp())
            else:
                server_time = int(server_time)
            
            # 用 server_time 与本机 UTC 的差值计算实际偏移（更可靠，不依赖 TimeGet 配置）
            utc_now = int(time.time())
            actual_offset_hours = round((server_time - utc_now) / 3600)

            # timezone_name: 优先用 TimeGet 返回的名称，若是默认 UTC 则用计算值覆盖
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
