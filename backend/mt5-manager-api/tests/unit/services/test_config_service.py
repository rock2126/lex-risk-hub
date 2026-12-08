"""ConfigService 单元测试

Holiday/Route/Common 配置走 AdminAPI（经注入的 admin_service 单例连接）。
用 Fake admin 连接验证真实读写路径。
"""
import json
from types import SimpleNamespace

import pytest
from unittest.mock import Mock, patch, MagicMock


class FakeMTConHoliday(SimpleNamespace):
    """替代全局 MagicMock：MTConHoliday() 必须每次返回新实例"""
    class EnHolidayMode:
        HOLIDAY_DISABLED = 0
        HOLIDAY_ENABLED = 1


@pytest.fixture(autouse=True)
def _fresh_holiday_cls():
    """全局 MT5Manager 是 MagicMock，MTConHoliday() 会返回同一缓存实例；
    换成每次实例化都新建对象的 fake 类"""
    with patch('services.config_service.mt5manager.MTConHoliday', FakeMTConHoliday):
        yield


class _FakeAdminCtx:
    def __init__(self, api):
        self._api = api

    def __enter__(self):
        return self._api

    def __exit__(self, *args):
        return False


class FakeAdminService:
    def __init__(self, api):
        self._api = api

    def _get_admin_connection(self):
        return _FakeAdminCtx(self._api)


class FakeHolidayAPI:
    """内存版 Holiday/Route/Common Admin API"""

    def __init__(self):
        self.holidays = []
        self.common = SimpleNamespace(AccountURL="https://old.example", Name="DemoServer")
        self.common_set_calls = 0
        self.routes = {}

    # Holiday
    def HolidayTotal(self):
        return len(self.holidays)

    def HolidayNext(self, pos):
        return self.holidays[pos] if 0 <= pos < len(self.holidays) else None

    def HolidayUpdate(self, holiday):
        self.holidays.append(holiday)
        return True

    def HolidayDelete(self, pos):
        if 0 <= pos < len(self.holidays):
            del self.holidays[pos]
            return True
        return False

    # Common
    def CommonGet(self):
        return self.common

    def CommonSet(self, common):
        self.common_set_calls += 1
        self.common = common
        return True

    # Route
    def RouteTotal(self):
        return len(self.routes)

    def RouteNext(self, pos):
        return list(self.routes.values())[pos] if 0 <= pos < len(self.routes) else None

    def RouteGet(self, name):
        return self.routes.get(name)

    def RouteUpdate(self, route):
        self.routes[route.Name] = route
        return True


def _make_service(api=None, cache=None):
    with patch('services.config_service.MT5ConnectionPool'):
        from services.config_service import ConfigService
        mock_pool = Mock()
        admin = FakeAdminService(api) if api is not None else None
        return ConfigService(mock_pool, admin_service=admin, cache=cache)


class TestConfigServiceInit:

    def test_init_with_pool(self):
        service = _make_service()
        assert service._pool is not None

    def test_methods_list(self):
        with patch('services.config_service.MT5ConnectionPool'):
            from services.config_service import ConfigService
            assert ConfigService.METHODS == [
                "GetServerConfig",
                "UpdateServerConfig",
                "GetHolidays",
                "AddHoliday",
                "DeleteHoliday",
                "GetRoutes",
                "UpdateRoute",
                "GetDataSources",
            ]


class TestAdminRequired:
    """未注入 admin_service 时返回结构化错误，绝不假成功"""

    def test_all_admin_endpoints_fail_without_admin(self):
        service = _make_service(api=None)
        req = SimpleNamespace(year=0, name="X", start_date="2026-12-25",
                              end_date="", holiday_id="X", route_id="r",
                              symbol="", gateway="", enabled=True,
                              config_json='{"AccountURL": "x"}', section="")
        for method in ("GetHolidays", "AddHoliday", "DeleteHoliday",
                       "UpdateRoute", "UpdateServerConfig", "GetServerConfig", "GetRoutes"):
            resp = getattr(service, method)(req, None)
            assert resp.ret_code == -1, method


def _seed_holiday(api, year, month, day, description, work_from=0, work_to=0):
    """直接往 FakeHolidayAPI 里塞一条假期记录，绕开 AddHoliday（该方法不再创建对象——
    见 TestAddHolidayUnsupported：Python SDK 未绑定 IMTAdminAPI::HolidayCreate，
    新建假期在当前 SDK 下不可行，仅 GetHolidays/DeleteHoliday 走真实数据）"""
    holiday = FakeMTConHoliday(Year=year, Month=month, Day=day, Description=description,
                                Mode=FakeMTConHoliday.EnHolidayMode.HOLIDAY_ENABLED,
                                WorkFrom=work_from, WorkTo=work_to)
    api.holidays.append(holiday)
    return holiday


class TestAddHolidayUnsupported:
    """当前 Python SDK 未绑定 IMTAdminAPI::HolidayCreate，AddHoliday 恒返回不支持错误"""

    def test_add_holiday_returns_unsupported(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        req = SimpleNamespace(name="Xmas", start_date="2026-12-25",
                              end_date="2026-12-27", full_day=True)
        resp = service.AddHoliday(req, None)

        assert resp.ret_code == -1
        assert "不支持" in resp.ret_msg
        assert len(api.holidays) == 0

    def test_add_holiday_missing_required_fields(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        resp = service.AddHoliday(SimpleNamespace(name="", start_date="", end_date=""), None)
        assert resp.ret_code == -1
        assert "必须提供" in resp.ret_msg


class TestHolidayLifecycle:
    """GetHolidays（读）/DeleteHoliday（删）不需要新建对象，不受 SDK 缺口影响"""

    def test_get_holidays_with_year_filter(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        _seed_holiday(api, 2026, 12, 25, "Xmas")
        _seed_holiday(api, 2027, 1, 1, "NY")

        resp_all = service.GetHolidays(SimpleNamespace(year=0), None)
        assert resp_all.ret_code == 0
        assert len(resp_all.result.holidays) == 2

        resp_2027 = service.GetHolidays(SimpleNamespace(year=2027), None)
        names = [h.name for h in resp_2027.result.holidays]
        assert names == ["NY"]
        assert all(h.full_day for h in resp_2027.result.holidays)

    def test_delete_holiday_by_name_removes_all_days(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        _seed_holiday(api, 2026, 12, 25, "Xmas")
        _seed_holiday(api, 2026, 12, 26, "Xmas")
        _seed_holiday(api, 2027, 1, 1, "NY")

        resp = service.DeleteHoliday(SimpleNamespace(holiday_id="Xmas"), None)
        assert resp.ret_code == 0
        assert len(api.holidays) == 1
        assert api.holidays[0].Description == "NY"

    def test_delete_holiday_by_position(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        _seed_holiday(api, 2026, 12, 25, "Xmas")
        resp = service.DeleteHoliday(SimpleNamespace(holiday_id="0"), None)
        assert resp.ret_code == 0
        assert len(api.holidays) == 0

    def test_delete_holiday_not_found(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        resp = service.DeleteHoliday(SimpleNamespace(holiday_id="Nope"), None)
        assert resp.ret_code == -1


class TestUpdateServerConfig:

    def test_update_whitelisted_field(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        req = SimpleNamespace(config_json=json.dumps(
            {"AccountURL": "https://new.example", "LimitAccounts": 999}), section="")
        resp = service.UpdateServerConfig(req, None)

        assert resp.ret_code == 0
        assert api.common.AccountURL == "https://new.example"
        assert api.common_set_calls == 1
        # 只读字段被拒绝且在消息中说明
        assert "LimitAccounts" in resp.ret_msg

    def test_update_rejects_all_readonly(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        req = SimpleNamespace(config_json=json.dumps({"LimitAccounts": 999}), section="")
        resp = service.UpdateServerConfig(req, None)
        assert resp.ret_code == -1
        assert api.common_set_calls == 0

    def test_update_invalid_json(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        resp = service.UpdateServerConfig(SimpleNamespace(config_json="not json", section=""), None)
        assert resp.ret_code == -1


class TestUpdateRoute:

    def _add_route(self, api, name="myroute"):
        import MT5Manager as mt5manager
        route = SimpleNamespace(Name=name, Action=1, Type=0,
                                Mode=mt5manager.MTConRoute.EnRouteMode.MODE_ENABLED)
        api.routes[name] = route
        return route

    def test_disable_route(self):
        import MT5Manager as mt5manager
        api = FakeHolidayAPI()
        route = self._add_route(api)
        service = _make_service(api)

        req = SimpleNamespace(route_id="myroute", enabled=False, symbol="", gateway="")
        resp = service.UpdateRoute(req, None)

        assert resp.ret_code == 0
        assert route.Mode == mt5manager.MTConRoute.EnRouteMode.MODE_DISABLED

    def test_route_not_found(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        req = SimpleNamespace(route_id="nope", enabled=True, symbol="", gateway="")
        resp = service.UpdateRoute(req, None)
        assert resp.ret_code == -1

    def test_symbol_change_rejected_not_ignored(self):
        api = FakeHolidayAPI()
        self._add_route(api)
        service = _make_service(api)
        req = SimpleNamespace(route_id="myroute", enabled=True, symbol="EURUSD", gateway="")
        resp = service.UpdateRoute(req, None)
        assert resp.ret_code == -1
        assert "不支持" in resp.ret_msg

    def test_get_routes_lists_names(self):
        api = FakeHolidayAPI()
        self._add_route(api, "r1")
        service = _make_service(api)
        resp = service.GetRoutes(SimpleNamespace(), None)
        assert resp.ret_code == 0
        assert [r.symbol for r in resp.result.routes] == ["r1"]
        assert resp.result.routes[0].enabled is True


class TestHolidayCache:
    """GetHolidays 缓存与 DeleteHoliday 失效"""

    def _seed(self, api):
        _seed_holiday(api, 2026, 12, 25, "Xmas")

    def test_get_holidays_cache_hit_skips_admin(self):
        api = FakeHolidayAPI()
        cache = Mock()
        cache.enabled = True
        cached_response = Mock()
        cache.get.return_value = cached_response
        service = _make_service(api, cache=cache)

        resp = service.GetHolidays(SimpleNamespace(year=0), None)

        assert resp is cached_response
        cache.get.assert_called_once()

    def test_get_holidays_sets_cache_with_ttl(self):
        from cache import CacheTTL

        api = FakeHolidayAPI()
        self._seed(api)
        cache = Mock()
        cache.enabled = True
        cache.get.return_value = None
        service = _make_service(api, cache=cache)

        resp = service.GetHolidays(SimpleNamespace(year=0), None)

        assert resp.ret_code == 0
        cache.set.assert_called_once()
        assert cache.set.call_args.kwargs.get('ttl') == CacheTTL.HOLIDAYS

    def test_get_holidays_year_filter_uses_distinct_keys(self):
        api = FakeHolidayAPI()
        self._seed(api)
        cache = Mock()
        cache.enabled = True
        cache.get.return_value = None
        service = _make_service(api, cache=cache)

        service.GetHolidays(SimpleNamespace(year=0), None)
        service.GetHolidays(SimpleNamespace(year=2026), None)

        keys = [c.args[0] for c in cache.get.call_args_list]
        assert keys == ["holidays:0", "holidays:2026"]

    def test_delete_holiday_invalidates_cache(self):
        api = FakeHolidayAPI()
        self._seed(api)
        cache = Mock()
        cache.enabled = True
        service = _make_service(api, cache=cache)

        resp = service.DeleteHoliday(SimpleNamespace(holiday_id="0"), None)

        assert resp.ret_code == 0
        cache.delete_pattern.assert_called_once_with("holidays:*")
