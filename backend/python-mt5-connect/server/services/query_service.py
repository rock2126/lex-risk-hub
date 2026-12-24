import datetime
import logging
import threading
import time as time_module
from typing import Optional, TYPE_CHECKING

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from cache import RedisCache, CacheKeys, CacheTTL
from mt5_utils import (
    SUCCESS, ERROR_INVALID_PARAM, ERROR_TIMEOUT, ERROR_GENERIC,
    ERROR_NOT_FOUND, ERROR_USER_NOT_FOUND,
    get_current_timestamp, build_mt_user, build_mt_account,
    build_mt_order, build_mt_position, build_mt_deal, build_mt_request,
    build_mt_con_symbol,
)
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError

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
        "GetUser", "GetUsersByGroup", "GetUsersTotal",
        "GetAccount", "GetAccounts",
        "GetPositions",
        "GetOpenOrders", "GetOrder", "GetHistoryOrders", "GetHistoryOrdersByTickets",
        "GetDeals",
        "GetSymbol", "GetAllSymbols",
        "GetAllGroups",
        "GetDealerRequests", "GetDealerRequest", "GetDealerRequestsTotal",
    ]

    def __init__(self, pool: MT5ConnectionPool, cache: Optional[RedisCache] = None,
                 pumping_manager: Optional['PumpingManager'] = None):
        super().__init__(pool)

        self._cache = cache
        self._pumping = pumping_manager

        self._cache_invalidation_stop = threading.Event()
        self._cache_invalidation_thread = None
        if self._pumping and _PUMPING_AVAILABLE and self._cache and getattr(self._cache, "enabled", False):
            self._start_cache_invalidation_listener()

        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info("QueryService initialized with %d methods, cache=%s",
                    len(self.METHODS), cache_status)

    def shutdown(self):
        logger.info("QueryService shutting down...")
        self._cache_invalidation_stop.set()
        super().shutdown()

    def _start_cache_invalidation_listener(self):
        invalidation_events = [
            _PumpingEventType.POSITION_ADD,
            _PumpingEventType.POSITION_UPDATE,
            _PumpingEventType.POSITION_DELETE,
            _PumpingEventType.ORDER_ADD,
            _PumpingEventType.ORDER_UPDATE,
            _PumpingEventType.ORDER_DELETE,
            _PumpingEventType.DEAL_ADD,
        ]

        def _invalidate_logins(logins):
            if not logins or not self._cache or not self._cache.enabled:
                return
            keys = []
            for lg in logins:
                keys.append(CacheKeys.open_orders(lg))
                keys.append(CacheKeys.positions(lg))
            try:
                if hasattr(self._cache, "delete_many"):
                    self._cache.delete_many(keys)
                else:
                    for k in keys:
                        self._cache.delete(k)
            except Exception as e:
                logger.warning("Cache invalidation Redis error logins=%d: %s", len(logins), e)

        def _run():
            sub_id = self._pumping.dispatcher.subscribe(invalidation_events, "cache_invalidator")
            logger.info("Cache invalidation listener started, events=%s", invalidation_events)
            has_batches = callable(getattr(type(self._pumping.dispatcher), "get_event_batches", None))
            try:
                while not self._cache_invalidation_stop.is_set():
                    try:
                        if has_batches:
                            for batch in self._pumping.dispatcher.get_event_batches(sub_id, timeout=1.0, max_batch=256):
                                if self._cache_invalidation_stop.is_set():
                                    return
                                logins = set()
                                resub = False
                                hit_hb = False
                                for event in batch:
                                    if event.event_type == _PumpingEventType.UNSUBSCRIBED:
                                        resub = True
                                        break
                                    if event.event_type == _PumpingEventType.HEARTBEAT:
                                        hit_hb = True
                                        break
                                    login = event.data.get('login', 0) if isinstance(event.data, dict) else 0
                                    if login > 0:
                                        logins.add(login)
                                _invalidate_logins(logins)
                                if resub:
                                    logger.warning("Cache invalidator received UNSUBSCRIBED, re-subscribing")
                                    sub_id = self._pumping.dispatcher.subscribe(invalidation_events, "cache_invalidator")
                                    break
                                if hit_hb:
                                    break
                        else:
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

                                _invalidate_logins((login,))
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
            "GetUser": lambda: pb.GetUserResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTUser()),
            "GetUsersByGroup": lambda: pb.GetUsersByGroupResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetUsersByGroupResponse.Result(data=[])),
            "GetUsersTotal": lambda: pb.GetUsersTotalResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetUsersTotalResponse.Result(total=0)),
            "GetAccount": lambda: pb.GetAccountResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTAccount()),
            "GetAccounts": lambda: pb.GetAccountsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAccountsResponse.Result(data=[])),
            "GetPositions": lambda: pb.GetPositionsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetPositionsResponse.Result(data=[])),
            "GetOpenOrders": lambda: pb.GetOpenOrdersResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetOpenOrdersResponse.Result(data=[])),
            "GetOrder": lambda: pb.GetOrderResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTOrder()),
            "GetHistoryOrders": lambda: pb.GetHistoryOrdersResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetHistoryOrdersResponse.Result(data=[])),
            "GetHistoryOrdersByTickets": lambda: pb.GetHistoryOrdersByTicketsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetHistoryOrdersByTicketsResponse.Result(data=[])),
            "GetDeals": lambda: pb.GetDealsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetDealsResponse.Result(data=[])),
            "GetSymbol": lambda: pb.GetSymbolResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTConSymbol()),
            "GetAllSymbols": lambda: pb.GetAllSymbolsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllSymbolsResponse.Result(data=[])),
            "GetAllGroups": lambda: pb.GetAllGroupsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllGroupsResponse.Result(data=[])),
            "GetDealerRequests": lambda: pb.GetDealerRequestsResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetDealerRequestsResponse.Result(data=[])),
            "GetDealerRequest": lambda: pb.GetDealerRequestResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTRequest()),
            "GetDealerRequestsTotal": lambda: pb.GetDealerRequestsTotalResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.GetDealerRequestsTotalResponse.Result(total=0)),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()

    def _unknown_error_response(self, method_name: str, error_msg: str):
        response_map = {
            "GetUser": lambda: pb.GetUserResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTUser()),
            "GetUsersByGroup": lambda: pb.GetUsersByGroupResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetUsersByGroupResponse.Result(data=[])),
            "GetUsersTotal": lambda: pb.GetUsersTotalResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetUsersTotalResponse.Result(total=0)),
            "GetAccount": lambda: pb.GetAccountResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTAccount()),
            "GetAccounts": lambda: pb.GetAccountsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAccountsResponse.Result(data=[])),
            "GetPositions": lambda: pb.GetPositionsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetPositionsResponse.Result(data=[])),
            "GetOpenOrders": lambda: pb.GetOpenOrdersResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetOpenOrdersResponse.Result(data=[])),
            "GetOrder": lambda: pb.GetOrderResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTOrder()),
            "GetHistoryOrders": lambda: pb.GetHistoryOrdersResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetHistoryOrdersResponse.Result(data=[])),
            "GetHistoryOrdersByTickets": lambda: pb.GetHistoryOrdersByTicketsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetHistoryOrdersByTicketsResponse.Result(data=[])),
            "GetDeals": lambda: pb.GetDealsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetDealsResponse.Result(data=[])),
            "GetSymbol": lambda: pb.GetSymbolResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTConSymbol()),
            "GetAllSymbols": lambda: pb.GetAllSymbolsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllSymbolsResponse.Result(data=[])),
            "GetAllGroups": lambda: pb.GetAllGroupsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetAllGroupsResponse.Result(data=[])),
            "GetDealerRequests": lambda: pb.GetDealerRequestsResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetDealerRequestsResponse.Result(data=[])),
            "GetDealerRequest": lambda: pb.GetDealerRequestResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTRequest()),
            "GetDealerRequestsTotal": lambda: pb.GetDealerRequestsTotalResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.GetDealerRequestsTotalResponse.Result(total=0)),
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
                result=pb.MTUser()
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
                user = _fetch()
            except MT5TimeoutError as e:
                logger.error("GetUser timeout: %s", e)
                return pb.GetUserResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"MT5 API 超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.MTUser()
                )
            except Exception as e:
                logger.exception("GetUser error: login=%s error=%s", request.login, e)
                return pb.GetUserResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"获取失败: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.MTUser()
                )

            if not user:
                return pb.GetUserResponse(
                    ret_code=ERROR_USER_NOT_FOUND,
                    ret_msg="用户不存在",
                    time_now=get_current_timestamp(),
                    result=pb.MTUser()
                )

        user_detail = build_mt_user(user)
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

    def GetUsersByGroup(self, request, context):
        logger.debug("GetUsersByGroup request group=%s", request.group)
        group_name = request.group if request.group else "*"

        cache_key = CacheKeys.users_group(group_name)
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetUsersByGroup cache hit group=%s", group_name)
            return cached

        users = None
        if self._pumping and callable(getattr(type(self._pumping), "get_users_by_group", None)):
            pumped = self._pumping.get_users_by_group(group_name)
            if isinstance(pumped, (list, tuple)):
                users = pumped

        if users is None:
            try:
                from mt5_worker import RemoteAPI

                with self._pool.get_connection() as conn:
                    api = conn.api
                    if isinstance(api, RemoteAPI) and api.has_real_method("users_by_group_rows"):
                        users = mt5_call_with_timeout(
                            lambda: api.users_by_group_rows(group_name),
                            timeout=30,
                            operation="users_by_group_rows",
                        )
                    else:
                        users = mt5_call_with_timeout(
                            lambda: api.UserRequestByGroup(group_name),
                            timeout=30,
                            operation="UserRequestByGroup",
                        )
            except MT5TimeoutError as e:
                logger.error("GetUsersByGroup timeout: %s", e)
                return pb.GetUsersByGroupResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"MT5 API 超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetUsersByGroupResponse.Result(data=[])
                )
            except TimeoutError as e:
                logger.error("GetUsersByGroup pool timeout: %s", e)
                return pb.GetUsersByGroupResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"连接池超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetUsersByGroupResponse.Result(data=[])
                )
            except Exception as e:
                logger.exception("GetUsersByGroup error: %s", e)
                return pb.GetUsersByGroupResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"系统异常: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetUsersByGroupResponse.Result(data=[])
                )

        user_list = [build_mt_user(u) for u in users] if users else []

        logger.debug("GetUsersByGroup success count=%s", len(user_list))
        response = pb.GetUsersByGroupResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetUsersByGroupResponse.Result(data=user_list)
        )
        if user_list and self._cache and self._cache.enabled:
            self._cache.set(cache_key, response, ttl=CacheTTL.USERS_GROUP)
        return response

    def GetUsersTotal(self, request, context):
        logger.debug("GetUsersTotal request")

        cache_key = CacheKeys.USERS_TOTAL
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetUsersTotal cache hit")
            return cached

        total = None
        if self._pumping and hasattr(self._pumping, "get_users_total"):
            pumped_total = self._pumping.get_users_total()
            if isinstance(pumped_total, int) and pumped_total > 0:
                total = int(pumped_total)

        if total is None:
            try:
                from mt5_worker import RemoteAPI

                with self._pool.get_connection() as conn:
                    api = conn.api
                    if isinstance(api, RemoteAPI) and api.has_real_method("users_total"):
                        total = int(
                            mt5_call_with_timeout(
                                lambda: api.users_total(),
                                timeout=30,
                                operation="users_total",
                            )
                            or 0
                        )
                    else:
                        # 空掩码匹配零个账户，全量查询需传 "*"。
                        # UserLogins 依赖本地 Pumping 缓存，在 pump_mode=0 的连接池 Worker 上返回空/False，需回退远端 RPC。
                        entries = None
                        if api.has_real_method("UserLogins"):
                            entries = mt5_call_with_timeout(
                                lambda: api.UserLogins("*"),
                                timeout=10,
                                operation="UserLogins",
                            )
                        if not entries and (
                            not api.has_real_method("UserLogins")
                            or api.has_real_method("UserRequestByGroup")
                        ):
                            entries = mt5_call_with_timeout(
                                lambda: api.UserRequestByGroup("*"),
                                timeout=30,
                                operation="UserRequestByGroup",
                            )
                        total = len(entries) if entries else 0
            except MT5TimeoutError as e:
                logger.error("GetUsersTotal timeout: %s", e)
                return pb.GetUsersTotalResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"MT5 API 超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetUsersTotalResponse.Result(total=0)
                )
            except TimeoutError as e:
                logger.error("GetUsersTotal pool timeout: %s", e)
                return pb.GetUsersTotalResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"连接池超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetUsersTotalResponse.Result(total=0)
                )
            except Exception as e:
                logger.exception("GetUsersTotal error: %s", e)
                return pb.GetUsersTotalResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"系统异常: {e}",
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
        logger.debug("GetAccount request login=%s force_refresh=%s", request.login, request.force_refresh)
        if not request.login:
            return pb.GetAccountResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTAccount()
            )

        cache_key = CacheKeys.account(request.login)
        if not request.force_refresh and self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetAccount cache hit login=%s", request.login)
                return cached

        # 仅在确认空仓时使用本地账户缓存，否则净值会漏掉浮动盈亏。
        if not request.force_refresh and self._pumping is not None:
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

        logger.info("GetAccount cache miss, calling MT5: login=%s force_refresh=%s", request.login, request.force_refresh)

        def _fetch():
            with self._pool.get_connection() as conn:
                return mt5_call_with_timeout(
                    lambda: conn.api.UserAccountRequest(request.login),
                    timeout=30,
                    operation="UserAccountRequest",
                )

        try:
            account = _fetch()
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

    def GetAccounts(self, request, context):
        logger.info("GetAccounts request group=%s filter=%s", request.group, request.filter)
        filter_type = 1 if request.filter == "MarginCall" else 0
        accounts = None

        if filter_type == 0 and self._pumping and callable(getattr(type(self._pumping), "get_accounts_by_group", None)):
            pumped = self._pumping.get_accounts_by_group(request.group or "*")
            if isinstance(pumped, (list, tuple)):
                accounts = pumped

        if accounts is None:
            try:
                from mt5_worker import RemoteAPI

                with self._pool.get_connection() as conn:
                    api = conn.api
                    if isinstance(api, RemoteAPI) and api.has_real_method("accounts_by_group_rows"):
                        accounts = mt5_call_with_timeout(
                            lambda: api.accounts_by_group_rows(request.group or "", filter_type),
                            timeout=30,
                            operation="accounts_by_group_rows",
                        )
                    else:
                        accounts = mt5_call_with_timeout(
                            lambda: api.UserAccountRequestArray(request.group or "", filter_type),
                            timeout=30,
                            operation="UserAccountRequestArray"
                        )
            except MT5TimeoutError as e:
                logger.error("GetAccounts timeout: %s", e)
                return pb.GetAccountsResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"MT5 API 超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetAccountsResponse.Result(data=[])
                )
            except TimeoutError as e:
                logger.error("GetAccounts pool timeout: %s", e)
                return pb.GetAccountsResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"连接池超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetAccountsResponse.Result(data=[])
                )
            except Exception as e:
                logger.exception("GetAccounts error: %s", e)
                return pb.GetAccountsResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"系统异常: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.GetAccountsResponse.Result(data=[])
                )

        account_list = [build_mt_account(acc) for acc in accounts] if accounts else []

        logger.info("GetAccounts success count=%s", len(account_list))
        return pb.GetAccountsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetAccountsResponse.Result(data=account_list)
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
                positions = _fetch()
            except MT5TimeoutError as e:
                logger.error("GetPositions timeout: login=%s error=%s", request.login, e)
                return pb.GetPositionsResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"MT5 API 超时: {e}",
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

    def GetOpenOrders(self, request, context):
        logger.debug("GetOpenOrders request: login=%s force_refresh=%s", request.login, request.force_refresh)
        if not request.login or request.login <= 0:
            return pb.GetOpenOrdersResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.GetOpenOrdersResponse.Result(data=[])
            )

        cache_key = CacheKeys.open_orders(request.login)
        if not request.force_refresh and self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetOpenOrders cache hit: login=%s", request.login)
                return cached

        try:
            orders = None
            if not request.force_refresh and self._pumping and callable(getattr(type(self._pumping), "get_open_orders", None)):
                pumped = self._pumping.get_open_orders(request.login)
                if isinstance(pumped, (list, tuple)):
                    orders = pumped

            if orders is None:
                with self._pool.get_connection() as conn:
                    orders = mt5_call_with_timeout(
                        lambda: conn.api.OrderRequestOpen(request.login),
                        timeout=30,
                        operation="OrderRequestOpen",
                    )
            order_list = [build_mt_order(order) for order in orders] if orders else []

            logger.debug("GetOpenOrders success: login=%s count=%d", request.login, len(order_list))
            response = pb.GetOpenOrdersResponse(
                ret_code=SUCCESS,
                ret_msg="获取成功",
                time_now=get_current_timestamp(),
                result=pb.GetOpenOrdersResponse.Result(data=order_list)
            )
            if self._cache and self._cache.enabled:
                self._cache.set(cache_key, response, ttl=CacheTTL.ORDERS)
            return response
        except MT5TimeoutError as e:
            logger.error("GetOpenOrders OrderRequestOpen timeout: login=%s error=%s", request.login, e)
            return pb.GetOpenOrdersResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetOpenOrdersResponse.Result(data=[])
            )
        except TimeoutError as e:
            logger.error("GetOpenOrders timeout: login=%s error=%s", request.login, e)
            return pb.GetOpenOrdersResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"请求超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetOpenOrdersResponse.Result(data=[])
            )
        except Exception as e:
            logger.exception("GetOpenOrders exception: %s", e)
            return pb.GetOpenOrdersResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetOpenOrdersResponse.Result(data=[])
            )

    @with_pool_connection
    def GetHistoryOrders(self, request, context):
        from_time = request.from_time if request.from_time > 0 else 0
        to_time = request.to_time if request.to_time > 0 else 0
        logger.debug("GetHistoryOrders request login=%s from_time=%s to_time=%s",
                     request.login, from_time, to_time)

        if not request.login or request.login <= 0:
            return pb.GetHistoryOrdersResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.GetHistoryOrdersResponse.Result(data=[])
            )

        if from_time == 0:
            from_time = int(time_module.time()) - 30 * 24 * 3600
        if to_time == 0:
            to_time = int(time_module.time()) + 24 * 3600

        now = int(time_module.time())
        today_start = (now // 86400) * 86400
        today_str = datetime.datetime.utcfromtimestamp(now).strftime("%Y%m%d")

        all_orders = []

        if from_time < today_start:
            historical_orders = self._get_history_orders_historical(
                request.login, from_time, min(to_time, today_start), today_str
            )
            all_orders.extend(historical_orders)

        if to_time >= today_start:
            today_from = max(from_time, today_start)
            today_orders = self._get_history_orders_today(
                request.login, today_from, to_time, today_str
            )
            all_orders.extend(today_orders)

        all_orders.sort(key=lambda o: o.order)

        logger.debug("GetHistoryOrders success count=%s (login=%s)", len(all_orders), request.login)
        return pb.GetHistoryOrdersResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetHistoryOrdersResponse.Result(data=all_orders)
        )

    def _get_history_orders_today(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
        api = self.api

        cache_key = CacheKeys.history_orders_daily(login, today_str)
        if self._cache and self._cache.enabled:
            cached_orders = self._cache.get(cache_key)
            if cached_orders is not None:
                logger.debug("GetHistoryOrders today cache hit: login=%s date=%s count=%d",
                             login, today_str, len(cached_orders))
                return cached_orders

        try:
            orders = mt5_call_with_timeout(
                lambda: api.HistoryRequest(login, from_time, to_time),
                timeout=30,
                operation="HistoryRequest",
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetHistoryOrders today timeout: %s", e)
            return []

        order_list = [build_mt_order(order) for order in orders] if orders else []

        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, order_list, ttl=CacheTTL.DEALS)
            logger.debug("GetHistoryOrders today cached: login=%s date=%s count=%d ttl=%ds",
                         login, today_str, len(order_list), CacheTTL.DEALS)

        return order_list

    def _get_history_orders_historical(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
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

        cache_keys = [CacheKeys.history_orders_daily(login, d[0]) for d in days]
        cached_results = [None] * len(days)
        if self._cache and self._cache.enabled:
            cached_results = self._cache.mget(cache_keys)

        all_orders = []
        missing_days = []

        for i, (date_str, day_start, day_end) in enumerate(days):
            if cached_results[i] is not None:
                all_orders.extend(cached_results[i])
            else:
                missing_days.append((date_str, day_start, day_end))

        if missing_days:
            range_start = missing_days[0][1]
            range_end = missing_days[-1][2]
            try:
                orders = mt5_call_with_timeout(
                    lambda: api.HistoryRequest(login, range_start, range_end),
                    timeout=30,
                    operation="HistoryRequest",
                )
            except MT5TimeoutError as e:
                self._mark_conn_poisoned(e.operation)
                logger.error("GetHistoryOrders historical timeout: login=%s range=[%s~%s] error=%s",
                             login, missing_days[0][0], missing_days[-1][0], e)
                return all_orders

            orders_by_day = {}
            if orders:
                for order in orders:
                    order_ts = int(getattr(order, 'TimeDone', 0) or getattr(order, 'TimeSetup', 0))
                    if order_ts <= 0:
                        continue
                    order_date = datetime.datetime.utcfromtimestamp(order_ts).strftime("%Y%m%d")
                    orders_by_day.setdefault(order_date, []).append(order)

            cache_to_write = {}
            for date_str, _day_start, _day_end in missing_days:
                raw_orders = orders_by_day.get(date_str, [])
                order_list = [build_mt_order(o) for o in raw_orders]
                all_orders.extend(order_list)
                cache_to_write[CacheKeys.history_orders_daily(login, date_str)] = order_list

            if self._cache and self._cache.enabled and cache_to_write:
                self._cache.mset(cache_to_write, ttl=CacheTTL.HISTORY_ORDERS_DAILY)

        return all_orders

    @with_pool_connection
    def GetDeals(self, request, context):
        from_time = request.from_time if request.from_time > 0 else 0
        to_time = request.to_time if request.to_time > 0 else 0
        logger.debug("GetDeals request login=%s from_time=%s to_time=%s", request.login, from_time, to_time)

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
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetDeals today timeout: %s", e)
            return []

        deal_list = [build_mt_deal(deal) for deal in deals] if deals else []

        if self._cache and self._cache.enabled:
            self._cache.set(cache_key, deal_list, ttl=CacheTTL.DEALS)
            logger.debug("GetDeals today cached: login=%s date=%s count=%d ttl=%ds",
                         login, today_str, len(deal_list), CacheTTL.DEALS)

        return deal_list

    def _get_deals_historical(self, login: int, from_time: int, to_time: int, today_str: str) -> list:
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
                    deals_by_day.setdefault(deal_date, []).append(deal)

            cache_to_write = {}
            for date_str, _day_start, _day_end in missing_days:
                raw_deals = deals_by_day.get(date_str, [])
                deal_list = [build_mt_deal(d) for d in raw_deals]
                all_deals.extend(deal_list)
                cache_to_write[CacheKeys.deals_daily(login, date_str)] = deal_list

            if self._cache and self._cache.enabled and cache_to_write:
                self._cache.mset(cache_to_write, ttl=CacheTTL.DEALS_DAILY)
                logger.debug("GetDeals historical persisted: login=%s days=%d ttl=%ds",
                             login, len(cache_to_write), CacheTTL.DEALS_DAILY)

        return all_deals

    def GetOrder(self, request, context):
        logger.debug("GetOrder request order_ticket=%s", request.order_ticket)
        if not request.order_ticket or request.order_ticket <= 0:
            return pb.GetOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="order_ticket 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTOrder()
            )

        order = None
        if self._pumping and callable(getattr(type(self._pumping), "get_order", None)):
            order = self._pumping.get_order(request.order_ticket)

        if order is None:
            try:
                with self._pool.get_connection() as conn:
                    order = mt5_call_with_timeout(
                        lambda: conn.api.OrderRequest(request.order_ticket),
                        timeout=10,
                        operation="OrderRequest"
                    )
            except MT5TimeoutError as e:
                logger.error("GetOrder timeout: %s", e)
                return pb.GetOrderResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"MT5 API 超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.MTOrder()
                )
            except TimeoutError as e:
                logger.error("GetOrder pool timeout: %s", e)
                return pb.GetOrderResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"连接池超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.MTOrder()
                )
            except Exception as e:
                logger.exception("GetOrder error: %s", e)
                return pb.GetOrderResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"系统异常: {e}",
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
        logger.debug("GetOrder success order_ticket=%s", request.order_ticket)
        return pb.GetOrderResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=order_detail
        )

    @with_pool_connection
    def GetHistoryOrdersByTickets(self, request, context):
        tickets = list(request.order_tickets)
        logger.debug("GetHistoryOrdersByTickets request order_tickets=%s", tickets)

        if not tickets:
            return pb.GetHistoryOrdersByTicketsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="order_tickets 不能为空",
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
            logger.debug("GetHistoryOrdersByTickets no orders found for order_tickets=%s", tickets)
            return pb.GetHistoryOrdersByTicketsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="未找到对应的历史订单",
                time_now=get_current_timestamp(),
                result=pb.GetHistoryOrdersByTicketsResponse.Result(data=[])
            )

        order_list = [build_mt_order(o) for o in orders]
        logger.debug("GetHistoryOrdersByTickets success count=%s order_tickets=%s", len(order_list), tickets)
        return pb.GetHistoryOrdersByTicketsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetHistoryOrdersByTicketsResponse.Result(data=order_list)
        )

    @with_pool_connection
    def GetDealerRequests(self, request, context):
        logger.debug("GetDealerRequests request")
        api = self.api

        try:
            requests = mt5_call_with_timeout(
                lambda: api.RequestGetAll(),
                timeout=10,
                operation="RequestGetAll"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetDealerRequests timeout: %s", e)
            return pb.GetDealerRequestsResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetDealerRequestsResponse.Result(data=[])
            )

        request_list = [build_mt_request(req) for req in requests] if requests else []

        logger.debug("GetDealerRequests success count=%s", len(request_list))
        return pb.GetDealerRequestsResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetDealerRequestsResponse.Result(data=request_list)
        )

    @with_pool_connection
    def GetDealerRequest(self, request, context):
        request_id = getattr(request, 'request_id', 0)
        logger.debug("GetDealerRequest request_id=%s", request_id)
        if not request_id or request_id <= 0:
            return pb.GetDealerRequestResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="request_id 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )

        api = self.api

        try:
            req = mt5_call_with_timeout(
                lambda: api.RequestGet(request_id),
                timeout=10,
                operation="RequestGet"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetDealerRequest timeout: %s", e)
            return pb.GetDealerRequestResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )

        if not req:
            return pb.GetDealerRequestResponse(
                ret_code=ERROR_NOT_FOUND,
                ret_msg="请求不存在",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )

        request_detail = build_mt_request(req)
        logger.debug("GetDealerRequest success request_id=%s", request_id)
        return pb.GetDealerRequestResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=request_detail
        )

    @with_pool_connection
    def GetDealerRequestsTotal(self, request, context):
        logger.debug("GetDealerRequestsTotal request")
        api = self.api

        try:
            total = mt5_call_with_timeout(
                lambda: api.RequestTotal(),
                timeout=10,
                operation="RequestTotal"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("GetDealerRequestsTotal timeout: %s", e)
            return pb.GetDealerRequestsTotalResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.GetDealerRequestsTotalResponse.Result(total=0)
            )

        logger.debug("GetDealerRequestsTotal success total=%s", total)
        return pb.GetDealerRequestsTotalResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=pb.GetDealerRequestsTotalResponse.Result(total=total)
        )

    def GetAllGroups(self, request, context):
        logger.debug("GetAllGroups request: pattern=*")

        cache_key = CacheKeys.GROUPS_ALL
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetAllGroups cache hit")
            return cached

        groups = []

        try:
            group_entries = None
            if self._pumping and callable(getattr(type(self._pumping), "get_all_groups", None)):
                pumped = self._pumping.get_all_groups()
                if isinstance(pumped, (list, tuple)) and pumped:
                    group_entries = pumped

            if group_entries is None:
                with self._pool.get_connection() as conn:
                    api = conn.api
                    if not api:
                        logger.error("GetAllGroups failed: No connection available")
                        return pb.GetAllGroupsResponse(
                            ret_code=ERROR_GENERIC,
                            ret_msg="无可用连接",
                            time_now=get_current_timestamp(),
                            result=pb.GetAllGroupsResponse.Result(data=[])
                        )
                    logger.debug("GetAllGroups calling GroupRequestArray: pattern=*")
                    group_entries = mt5_call_with_timeout(
                        lambda: api.group_request_array("*"),
                        timeout=30,
                        operation="GroupRequestArray",
                    )

            last_error = mt5manager.LastError() if hasattr(mt5manager, 'LastError') else "N/A"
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
                    company=getattr(group, 'Company', '') or "",
                    margin_call=int(getattr(group, 'MarginCall', 0) or 0),
                    margin_stopout=int(getattr(group, 'MarginStopOut', 0) or 0),
                    margin_mode=int(getattr(group, 'MarginMode', 0) or 0),
                    trade_flags=int(getattr(group, 'TradeFlags', 0) or 0),
                    currency_digits=int(getattr(group, 'CurrencyDigits', 0) or 0),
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
        symbol_name = request.symbol
        logger.debug("GetSymbol request symbol=%s", symbol_name)
        if not symbol_name:
            return pb.GetSymbolResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTConSymbol()
            )

        cache_key = CacheKeys.symbol(symbol_name)
        if self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                logger.debug("GetSymbol cache hit symbol=%s", symbol_name)
                return cached

        try:
            api = self.api
            entry = mt5_call_with_timeout(
                lambda: api.symbol_request_full(symbol_name),
                timeout=10,
                operation="SymbolRequest"
            )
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

            logger.debug("GetSymbol success symbol=%s", symbol_name)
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
        start_time = time_module.time()

        logger.debug("GetAllSymbols request...")

        cache_key = CacheKeys.SYMBOLS_ALL
        if self._cache and self._cache.enabled:
            cached = self._cache.get(cache_key)
            if cached:
                elapsed = (time_module.time() - start_time) * 1000
                logger.debug("GetAllSymbols Redis cache hit, total=%s, %.1fms", cached.result.total, elapsed)
                return cached

        try:
            symbols = None
            if self._pumping and callable(getattr(type(self._pumping), "get_all_symbols", None)):
                pumped = self._pumping.get_all_symbols()
                if isinstance(pumped, (list, tuple)) and pumped:
                    symbols = pumped

            if symbols is None:
                from mt5_worker import RemoteAPI

                with self._pool.get_connection() as conn:
                    api = conn.api
                    if isinstance(api, RemoteAPI) and api.has_real_method("symbols_all_rows"):
                        raw_symbols = mt5_call_with_timeout(
                            lambda: api.symbols_all_rows(),
                            timeout=30,
                            operation="symbols_all_rows",
                        )
                        symbols = raw_symbols if raw_symbols else []
                    else:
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

            elapsed = (time_module.time() - start_time) * 1000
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
