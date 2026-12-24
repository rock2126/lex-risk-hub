import json
import logging
from datetime import datetime, timezone

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from cache import CacheKeys, CacheTTL
from connection_pool import MT5ConnectionPool
from mt5_singleflight import Singleflight
from mt5_timeout import mt5_call_with_timeout
from mt5_utils import (
    SUCCESS,
    ERROR_GENERIC,
    ERROR_INVALID_PARAM,
    ERROR_NOT_FOUND,
    get_current_timestamp,
)

logger = logging.getLogger(__name__)


class ConfigService(BaseService, rpc.MT5ManagerServicer):

    METHODS = [
        "GetServerConfig",
        "UpdateServerConfig",
        "GetHolidays",
        "AddHoliday",
        "DeleteHoliday",
        "GetRoutes",
        "UpdateRoute",
        "GetFeeders",
    ]

    def __init__(self, pool: MT5ConnectionPool, admin_service=None, cache=None):
        super().__init__(pool)
        self._admin_service = admin_service
        self._cache = cache
        # Admin 会话只支持单并发，假期枚举需合并并发请求。
        self._singleflight = Singleflight()

    def _admin(self):
        if self._admin_service is None:
            raise RuntimeError("AdminAPI 未配置：ConfigService 需要注入 admin_service")
        return self._admin_service._get_admin_connection()

    def _list_holidays(self, admin_api):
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

    COMMON_WRITABLE = {
        "AccountURL", "AccountDepositURL", "AccountWithdrawalURL",
        "LiveUpdateMode", "Owner", "OwnerID", "OwnerHost", "OwnerEmail",
    }

    def GetServerConfig(self, request, context):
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
                ret_code=SUCCESS,
                ret_msg="Server configuration retrieved",
                time_now=get_current_timestamp(),
                result=pb.GetServerConfigResponse.Result(
                    config_json=json.dumps(config, ensure_ascii=False)
                )
            )

        except Exception as e:
            logger.error("Get server config failed: %s", e, exc_info=True)
            return pb.GetServerConfigResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Get server config failed: {str(e)}",
                time_now=get_current_timestamp(),
            )

    def UpdateServerConfig(self, request, context):
        try:
            cfg = json.loads(request.config_json or "{}")
            if not isinstance(cfg, dict) or not cfg:
                return pb.UpdateServerConfigResponse(
                    ret_code=ERROR_INVALID_PARAM,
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
                        ret_code=ERROR_INVALID_PARAM,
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
                ret_code=SUCCESS,
                ret_msg=msg,
                time_now=get_current_timestamp(),
            )

        except json.JSONDecodeError as e:
            return pb.UpdateServerConfigResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"Update server config failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
        except Exception as e:
            logger.error("Update server config failed: %s", e, exc_info=True)
            return pb.UpdateServerConfigResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Update server config failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
    
    def GetHolidays(self, request, context):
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
                ret_code=SUCCESS,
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
                ret_code=ERROR_GENERIC,
                ret_msg=f"Get holidays failed: {str(e)}",
                time_now=get_current_timestamp(),
            )

    def AddHoliday(self, request, context):
        name = request.name.strip()
        if not name or not request.start_date or name.isdigit():
            return pb.AddHolidayResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="必须提供非数字名称和日期",
                time_now=get_current_timestamp(),
            )
        try:
            day = datetime.strptime(request.start_date, "%Y-%m-%d").date()
            if (request.end_date and request.end_date != request.start_date) or not request.full_day:
                raise ValueError("不支持多日或非全天假期，请按单日全天提交")
            with self._admin() as api:
                for _, row in self._list_holidays(api):
                    if row.Description == name or (row.Year, row.Month, row.Day) in (
                        (day.year, day.month, day.day), (0, day.month, day.day)
                    ):
                        raise ValueError("假期名称或日期冲突")
                holiday = mt5manager.MTConHoliday(api)
                holiday.Year, holiday.Month, holiday.Day = day.year, day.month, day.day
                holiday.Description = name
                holiday.Mode = mt5manager.MTConHoliday.EnHolidayMode.HOLIDAY_ENABLED
                holiday.WorkFrom = holiday.WorkTo = 0
                if not mt5_call_with_timeout(lambda: api.HolidayUpdate(holiday), timeout=10, operation="HolidayUpdate"):
                    raise RuntimeError(f"HolidayUpdate failed: {mt5manager.LastError()}")
                if self._cache and self._cache.enabled:
                    self._cache.delete_pattern("holidays:*")
                if not any(row.Description == name and (row.Year, row.Month, row.Day) ==
                           (day.year, day.month, day.day) for _, row in self._list_holidays(api)):
                    raise RuntimeError("假期保存后未能回读")
            return pb.AddHolidayResponse(
                ret_code=SUCCESS,
                ret_msg="OK",
                time_now=get_current_timestamp(),
            )
        except ValueError as e:
            return pb.AddHolidayResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"Add holiday failed: {e}",
                time_now=get_current_timestamp(),
            )
        except Exception as e:
            return pb.AddHolidayResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Add holiday failed: {e}",
                time_now=get_current_timestamp(),
            )

    def DeleteHoliday(self, request, context):
        holiday_id = str(getattr(request, 'holiday_id', '')).strip()
        logger.info("Deleting holiday: %s", holiday_id)
        try:
            if not holiday_id:
                return pb.DeleteHolidayResponse(
                    ret_code=ERROR_INVALID_PARAM,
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
                            ret_code=ERROR_NOT_FOUND,
                            ret_msg=f"未找到名为 '{holiday_id}' 的假期",
                            time_now=get_current_timestamp(),
                        )

                deleted = 0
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
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"Holiday 删除失败: {mt5manager.LastError()}",
                    time_now=get_current_timestamp(),
                )
            if self._cache and self._cache.enabled:
                self._cache.delete_pattern("holidays:*")
            return pb.DeleteHolidayResponse(
                ret_code=SUCCESS,
                ret_msg=f"Holiday deleted: {deleted} entry(ies)",
                time_now=get_current_timestamp(),
            )

        except Exception as e:
            logger.error("Delete holiday failed: %s", e, exc_info=True)
            return pb.DeleteHolidayResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Delete holiday failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
    
    def GetRoutes(self, request, context):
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
                        name=str(getattr(route, 'Name', '')),
                        action=str(getattr(route, 'Action', '')),
                        type=str(getattr(route, 'Type', '')),
                        enabled=enabled,
                    ))

            return pb.GetRoutesResponse(
                ret_code=SUCCESS,
                ret_msg=f"Routes retrieved: {len(pb_routes)}",
                time_now=get_current_timestamp(),
                result=pb.GetRoutesResponse.Result(routes=pb_routes)
            )

        except Exception as e:
            logger.error("Get routes failed: %s", e, exc_info=True)
            return pb.GetRoutesResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Get routes failed: {str(e)}",
                time_now=get_current_timestamp(),
            )

    def UpdateRoute(self, request, context):
        route_name = str(getattr(request, 'route_name', '')).strip()
        logger.info("Updating route: %s (enabled=%s)", route_name, request.enabled)
        try:
            if not route_name:
                return pb.UpdateRouteResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg="route_name（路由规则名）必须提供",
                    time_now=get_current_timestamp(),
                )

            with self._admin() as admin_api:
                route = mt5_call_with_timeout(
                    lambda: admin_api.RouteGet(route_name),
                    timeout=10,
                    operation="RouteGet"
                )
                if not route:
                    return pb.UpdateRouteResponse(
                        ret_code=ERROR_NOT_FOUND,
                        ret_msg=f"未找到路由: {route_name}",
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
                ret_code=SUCCESS,
                ret_msg=f"Route '{route_name}' {'enabled' if request.enabled else 'disabled'}",
                time_now=get_current_timestamp(),
            )

        except Exception as e:
            logger.error("Update route failed: %s", e, exc_info=True)
            return pb.UpdateRouteResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Update route failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
    
    def GetFeeders(self, request, context):
        try:
            feeders = []
            with self._admin() as api:
                total = mt5_call_with_timeout(api.FeederTotal, timeout=10, operation="FeederTotal")
                if type(total) is not int or total < 0:
                    raise RuntimeError("FeederTotal failed")
                for pos in range(total):
                    feeder = mt5_call_with_timeout(
                        lambda i=pos: api.FeederNext(i),
                        timeout=10,
                        operation="FeederNext",
                    )
                    if not feeder:
                        raise RuntimeError("FeederNext failed")
                    feeders.append(pb.GetFeedersResponse.Feeder(
                        name=feeder.Name,
                        module=feeder.Module,
                        server=(feeder.FeedServer or "").split("?")[0].rsplit("@", 1)[-1],
                        connected=bool(feeder.StateConnected),
                    ))
            return pb.GetFeedersResponse(
                ret_code=SUCCESS,
                ret_msg="OK",
                time_now=get_current_timestamp(),
                result=pb.GetFeedersResponse.Result(feeders=feeders),
            )
        except Exception as e:
            return pb.GetFeedersResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Get feeders failed: {e}",
                time_now=get_current_timestamp(),
            )
