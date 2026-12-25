import fnmatch
import json
import logging
from datetime import datetime, timedelta, timezone

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from cache import CacheKeys, CacheTTL
from connection_pool import MT5ConnectionPool
from mt5_timeout import mt5_call_with_timeout
from mt5_utils import (
    SUCCESS,
    ERROR_GENERIC,
    ERROR_INVALID_PARAM,
    ERROR_NOT_FOUND,
    get_current_timestamp,
)

logger = logging.getLogger(__name__)

MAX_HOLIDAY_DAYS = 366
MAX_HOLIDAY_NAME_LEN = 128


def _extract_holiday_symbols(h) -> list[str]:
    sym_get = getattr(h, "SymbolGet", None)
    if callable(sym_get):
        syms = sym_get()
        if syms is not None:
            return [str(s) for s in syms]
    sym_total = getattr(h, "SymbolTotal", None)
    sym_next = getattr(h, "SymbolNext", None)
    if callable(sym_total) and callable(sym_next):
        total = int(sym_total() or 0)
        return [str(sym_next(i)) for i in range(total)]
    raw = getattr(h, "Symbols", None)
    if isinstance(raw, (list, tuple)):
        return [str(s) for s in raw]
    return []


def _holiday_matches_symbol(holiday_symbols: list[str], query: str) -> bool:
    q = query.strip().lower()
    if not q:
        return True
    for sym in holiday_symbols:
        s = sym.strip().lower()
        if not s:
            continue
        if s == q or fnmatch.fnmatchcase(q, s) or fnmatch.fnmatchcase(s, q):
            return True
        if "\\" not in q and s.rsplit("\\", 1)[-1] == q:
            return True
    return False


def _parse_minutes(value, field_name: str) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        raise ValueError(f"{field_name} 必须是分钟数整数或 HH:MM 格式")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return 0
        if ":" in s:
            parts = s.split(":")
            if (
                len(parts) != 2
                or not parts[0].isdigit()
                or not parts[1].isdigit()
                or not (1 <= len(parts[0]) <= 2)
                or len(parts[1]) != 2
            ):
                raise ValueError(f"{field_name} 格式无效: {value!r}，应为 HH:MM 或分钟数 (0-1440)")
            hh, mm = int(parts[0]), int(parts[1])
            if not ((0 <= hh <= 23 and 0 <= mm <= 59) or (hh == 24 and mm == 0)):
                raise ValueError(f"{field_name} 时间超出范围: {value!r}，有效范围为 00:00-24:00")
            return hh * 60 + mm
        if s.isdigit():
            return int(s)
        raise ValueError(f"{field_name} 格式无效: {value!r}，应为 HH:MM 或分钟数 (0-1440)")
    raise ValueError(f"{field_name} 类型无效，应为整数分钟或 HH:MM 字符串")


def _parse_single_holiday_date(text: str, allow_mmdd: bool):
    s = text.strip()
    if allow_mmdd and len(s) == 5 and s[2] == "-":
        return datetime.strptime(f"2024-{s}", "%Y-%m-%d").date(), True
    return datetime.strptime(s, "%Y-%m-%d").date(), False


def _parse_holiday_dates(start_date_str: str, end_date_str: str, annual: bool) -> list[tuple[int, int, int]]:
    start_d, start_is_mmdd = _parse_single_holiday_date(start_date_str, allow_mmdd=annual)
    if end_date_str:
        end_d, end_is_mmdd = _parse_single_holiday_date(end_date_str, allow_mmdd=annual)
        if start_is_mmdd != end_is_mmdd:
            raise ValueError("start_date 与 end_date 日期格式必须一致")
    else:
        end_d = start_d
    if end_d < start_d:
        raise ValueError("end_date 不能早于 start_date")
    span = (end_d - start_d).days + 1
    if span > MAX_HOLIDAY_DAYS:
        raise ValueError(f"单次最多添加 {MAX_HOLIDAY_DAYS} 天假期，当前跨越 {span} 天")
    dates: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int, int]] = set()
    for offset in range(span):
        d = start_d + timedelta(days=offset)
        key = (0 if annual else d.year, d.month, d.day)
        if key not in seen:
            seen.add(key)
            dates.append(key)
    return dates


def _optional_bool(request, field_name: str, default):
    if hasattr(request, "HasField"):
        try:
            if request.HasField(field_name):
                return bool(getattr(request, field_name))
            return default
        except ValueError:
            pass
    val = getattr(request, field_name, None)
    return default if val is None else bool(val)


def _normalize_symbols(raw_symbols) -> list[str]:
    if not raw_symbols or isinstance(raw_symbols, (int, bool)):
        return ["*"]
    items = [raw_symbols] if isinstance(raw_symbols, str) else list(raw_symbols)
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        s = str(item).strip()
        if s and s not in seen:
            seen.add(s)
            cleaned.append(s)
    return cleaned or ["*"]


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
        "LiveUpdateMode",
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
                        try:
                            setattr(common, key, value)
                            applied.append(key)
                        except (SystemError, AttributeError, TypeError, ValueError) as set_err:
                            logger.warning("UpdateServerConfig rejected field %s: %s", key, set_err)
                            rejected.append(key)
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
        raw_symbol = getattr(request, 'symbol', '')
        symbol_filter = raw_symbol.strip() if isinstance(raw_symbol, str) else ''
        cache_key = CacheKeys.holidays(year_filter)
        cached = self._cache.get(cache_key) if self._cache and self._cache.enabled else None
        if cached:
            logger.debug("GetHolidays cache hit (year=%s, symbol=%s)", year_filter or "all", symbol_filter or "all")
            if not symbol_filter:
                return cached
            filtered = [
                h for h in cached.result.holidays
                if _holiday_matches_symbol(list(h.symbols), symbol_filter)
            ]
            return pb.GetHolidaysResponse(
                ret_code=SUCCESS,
                ret_msg=f"Holidays retrieved: {len(filtered)}",
                time_now=get_current_timestamp(),
                result=pb.GetHolidaysResponse.Result(holidays=filtered),
            )

        try:
            logger.info("Getting holidays list (year=%s, symbol=%s)", year_filter or "all", symbol_filter or "all")

            with self._admin() as admin_api:
                entries = self._list_holidays(admin_api)
            enabled_mode = int(mt5manager.MTConHoliday.EnHolidayMode.HOLIDAY_ENABLED)
            pb_holidays = []
            for pos, h in entries:
                year = int(getattr(h, 'Year', 0))
                if year_filter and year not in (year_filter, 0):
                    continue
                month = int(getattr(h, 'Month', 0))
                day = int(getattr(h, 'Day', 0))
                annual = (year == 0)
                date_str = f"{month:02d}-{day:02d}" if annual else f"{year:04d}-{month:02d}-{day:02d}"
                if annual:
                    date_ts = 0
                else:
                    try:
                        date_ts = int(datetime(year, month, day, tzinfo=timezone.utc).timestamp())
                    except ValueError:
                        date_ts = 0
                work_from = int(getattr(h, 'WorkFrom', 0))
                work_to = int(getattr(h, 'WorkTo', 0))
                symbols = _extract_holiday_symbols(h)
                mode_val = int(getattr(h, 'Mode', enabled_mode))
                pb_holidays.append(pb.GetHolidaysResponse.Holiday(
                    name=str(getattr(h, 'Description', '')),
                    date=date_ts,
                    full_day=(work_from == 0 and work_to == 0),
                    start_time=work_from,
                    end_time=work_to,
                    symbols=symbols,
                    enabled=(mode_val == enabled_mode),
                    annual=annual,
                    date_str=date_str,
                    index=pos,
                ))

            response = pb.GetHolidaysResponse(
                ret_code=SUCCESS,
                ret_msg=f"Holidays retrieved: {len(pb_holidays)}",
                time_now=get_current_timestamp(),
                result=pb.GetHolidaysResponse.Result(holidays=pb_holidays)
            )
            if self._cache and self._cache.enabled:
                self._cache.set(cache_key, response, ttl=CacheTTL.HOLIDAYS)
            if symbol_filter:
                filtered = [
                    h for h in pb_holidays
                    if _holiday_matches_symbol(list(h.symbols), symbol_filter)
                ]
                return pb.GetHolidaysResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"Holidays retrieved: {len(filtered)}",
                    time_now=get_current_timestamp(),
                    result=pb.GetHolidaysResponse.Result(holidays=filtered),
                )
            return response

        except Exception as e:
            logger.error("Get holidays failed: %s", e, exc_info=True)
            return pb.GetHolidaysResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Get holidays failed: {str(e)}",
                time_now=get_current_timestamp(),
            )

    def AddHoliday(self, request, context):
        raw_name = getattr(request, "name", "")
        raw_start = getattr(request, "start_date", "")
        raw_end = getattr(request, "end_date", "")
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        start_date_str = raw_start.strip() if isinstance(raw_start, str) else ""
        end_date_str = raw_end.strip() if isinstance(raw_end, str) else ""
        if not name or not start_date_str or name.isdigit():
            return pb.AddHolidayResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="必须提供非数字名称和日期",
                time_now=get_current_timestamp(),
            )
        if len(name) > MAX_HOLIDAY_NAME_LEN:
            return pb.AddHolidayResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"假期名称长度不能超过 {MAX_HOLIDAY_NAME_LEN} 个字符",
                time_now=get_current_timestamp(),
            )
        try:
            annual = bool(getattr(request, "annual", False))
            dates = _parse_holiday_dates(start_date_str, end_date_str, annual=annual)
            work_from = _parse_minutes(getattr(request, "start_time", 0), "start_time")
            work_to = _parse_minutes(getattr(request, "end_time", 0), "end_time")

            explicit_full_day = _optional_bool(request, "full_day", None)
            full_day = (work_from == 0 and work_to == 0) if explicit_full_day is None else explicit_full_day
            if full_day:
                if work_from != 0 or work_to != 0:
                    raise ValueError("全天休市(full_day=true)时不可同时指定非零交易时段(start_time/end_time)")
            else:
                if not (0 <= work_from < work_to <= 1440):
                    raise ValueError(
                        "非全天假期必须指定有效的允许交易时段 (0 <= start_time < end_time <= 1440)"
                    )

            symbols = _normalize_symbols(getattr(request, "symbols", None))
            enabled = _optional_bool(request, "enabled", True)
            mode = (
                mt5manager.MTConHoliday.EnHolidayMode.HOLIDAY_ENABLED
                if enabled
                else mt5manager.MTConHoliday.EnHolidayMode.HOLIDAY_DISABLED
            )

            with self._admin() as api:
                existing = self._list_holidays(api)
                for year, month, day in dates:
                    for _, row in existing:
                        row_year = int(getattr(row, "Year", 0))
                        if (
                            str(getattr(row, "Description", "")) == name
                            and int(getattr(row, "Month", 0)) == month
                            and int(getattr(row, "Day", 0)) == day
                            and int(getattr(row, "WorkFrom", 0)) == work_from
                            and int(getattr(row, "WorkTo", 0)) == work_to
                            and (row_year == year or row_year == 0 or year == 0)
                        ):
                            raise ValueError(
                                f"假期冲突: '{name}' 在 {year:04d}-{month:02d}-{day:02d} "
                                f"({work_from}..{work_to}) 已存在"
                            )

                new_holidays = []
                for year, month, day in dates:
                    holiday = mt5manager.MTConHoliday(api)
                    holiday.Year, holiday.Month, holiday.Day = year, month, day
                    holiday.Description = name
                    holiday.Mode = mode
                    holiday.WorkFrom = work_from
                    holiday.WorkTo = work_to
                    sym_set = getattr(holiday, "SymbolSet", None)
                    sym_add = getattr(holiday, "SymbolAdd", None)
                    if callable(sym_set):
                        if not sym_set(symbols):
                            raise RuntimeError(f"SymbolSet({symbols}) failed: {mt5manager.LastError()}")
                    elif callable(sym_add):
                        for sym in symbols:
                            if not sym_add(sym):
                                raise RuntimeError(f"SymbolAdd({sym!r}) failed: {mt5manager.LastError()}")
                    new_holidays.append(holiday)

                batch_fn = getattr(api, "HolidayUpdateBatch", None)
                if len(new_holidays) > 1 and callable(batch_fn):
                    res = mt5_call_with_timeout(
                        lambda: batch_fn(new_holidays),
                        timeout=15,
                        operation="HolidayUpdateBatch",
                    )
                    if isinstance(res, (list, tuple)):
                        if any(rc == 0 for rc in res) and self._cache and self._cache.enabled:
                            self._cache.delete_pattern("holidays:*")
                        failed = [(i, rc) for i, rc in enumerate(res) if rc != 0]
                        if len(res) != len(new_holidays) or failed:
                            raise RuntimeError(
                                f"HolidayUpdateBatch failed: {failed}, last_error={mt5manager.LastError()}"
                            )
                    elif not res:
                        raise RuntimeError(f"HolidayUpdateBatch failed: {mt5manager.LastError()}")
                else:
                    for holiday in new_holidays:
                        if not mt5_call_with_timeout(
                            lambda h=holiday: api.HolidayUpdate(h),
                            timeout=10,
                            operation="HolidayUpdate",
                        ):
                            if self._cache and self._cache.enabled:
                                self._cache.delete_pattern("holidays:*")
                            raise RuntimeError(f"HolidayUpdate failed: {mt5manager.LastError()}")

                if self._cache and self._cache.enabled:
                    self._cache.delete_pattern("holidays:*")

                after_keys = {
                    (
                        str(getattr(row, "Description", "")),
                        int(getattr(row, "Year", 0)),
                        int(getattr(row, "Month", 0)),
                        int(getattr(row, "Day", 0)),
                        int(getattr(row, "WorkFrom", 0)),
                        int(getattr(row, "WorkTo", 0)),
                    )
                    for _, row in self._list_holidays(api)
                }
                missing = [
                    (year, month, day)
                    for year, month, day in dates
                    if (name, year, month, day, work_from, work_to) not in after_keys
                ]
                if missing:
                    raise RuntimeError(f"假期保存后未能回读: {missing}")

            return pb.AddHolidayResponse(
                ret_code=SUCCESS,
                ret_msg=f"Holiday added: {len(new_holidays)} entry(ies)",
                time_now=get_current_timestamp(),
                created_count=len(new_holidays),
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
        raw_id = getattr(request, 'holiday_id', '')
        holiday_id = raw_id.strip() if isinstance(raw_id, str) else ''
        logger.info("Deleting holiday: %s", holiday_id)
        try:
            if not holiday_id:
                return pb.DeleteHolidayResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg="holiday_id 必须提供",
                    time_now=get_current_timestamp(),
                )

            with self._admin() as admin_api:
                entries = self._list_holidays(admin_api)
                if holiday_id.isdigit():
                    target_pos = int(holiday_id)
                    if not any(pos == target_pos for pos, _ in entries):
                        return pb.DeleteHolidayResponse(
                            ret_code=ERROR_NOT_FOUND,
                            ret_msg=f"未找到索引为 '{holiday_id}' 的假期",
                            time_now=get_current_timestamp(),
                        )
                    ok = mt5_call_with_timeout(
                        lambda p=target_pos: admin_api.HolidayDelete(p),
                        timeout=10,
                        operation="HolidayDelete",
                    )
                    deleted = 1 if ok else 0
                    expected = 1
                else:
                    matched = [
                        (pos, h) for pos, h in entries
                        if str(getattr(h, 'Description', '')) == holiday_id
                    ]
                    if not matched:
                        return pb.DeleteHolidayResponse(
                            ret_code=ERROR_NOT_FOUND,
                            ret_msg=f"未找到名为 '{holiday_id}' 的假期",
                            time_now=get_current_timestamp(),
                        )
                    expected = len(matched)
                    batch_del = getattr(admin_api, "HolidayDeleteBatch", None)
                    if len(matched) > 1 and callable(batch_del):
                        res = mt5_call_with_timeout(
                            lambda: batch_del([h for _, h in matched]),
                            timeout=15,
                            operation="HolidayDeleteBatch",
                        )
                        if isinstance(res, (list, tuple)):
                            deleted = sum(1 for rc in res if rc == 0)
                        elif res:
                            deleted = len(matched)
                        else:
                            deleted = 0
                    else:
                        deleted = 0
                        for pos, _ in sorted(matched, key=lambda x: x[0], reverse=True):
                            ok = mt5_call_with_timeout(
                                lambda p=pos: admin_api.HolidayDelete(p),
                                timeout=10,
                                operation="HolidayDelete",
                            )
                            if ok:
                                deleted += 1
                            else:
                                logger.warning("HolidayDelete(%d) failed: %s", pos, mt5manager.LastError())

            if deleted > 0 and self._cache and self._cache.enabled:
                self._cache.delete_pattern("holidays:*")
            if deleted == 0:
                return pb.DeleteHolidayResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"Holiday 删除失败: {mt5manager.LastError()}",
                    time_now=get_current_timestamp(),
                )
            if deleted < expected:
                return pb.DeleteHolidayResponse(
                    ret_code=ERROR_GENERIC,
                    ret_msg=f"Holiday 部分删除: {deleted}/{expected} entry(ies), last_error={mt5manager.LastError()}",
                    time_now=get_current_timestamp(),
                    deleted_count=deleted,
                )
            return pb.DeleteHolidayResponse(
                ret_code=SUCCESS,
                ret_msg=f"Holiday deleted: {deleted} entry(ies)",
                time_now=get_current_timestamp(),
                deleted_count=deleted,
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
