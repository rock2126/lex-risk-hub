"""MT5 查询服务

处理只读查询操作:
- GetUser / GetUsersFromGroup / GetUsersTotal: 用户查询
- GetAccount / GetAllAccounts: 账户查询
- GetPositions: 持仓查询
- GetDeals: 成交记录查询
- GetAllOrders / GetOrder: 订单查询
- GetSymbol / GetAllSymbols: 品种查询 (使用 ManagerAPI 连接池)
- GetAllRequests / GetRequest / TotalRequest: Dealer 请求查询 (RequestFirst / RequestLock 属于 TradeService)
- StreamEvents: 实时事件流推送

特点:
- 独立连接池（高并发只读配置）
- 可横向扩展部署多实例
- 支持 Redis 缓存（可选，通过 REDIS_CACHE_ENABLED 开启）
"""
import logging
import time as time_module
import threading
from typing import Optional

import grpc
import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from cache import RedisCache, CacheKeys, CacheTTL
from mt5_utils import (
    SUCCESS, ERROR_INVALID_PARAM, ERROR_TIMEOUT, ERROR_GENERIC,
    ERROR_USER_NOT_FOUND,
    get_current_timestamp, mt5_error,
    build_user_detail, build_mt_user, build_mt_account,
    build_mt_order, build_mt_position, build_mt_deal, build_mt_request,
    build_mt_tick_short, build_mt_con_symbol,
)
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from mt5_singleflight import Singleflight, TooManyWaitersError

# TYPE_CHECKING 避免循环导入
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from pumping import PumpingManager

try:
    from pumping import EventType as _PumpingEventType
    _PUMPING_AVAILABLE = True
except ImportError:
    _PumpingEventType = None
    _PUMPING_AVAILABLE = False

logger = logging.getLogger(__name__)







class QueryService(BaseService, rpc.MT5ManagerServicer):
    """MT5 查询服务
    
    包含的方法:
    - User: GetUser, GetUsersFromGroup, GetUsersTotal
    - Account: GetAccount, GetAllAccounts
    - Position: GetPositions
    - Deal: GetDeals
    - Order: GetAllOrders, GetOrder, GetHistoryOrdersByTickets
    - Symbol: GetSymbol, GetAllSymbols (使用 ManagerAPI 连接池)
    - Groups: GetAllGroups
    - Dealer Request: GetAllRequests, GetRequest, TotalRequest (RequestFirst / RequestLock 属于 TradeService)

    缓存策略:
    - GetUser: 缓存 5 分钟
    - GetAccount: 缓存 15 秒
    - GetPositions: 缓存 60 秒
    - GetSymbol / GetAllSymbols: 缓存 6 小时
    """
    
    # 服务包含的方法列表 (根据 SERVICE_SPLIT_ARCHITECTURE.md 文档)
    METHODS = [
        # User
        "GetUser", "GetUsersFromGroup", "GetUsersTotal",
        # Account
        "GetAccount", "GetAllAccounts",
        # Position
        "GetPositions",
        # Deal
        "GetDeals",
        # Order
        "GetAllOrders", "GetOrder", "GetHistoryOrdersByTickets",
        # Symbol
        "GetSymbol", "GetAllSymbols",
        # Groups
        "GetAllGroups",
        # Dealer Requests
        "GetAllRequests", "GetRequest", "TotalRequest",
    ]
    
    def __init__(self, pool: MT5ConnectionPool, cache: Optional[RedisCache] = None,
                 pumping_manager: Optional['PumpingManager'] = None):
        super().__init__(pool)
        
        # Redis 缓存（用于 @with_cache 装饰器）
        self._cache = cache
        
        # Pumping 管理器：用于通过本地 Pump 缓存读取持仓数据 (PositionGet)
        # 比 PositionRequest (网络 RPC) 快几个数量级，且不会超时
        self._pumping = pumping_manager
        
        # Singleflight: 合并同一 login 的并发查询，且不浪费连接池资源
        # singleflight 包裹整个 "获取连接 + DLL 调用"，等待者无需获取连接
        self._singleflight = Singleflight()
        
        # 并发限制器: 限制 GetAllOrders 并发数, 避免连接池耗尽
        # 默认最大并发 = 连接池大小的一半, 确保其他方法也能获取连接
        import os
        max_concurrent = int(os.environ.get(
            "MT5_MAX_CONCURRENT_GET_ALL_ORDERS",
            str(max(pool.max_connections // 2, 5))
        ))
        self._get_all_orders_semaphore = threading.Semaphore(max_concurrent)
        
        # 线程池: 复用线程执行 GetAllOrders 的并行 MT5 DLL 调用
        # 避免每次请求创建 2 个新线程 (FetchOrders + FetchPositions)
        # 29 logins × 2 threads/s = 58 threads/s 创建/销毁 → 线程池复用
        from concurrent.futures import ThreadPoolExecutor
        orders_pool_size = int(os.environ.get("MT5_ORDERS_THREAD_POOL_SIZE", "10"))
        self._orders_executor = ThreadPoolExecutor(
            max_workers=orders_pool_size,
            thread_name_prefix="GetAllOrdersWorker",
        )
        
        # 后台缓存失效线程: 监听 pumping 持仓/成交事件，TP/SL 等服务端自动平仓时主动清除缓存
        # 避免用户必须等待 Redis 60s TTL 才看到持仓消失
        self._cache_invalidation_stop = threading.Event()
        self._cache_invalidation_thread = None
        if self._pumping and _PUMPING_AVAILABLE:
            self._start_cache_invalidation_listener()

        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info("QueryService initialized with %d methods, cache=%s, max_concurrent_orders=%d, orders_pool=%d", 
                    len(self.METHODS), cache_status, max_concurrent, orders_pool_size)
    
    def shutdown(self):
        """关闭服务，清理线程池"""
        logger.info("QueryService shutting down, cleaning up thread pool...")
        # 通知缓存失效监听线程退出
        self._cache_invalidation_stop.set()
        self._orders_executor.shutdown(wait=False)
        super().shutdown()

    def _start_cache_invalidation_listener(self):
        """启动后台缓存失效监听线程

        订阅 pumping 持仓/订单/成交事件，当 TP/SL 等服务端自动平仓触发时，
        立即清除对应 login 的 Redis 和内存缓存，避免等待 60s TTL 才刷新仓位数据。
        """
        invalidation_events = [
            _PumpingEventType.POSITION_ADD,
            _PumpingEventType.POSITION_UPDATE,
            _PumpingEventType.POSITION_DELETE,
            _PumpingEventType.ORDER_DELETE,
            _PumpingEventType.DEAL_ADD,
        ]

        def _run():
            sub_id = self._pumping.dispatcher.subscribe(invalidation_events, "cache_invalidator")
            logger.info("Cache invalidation listener started, events=%s", invalidation_events)
            try:
                while not self._cache_invalidation_stop.is_set():
                    try:
                        for event in self._pumping.dispatcher.get_events(sub_id, timeout=1.0):
                            if self._cache_invalidation_stop.is_set():
                                return
                            if event.event_type == _PumpingEventType.UNSUBSCRIBED:
                                logger.warning("Cache invalidator received UNSUBSCRIBED, re-subscribing")
                                sub_id = self._pumping.dispatcher.subscribe(invalidation_events, "cache_invalidator")
                                break
                            if event.event_type == _PumpingEventType.HEARTBEAT:
                                break

                            login = event.data.get('login', 0) if isinstance(event.data, dict) else 0
                            if login <= 0:
                                continue

                            # 清除 Redis 缓存
                            if self._cache and self._cache.enabled:
                                try:
                                    self._cache.delete(CacheKeys.orders(login, "Opened"))
                                    self._cache.delete(CacheKeys.orders(login, "PendingOnly"))
                                    self._cache.delete(CacheKeys.positions(login))
                                except Exception as e:
                                    logger.warning("Cache invalidation Redis error login=%d: %s", login, e)

                            logger.debug("Cache invalidated via pumping event=%s login=%d", event.event_type, login)

                    except Exception as e:
                        if not self._cache_invalidation_stop.is_set():
                            logger.warning("Cache invalidation listener loop error: %s", e)
                            # 持续异常时退避，防止无 sleep 热循环耗尽 CPU/内存
                            self._cache_invalidation_stop.wait(1.0)
            finally:
                try:
                    self._pumping.dispatcher.unsubscribe(sub_id)
                except Exception:
                    pass
                logger.info("Cache invalidation listener stopped")

        t = threading.Thread(target=_run, daemon=True, name="CacheInvalidator")
        t.start()
        self._cache_invalidation_thread = t
    
    def _timeout_error_response(self, method_name: str, error_msg: str):
        """生成超时错误响应"""
        # 根据方法名返回对应的错误响应
        response_map = {
            "GetUser": lambda: pb.GetUserResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.UserDetail()),
            "GetUsersFromGroup": lambda: pb.GetUsersFromGroupResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetUsersFromGroupResponse.Result(data=[])),
            "GetUsersTotal": lambda: pb.GetUsersTotalResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetUsersTotalResponse.Result(total=0)),
            "GetAccount": lambda: pb.GetAccountResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTAccount()),
            "GetAllAccounts": lambda: pb.GetAllAccountsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllAccountsResponse.Result(data=[])),
            "GetPositions": lambda: pb.GetPositionsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetPositionsResponse.Result(data=[])),
            "GetDeals": lambda: pb.GetDealsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetDealsResponse.Result(data=[])),
            "GetAllOrders": lambda: pb.GetAllOrdersResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllOrdersResponse.Result(data=[])),
            "GetOrder": lambda: pb.GetOrderResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTOrder()),
            "GetSymbol": lambda: pb.GetSymbolResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTConSymbol()),
            "GetAllSymbols": lambda: pb.GetAllSymbolsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllSymbolsResponse.Result(data=[])),
            "GetAllGroups": lambda: pb.GetAllGroupsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllGroupsResponse.Result(data=[])),
            "GetAllRequests": lambda: pb.GetAllRequestsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllRequestsResponse.Result(data=[])),
            "GetRequest": lambda: pb.GetRequestResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTRequest()),
            "RequestFirst": lambda: pb.RequestFirstResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTRequest()),
            "RequestLock": lambda: pb.RequestLockResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTRequest()),
            "TotalRequest": lambda: pb.TotalRequestResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.TotalRequestResponse.Result(total=0)),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()
    
    def _unknown_error_response(self, method_name: str, error_msg: str):
        """生成未知错误响应"""
        response_map = {
            "GetUser": lambda: pb.GetUserResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.UserDetail()),
            "GetUsersFromGroup": lambda: pb.GetUsersFromGroupResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetUsersFromGroupResponse.Result(data=[])),
            "GetUsersTotal": lambda: pb.GetUsersTotalResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetUsersTotalResponse.Result(total=0)),
            "GetAccount": lambda: pb.GetAccountResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTAccount()),
            "GetAllAccounts": lambda: pb.GetAllAccountsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllAccountsResponse.Result(data=[])),
            "GetPositions": lambda: pb.GetPositionsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetPositionsResponse.Result(data=[])),
            "GetDeals": lambda: pb.GetDealsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetDealsResponse.Result(data=[])),
            "GetAllOrders": lambda: pb.GetAllOrdersResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllOrdersResponse.Result(data=[])),
            "GetOrder": lambda: pb.GetOrderResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTOrder()),
            "GetSymbol": lambda: pb.GetSymbolResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTConSymbol()),
            "GetAllSymbols": lambda: pb.GetAllSymbolsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllSymbolsResponse.Result(data=[])),
            "GetAllGroups": lambda: pb.GetAllGroupsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllGroupsResponse.Result(data=[])),
            "GetAllRequests": lambda: pb.GetAllRequestsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllRequestsResponse.Result(data=[])),
            "GetRequest": lambda: pb.GetRequestResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTRequest()),
            "RequestFirst": lambda: pb.RequestFirstResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTRequest()),
            "RequestLock": lambda: pb.RequestLockResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTRequest()),
            "TotalRequest": lambda: pb.TotalRequestResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.TotalRequestResponse.Result(total=0)),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()
    
    # ========== User APIs ==========
    def GetUser(self, request, context):
        """获取单个用户信息

        优先级: Redis Cache → Pump 本地缓存 (UserGet) → Singleflight(UserRequest)
        缓存: 启用时缓存 5 分钟
        用户是否存在以网络路径 (UserRequest) 的结果为准，pump 本地 miss 只触发 fallback。
        """

        logger.debug("GetUser request login=%s", request.login)
        if not request.login:
            return pb.GetUserResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )

        # 1. Redis 缓存
        cache_key = CacheKeys.user(request.login)
        if self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetUser cache hit login=%s", request.login)
                return cached

        # 2. Pump 本地缓存 (UserGet)
        user = None
        source = "pump"
        if self._pumping:
            user = self._pumping.get_user(request.login)

        # 3. fallback: 连接池直连 (UserRequest)
        if user is None:
            source = "request"
            logger.info("GetUser cache miss, calling MT5: login=%s", request.login)

            def _fetch():
                with self._pool.get_connection() as conn:
                    return mt5_call_with_timeout(
                        lambda: conn.api.UserRequest(request.login),
                        timeout=10,
                        operation="UserRequest",
                    )

            try:
                user = self._singleflight.do(f"user:{request.login}", _fetch, timeout=15)
            except MT5TimeoutError as e:
                logger.error("GetUser timeout: %s", e)
                return pb.GetUserResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"MT5 API 超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
            except TooManyWaitersError as e:
                logger.warning("GetUser overloaded: login=%s error=%s", request.login, e)
                return pb.GetUserResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"服务繁忙，请稍后重试: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
            except Exception as e:
                logger.exception("GetUser error: login=%s error=%s", request.login, e)
                return pb.GetUserResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"获取失败: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )

            if not user:
                return pb.GetUserResponse(
                    ret_code=ERROR_USER_NOT_FOUND,
                    ret_msg="用户不存在",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )

        user_detail = build_user_detail(user)
        response = pb.GetUserResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=user_detail,
        )

        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.USER)

        logger.info("GetUser success: login=%s source=%s", request.login, source)
        return response
    
    @with_pool_connection
    def GetUsersFromGroup(self, request, context):
        """获取指定组的所有用户"""

        logger.debug("GetUsersFromGroup request group=%s", request.group)
        # mask 传空字符串会被当成"零匹配"返回 0 个，不指定分组时要用 "*" 通配符取全部
        group_name = request.group if request.group else "*"

        # 组成员全量拉取是重查询（压测 P95 ~900ms）；成员变更由
        # AddUser/UpdateUser 主动失效，短 TTL 兜底
        cache_key = CacheKeys.users_group(group_name)
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetUsersFromGroup cache hit group=%s", group_name)
            return cached

        api = self.api

        try:
            users = mt5_call_with_timeout(
                lambda: api.UserRequestByGroup(group_name),
                timeout=10,
                operation="UserRequestByGroup",
                singleflight_key=f"users_group:{group_name}"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetUsersFromGroup timeout: %s", e)
            return pb.GetUsersFromGroupResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetUsersFromGroupResponse.Result(data=[])
            )
        
        user_list = [build_mt_user(u) for u in users] if users else []

        logger.debug("GetUsersFromGroup success count=%s", len(user_list))
        response = pb.GetUsersFromGroupResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetUsersFromGroupResponse.Result(data=user_list)
        )
        # 空列表可能是 SDK 假阴性（mask 前科），不缓存
        if user_list and self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.USERS_GROUP)
        return response
    
    @with_pool_connection
    def GetUsersTotal(self, request, context):
        """获取用户总数"""

        logger.debug("GetUsersTotal request")

        # 全库计数要把用户数据整体拉回来，是最重的查询之一（压测实测
        # 200 并发下 P95 15s、7% 超时）；总数变化缓慢，用 Redis 短缓存
        # + singleflight 把并发收敛为最多一次真实拉取
        cache_key = CacheKeys.USERS_TOTAL
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetUsersTotal cache hit")
            return cached

        api = self.api

        try:
            # api.UserTotal() 和 GetAllSymbols 里的 SymbolGetArray 是同一类问题：
            # 基于连接的本地 pump 缓存，pump_mode=0 的连接池下永远返回 0，
            # 即使账户库里确有真实用户。
            # 优先 UserLogins("*")——只回传 login 数组，比回传全量用户对象的
            # UserRequestByGroup 轻一个数量级；SDK 绑定没有导出该方法时退回
            # GetUsersFromGroup 已验证可靠的 UserRequestByGroup。
            # 注意：mask 传空字符串会被当成"零匹配"返回 0 个，必须传 "*" 通配符
            if api.has_real_method("UserLogins"):
                entries = mt5_call_with_timeout(
                    lambda: api.UserLogins("*"),
                    timeout=10,
                    operation="UserLogins",
                    singleflight_key="users:total"
                )
            else:
                entries = mt5_call_with_timeout(
                    lambda: api.UserRequestByGroup("*"),
                    timeout=10,
                    operation="UserRequestByGroup",
                    singleflight_key="users:total"
                )
            total = len(entries) if entries else 0
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetUsersTotal timeout: %s", e)
            return pb.GetUsersTotalResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetUsersTotalResponse.Result(total=0)
            )

        logger.debug("GetUsersTotal success total=%s", total)
        response = pb.GetUsersTotalResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetUsersTotalResponse.Result(total=total)
        )
        if total > 0 and self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.USERS_TOTAL)
        return response
    
    # ========== Account APIs ==========
    def GetAccount(self, request, context):
        """获取账户信息
        
        缓存优先级: Redis Cache → Singleflight(Pool 连接 + UserAccountRequest)
        缓存: 启用时缓存 15 秒（账户余额变化较频繁）
        注意: force_request=true 时跳过缓存
        """
        
        logger.debug("GetAccount request login=%s force=%s", request.login, request.force_request)
        if not request.login:
            return pb.GetAccountResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTAccount()
            )
        
        # 1. 尝试从 Redis 缓存获取（force_request 时跳过）
        cache_key = CacheKeys.account(request.login)
        if not request.force_request and self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetAccount cache hit login=%s", request.login)
                return cached
        
        # 1.5 本地快路径：确认账户当前无持仓时，Equity 恒等于 Balance，没有浮动
        #     盈亏需要担心，可以放心用零网络延迟的本地 UserAccountGet。
        #     有持仓的账户绝不能走这条路——本地版本的 Equity 不含浮盈，会导致
        #     可用保证金算错，直接影响交易判断（跟 margin 轮询坚持用
        #     UserAccountRequest 而不用 UserAccountGetByLogins 是同一个原因）。
        if not request.force_request and self._pumping is not None:
            positions = self._pumping.get_positions(request.login)
            if positions == []:
                local_account = self._pumping.get_account_local(request.login)
                if local_account:
                    response = pb.GetAccountResponse(
                        ret_code=SUCCESS,
                        ret_msg="获取成功",
                        time_now=get_current_timestamp(),
                        result=build_mt_account(local_account)
                    )
                    if self._cache and self._cache.enabled:
                        self._cache.set(cache_key, response, ttl=CacheTTL.ACCOUNT)
                    logger.debug("GetAccount success login=%s (local, no positions)", request.login)
                    return response

        # 2. Singleflight 包裹 "获取连接 + DLL 调用" — cache miss
        logger.info("GetAccount cache miss, calling MT5: login=%s force=%s", request.login, request.force_request)
        #    只有执行者线程获取连接，等待者共享结果，不浪费连接池
        def _fetch():
            with self._pool.get_connection() as conn:
                return mt5_call_with_timeout(
                    lambda: conn.api.UserAccountRequest(request.login),
                    timeout=30,
                    operation="UserAccountRequest",
                )
        
        try:
            account = self._singleflight.do(
                f"account:{request.login}", _fetch, timeout=35
            )
        except MT5TimeoutError as e:
            # 连接已在 get_connection() 上下文管理器中被标记为 poisoned
            logger.error("GetAccount timeout: %s", e)
            return pb.GetAccountResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTAccount()
            )
        except TimeoutError as e:
            logger.error("GetAccount failed: %s", e)
            return pb.GetAccountResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"请求失败: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTAccount()
            )
        except Exception as e:
            logger.exception("GetAccount error: %s", e)
            return pb.GetAccountResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"获取失败: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTAccount()
            )
        
        if not account:
            return pb.GetAccountResponse(
                ret_code=ERROR_USER_NOT_FOUND,
                ret_msg="账户不存在",
                time_now=get_current_timestamp(),
                result=pb.MTAccount()
            )
        
        account_detail = build_mt_account(account)
        response = pb.GetAccountResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=account_detail
        )
        
        # 缓存成功响应 (提高 TTL 到 15s 减少 DLL 调用频率)
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.ACCOUNT)
        
        logger.info("GetAccount success: login=%s (from MT5)", request.login)
        return response
    
    @with_pool_connection
    def GetAllAccounts(self, request, context):
        """获取所有账户（支持分组和筛选）"""
        
        logger.info("GetAllAccounts request group=%s filter=%s", request.group, request.filter)
        api = self.api
        filter_type = 0  # All
        if request.filter == "MarginCall":
            filter_type = 1

        try:
            accounts = mt5_call_with_timeout(
                lambda: api.UserAccountRequestArray(request.group or "", filter_type),
                timeout=30,  # 批量查询给更长超时
                operation="UserAccountRequestArray"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetAllAccounts timeout: %s", e)
            return pb.GetAllAccountsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetAllAccountsResponse.Result(data=[])
            )
        
        account_list = [build_mt_account(acc) for acc in accounts] if accounts else []
        
        logger.info("GetAllAccounts success count=%s", len(account_list))
        return pb.GetAllAccountsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetAllAccountsResponse.Result(data=account_list)
        )
    
    # ========== Position APIs ==========
    def GetPositions(self, request, context):
        """获取持仓
        
        优先级: Redis Cache → Pump 本地缓存 (PositionGet) → Singleflight(PositionRequest)

        PositionGet 是 pump 本地读取（微秒级、不经网络）；Pump 不可用时才
        fallback 到 PositionRequest 网络 RPC。
        """
        
        logger.debug("GetPositions request: login=%s", request.login)
        if not request.login:
            return pb.GetPositionsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.GetPositionsResponse.Result(data=[])
            )
        
        # 1. 尝试从 Redis 缓存获取（force_refresh=true 时跳过，直取 Pump 实时数据/PositionRequest）
        cache_key = CacheKeys.positions(request.login)
        if self._cache and self._cache.enabled and not request.force_refresh:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetPositions cache hit: login=%s", request.login)
                return cached
        
        # 2. 优先尝试 Pump 本地缓存 (PositionGet = 本地读取，无网络延迟)
        positions = None
        source = "pump"
        if self._pumping:
            positions = self._pumping.get_positions(request.login)
            if positions is not None:
                logger.debug("GetPositions via PositionGet (pump local): login=%s count=%d",
                           request.login, len(positions))
        
        # 3. Pump 不可用时，fallback 到 PositionRequest（网络 RPC）
        if positions is None:
            source = "request"
            logger.info("GetPositions cache miss, fallback to PositionRequest (network RPC): login=%s", request.login)
            def _fetch():
                with self._pool.get_connection() as conn:
                    return mt5_call_with_timeout(
                        lambda: conn.api.PositionRequest(request.login),
                        timeout=30,
                        operation="PositionRequest",
                    )
            
            try:
                positions = self._singleflight.do(
                    f"position:{request.login}", _fetch, timeout=35
                )
            except MT5TimeoutError as e:
                logger.error("GetPositions timeout: login=%s error=%s", request.login, e)
                return pb.GetPositionsResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"MT5 API 超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetPositionsResponse.Result(data=[])
                )
            except TooManyWaitersError as e:
                logger.warning("GetPositions overloaded: login=%s error=%s", request.login, e)
                return pb.GetPositionsResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"服务繁忙，请稍后重试: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetPositionsResponse.Result(data=[])
                )
            except TimeoutError as e:
                logger.error("GetPositions failed: login=%s error=%s", request.login, e)
                return pb.GetPositionsResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"请求失败: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetPositionsResponse.Result(data=[])
                )
            except Exception as e:
                logger.exception("GetPositions error: login=%s error=%s", request.login, e)
                return pb.GetPositionsResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"获取失败: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetPositionsResponse.Result(data=[])
                )
        
        # positions 可能为 [] (空列表，正常) 或 False/None (API 失败)
        # 使用 is not False 区分空列表和失败
        position_list = [build_mt_position(pos) for pos in positions] if positions is not False and positions is not None else []
        
        logger.info("GetPositions success: login=%s count=%d source=%s", request.login, len(position_list), source)
        response = pb.GetPositionsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetPositionsResponse.Result(data=position_list)
        )
        
        # 写入缓存
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.POSITIONS)
            logger.debug("GetPositions cached for %ds: login=%s", CacheTTL.POSITIONS, request.login)
        
        return response
    
    # ========== Deal APIs ==========
    @with_pool_connection
    def GetDeals(self, request, context):
        """获取成交记录
        
        缓存策略 (按天):
        - 今天的数据: 从 Manager API 查询，短 TTL (60s)
        - 历史数据: 从 Redis 读取，长 TTL (30天)，如果没有则从 API 查并写入
        """
        import datetime
        
        from_time = getattr(request, 'from', 0) if getattr(request, 'from', 0) > 0 else 0
        to_time = request.to if request.to > 0 else 0
        logger.debug("GetDeals request login=%s from=%s to=%s", request.login, from_time, to_time)
        
        if not request.login:
            return pb.GetDealsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.GetDealsResponse.Result(data=[])
            )
        
        # 默认时间范围
        if from_time == 0:
            from_time = int(time_module.time()) - 30 * 24 * 3600  # 默认最近 30 天
        if to_time == 0:
            to_time = int(time_module.time()) + 24 * 3600  # 明天
        
        # 获取今天的日期边界 (UTC 0点)
        now = int(time_module.time())
        today_start = (now // 86400) * 86400  # 今天 00:00 UTC
        today_str = datetime.datetime.utcfromtimestamp(now).strftime("%Y%m%d")
        
        all_deals = []
        api = self.api
        
        # ========== 按天分割查询 ==========
        # 1. 历史天数据：优先从 Redis 读取
        if from_time < today_start:
            historical_deals = self._get_deals_historical(
                request.login, from_time, min(to_time, today_start), today_str
            )
            all_deals.extend(historical_deals)
        
        # 2. 今天数据：始终从 Manager API 查询
        if to_time >= today_start:
            today_from = max(from_time, today_start)
            today_deals = self._get_deals_today(request.login, today_from, to_time, today_str)
            all_deals.extend(today_deals)
        
        # 按时间排序（Deal ID 通常递增）
        all_deals.sort(key=lambda d: d.deal)
        
        logger.debug("GetDeals success count=%s (login=%s)", len(all_deals), request.login)
        return pb.GetDealsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetDealsResponse.Result(data=all_deals)
        )
    
    def _get_deals_today(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
        """获取今天的 deals - 从 Manager API 查询，短 TTL 缓存 (60s)
        """
        api = self.api
        
        # 尝试从缓存获取今天的数据
        cache_key = CacheKeys.deals_daily(login, today_str)
        if self._cache and self._cache.enabled:
            cached_deals = self._cache.get(cache_key)
            if cached_deals is not None:
                logger.debug("GetDeals today cache hit: login=%s date=%s count=%d", login, today_str, len(cached_deals))
                return cached_deals
        
        try:
            # singleflight key 用 today_str 而非精确到秒的 to_time，确保同一 login 同一天的并发请求可合并
            deals = mt5_call_with_timeout(
                lambda: api.DealRequest(login, from_time, to_time),
                timeout=30,
                operation="DealRequest",
                singleflight_key=f"deal_today:{login}:{today_str}",
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetDeals today timeout: %s", e)
            return []
        
        deal_list = [build_mt_deal(deal) for deal in deals] if deals else []
        
        # 写入缓存 (短 TTL)
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, deal_list, ttl=CacheTTL.DEALS)  # 60s
            logger.debug("GetDeals today cached: login=%s date=%s count=%d ttl=%ds", login, today_str, len(deal_list), CacheTTL.DEALS)
        
        return deal_list
    
    def _get_deals_historical(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
        """获取历史天的 deals - 优先从 Redis 批量读取，缺失的天一次性从 API 查询
        
        性能优化:
        - 使用 MGET 批量读取所有天的缓存 (1 次 Redis 往返代替 N 次)
        - 缺失的天合并为一次 DealRequest (1 次 MT5 调用代替 N 次)
        - 空数据也缓存，避免反复查询无成交的天
        """
        import datetime
        
        api = self.api
        
        # 1. 预计算所有需要查询的天
        days = []  # [(date_str, day_start, day_end), ...]
        current_ts = from_time
        while current_ts < to_time:
            date_str = datetime.datetime.utcfromtimestamp(current_ts).strftime("%Y%m%d")
            if date_str != today_str:
                day_start = (current_ts // 86400) * 86400
                day_end = day_start + 86400
                days.append((date_str, day_start, day_end))
            current_ts += 86400
        
        if not days:
            return []
        
        # 2. 批量读 Redis (1 次 MGET 代替 N 次 GET)
        cache_keys = [CacheKeys.deals_daily(login, d[0]) for d in days]
        cached_results = [None] * len(days)
        if self._cache and self._cache.enabled:
            cached_results = self._cache.mget(cache_keys)
        
        all_deals = []
        missing_days = []  # [(date_str, day_start, day_end), ...]
        
        for i, (date_str, day_start, day_end) in enumerate(days):
            if cached_results[i] is not None:
                all_deals.extend(cached_results[i])
            else:
                missing_days.append((date_str, day_start, day_end))
        
        if missing_days:
            logger.info("GetDeals historical: login=%s total_days=%d cached=%d missing=%d",
                        login, len(days), len(days) - len(missing_days), len(missing_days))
        
        # 3. 缺失的天：一次 DealRequest 查询整个范围，再按天拆分缓存
        if missing_days:
            range_start = missing_days[0][1]  # 最早的 day_start
            range_end = missing_days[-1][2]    # 最晚的 day_end
            
            try:
                deals = mt5_call_with_timeout(
                    lambda: api.DealRequest(login, range_start, range_end),
                    timeout=30,
                    operation="DealRequest",
                    singleflight_key=f"deal_hist:{login}:{range_start}:{range_end}",
                )
            except MT5TimeoutError as e:
                self._mark_conn_poisoned(e.operation)
                logger.error("GetDeals historical timeout: login=%s range=[%s~%s] error=%s",
                             login, missing_days[0][0], missing_days[-1][0], e)
                return all_deals
            
            # 按天拆分结果
            deals_by_day = {}
            if deals:
                for deal in deals:
                    # MT5 Deal 对象的时间字段是 Time (Unix timestamp)
                    deal_ts = getattr(deal, 'Time', 0)
                    if deal_ts <= 0:
                        continue
                    deal_date = datetime.datetime.utcfromtimestamp(deal_ts).strftime("%Y%m%d")
                    if deal_date not in deals_by_day:
                        deals_by_day[deal_date] = []
                    deals_by_day[deal_date].append(deal)
            
            # 逐天构建 protobuf + 写入缓存
            cache_to_write = {}
            for date_str, day_start, day_end in missing_days:
                raw_deals = deals_by_day.get(date_str, [])
                deal_list = [build_mt_deal(d) for d in raw_deals]
                all_deals.extend(deal_list)
                cache_to_write[CacheKeys.deals_daily(login, date_str)] = deal_list
            
            # 批量写入 Redis (Pipeline)
            if self._cache and self._cache.enabled and cache_to_write:
                self._cache.mset(cache_to_write, ttl=CacheTTL.DEALS_DAILY)
                logger.debug("GetDeals historical persisted: login=%s days=%d ttl=%ds",
                            login, len(cache_to_write), CacheTTL.DEALS_DAILY)
        
        return all_deals
    
    # ========== Order APIs ==========
    def GetAllOrders(self, request, context):
        """获取所有订单
        
        缓存策略:
        - Opened (活跃订单): 60 秒，从 Manager API 查询
        - History (历史订单): 按天缓存，今天从 API，历史从 Redis
        
        连接池优化 (不使用 @with_pool_connection):
        - Opened 类型: 每个 MT5 API 调用独立获取/释放连接,
          避免 OrderRequestOpen + PositionRequest 串行持有连接 60s
          单次连接持有时间从最大 60s 降至 30s, 大幅减少连接池耗尽风险
        - History 类型: 使用单个连接 (调用频次低, 大部分命中 Redis 缓存)
        """
        import datetime
        
        from_time = getattr(request, 'from', 0) if getattr(request, 'from', 0) > 0 else 0
        to_time = request.to if request.to > 0 else 0
        logger.debug("GetAllOrders request: login=%s from=%s to=%s type=%s",
                    request.login, from_time, to_time, request.type)
        
        # 缓存快速路径: 先查 Redis 缓存再争抢信号量, 避免 cache hit 也排队等待
        # force_refresh=true 时跳过缓存直查 MT5（账户迁移冻结窗口快照等强一致场景）
        if request.type in ("Opened", "PendingOnly") and not request.force_refresh:
            cache_key = CacheKeys.orders(request.login, request.type)
            if self._cache and self._cache.enabled:
                cached = self._cache.get(cache_key)
                if cached:
                    logger.debug("GetAllOrders cache hit (fast path): login=%s type=%s", request.login, request.type)
                    return cached
        
        # 并发限制: 避免大量 GetAllOrders 请求耗尽连接池
        acquired = self._get_all_orders_semaphore.acquire(timeout=5)
        if not acquired:
            logger.warning("GetAllOrders rejected: too many concurrent requests, login=%s", request.login)
            return pb.GetAllOrdersResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="请求过多，请稍后重试",
                time_now=get_current_timestamp(),
                result=pb.GetAllOrdersResponse.Result(data=[])
            )
        
        try:
            if request.type == "Opened":
                logger.info("GetAllOrders cache miss, fetching from MT5: login=%s type=%s", request.login, request.type)
                return self._get_all_orders_opened(request)
            elif request.type == "PendingOnly":
                logger.info("GetAllOrders cache miss, fetching from MT5: login=%s type=%s", request.login, request.type)
                return self._get_all_orders_pending_only(request)
            else:
                logger.info("GetAllOrders history request: login=%s from=%s to=%s", request.login, from_time, to_time)
                return self._get_all_orders_history(request, from_time, to_time)
        except TimeoutError as e:
            logger.error("GetAllOrders connection pool timeout: %s", e)
            return pb.GetAllOrdersResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"连接池超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetAllOrdersResponse.Result(data=[])
            )
        except Exception as e:
            logger.exception("GetAllOrders exception: %s", e)
            return pb.GetAllOrdersResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetAllOrdersResponse.Result(data=[])
            )
        finally:
            self._get_all_orders_semaphore.release()
    
    def _get_all_orders_opened(self, request):
        """获取活跃订单 - 并行执行 OrderRequestOpen + PositionRequest
        
        优化:
        - 线程池复用 (避免每次创建/销毁 2 个线程)
        - 最坏情况从串行 60s (30+30) 降至并行 30s
        """
        from concurrent.futures import Future
        
        # Redis 缓存 (double-check: 等待信号量期间可能已被其他线程填充)
        cache_key = CacheKeys.orders(request.login, request.type)
        if self._cache and self._cache.enabled and not request.force_refresh:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetAllOrders cache hit: login=%s type=%s", request.login, request.type)
                return cached
        
        # 并行执行 OrderRequestOpen 和 PositionRequest (使用线程池复用线程)
        def _fetch_orders():
            logger.debug("GetAllOrders calling OrderRequestOpen: login=%s", request.login)
            def _do_fetch_orders():
                with self._pool.get_connection() as conn:
                    return mt5_call_with_timeout(
                        lambda: conn.api.OrderRequestOpen(request.login),
                        timeout=30,
                        operation="OrderRequestOpen",
                    )
            return self._singleflight.do(
                f"order_open:{request.login}", _do_fetch_orders, timeout=35
            ) if request.login > 0 else []
        
        def _fetch_positions():
            if request.login <= 0:
                return []
            # 优先 Pump 本地读取 (微秒级, 无网络, 不会超时)
            if self._pumping:
                positions = self._pumping.get_positions(request.login)
                if positions is not None:
                    logger.debug("GetAllOrders positions via Pump local: login=%s count=%d",
                                request.login, len(positions))
                    return positions
            # Pump 不可用时 fallback 到 PositionRequest (网络 RPC)
            logger.debug("GetAllOrders fallback to PositionRequest: login=%s", request.login)
            def _do_fetch_positions():
                with self._pool.get_connection() as conn:
                    return mt5_call_with_timeout(
                        lambda: conn.api.PositionRequest(request.login),
                        timeout=30,
                        operation="PositionRequest",
                    )
            return self._singleflight.do(
                f"position:{request.login}", _do_fetch_positions, timeout=35
            )
        
        # 提交到线程池并行执行 (复用线程, 不再每次创建/销毁)
        future_orders: Future = self._orders_executor.submit(_fetch_orders)
        future_positions: Future = self._orders_executor.submit(_fetch_positions)
        
        # 处理 OrderRequestOpen 结果
        orders = None
        try:
            orders = future_orders.result(timeout=35)
        except MT5TimeoutError as e:
            logger.error("GetAllOrders OrderRequestOpen failed: login=%s error=%s", request.login, e)
            return pb.GetAllOrdersResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetAllOrdersResponse.Result(data=[])
            )
        except Exception as e:
            logger.error("GetAllOrders OrderRequestOpen error: login=%s error=%s", request.login, e)
            orders = []
        
        order_list = [build_mt_order(order) for order in orders] if orders is not None and orders is not False else []
        
        # 处理 PositionRequest 结果
        positions = None
        try:
            positions = future_positions.result(timeout=35)
        except Exception as e:
            logger.warning("GetAllOrders PositionRequest error: login=%s error=%s", request.login, e)
            positions = []
        
        if positions is not None and positions is not False and positions:
            for pos in positions:
                order_list.append(self._position_to_order(pos))
        
        logger.debug("GetAllOrders Opened (parallel): pending_orders=%d, positions=%d, total=%d", 
                   len(orders) if orders else 0, len(positions) if positions else 0, len(order_list))
        
        # 构建响应 & 写入缓存 (此时无连接被持有)
        response = pb.GetAllOrdersResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetAllOrdersResponse.Result(data=order_list)
        )
        # 写入 Redis 缓存
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.ORDERS)
            logger.debug("GetAllOrders cached for %ds: login=%s type=Opened", CacheTTL.ORDERS, request.login)
        return response
    
    def _get_all_orders_pending_only(self, request):
        """获取挂单 - 仅 OrderRequestOpen, 不获取仓位 (PositionRequest)
        
        用于 pushgw 轮询场景: pushgw 已通过 MT5BrokereePositionsV2 单独获取仓位,
        不需要在 GetAllOrders 中重复获取, 每个轮询周期节省 ~29 次 PositionRequest DLL 调用.
        """
        # Redis 缓存 (double-check: 等待信号量期间可能已被其他线程填充; force_refresh 时跳过)
        cache_key = CacheKeys.orders(request.login, request.type)
        if self._cache and self._cache.enabled and not request.force_refresh:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetAllOrders cache hit: login=%s type=%s", request.login, request.type)
                return cached
        
        # 仅调用 OrderRequestOpen (跳过 PositionRequest)
        logger.debug("GetAllOrders PendingOnly calling OrderRequestOpen: login=%s", request.login)
        orders = None
        try:
            def _do_fetch_orders():
                with self._pool.get_connection() as conn:
                    return mt5_call_with_timeout(
                        lambda: conn.api.OrderRequestOpen(request.login),
                        timeout=30,
                        operation="OrderRequestOpen",
                    )
            orders = self._singleflight.do(
                f"order_open:{request.login}", _do_fetch_orders, timeout=35
            ) if request.login > 0 else []
        except MT5TimeoutError as e:
            logger.error("GetAllOrders PendingOnly OrderRequestOpen failed: login=%s error=%s", request.login, e)
            return pb.GetAllOrdersResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetAllOrdersResponse.Result(data=[])
            )
        except Exception as e:
            logger.error("GetAllOrders PendingOnly OrderRequestOpen error: login=%s error=%s", request.login, e)
            orders = []
        
        order_list = [build_mt_order(order) for order in orders] if orders else []
        
        logger.debug("GetAllOrders PendingOnly: pending_orders=%d, login=%s", len(order_list), request.login)
        
        response = pb.GetAllOrdersResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetAllOrdersResponse.Result(data=order_list)
        )
        # 写入 Redis 缓存
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.ORDERS)
        return response
    
    def _get_all_orders_history(self, request, from_time, to_time):
        """获取历史订单 - 使用单个连接 (低频调用, 大部分命中 Redis 缓存)"""
        import datetime
        
        if from_time == 0:
            from_time = int(time_module.time()) - 30 * 24 * 3600  # 默认最近 30 天
        if to_time == 0:
            to_time = int(time_module.time()) + 24 * 3600
        
        # 获取今天的日期边界 (UTC 0点)
        now = int(time_module.time())
        today_start = (now // 86400) * 86400
        today_str = datetime.datetime.utcfromtimestamp(now).strftime("%Y%m%d")
        
        all_deals = []
        
        # 使用单个连接处理 History 查询 (低频调用, 大部分命中 Redis 缓存)
        with self._pool.get_connection() as conn:
            self._thread_local.current_conn = conn
            try:
                # 1. 历史天数据：优先从 Redis 读取
                if from_time < today_start:
                    historical_deals = self._get_orders_history_historical(
                        request.login, from_time, min(to_time, today_start), today_str
                    )
                    all_deals.extend(historical_deals)
                
                # 2. 今天数据：始终从 Manager API 查询
                if to_time >= today_start:
                    today_from = max(from_time, today_start)
                    today_deals = self._get_orders_history_today(request.login, today_from, to_time, today_str)
                    all_deals.extend(today_deals)
            finally:
                self._thread_local.current_conn = None
        # 连接已释放
        
        # 构建 ENTRY_IN 的映射：PositionID -> 开仓 Deal（用于获取开仓时间和开仓价格）
        entry_in_map = {}
        for deal in all_deals:
            entry = getattr(deal, 'entry', '')
            if entry in ("0", "ENTRY_IN"):
                pos_id = int(getattr(deal, 'position_id', 0))
                if pos_id > 0:
                    entry_in_map[pos_id] = deal
        
        # 将 ENTRY_OUT Deal 转换为 Order 格式，并补充开仓信息
        order_list = []
        for deal in all_deals:
            entry = getattr(deal, 'entry', '')
            if entry == "1" or entry == "ENTRY_OUT":
                pos_id = int(getattr(deal, 'position_id', 0))
                entry_in_deal = entry_in_map.get(pos_id) if pos_id > 0 else None
                order_list.append(self._deal_to_order_from_pb(deal, entry_in_deal=entry_in_deal))

        logger.debug("GetAllOrders success count=%s", len(order_list))
        return pb.GetAllOrdersResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetAllOrdersResponse.Result(data=order_list)
        )
    
    def _get_orders_history_today(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
        """获取今天的 orders history (deals) - 从 Manager API 查询，短 TTL 缓存 (60s)
        """
        api = self.api
        
        # 尝试从缓存获取今天的数据
        cache_key = CacheKeys.orders_history_daily(login, today_str)
        if self._cache and self._cache.enabled:
            cached_deals = self._cache.get(cache_key)
            if cached_deals is not None:
                logger.debug("GetAllOrders history today cache hit: login=%s date=%s count=%d", login, today_str, len(cached_deals))
                return cached_deals
        
        try:
            deals = mt5_call_with_timeout(
                lambda: api.DealRequest(login, from_time, to_time),
                timeout=30,
                operation="DealRequest"
            ) if login > 0 else []
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetAllOrders history today timeout: %s", e)
            return []
        
        deal_list = [build_mt_deal(deal) for deal in deals] if deals else []
        
        # 写入缓存 (短 TTL)
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, deal_list, ttl=CacheTTL.DEALS)  # 60s
            logger.debug("GetAllOrders history today cached: login=%s date=%s count=%d ttl=%ds", login, today_str, len(deal_list), CacheTTL.DEALS)
        
        return deal_list
    
    def _get_orders_history_historical(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
        """获取历史天的 orders history (deals) - 优先从 Redis 批量读取，缺失的天一次性从 API 查询

        - 使用 MGET 批量读取所有天的缓存 (1 次 Redis 往返代替 N 次)
        - 缺失的天合并为一次 DealRequest (1 次 MT5 调用代替 N 次)
        - 空数据也缓存，避免反复查询无成交的天
        """
        import datetime
        
        api = self.api
        
        # 1. 预计算所有需要查询的天
        days = []  # [(date_str, day_start, day_end), ...]
        current_ts = from_time
        while current_ts < to_time:
            date_str = datetime.datetime.utcfromtimestamp(current_ts).strftime("%Y%m%d")
            if date_str != today_str:
                day_start = (current_ts // 86400) * 86400
                day_end = day_start + 86400
                days.append((date_str, day_start, day_end))
            current_ts += 86400
        
        if not days:
            return []
        
        # 2. 批量读 Redis (1 次 MGET 代替 N 次 GET)
        cache_keys = [CacheKeys.orders_history_daily(login, d[0]) for d in days]
        cached_results = [None] * len(days)
        if self._cache and self._cache.enabled:
            cached_results = self._cache.mget(cache_keys)
        
        all_deals = []
        missing_days = []  # [(date_str, day_start, day_end), ...]
        
        for i, (date_str, day_start, day_end) in enumerate(days):
            if cached_results[i] is not None:
                all_deals.extend(cached_results[i])
            else:
                missing_days.append((date_str, day_start, day_end))
        
        if missing_days:
            logger.debug("GetAllOrders history historical: login=%s total_days=%d cached=%d missing=%d",
                        login, len(days), len(days) - len(missing_days), len(missing_days))
        
        # 3. 缺失的天：一次 DealRequest 查询整个范围，再按天拆分缓存
        if missing_days:
            range_start = missing_days[0][1]  # 最早的 day_start
            range_end = missing_days[-1][2]    # 最晚的 day_end
            
            try:
                deals = mt5_call_with_timeout(
                    lambda: api.DealRequest(login, range_start, range_end),
                    timeout=30,
                    operation="DealRequest",
                )
            except MT5TimeoutError as e:
                self._mark_conn_poisoned(e.operation)
                logger.error("GetAllOrders history historical timeout: login=%s range=[%s~%s] error=%s",
                             login, missing_days[0][0], missing_days[-1][0], e)
                return all_deals
            
            # 按天拆分结果
            deals_by_day = {}
            if deals:
                for deal in deals:
                    deal_ts = getattr(deal, 'Time', 0)
                    if deal_ts <= 0:
                        continue
                    deal_date = datetime.datetime.utcfromtimestamp(deal_ts).strftime("%Y%m%d")
                    if deal_date not in deals_by_day:
                        deals_by_day[deal_date] = []
                    deals_by_day[deal_date].append(deal)
            
            # 逐天构建 protobuf + 写入缓存
            cache_to_write = {}
            for date_str, day_start, day_end in missing_days:
                raw_deals = deals_by_day.get(date_str, [])
                deal_list = [build_mt_deal(d) for d in raw_deals]
                all_deals.extend(deal_list)
                cache_to_write[CacheKeys.orders_history_daily(login, date_str)] = deal_list
            
            # 批量写入 Redis (Pipeline)
            if self._cache and self._cache.enabled and cache_to_write:
                self._cache.mset(cache_to_write, ttl=CacheTTL.ORDERS_HISTORY_DAILY)
                logger.debug("GetAllOrders history historical persisted: login=%s days=%d ttl=%ds",
                            login, len(cache_to_write), CacheTTL.ORDERS_HISTORY_DAILY)
        
        return all_deals
    
    def _deal_to_order_from_pb(self, deal, entry_in_deal=None) -> pb.MTOrder:
        """将 pb.MTDeal 转换为 MTOrder 格式（用于按天缓存后的转换）"""
        # 从 pb.MTDeal 获取属性
        action = getattr(deal, 'action', 0)
        order_type = "0" if action == 0 else "1" if action == 1 else str(action)
        
        volume_ext = float(getattr(deal, 'volume_ext', 0))
        volume_lots = volume_ext / 100000000.0 if volume_ext > 0 else float(getattr(deal, 'volume', 0)) / 10000.0
        
        # 开仓信息（如果有配对的 ENTRY_IN）
        open_time = 0
        open_price = 0.0
        if entry_in_deal:
            open_time = int(getattr(entry_in_deal, 'time', 0))
            open_price = float(getattr(entry_in_deal, 'price', 0.0))
        
        return pb.MTOrder(
            order=int(getattr(deal, 'order', 0)),
            login=int(getattr(deal, 'login', 0)),
            symbol=str(getattr(deal, 'symbol', '')),
            type=order_type,
            volume_initial_lots=volume_lots,
            volume_current_lots=0.0,
            price_order=open_price,
            price_trigger=0.0,
            price_current=float(getattr(deal, 'price', 0.0)),
            price_sl=float(getattr(deal, 'price_sl', 0.0)),
            price_tp=float(getattr(deal, 'price_tp', 0.0)),
            time_setup=open_time,
            time_expiration=0,
            time_done=int(getattr(deal, 'time', 0)),
            state="ORDER_STATE_FILLED",
            comment=str(getattr(deal, 'comment', '')),
            external_id=str(getattr(deal, 'external_id', '')),
            position_id=int(getattr(deal, 'position_id', 0)),
            contract_size=float(getattr(deal, 'contract_size', 0.0)),
            digits=int(getattr(deal, 'digits', 0)),
            digits_currency=int(getattr(deal, 'digits_currency', 0)),
            profit=float(getattr(deal, 'profit', 0.0)),
            storage=float(getattr(deal, 'storage', 0.0)),
            commission=float(getattr(deal, 'commission', 0.0)),
            fee=float(getattr(deal, 'fee', 0.0)),
            price_open=open_price,
        )
    
    def _position_to_order(self, position) -> pb.MTOrder:
        """将 Position 转换为 Order 格式"""
        # 处理 Action 枚举：直接转换为字符串类型值
        action = getattr(position, "Action", 0)
        # MT5 Action 枚举值：0=buy, 1=sell
        order_type = "0" if action == 0 else "1" if action == 1 else str(action)
        
        # Position.Volume 和 VolumeExt 的转换
        # VolumeExt 是扩展精度（0.00000001手），Volume 是标准精度（0.0001手）
        volume_ext = float(getattr(position, "VolumeExt", 0))
        volume_lots = volume_ext / 100000000.0 if volume_ext > 0 else float(getattr(position, "Volume", 0)) / 10000.0
        
        return pb.MTOrder(
            order=int(getattr(position, "Position", 0)),
            login=int(getattr(position, "Login", 0)),
            symbol=str(getattr(position, "Symbol", "")),
            type=order_type,
            volume_initial_lots=volume_lots,
            volume_current_lots=volume_lots,
            price_order=float(getattr(position, "PriceOpen", 0.0)),
            price_trigger=0.0,
            price_current=float(getattr(position, "PriceCurrent", 0.0)),
            price_sl=float(getattr(position, "PriceSL", 0.0)),
            price_tp=float(getattr(position, "PriceTP", 0.0)),
            time_setup=int(getattr(position, "TimeCreate", 0)),
            time_expiration=0,
            time_done=0,
            state="ORDER_STATE_FILLED",  # 持仓状态为已成交
            comment=str(getattr(position, "Comment", "")),
            external_id=str(getattr(position, "ExternalID", "")),
            # Position 特有字段
            position_id=int(getattr(position, "Position", 0)),
            contract_size=float(getattr(position, "ContractSize", 0.0)),
            digits=int(getattr(position, "Digits", 0)),
            digits_currency=int(getattr(position, "DigitsCurrency", 0)),
            # 补充字段 - 用于客户端完整展示
            reason=str(getattr(position, "Reason", "")),
            expert_id=int(getattr(position, "ExpertID", 0)),
            time_setup_msc=int(getattr(position, "TimeCreateMsc", 0)),
            time_done_msc=0,
            dealer=int(getattr(position, "Dealer", 0)),
        )
    
    def _deal_to_order(self, deal, entry_in_deal=None) -> pb.MTOrder:
        """将 Deal 转换为 Order 格式
        
        Args:
            deal: ENTRY_OUT 平仓成交记录
            entry_in_deal: 对应的 ENTRY_IN 开仓成交记录（可选，用于获取开仓时间和价格）
        """
        action = str(getattr(deal, "Action", ""))
        order_type = "0" if action in ["0", "DEAL_BUY"] else "1" if action in ["1", "DEAL_SELL"] else action
        
        # VolumeExt 是扩展精度（0.00000001手），Volume 是标准精度（0.0001手）
        volume_ext = float(getattr(deal, "VolumeExt", 0))
        volume_lots = volume_ext / 100000000.0 if volume_ext > 0 else float(getattr(deal, "Volume", 0)) / 10000.0
        
        # Deal.Time 是平仓成交时间 → time_done
        close_time = int(getattr(deal, "Time", 0))
        close_time_msc = int(getattr(deal, "TimeMsc", 0))
        
        # 从 ENTRY_IN deal 获取开仓时间和开仓价格
        if entry_in_deal:
            open_time = int(getattr(entry_in_deal, "Time", 0))
            open_time_msc = int(getattr(entry_in_deal, "TimeMsc", 0))
            open_price = float(getattr(entry_in_deal, "Price", 0.0))
        else:
            # 没有找到对应的 ENTRY_IN deal，开仓时间未知
            open_time = 0
            open_time_msc = 0
            open_price = 0.0
        
        return pb.MTOrder(
            order=int(getattr(deal, "Order", 0)),
            login=int(getattr(deal, "Login", 0)),
            symbol=str(getattr(deal, "Symbol", "")),
            type=order_type,
            volume_initial_lots=volume_lots,
            volume_current_lots=volume_lots,
            price_order=open_price,
            price_trigger=0.0,
            price_current=float(getattr(deal, "Price", 0.0)),
            price_sl=float(getattr(deal, "PriceSL", 0.0)),
            price_tp=float(getattr(deal, "PriceTP", 0.0)),
            time_setup=open_time,
            time_expiration=0,
            time_done=close_time,
            state="ORDER_STATE_FILLED",
            comment=str(getattr(deal, "Comment", "")),
            external_id=str(getattr(deal, "ExternalID", "")),
            # 补充 Deal 特有字段
            position_id=int(getattr(deal, "PositionID", 0)),
            contract_size=float(getattr(deal, "ContractSize", 0.0)),
            digits=int(getattr(deal, "Digits", 0)),
            digits_currency=int(getattr(deal, "DigitsCurrency", 0)),
            reason=str(getattr(deal, "Reason", "")),
            expert_id=int(getattr(deal, "ExpertID", 0)),
            time_setup_msc=open_time_msc,
            time_done_msc=close_time_msc,
            dealer=int(getattr(deal, "Dealer", 0)),
            rate_margin=float(getattr(deal, "RateMargin", 0.0)),
            # Deal 盈亏数据
            profit=float(getattr(deal, "Profit", 0.0)),
            storage=float(getattr(deal, "Storage", 0.0)),
            commission=float(getattr(deal, "Commission", 0.0)),
            fee=float(getattr(deal, "Fee", 0.0)),
            profit_raw=float(getattr(deal, "ProfitRaw", 0.0)),
            rate_profit=float(getattr(deal, "RateProfit", 0.0)),
            price_open=open_price,
        )
    
    @with_pool_connection
    def GetOrder(self, request, context):
        """获取单个订单"""
        
        logger.debug("GetOrder request order_id=%s", request.order_id)
        if not request.order_id or request.order_id <= 0:
            return pb.GetOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Order ID 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTOrder()
            )
        
        api = self.api
        
        try:
            order = mt5_call_with_timeout(
                lambda: api.OrderRequest(request.order_id),
                timeout=10,
                operation="OrderRequest"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetOrder timeout: %s", e)
            return pb.GetOrderResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTOrder()
            )
        
        if not order:
            return pb.GetOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="订单不存在",
                time_now=get_current_timestamp(),
                result=pb.MTOrder()
            )
        
        order_detail = build_mt_order(order)
        logger.debug("GetOrder success order_id=%s", request.order_id)
        return pb.GetOrderResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=order_detail
        )
    
    @with_pool_connection
    def GetHistoryOrdersByTickets(self, request, context):
        """按 ticket 列表批量查询历史订单
        
        底层使用 MT5Manager.HistoryRequestByTickets(ticket_list)，
        直接按 order ticket 查历史，不需要时间范围。
        支持批量查询（单次最多建议 100 个）。
        """
        tickets = list(request.tickets)
        logger.debug("GetHistoryOrdersByTickets request tickets=%s", tickets)
        
        if not tickets:
            return pb.GetHistoryOrdersByTicketsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="tickets 不能为空",
                time_now=get_current_timestamp(),
                result=pb.GetHistoryOrdersByTicketsResponse.Result(data=[])
            )
        
        api = self.api
        
        try:
            orders = mt5_call_with_timeout(
                lambda: api.HistoryRequestByTickets(tickets),
                timeout=30,
                operation="HistoryRequestByTickets"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetHistoryOrdersByTickets timeout: %s", e)
            return pb.GetHistoryOrdersByTicketsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetHistoryOrdersByTicketsResponse.Result(data=[])
            )
        
        if not orders:
            logger.debug("GetHistoryOrdersByTickets no orders found for tickets=%s", tickets)
            return pb.GetHistoryOrdersByTicketsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="未找到对应的历史订单",
                time_now=get_current_timestamp(),
                result=pb.GetHistoryOrdersByTicketsResponse.Result(data=[])
            )
        
        order_list = [build_mt_order(o) for o in orders]
        logger.debug("GetHistoryOrdersByTickets success count=%s tickets=%s", len(order_list), tickets)
        return pb.GetHistoryOrdersByTicketsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetHistoryOrdersByTicketsResponse.Result(data=order_list)
        )

    # ========== Dealer Request APIs ==========
    @with_pool_connection
    def GetAllRequests(self, request, context):
        """获取所有 Dealer 请求"""
        
        logger.debug("GetAllRequests request")
        api = self.api
        
        try:
            requests = mt5_call_with_timeout(
                lambda: api.RequestGetAll(),
                timeout=10,
                operation="RequestGetAll"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetAllRequests timeout: %s", e)
            return pb.GetAllRequestsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetAllRequestsResponse.Result(data=[])
            )
        
        request_list = [build_mt_request(req) for req in requests] if requests else []
        
        logger.debug("GetAllRequests success count=%s", len(request_list))
        return pb.GetAllRequestsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetAllRequestsResponse.Result(data=request_list)
        )
    
    @with_pool_connection
    def GetRequest(self, request, context):
        """获取单个 Dealer 请求"""
        
        logger.debug("GetRequest request id=%s", getattr(request, 'id', None))
        if not getattr(request, 'id', None) or request.id <= 0:
            return pb.GetRequestResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Request ID 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )
        
        api = self.api
        
        try:
            req = mt5_call_with_timeout(
                lambda: api.RequestGet(request.id),
                timeout=10,
                operation="RequestGet"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetRequest timeout: %s", e)
            return pb.GetRequestResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )
        
        if not req:
            return pb.GetRequestResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="请求不存在",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )
        
        request_detail = build_mt_request(req)
        logger.debug("GetRequest success id=%s", request.id)
        return pb.GetRequestResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=request_detail
        )
    
    @with_pool_connection
    def TotalRequest(self, request, context):
        """获取 Dealer 请求总数"""
        
        logger.debug("TotalRequest request")
        api = self.api
        
        try:
            total = mt5_call_with_timeout(
                lambda: api.RequestTotal(),
                timeout=10,
                operation="RequestTotal"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("TotalRequest timeout: %s", e)
            return pb.TotalRequestResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.TotalRequestResponse.Result(total=0)
            )
        
        logger.debug("TotalRequest success total=%s", total)
        return pb.TotalRequestResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.TotalRequestResponse.Result(total=total)
        )
    
    # ========== StreamEvents 归属于 NotificationService ==========
    # 根据 SERVICE_SPLIT_ARCHITECTURE.md，StreamEvents 归属于 mt5-notification (订单) 服务

    # ========== Group APIs ==========
    @with_pool_connection
    def GetAllGroups(self, request, context):
        """获取所有分组
        
        使用连接池获取 ManagerAPI 连接
        返回 MT5 服务器上配置的所有交易分组信息
        
        缓存策略: 10 分钟 (Groups 配置几乎不变)
        """
        logger.debug("GetAllGroups request: pattern=*")
        
        # 尝试从缓存获取
        cache_key = CacheKeys.GROUPS_ALL
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetAllGroups cache hit")
            return cached
        
        api = self.api
        if not api:
            logger.error("GetAllGroups failed: No connection available")
            return pb.GetAllGroupsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg="无可用连接",
                time_now=get_current_timestamp(),
                result=pb.GetAllGroupsResponse.Result(data=[])
            )
        
        groups = []
        
        try:
            # 使用 ManagerAPI 的 GroupRequestArray 直接从服务器请求所有分组。
            # 走 group_request_array 复合操作而不是裸 GroupRequestArray——
            # MTConGroup.SymbolGet()/SymbolTotal()+SymbolNext(pos) 是方法不是
            # 数据字段，worker 序列化返回值时会把方法过滤掉，一旦 group 对象
            # 序列化完传回主进程，这几个取 symbol 覆盖列表的方法就再也调用
            # 不到了；复合操作在 worker 内、对象还活着的时候把每个 group 的
            # symbol 列表一并取出来打包返回。
            logger.debug("GetAllGroups calling GroupRequestArray: pattern=*")
            # singleflight：缓存冷失时并发请求会全部 miss 同时打到 MT5
            # （压测实测 10 个并发各自跑一遍 ~1s 的全量拉取），合并为一次
            group_entries = mt5_call_with_timeout(
                lambda: api.group_request_array("*"),
                timeout=30,
                operation="GroupRequestArray",
                singleflight_key="groups:all"
            )

            # 获取 LastError 以便诊断问题
            last_error = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "N/A"
            logger.debug("GetAllGroups GroupRequestArray result: type=%s, value=%s, last_error=%s",
                       type(group_entries).__name__,
                       f"list[{len(group_entries)}]" if isinstance(group_entries, list) else group_entries,
                       last_error)

            # GroupRequestArray 返回 False 表示失败，返回列表表示成功
            if group_entries is False:
                logger.error("GetAllGroups failed: GroupRequestArray returned False, last_error=%s", last_error)
                return pb.GetAllGroupsResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"GroupRequestArray 调用失败: {last_error}",
                    time_now=get_current_timestamp(),
                    result=pb.GetAllGroupsResponse.Result(data=[])
                )

            # 如果返回空列表，也记录警告
            if not group_entries:
                logger.warning("GetAllGroups: GroupRequestArray returned empty list, last_error=%s", last_error)

            logger.debug("GroupRequestArray returned %d groups", len(group_entries) if group_entries else 0)

            for entry in (group_entries or []):
                group = entry.group
                raw_symbols = entry.symbols

                group_symbols = []
                for symbol_cfg in (raw_symbols or []):
                    path = (
                        getattr(symbol_cfg, 'Path', None)
                        or getattr(symbol_cfg, 'path', None)
                        or ""
                    )
                    spread_diff = (
                        getattr(symbol_cfg, 'SpreadDiff', None)
                        or getattr(symbol_cfg, 'spreadDiff', None)
                        or getattr(symbol_cfg, 'spread_diff', None)
                        or 0
                    )
                    spread_diff_balance = (
                        getattr(symbol_cfg, 'SpreadDiffBalance', None)
                        or getattr(symbol_cfg, 'spreadDiffBalance', None)
                        or getattr(symbol_cfg, 'spread_diff_balance', None)
                        or 0
                    )

                    group_symbols.append(pb.MTConGroupSymbol(
                        path=str(path),
                        spread_diff=int(spread_diff),
                        spread_diff_balance=int(spread_diff_balance),
                    ))

                # MTConGroup 属性名 (根据 _core.pyi):
                # Group, Currency, Company, MarginCall, MarginStopOut, MarginMode, TradeFlags
                groups.append(pb.MTConGroup(
                    group=getattr(group, 'Group', '') or "",
                    currency=getattr(group, 'Currency', 'USD') or "USD",
                    description=getattr(group, 'Company', '') or "",  # MT5 用 Company 而非 Description
                    margin_call=int(getattr(group, 'MarginCall', 0) or 0),
                    margin_stopout=int(getattr(group, 'MarginStopOut', 0) or 0),
                    margin_mode=int(getattr(group, 'MarginMode', 0) or 0),
                    trade_rights=int(getattr(group, 'TradeFlags', 0) or 0),  # MT5 用 TradeFlags 而非 TradeRights
                    color=int(getattr(group, 'CurrencyDigits', 0) or 0),  # 没有 Color，用 CurrencyDigits
                    symbols=group_symbols,
                ))
            
            logger.debug("GetAllGroups success count=%d", len(groups))
            response = pb.GetAllGroupsResponse(
                ret_code=SUCCESS,
                ret_msg="success",
                time_now=get_current_timestamp(),
                result=pb.GetAllGroupsResponse.Result(data=groups)
            )
            
            # 写入缓存
            if self._cache and self._cache.enabled:
                self._cache.set(cache_key, response, ttl=CacheTTL.GROUPS)
                logger.debug("GetAllGroups cached for %ds", CacheTTL.GROUPS)
            
            return response
            
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetAllGroups timeout: pattern=* error=%s", e)
            return pb.GetAllGroupsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetAllGroupsResponse.Result(data=[])
            )
        except Exception as e:
            logger.exception("GetAllGroups exception")
            return pb.GetAllGroupsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {str(e)}",
                time_now=get_current_timestamp(),
                result=pb.GetAllGroupsResponse.Result(data=[])
            )

    # ========== Symbol APIs ==========
    @with_pool_connection
    def GetSymbol(self, request, context):
        """获取单个品种信息（使用 ManagerAPI 连接池）
        
        品种配置数据缓存 6 小时，几乎不变。
        """
        logger.debug("GetSymbol request name=%s", request.name)
        if not request.name:
            return pb.GetSymbolResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Symbol name 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTConSymbol()
            )
        
        # 尝试从缓存获取
        cache_key = CacheKeys.symbol(request.name)
        if self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetSymbol cache hit name=%s", request.name)
                return cached
        
        try:
            api = self.api
            # 走 symbol_request_full 复合操作而不是裸 SymbolRequest——
            # SessionTradeNext/SessionQuoteNext 是方法不是数据字段，worker 序列化
            # 会过滤掉方法，对象传回主进程后时段再也取不到（sessions 恒为空）；
            # 复合操作在 worker 内把时段抽取成纯数据一并返回。
            entry = mt5_call_with_timeout(
                lambda: api.symbol_request_full(request.name),
                timeout=10,
                operation="SymbolRequest"
            )
            logger.debug("GetSymbol: symbol_request_full(%s) returned %s (type=%s)",
                        request.name, entry, type(entry).__name__ if entry else "None")
            if not entry:
                return pb.GetSymbolResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg="品种不存在",
                    time_now=get_current_timestamp(),
                    result=pb.MTConSymbol()
                )

            symbol_detail = build_mt_con_symbol(
                entry.symbol,
                sessions_trade=entry.sessions_trade,
                sessions_quote=entry.sessions_quote,
            )
            
            response = pb.GetSymbolResponse(
                ret_code=SUCCESS,
                ret_msg="获取成功",
                time_now=get_current_timestamp(),
                result=symbol_detail
            )
            
            # 缓存成功响应
            if self._cache and self._cache.enabled:
                self._cache.set(cache_key, response, ttl=CacheTTL.SYMBOLS)
            
            logger.debug("GetSymbol success name=%s", request.name)
            return response
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetSymbol timeout: %s", e)
            return pb.GetSymbolResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTConSymbol()
            )
        except Exception as e:
            logger.exception("GetSymbol exception")
            return pb.GetSymbolResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {str(e)}",
                time_now=get_current_timestamp(),
                result=pb.MTConSymbol()
            )

    def GetAllSymbols(self, request, context):
        """获取所有品种（使用 ManagerAPI 连接池 + Redis 缓存）
        
        缓存策略: Redis 缓存 (6 小时)，品种配置几乎不变。
        
        注意: 不使用 @with_pool_connection，因为缓存命中时不需要连接
        """
        import time
        start_time = time.time()
        
        logger.debug("GetAllSymbols request...")
        
        # 1. 尝试 Redis 缓存
        cache_key = CacheKeys.SYMBOLS_ALL
        if self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                elapsed = (time.time() - start_time) * 1000
                logger.debug("GetAllSymbols Redis cache hit, total=%s, %.1fms", cached.result.total, elapsed)
                return cached
        
        # 2. 从 MT5 加载
        try:
            with self._pool.get_connection() as conn:
                api = conn.api
                # 首选 SymbolRequestArray：直接向 MT5 服务器发起网络请求，不依赖本地缓存，
                # 保证能看到刚通过 AdminAPI 创建/删除的品种。
                # SymbolGetArray/SymbolTotal/SymbolNext 基于连接的本地 pump 缓存，
                # pump_mode=0 的连接池下这份缓存只在连接建立时同步一次、之后不会再更新，
                # 曾导致新建品种永远不出现在 GetAllSymbols 里（不是"暂时未命中"，是永久性过期）。
                # 仅在网络请求失败/返回为空时才退回本地缓存，保证服务可用性优先于极致性能。
                raw_symbols = mt5_call_with_timeout(
                    lambda: api.SymbolRequestArray("*", ""),
                    timeout=30,
                    operation="SymbolRequestArray"
                )
                symbols = raw_symbols if raw_symbols else []
                logger.debug("GetAllSymbols: SymbolRequestArray returned %s symbols", len(symbols))

                if not symbols:
                    logger.warning("GetAllSymbols: SymbolRequestArray empty, falling back to SymbolGetArray (local pump cache)")
                    raw_symbols2 = mt5_call_with_timeout(
                        lambda: api.SymbolGetArray(),
                        timeout=30,
                        operation="SymbolGetArray"
                    )
                    symbols = raw_symbols2 if raw_symbols2 else []
                    logger.info("GetAllSymbols fallback: SymbolGetArray returned %d symbols", len(symbols))
            
            symbol_list = [build_mt_con_symbol(s) for s in symbols]
            
            elapsed = (time.time() - start_time) * 1000
            logger.info("GetAllSymbols loaded from MT5: %d symbols in %.1fms", len(symbol_list), elapsed)
            
            response = pb.GetAllSymbolsResponse(
                ret_code=SUCCESS,
                ret_msg="获取成功",
                time_now=get_current_timestamp(),
                result=pb.GetAllSymbolsResponse.Result(data=symbol_list, total=len(symbol_list))
            )
            
            if symbol_list:
                # 仅缓存非空结果，避免临时空结果被放大
                if self._cache and self._cache.enabled:
                    self._cache.set(cache_key, response, ttl=CacheTTL.SYMBOLS)
            else:
                logger.warning("GetAllSymbols returned empty list, skip caching")
            
            return response
            
        except MT5TimeoutError as e:
            logger.error("GetAllSymbols timeout: %s", e)
            return pb.GetAllSymbolsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetAllSymbolsResponse.Result(data=[])
            )
        except Exception as e:
            logger.exception("GetAllSymbols exception")
            return pb.GetAllSymbolsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {str(e)}",
                time_now=get_current_timestamp(),
                result=pb.GetAllSymbolsResponse.Result(data=[])
            )
