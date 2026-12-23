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
    
    METHODS = [
        "GetUser", "GetUsersFromGroup", "GetUsersTotal",
        "GetAccount", "GetAllAccounts",
        "GetPositions",
        "GetDeals",
        "GetAllOrders", "GetOrder", "GetHistoryOrdersByTickets",
        "GetSymbol", "GetAllSymbols",
        "GetAllGroups",
        "GetAllRequests", "GetRequest", "TotalRequest",
    ]
    
    def __init__(self, pool: MT5ConnectionPool, cache: Optional[RedisCache] = None,
                 pumping_manager: Optional['PumpingManager'] = None):
        super().__init__(pool)
        
        self._cache = cache
        
        self._pumping = pumping_manager
        
        self._singleflight = Singleflight()
        
        import os
        max_concurrent = int(os.environ.get(
            "MT5_MAX_CONCURRENT_GET_ALL_ORDERS",
            str(max(pool.max_connections // 2, 5))
        ))
        self._get_all_orders_semaphore = threading.Semaphore(max_concurrent)
        
        from concurrent.futures import ThreadPoolExecutor
        orders_pool_size = int(os.environ.get("MT5_ORDERS_THREAD_POOL_SIZE", "10"))
        self._orders_executor = ThreadPoolExecutor(
            max_workers=orders_pool_size,
            thread_name_prefix="GetAllOrdersWorker",
        )
        
        self._cache_invalidation_stop = threading.Event()
        self._cache_invalidation_thread = None
        if self._pumping and _PUMPING_AVAILABLE:
            self._start_cache_invalidation_listener()

        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info("QueryService initialized with %d methods, cache=%s, max_concurrent_orders=%d, orders_pool=%d", 
                    len(self.METHODS), cache_status, max_concurrent, orders_pool_size)
    
    def shutdown(self):
        logger.info("QueryService shutting down, cleaning up thread pool...")
        self._cache_invalidation_stop.set()
        self._orders_executor.shutdown(wait=False)
        super().shutdown()

    def _start_cache_invalidation_listener(self):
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
    
    def GetUser(self, request, context):

        logger.debug("GetUser request login=%s", request.login)
        if not request.login:
            return pb.GetUserResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )

        cache_key = CacheKeys.user(request.login)
        if self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetUser cache hit login=%s", request.login)
                return cached

        user = None
        source = "pump"
        if self._pumping:
            user = self._pumping.get_user(request.login)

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

        logger.debug("GetUsersFromGroup request group=%s", request.group)
        group_name = request.group if request.group else "*"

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
        if user_list and self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.USERS_GROUP)
        return response
    
    @with_pool_connection
    def GetUsersTotal(self, request, context):

        logger.debug("GetUsersTotal request")

        cache_key = CacheKeys.USERS_TOTAL
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetUsersTotal cache hit")
            return cached

        api = self.api

        try:
            # 空掩码匹配零个账户，全量查询需传 "*"。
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
    
    def GetAccount(self, request, context):
        
        logger.debug("GetAccount request login=%s force=%s", request.login, request.force_request)
        if not request.login:
            return pb.GetAccountResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTAccount()
            )
        
        cache_key = CacheKeys.account(request.login)
        if not request.force_request and self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetAccount cache hit login=%s", request.login)
                return cached
        
        # 仅在确认空仓时使用本地账户缓存，否则净值会漏掉浮动盈亏。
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

        logger.info("GetAccount cache miss, calling MT5: login=%s force=%s", request.login, request.force_request)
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
        
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.ACCOUNT)
        
        logger.info("GetAccount success: login=%s (from MT5)", request.login)
        return response
    
    @with_pool_connection
    def GetAllAccounts(self, request, context):
        
        logger.info("GetAllAccounts request group=%s filter=%s", request.group, request.filter)
        api = self.api
        filter_type = 0
        if request.filter == "MarginCall":
            filter_type = 1

        try:
            accounts = mt5_call_with_timeout(
                lambda: api.UserAccountRequestArray(request.group or "", filter_type),
                timeout=30,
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
    
    def GetPositions(self, request, context):
        
        logger.debug("GetPositions request: login=%s", request.login)
        if not request.login:
            return pb.GetPositionsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.GetPositionsResponse.Result(data=[])
            )
        
        cache_key = CacheKeys.positions(request.login)
        if self._cache and self._cache.enabled and not request.force_refresh:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetPositions cache hit: login=%s", request.login)
                return cached
        
        positions = None
        source = "pump"
        if self._pumping:
            positions = self._pumping.get_positions(request.login)
            if positions is not None:
                logger.debug("GetPositions via PositionGet (pump local): login=%s count=%d",
                           request.login, len(positions))
        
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
        
        position_list = [build_mt_position(pos) for pos in positions] if positions is not False and positions is not None else []
        
        logger.info("GetPositions success: login=%s count=%d source=%s", request.login, len(position_list), source)
        response = pb.GetPositionsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetPositionsResponse.Result(data=position_list)
        )
        
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.POSITIONS)
            logger.debug("GetPositions cached for %ds: login=%s", CacheTTL.POSITIONS, request.login)
        
        return response
    
    @with_pool_connection
    def GetDeals(self, request, context):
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
        
        if from_time == 0:
            from_time = int(time_module.time()) - 30 * 24 * 3600
        if to_time == 0:
            to_time = int(time_module.time()) + 24 * 3600
        
        now = int(time_module.time())
        today_start = (now // 86400) * 86400
        today_str = datetime.datetime.utcfromtimestamp(now).strftime("%Y%m%d")
        
        all_deals = []
        api = self.api
        
        if from_time < today_start:
            historical_deals = self._get_deals_historical(
                request.login, from_time, min(to_time, today_start), today_str
            )
            all_deals.extend(historical_deals)
        
        if to_time >= today_start:
            today_from = max(from_time, today_start)
            today_deals = self._get_deals_today(request.login, today_from, to_time, today_str)
            all_deals.extend(today_deals)
        
        all_deals.sort(key=lambda d: d.deal)
        
        logger.debug("GetDeals success count=%s (login=%s)", len(all_deals), request.login)
        return pb.GetDealsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetDealsResponse.Result(data=all_deals)
        )
    
    def _get_deals_today(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
        api = self.api
        
        cache_key = CacheKeys.deals_daily(login, today_str)
        if self._cache and self._cache.enabled:
            cached_deals = self._cache.get(cache_key)
            if cached_deals is not None:
                logger.debug("GetDeals today cache hit: login=%s date=%s count=%d", login, today_str, len(cached_deals))
                return cached_deals
        
        try:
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
        
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, deal_list, ttl=CacheTTL.DEALS)
            logger.debug("GetDeals today cached: login=%s date=%s count=%d ttl=%ds", login, today_str, len(deal_list), CacheTTL.DEALS)
        
        return deal_list
    
    def _get_deals_historical(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
        import datetime
        
        api = self.api
        
        days = []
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
        
        cache_keys = [CacheKeys.deals_daily(login, d[0]) for d in days]
        cached_results = [None] * len(days)
        if self._cache and self._cache.enabled:
            cached_results = self._cache.mget(cache_keys)
        
        all_deals = []
        missing_days = []
        
        for i, (date_str, day_start, day_end) in enumerate(days):
            if cached_results[i] is not None:
                all_deals.extend(cached_results[i])
            else:
                missing_days.append((date_str, day_start, day_end))
        
        if missing_days:
            logger.info("GetDeals historical: login=%s total_days=%d cached=%d missing=%d",
                        login, len(days), len(days) - len(missing_days), len(missing_days))
        
        if missing_days:
            range_start = missing_days[0][1]
            range_end = missing_days[-1][2]
            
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
            
            cache_to_write = {}
            for date_str, day_start, day_end in missing_days:
                raw_deals = deals_by_day.get(date_str, [])
                deal_list = [build_mt_deal(d) for d in raw_deals]
                all_deals.extend(deal_list)
                cache_to_write[CacheKeys.deals_daily(login, date_str)] = deal_list
            
            if self._cache and self._cache.enabled and cache_to_write:
                self._cache.mset(cache_to_write, ttl=CacheTTL.DEALS_DAILY)
                logger.debug("GetDeals historical persisted: login=%s days=%d ttl=%ds",
                            login, len(cache_to_write), CacheTTL.DEALS_DAILY)
        
        return all_deals
    
    def GetAllOrders(self, request, context):
        import datetime
        
        from_time = getattr(request, 'from', 0) if getattr(request, 'from', 0) > 0 else 0
        to_time = request.to if request.to > 0 else 0
        logger.debug("GetAllOrders request: login=%s from=%s to=%s type=%s",
                    request.login, from_time, to_time, request.type)
        
        if request.type in ("Opened", "PendingOnly") and not request.force_refresh:
            cache_key = CacheKeys.orders(request.login, request.type)
            if self._cache and self._cache.enabled:
                cached = self._cache.get(cache_key)
                if cached:
                    logger.debug("GetAllOrders cache hit (fast path): login=%s type=%s", request.login, request.type)
                    return cached
        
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
        from concurrent.futures import Future
        
        cache_key = CacheKeys.orders(request.login, request.type)
        if self._cache and self._cache.enabled and not request.force_refresh:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetAllOrders cache hit: login=%s type=%s", request.login, request.type)
                return cached
        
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
            if self._pumping:
                positions = self._pumping.get_positions(request.login)
                if positions is not None:
                    logger.debug("GetAllOrders positions via Pump local: login=%s count=%d",
                                request.login, len(positions))
                    return positions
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
        
        future_orders: Future = self._orders_executor.submit(_fetch_orders)
        future_positions: Future = self._orders_executor.submit(_fetch_positions)
        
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
        
        response = pb.GetAllOrdersResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetAllOrdersResponse.Result(data=order_list)
        )
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.ORDERS)
            logger.debug("GetAllOrders cached for %ds: login=%s type=Opened", CacheTTL.ORDERS, request.login)
        return response
    
    def _get_all_orders_pending_only(self, request):
        cache_key = CacheKeys.orders(request.login, request.type)
        if self._cache and self._cache.enabled and not request.force_refresh:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetAllOrders cache hit: login=%s type=%s", request.login, request.type)
                return cached
        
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
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.ORDERS)
        return response
    
    def _get_all_orders_history(self, request, from_time, to_time):
        import datetime
        
        if from_time == 0:
            from_time = int(time_module.time()) - 30 * 24 * 3600
        if to_time == 0:
            to_time = int(time_module.time()) + 24 * 3600
        
        now = int(time_module.time())
        today_start = (now // 86400) * 86400
        today_str = datetime.datetime.utcfromtimestamp(now).strftime("%Y%m%d")
        
        all_deals = []
        
        with self._pool.get_connection() as conn:
            self._thread_local.current_conn = conn
            try:
                if from_time < today_start:
                    historical_deals = self._get_orders_history_historical(
                        request.login, from_time, min(to_time, today_start), today_str
                    )
                    all_deals.extend(historical_deals)
                
                if to_time >= today_start:
                    today_from = max(from_time, today_start)
                    today_deals = self._get_orders_history_today(request.login, today_from, to_time, today_str)
                    all_deals.extend(today_deals)
            finally:
                self._thread_local.current_conn = None
        
        entry_in_map = {}
        for deal in all_deals:
            entry = getattr(deal, 'entry', '')
            if entry in ("0", "ENTRY_IN"):
                pos_id = int(getattr(deal, 'position_id', 0))
                if pos_id > 0:
                    entry_in_map[pos_id] = deal
        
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
        api = self.api
        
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
        
        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, deal_list, ttl=CacheTTL.DEALS)
            logger.debug("GetAllOrders history today cached: login=%s date=%s count=%d ttl=%ds", login, today_str, len(deal_list), CacheTTL.DEALS)
        
        return deal_list
    
    def _get_orders_history_historical(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
        import datetime
        
        api = self.api
        
        days = []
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
        
        cache_keys = [CacheKeys.orders_history_daily(login, d[0]) for d in days]
        cached_results = [None] * len(days)
        if self._cache and self._cache.enabled:
            cached_results = self._cache.mget(cache_keys)
        
        all_deals = []
        missing_days = []
        
        for i, (date_str, day_start, day_end) in enumerate(days):
            if cached_results[i] is not None:
                all_deals.extend(cached_results[i])
            else:
                missing_days.append((date_str, day_start, day_end))
        
        if missing_days:
            logger.debug("GetAllOrders history historical: login=%s total_days=%d cached=%d missing=%d",
                        login, len(days), len(days) - len(missing_days), len(missing_days))
        
        if missing_days:
            range_start = missing_days[0][1]
            range_end = missing_days[-1][2]
            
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
            
            cache_to_write = {}
            for date_str, day_start, day_end in missing_days:
                raw_deals = deals_by_day.get(date_str, [])
                deal_list = [build_mt_deal(d) for d in raw_deals]
                all_deals.extend(deal_list)
                cache_to_write[CacheKeys.orders_history_daily(login, date_str)] = deal_list
            
            if self._cache and self._cache.enabled and cache_to_write:
                self._cache.mset(cache_to_write, ttl=CacheTTL.ORDERS_HISTORY_DAILY)
                logger.debug("GetAllOrders history historical persisted: login=%s days=%d ttl=%ds",
                            login, len(cache_to_write), CacheTTL.ORDERS_HISTORY_DAILY)
        
        return all_deals
    
    def _deal_to_order_from_pb(self, deal, entry_in_deal=None) -> pb.MTOrder:
        action = getattr(deal, 'action', 0)
        order_type = "0" if action == 0 else "1" if action == 1 else str(action)
        
        volume_ext = float(getattr(deal, 'volume_ext', 0))
        volume_lots = volume_ext / 100000000.0 if volume_ext > 0 else float(getattr(deal, 'volume', 0))
        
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
        action = getattr(position, "Action", 0)
        order_type = "0" if action == 0 else "1" if action == 1 else str(action)
        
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
            state="ORDER_STATE_FILLED",
            comment=str(getattr(position, "Comment", "")),
            external_id=str(getattr(position, "ExternalID", "")),
            position_id=int(getattr(position, "Position", 0)),
            contract_size=float(getattr(position, "ContractSize", 0.0)),
            digits=int(getattr(position, "Digits", 0)),
            digits_currency=int(getattr(position, "DigitsCurrency", 0)),
            reason=str(getattr(position, "Reason", "")),
            expert_id=int(getattr(position, "ExpertID", 0)),
            time_setup_msc=int(getattr(position, "TimeCreateMsc", 0)),
            time_done_msc=0,
            dealer=int(getattr(position, "Dealer", 0)),
        )
    
    def _deal_to_order(self, deal, entry_in_deal=None) -> pb.MTOrder:
        action = str(getattr(deal, "Action", ""))
        order_type = "0" if action in ["0", "DEAL_BUY"] else "1" if action in ["1", "DEAL_SELL"] else action
        
        volume_ext = float(getattr(deal, "VolumeExt", 0))
        volume_lots = volume_ext / 100000000.0 if volume_ext > 0 else float(getattr(deal, "Volume", 0)) / 10000.0
        
        close_time = int(getattr(deal, "Time", 0))
        close_time_msc = int(getattr(deal, "TimeMsc", 0))
        
        if entry_in_deal:
            open_time = int(getattr(entry_in_deal, "Time", 0))
            open_time_msc = int(getattr(entry_in_deal, "TimeMsc", 0))
            open_price = float(getattr(entry_in_deal, "Price", 0.0))
        else:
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

    @with_pool_connection
    def GetAllRequests(self, request, context):
        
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
    

    @with_pool_connection
    def GetAllGroups(self, request, context):
        logger.debug("GetAllGroups request: pattern=*")
        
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
            logger.debug("GetAllGroups calling GroupRequestArray: pattern=*")
            group_entries = mt5_call_with_timeout(
                lambda: api.group_request_array("*"),
                timeout=30,
                operation="GroupRequestArray",
                singleflight_key="groups:all"
            )

            last_error = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "N/A"
            logger.debug("GetAllGroups GroupRequestArray result: type=%s, value=%s, last_error=%s",
                       type(group_entries).__name__,
                       f"list[{len(group_entries)}]" if isinstance(group_entries, list) else group_entries,
                       last_error)

            if group_entries is False:
                logger.error("GetAllGroups failed: GroupRequestArray returned False, last_error=%s", last_error)
                return pb.GetAllGroupsResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"GroupRequestArray 调用失败: {last_error}",
                    time_now=get_current_timestamp(),
                    result=pb.GetAllGroupsResponse.Result(data=[])
                )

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

                groups.append(pb.MTConGroup(
                    group=getattr(group, 'Group', '') or "",
                    currency=getattr(group, 'Currency', 'USD') or "USD",
                    description=getattr(group, 'Company', '') or "",
                    margin_call=int(getattr(group, 'MarginCall', 0) or 0),
                    margin_stopout=int(getattr(group, 'MarginStopOut', 0) or 0),
                    margin_mode=int(getattr(group, 'MarginMode', 0) or 0),
                    trade_rights=int(getattr(group, 'TradeFlags', 0) or 0),
                    color=int(getattr(group, 'CurrencyDigits', 0) or 0),
                    symbols=group_symbols,
                ))
            
            logger.debug("GetAllGroups success count=%d", len(groups))
            response = pb.GetAllGroupsResponse(
                ret_code=SUCCESS,
                ret_msg="success",
                time_now=get_current_timestamp(),
                result=pb.GetAllGroupsResponse.Result(data=groups)
            )
            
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

    @with_pool_connection
    def GetSymbol(self, request, context):
        logger.debug("GetSymbol request name=%s", request.name)
        if not request.name:
            return pb.GetSymbolResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Symbol name 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTConSymbol()
            )
        
        cache_key = CacheKeys.symbol(request.name)
        if self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetSymbol cache hit name=%s", request.name)
                return cached
        
        try:
            api = self.api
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
        import time
        start_time = time.time()
        
        logger.debug("GetAllSymbols request...")
        
        cache_key = CacheKeys.SYMBOLS_ALL
        if self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                elapsed = (time.time() - start_time) * 1000
                logger.debug("GetAllSymbols Redis cache hit, total=%s, %.1fms", cached.result.total, elapsed)
                return cached
        
        try:
            with self._pool.get_connection() as conn:
                api = conn.api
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
