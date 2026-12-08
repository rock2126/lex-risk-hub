"""MT5 配置管理服务

提供服务器配置、假期、路由等管理功能。

Holiday/Route/Common 配置均为 AdminAPI 能力，且 MT5 限制 Admin 账号
单并发连接，因此复用 AdminService 的单例连接（构造时注入）。
"""
import json
import logging
from datetime import datetime, timezone
from typing import Optional

import grpc
import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from cache import CacheKeys, CacheTTL
from connection_pool import MT5ConnectionPool
from mt5_singleflight import Singleflight
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from mt5_utils import get_current_timestamp

logger = logging.getLogger(__name__)


class ConfigService(BaseService, rpc.MT5ManagerServicer):
    """MT5 配置管理服务

    包含的方法:
    - GetServerConfig: 获取服务器配置
    - UpdateServerConfig: 更新服务器配置
    - GetHolidays: 获取假期列表
    - AddHoliday: 添加假期
    - DeleteHoliday: 删除假期
    - GetRoutes: 获取路由配置
    - UpdateRoute: 更新路由配置
    - GetDataSources: 获取数据源配置
    """

    METHODS = [
        "GetServerConfig",
        "UpdateServerConfig",
        "GetHolidays",
        "AddHoliday",
        "DeleteHoliday",
        "GetRoutes",
        "UpdateRoute",
        "GetDataSources",
    ]

    def __init__(self, pool, admin_service=None, cache=None):
        super().__init__(pool)
        self._admin_service = admin_service
        self._cache = cache
        # Admin 会话单并发+锁，假期枚举是 N+1，并发冷失必须合并
        self._singleflight = Singleflight()

    def _admin(self):
        """获取共享 AdminAPI 连接上下文（复用 AdminService 单例 + 锁）"""
        if self._admin_service is None:
            raise RuntimeError("AdminAPI 未配置：ConfigService 需要注入 admin_service")
        return self._admin_service._get_admin_connection()

    def _list_holidays(self, admin_api):
        """枚举全部假期，返回 [(pos, holiday)]"""
        holidays = []
        total = mt5_call_with_timeout(
            lambda: admin_api.HolidayTotal(),
            timeout=10,
            operation="HolidayTotal"
        )
        for pos in range(total if total else 0):
            h = mt5_call_with_timeout(
                lambda p=pos: admin_api.HolidayNext(p),
                timeout=10,
                operation="HolidayNext"
            )
            if h:
                holidays.append((pos, h))
        return holidays

    # MTConCommon 中允许通过 UpdateServerConfig 修改的字段白名单。
    # 其余字段（License/Limit/Total 等）由 MT5 服务器/license 决定，只读。
    COMMON_WRITABLE = {
        "AccountURL", "AccountDepositURL", "AccountWithdrawalURL",
        "LiveUpdateMode", "Owner", "OwnerID", "OwnerHost", "OwnerEmail",
    }

    def GetServerConfig(self, request, context):
        """获取服务器配置（AdminAPI CommonGet 实时读取）"""
        try:
            logger.info("Getting server configuration")
            with self._admin() as admin_api:
                common = mt5_call_with_timeout(
                    lambda: admin_api.CommonGet(),
                    timeout=10,
                    operation="CommonGet"
                )
            if not common:
                raise RuntimeError(f"CommonGet 返回空: {mt5manager.LastError()}")

            config = {}
            for attr in dir(common):
                if attr.startswith('_') or callable(getattr(common, attr, None)):
                    continue
                value = getattr(common, attr)
                if isinstance(value, (int, float, str, bool)):
                    config[attr] = value
                else:
                    config[attr] = str(value)

            return pb.GetServerConfigResponse(
                ret_code=0,
                ret_msg="Server configuration retrieved",
                time_now=get_current_timestamp(),
                result=pb.GetServerConfigResponse.Result(
                    config_json=json.dumps(config, ensure_ascii=False)
                )
            )

        except Exception as e:
            logger.error("Get server config failed: %s", e, exc_info=True)
            return pb.GetServerConfigResponse(
                ret_code=-1,
                ret_msg=f"Get server config failed: {str(e)}",
                time_now=get_current_timestamp(),
            )

    def UpdateServerConfig(self, request, context):
        """更新服务器配置（CommonGet → 应用白名单字段 → CommonSet）"""
        try:
            cfg = json.loads(request.config_json or "{}")
            if not isinstance(cfg, dict) or not cfg:
                return pb.UpdateServerConfigResponse(
                    ret_code=-1,
                    ret_msg="config_json 必须是非空 JSON 对象",
                    time_now=get_current_timestamp(),
                )

            applied, rejected = [], []
            with self._admin() as admin_api:
                common = mt5_call_with_timeout(
                    lambda: admin_api.CommonGet(),
                    timeout=10,
                    operation="CommonGet"
                )
                if not common:
                    raise RuntimeError(f"CommonGet 返回空: {mt5manager.LastError()}")

                for key, value in cfg.items():
                    if key in self.COMMON_WRITABLE and hasattr(common, key):
                        setattr(common, key, value)
                        applied.append(key)
                    else:
                        rejected.append(key)

                if not applied:
                    return pb.UpdateServerConfigResponse(
                        ret_code=-1,
                        ret_msg=f"无可更新字段，可写字段: {sorted(self.COMMON_WRITABLE)}",
                        time_now=get_current_timestamp(),
                    )

                ok = mt5_call_with_timeout(
                    lambda: admin_api.CommonSet(common),
                    timeout=10,
                    operation="CommonSet"
                )
                if not ok:
                    raise RuntimeError(f"CommonSet 失败: {mt5manager.LastError()}")

            msg = f"Server config updated: {applied}"
            if rejected:
                msg += f"; 忽略只读/未知字段: {rejected}"
            logger.info(msg)
            return pb.UpdateServerConfigResponse(
                ret_code=0,
                ret_msg=msg,
                time_now=get_current_timestamp(),
            )

        except Exception as e:
            logger.error("Update server config failed: %s", e, exc_info=True)
            return pb.UpdateServerConfigResponse(
                ret_code=-1,
                ret_msg=f"Update server config failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
    
    def GetHolidays(self, request, context):
        """获取假期列表（AdminAPI HolidayTotal/HolidayNext 实时枚举）

        枚举是 N+1 远程调用且走带锁的共享 Admin 会话（并发请求整体串行，
        压测 P95 6s+）；假期极少变化，Redis 缓存 + singleflight 收敛。
        DeleteHoliday 主动失效；桌面客户端新增的假期最多 TTL 后可见。
        """
        year_filter = int(getattr(request, 'year', 0) or 0)
        cache_key = CacheKeys.holidays(year_filter)
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetHolidays cache hit (year=%s)", year_filter or "all")
            return cached

        try:
            logger.info("Getting holidays list (year=%s)", year_filter or "all")

            def _fetch():
                with self._admin() as admin_api:
                    return self._list_holidays(admin_api)

            entries = self._singleflight.do("holidays:list", _fetch, timeout=60)
            pb_holidays = []
            for _pos, h in entries:
                year = int(getattr(h, 'Year', 0))
                if year_filter and year != year_filter:
                    continue
                month = int(getattr(h, 'Month', 0))
                day = int(getattr(h, 'Day', 0))
                try:
                    date_ts = int(datetime(year, month, day, tzinfo=timezone.utc).timestamp())
                except ValueError:
                    date_ts = 0
                work_from = int(getattr(h, 'WorkFrom', 0))
                work_to = int(getattr(h, 'WorkTo', 0))
                pb_holidays.append(pb.GetHolidaysResponse.Holiday(
                    name=str(getattr(h, 'Description', '')),
                    date=date_ts,
                    full_day=(work_from == 0 and work_to == 0),
                    start_time=work_from,
                    end_time=work_to,
                ))

            response = pb.GetHolidaysResponse(
                ret_code=0,
                ret_msg=f"Holidays retrieved: {len(pb_holidays)}",
                time_now=get_current_timestamp(),
                result=pb.GetHolidaysResponse.Result(holidays=pb_holidays)
            )
            if self._cache and self._cache.enabled:
                self._cache.set(cache_key, response, ttl=CacheTTL.HOLIDAYS)
            return response

        except Exception as e:
            logger.error("Get holidays failed: %s", e, exc_info=True)
            return pb.GetHolidaysResponse(
                ret_code=-1,
                ret_msg=f"Get holidays failed: {str(e)}",
                time_now=get_current_timestamp(),
            )

    def AddHoliday(self, request, context):
        """添加假期 —— 当前 SDK 不支持，仅做参数校验后返回明确的不支持错误

        新建假期需要一个有效的 IMTConHoliday 对象，官方 C++/.NET API 通过
        IMTAdminAPI::HolidayCreate() 工厂方法获取（COM 风格接口，无公开构造函数）。
        已确认当前安装的 Python SDK（含最新官方 PyPI 包）未绑定 HolidayCreate，
        AdminAPI 实例上完全没有这个方法（AttributeError），Python 侧无法创建新的
        holiday 配置对象，也没有其它可用的替代创建路径。这是 SDK 语言绑定层面的
        缺失，不是本仓库代码的 bug，无法在 Python 侧绕过。

        与 Group（交易分组）建组能力缺失是同一类问题：新建假期需要通过官方
        MetaTrader 5 Administrator 桌面客户端手动操作。GetHolidays（读）/
        DeleteHoliday（删，只需 pos，不需要新建对象）不受此限制，仍可用。
        """
        logger.info("AddHoliday called but not supported by current SDK: %s - %s to %s",
                   request.name, request.start_date, request.end_date)
        if not request.name or not request.start_date:
            return pb.AddHolidayResponse(
                ret_code=-1,
                ret_msg="name 与 start_date 必须提供",
                time_now=get_current_timestamp(),
            )
        return pb.AddHolidayResponse(
            ret_code=-1,
            ret_msg="AddHoliday 当前不支持：Python SDK 未绑定 IMTAdminAPI::HolidayCreate "
                    "工厂方法，无法创建新的假期配置对象。请通过 MetaTrader 5 Administrator "
                    "桌面客户端手动添加假期。",
            time_now=get_current_timestamp(),
        )

    def DeleteHoliday(self, request, context):
        """删除假期

        holiday_id 支持两种形式：
        - 纯数字：按枚举位置 HolidayDelete(pos)
        - 字符串：匹配 Description（假期名），删除全部同名条目
        """
        holiday_id = str(getattr(request, 'holiday_id', '')).strip()
        logger.info("Deleting holiday: %s", holiday_id)
        try:
            if not holiday_id:
                return pb.DeleteHolidayResponse(
                    ret_code=-1,
                    ret_msg="holiday_id 必须提供",
                    time_now=get_current_timestamp(),
                )

            with self._admin() as admin_api:
                if holiday_id.isdigit():
                    positions = [int(holiday_id)]
                else:
                    entries = self._list_holidays(admin_api)
                    positions = [pos for pos, h in entries
                                 if str(getattr(h, 'Description', '')) == holiday_id]
                    if not positions:
                        return pb.DeleteHolidayResponse(
                            ret_code=-1,
                            ret_msg=f"未找到名为 '{holiday_id}' 的假期",
                            time_now=get_current_timestamp(),
                        )

                deleted = 0
                # 倒序删除，避免删除后位置前移导致错删
                for pos in sorted(positions, reverse=True):
                    ok = mt5_call_with_timeout(
                        lambda p=pos: admin_api.HolidayDelete(p),
                        timeout=10,
                        operation="HolidayDelete"
                    )
                    if ok:
                        deleted += 1
                    else:
                        logger.warning("HolidayDelete(%d) failed: %s", pos, mt5manager.LastError())

            if deleted == 0:
                return pb.DeleteHolidayResponse(
                    ret_code=-1,
                    ret_msg=f"Holiday 删除失败: {mt5manager.LastError()}",
                    time_now=get_current_timestamp(),
                )
            if self._cache and self._cache.enabled:
                self._cache.delete_pattern("holidays:*")
            return pb.DeleteHolidayResponse(
                ret_code=0,
                ret_msg=f"Holiday deleted: {deleted} entry(ies)",
                time_now=get_current_timestamp(),
            )

        except Exception as e:
            logger.error("Delete holiday failed: %s", e, exc_info=True)
            return pb.DeleteHolidayResponse(
                ret_code=-1,
                ret_msg=f"Delete holiday failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
    
    def GetRoutes(self, request, context):
        """获取路由配置（AdminAPI RouteTotal/RouteNext 实时枚举）

        proto Route.symbol 字段承载路由规则名（Name），作为 UpdateRoute
        的 route_id；gateway 承载 Action/Type 描述。
        """
        try:
            logger.info("Getting routes configuration")
            pb_routes = []
            with self._admin() as admin_api:
                total = mt5_call_with_timeout(
                    lambda: admin_api.RouteTotal(),
                    timeout=10,
                    operation="RouteTotal"
                )
                for pos in range(total if total else 0):
                    route = mt5_call_with_timeout(
                        lambda p=pos: admin_api.RouteNext(p),
                        timeout=10,
                        operation="RouteNext"
                    )
                    if not route:
                        continue
                    mode = getattr(route, 'Mode', None)
                    enabled = mode == mt5manager.MTConRoute.EnRouteMode.MODE_ENABLED
                    pb_routes.append(pb.GetRoutesResponse.Route(
                        symbol=str(getattr(route, 'Name', '')),
                        gateway=f"action={getattr(route, 'Action', '')},type={getattr(route, 'Type', '')}",
                        enabled=enabled,
                    ))

            return pb.GetRoutesResponse(
                ret_code=0,
                ret_msg=f"Routes retrieved: {len(pb_routes)}",
                time_now=get_current_timestamp(),
                result=pb.GetRoutesResponse.Result(routes=pb_routes)
            )

        except Exception as e:
            logger.error("Get routes failed: %s", e, exc_info=True)
            return pb.GetRoutesResponse(
                ret_code=-1,
                ret_msg=f"Get routes failed: {str(e)}",
                time_now=get_current_timestamp(),
            )

    def UpdateRoute(self, request, context):
        """更新路由配置（RouteGet 按名定位 → 改 Mode → RouteUpdate）

        当前支持启用/禁用切换（enabled）。symbol/gateway 涉及
        MT5 路由条件/网关结构重建，属危险变更，不在本接口支持范围，
        传入非空值将显式拒绝而非静默忽略。
        """
        route_id = str(getattr(request, 'route_id', '')).strip()
        logger.info("Updating route: %s (enabled=%s)", route_id, request.enabled)
        try:
            if not route_id:
                return pb.UpdateRouteResponse(
                    ret_code=-1,
                    ret_msg="route_id（路由规则名）必须提供",
                    time_now=get_current_timestamp(),
                )
            if getattr(request, 'symbol', '') or getattr(request, 'gateway', ''):
                return pb.UpdateRouteResponse(
                    ret_code=-1,
                    ret_msg="symbol/gateway 修改暂不支持，仅支持 enabled 切换",
                    time_now=get_current_timestamp(),
                )

            with self._admin() as admin_api:
                route = mt5_call_with_timeout(
                    lambda: admin_api.RouteGet(route_id),
                    timeout=10,
                    operation="RouteGet"
                )
                if not route:
                    return pb.UpdateRouteResponse(
                        ret_code=-1,
                        ret_msg=f"未找到路由: {route_id}",
                        time_now=get_current_timestamp(),
                    )

                mode_enum = mt5manager.MTConRoute.EnRouteMode
                route.Mode = mode_enum.MODE_ENABLED if request.enabled else mode_enum.MODE_DISABLED
                ok = mt5_call_with_timeout(
                    lambda: admin_api.RouteUpdate(route),
                    timeout=10,
                    operation="RouteUpdate"
                )
                if not ok:
                    raise RuntimeError(f"RouteUpdate 失败: {mt5manager.LastError()}")

            return pb.UpdateRouteResponse(
                ret_code=0,
                ret_msg=f"Route '{route_id}' {'enabled' if request.enabled else 'disabled'}",
                time_now=get_current_timestamp(),
            )

        except Exception as e:
            logger.error("Update route failed: %s", e, exc_info=True)
            return pb.UpdateRouteResponse(
                ret_code=-1,
                ret_msg=f"Update route failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
    
    def GetDataSources(self, request, context):
        """获取数据源配置"""
        conn = None
        try:
            conn = self._pool.acquire()
            
            logger.info("Getting data sources")
            
            # MT5 数据源配置
            # 使用 Gateway 或 DataSource API
            data_sources = []
            
            return pb.DataSourcesResponse(
                ret_code=0,
                ret_msg="Data sources retrieved successfully",
                data_sources=data_sources
            )
            
        except Exception as e:
            logger.error("Get data sources failed: %s", e, exc_info=True)
            return pb.DataSourcesResponse(
                ret_code=-1,
                ret_msg=f"Get data sources failed: {str(e)}"
            )
        finally:
            if conn:
                self._pool.release(conn)
