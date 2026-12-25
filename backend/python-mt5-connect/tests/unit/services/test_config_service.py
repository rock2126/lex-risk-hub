import json
from types import SimpleNamespace

import pytest
from unittest.mock import Mock, patch, MagicMock


class FakeMTConHoliday(SimpleNamespace):
    class EnHolidayMode:
        HOLIDAY_DISABLED = 0
        HOLIDAY_ENABLED = 1

    def __init__(self, _api=None, **kwargs):
        symbols = list(kwargs.pop("Symbols", []))
        super().__init__(**kwargs)
        self._symbols = symbols

    def SymbolSet(self, symbol_list):
        self._symbols = [str(s) for s in symbol_list]
        return True

    def SymbolAdd(self, symbol):
        self._symbols.append(str(symbol))
        return True

    def SymbolGet(self):
        return list(self._symbols)

    def SymbolTotal(self):
        return len(self._symbols)

    def SymbolNext(self, pos):
        return self._symbols[pos] if 0 <= pos < len(self._symbols) else None


@pytest.fixture(autouse=True)
def _fresh_holiday_cls():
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

    def __init__(self):
        self.holidays = []
        self.batch_update_calls = 0
        self.batch_delete_calls = 0
        self.common = SimpleNamespace(AccountURL="https://old.example", Name="DemoServer")
        self.common_set_calls = 0
        self.routes = {}

    def HolidayTotal(self):
        return len(self.holidays)

    def HolidayNext(self, pos):
        return self.holidays[pos] if 0 <= pos < len(self.holidays) else None

    def HolidayUpdate(self, holiday):
        self.holidays.append(holiday)
        return True

    def HolidayUpdateBatch(self, holidays):
        self.batch_update_calls += 1
        self.holidays.extend(holidays)
        return [0] * len(holidays)

    def HolidayDelete(self, pos):
        if 0 <= pos < len(self.holidays):
            del self.holidays[pos]
            return True
        return False

    def HolidayDeleteBatch(self, holidays):
        self.batch_delete_calls += 1
        res = []
        for target in holidays:
            if not isinstance(target, FakeMTConHoliday):
                return False
            if target in self.holidays:
                self.holidays.remove(target)
                res.append(0)
            else:
                res.append(13)
        return res

    def CommonGet(self):
        return self.common

    def CommonSet(self, common):
        self.common_set_calls += 1
        self.common = common
        return True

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
                "GetFeeders",
            ]


class TestAdminRequired:

    def test_all_admin_endpoints_fail_without_admin(self):
        service = _make_service(api=None)
        req = SimpleNamespace(year=0, name="X", start_date="2026-12-25",
                              end_date="", holiday_id="X", route_name="r",
                              enabled=True,
                              config_json='{"AccountURL": "x"}', section="")
        for method in ("GetHolidays", "AddHoliday", "DeleteHoliday",
                       "UpdateRoute", "UpdateServerConfig", "GetServerConfig", "GetRoutes", "GetFeeders"):
            resp = getattr(service, method)(req, None)
            assert resp.ret_code != 0, method


def _seed_holiday(
    api,
    year,
    month,
    day,
    description,
    work_from=0,
    work_to=0,
    symbols=None,
    mode=None,
):
    holiday = FakeMTConHoliday(
        Year=year,
        Month=month,
        Day=day,
        Description=description,
        Mode=FakeMTConHoliday.EnHolidayMode.HOLIDAY_ENABLED if mode is None else mode,
        WorkFrom=work_from,
        WorkTo=work_to,
        Symbols=["*"] if symbols is None else list(symbols),
    )
    api.holidays.append(holiday)
    return holiday


class TestAddHoliday:

    def test_single_day_round_trip(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        req = SimpleNamespace(name="Holiday QA", start_date="2026-12-25", end_date="", full_day=True)
        with patch("services.config_service.mt5manager.MTConHoliday") as factory:
            factory.EnHolidayMode = FakeMTConHoliday.EnHolidayMode
            factory.return_value = FakeMTConHoliday()
            resp = service.AddHoliday(req, None)
            assert resp.ret_code == 0
            assert resp.created_count == 1
            factory.assert_called_once_with(api)
            assert service.AddHoliday(req, None).ret_code != 0
        assert len(api.holidays) == 1
        assert api.holidays[0].Description == req.name
        assert api.holidays[0].SymbolGet() == ["*"]
        assert api.holidays[0].Mode == FakeMTConHoliday.EnHolidayMode.HOLIDAY_ENABLED
        del_resp = service.DeleteHoliday(SimpleNamespace(holiday_id=req.name), None)
        assert del_resp.ret_code == 0
        assert del_resp.deleted_count == 1
        assert not api.holidays

    def test_multi_day_batch_create_and_batch_delete(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        req = SimpleNamespace(
            name="Xmas Break",
            start_date="2026-12-24",
            end_date="2026-12-26",
            full_day=True,
            symbols=["Index\\US500", "Forex\\*", "Index\\US500"],
        )
        resp = service.AddHoliday(req, None)

        assert resp.ret_code == 0
        assert resp.created_count == 3
        assert api.batch_update_calls == 1
        assert [(h.Year, h.Month, h.Day) for h in api.holidays] == [
            (2026, 12, 24), (2026, 12, 25), (2026, 12, 26)
        ]
        assert all(h.SymbolGet() == ["Index\\US500", "Forex\\*"] for h in api.holidays)

        del_resp = service.DeleteHoliday(SimpleNamespace(holiday_id="Xmas Break"), None)
        assert del_resp.ret_code == 0
        assert del_resp.deleted_count == 3
        assert api.batch_delete_calls == 1
        assert len(api.holidays) == 0

    def test_partial_working_hours_minutes_and_hhmm(self):
        api = FakeHolidayAPI()
        service = _make_service(api)

        r1 = service.AddHoliday(SimpleNamespace(
            name="Early Close",
            start_date="2026-11-27",
            end_date="",
            full_day=False,
            start_time=540,
            end_time=1020,
            symbols=["Index\\US500"],
        ), None)
        assert r1.ret_code == 0
        assert api.holidays[0].WorkFrom == 540
        assert api.holidays[0].WorkTo == 1020

        # Omitted full_day + HH:MM strings (including 24:00)
        r2 = service.AddHoliday(SimpleNamespace(
            name="Late Open",
            start_date="2026-11-27",
            end_date="",
            start_time="10:30",
            end_time="24:00",
            symbols=["Commodity\\XAGUSD"],
        ), None)
        assert r2.ret_code == 0
        assert api.holidays[1].WorkFrom == 630
        assert api.holidays[1].WorkTo == 1440

        got = service.GetHolidays(SimpleNamespace(year=2026), None)
        assert len(got.result.holidays) == 2
        assert got.result.holidays[0].full_day is False
        assert got.result.holidays[0].start_time == 540
        assert got.result.holidays[0].end_time == 1020
        assert list(got.result.holidays[0].symbols) == ["Index\\US500"]

    def test_invalid_time_windows_rejected(self):
        api = FakeHolidayAPI()
        service = _make_service(api)

        bad_cases = [
            dict(name="A", start_date="2026-05-01", full_day=True, start_time=540, end_time=1020),
            dict(name="B", start_date="2026-05-01", full_day=False, start_time=0, end_time=0),
            dict(name="C", start_date="2026-05-01", full_day=False, start_time=600, end_time=600),
            dict(name="D", start_date="2026-05-01", full_day=False, start_time=700, end_time=600),
            dict(name="E", start_date="2026-05-01", full_day=False, start_time=0, end_time=1441),
            dict(name="F", start_date="2026-05-01", full_day=False, start_time="25:00", end_time="26:00"),
            dict(name="G", start_date="2026-05-01", full_day=False, start_time="bad", end_time="17:00"),
        ]
        for kwargs in bad_cases:
            resp = service.AddHoliday(SimpleNamespace(**kwargs), None)
            assert resp.ret_code != 0, kwargs
        assert len(api.holidays) == 0

    def test_annual_holiday_mmdd_and_multi_day(self):
        api = FakeHolidayAPI()
        service = _make_service(api)

        r1 = service.AddHoliday(SimpleNamespace(
            name="Leap Holiday",
            start_date="02-29",
            annual=True,
            symbols=["Forex\\*"],
        ), None)
        assert r1.ret_code == 0
        assert (api.holidays[0].Year, api.holidays[0].Month, api.holidays[0].Day) == (0, 2, 29)

        r2 = service.AddHoliday(SimpleNamespace(
            name="Golden Week",
            start_date="10-01",
            end_date="10-03",
            annual=True,
            enabled=False,
        ), None)
        assert r2.ret_code == 0
        assert r2.created_count == 3
        assert [(h.Year, h.Month, h.Day) for h in api.holidays[1:]] == [(0, 10, 1), (0, 10, 2), (0, 10, 3)]
        assert all(h.Mode == FakeMTConHoliday.EnHolidayMode.HOLIDAY_DISABLED for h in api.holidays[1:])

        got = service.GetHolidays(SimpleNamespace(year=2028), None)
        assert got.ret_code == 0
        assert len(got.result.holidays) == 4
        assert got.result.holidays[0].annual is True
        assert got.result.holidays[0].date == 0
        assert got.result.holidays[0].date_str == "02-29"
        assert got.result.holidays[0].enabled is True
        assert got.result.holidays[1].enabled is False

    def test_proto_optional_enabled_and_full_day_defaults(self):
        import pb2 as pb

        api = FakeHolidayAPI()
        service = _make_service(api)

        # Proto request omitting enabled & full_day -> defaults to enabled=True, full_day=True
        req_default = pb.AddHolidayRequest(name="Default Proto", start_date="2026-08-01")
        assert service.AddHoliday(req_default, None).ret_code == 0
        assert api.holidays[0].Mode == FakeMTConHoliday.EnHolidayMode.HOLIDAY_ENABLED
        assert api.holidays[0].WorkFrom == 0 and api.holidays[0].WorkTo == 0
        assert api.holidays[0].SymbolGet() == ["*"]

        # Proto request explicitly setting enabled=False and partial working hours without full_day
        req_disabled = pb.AddHolidayRequest(
            name="Disabled Partial",
            start_date="2026-08-01",
            start_time=480,
            end_time=960,
            symbols=["EURUSD"],
            enabled=False,
        )
        assert service.AddHoliday(req_disabled, None).ret_code == 0
        assert api.holidays[1].Mode == FakeMTConHoliday.EnHolidayMode.HOLIDAY_DISABLED
        assert api.holidays[1].WorkFrom == 480 and api.holidays[1].WorkTo == 960
        assert api.holidays[1].SymbolGet() == ["EURUSD"]

        # Proto request explicitly setting full_day=False with 0..0 times -> rejected
        req_bad = pb.AddHolidayRequest(name="Bad Partial", start_date="2026-08-02", full_day=False)
        assert service.AddHoliday(req_bad, None).ret_code != 0

    def test_same_date_multiple_holidays_and_conflict_detection(self):
        api = FakeHolidayAPI()
        service = _make_service(api)

        r1 = service.AddHoliday(SimpleNamespace(
            name="Thanksgiving US",
            start_date="2026-11-26",
            symbols=["Index\\US500"],
        ), None)
        r2 = service.AddHoliday(SimpleNamespace(
            name="Thanksgiving Metal",
            start_date="2026-11-26",
            start_time=0,
            end_time=780,
            symbols=["Commodity\\XAGUSD"],
        ), None)
        assert r1.ret_code == 0 and r2.ret_code == 0
        assert len(api.holidays) == 2

        # Exact MT5 key duplicate (same Y/M/D/WorkFrom/WorkTo/Description) rejected
        dup = service.AddHoliday(SimpleNamespace(
            name="Thanksgiving US",
            start_date="2026-11-26",
            symbols=["Index\\US30"],
        ), None)
        assert dup.ret_code != 0

        # Annual vs specific year collision on same name/month/day/time rejected
        dup_annual = service.AddHoliday(SimpleNamespace(
            name="Thanksgiving US",
            start_date="11-26",
            annual=True,
        ), None)
        assert dup_annual.ret_code != 0

    def test_date_range_and_name_validation(self):
        api = FakeHolidayAPI()
        service = _make_service(api)

        assert service.AddHoliday(SimpleNamespace(name="", start_date="", end_date=""), None).ret_code != 0
        assert service.AddHoliday(SimpleNamespace(name="123", start_date="2026-01-01"), None).ret_code != 0
        assert service.AddHoliday(SimpleNamespace(name="A" * 129, start_date="2026-01-01"), None).ret_code != 0
        assert service.AddHoliday(SimpleNamespace(
            name="Reversed", start_date="2026-12-26", end_date="2026-12-24"
        ), None).ret_code != 0
        assert service.AddHoliday(SimpleNamespace(
            name="TooLong", start_date="2026-01-01", end_date="2027-02-01"
        ), None).ret_code != 0
        assert service.AddHoliday(SimpleNamespace(
            name="MismatchFmt", start_date="10-01", end_date="2026-10-02", annual=True
        ), None).ret_code != 0
        assert len(api.holidays) == 0


class TestHolidayLifecycle:

    def test_get_holidays_with_year_and_symbol_filter(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        _seed_holiday(api, 2026, 11, 3, "Culture Day", symbols=["Index\\JPN225"])
        _seed_holiday(api, 2026, 12, 25, "Xmas", symbols=["Forex\\*"])
        _seed_holiday(api, 2027, 1, 1, "NY", symbols=["*"])
        _seed_holiday(api, 0, 5, 1, "May Day", symbols=["Commodity\\XAUUSD"])

        resp_all = service.GetHolidays(SimpleNamespace(year=0), None)
        assert resp_all.ret_code == 0
        assert len(resp_all.result.holidays) == 4
        assert [h.index for h in resp_all.result.holidays] == [0, 1, 2, 3]
        assert [h.date_str for h in resp_all.result.holidays] == [
            "2026-11-03", "2026-12-25", "2027-01-01", "05-01"
        ]

        # Year filter includes annual (Year=0) holidays
        resp_2027 = service.GetHolidays(SimpleNamespace(year=2027), None)
        assert [h.name for h in resp_2027.result.holidays] == ["NY", "May Day"]
        assert all(h.full_day for h in resp_2027.result.holidays)

        # Bare symbol name matches full path + wildcard "*"
        resp_jpn = service.GetHolidays(SimpleNamespace(year=0, symbol="JPN225"), None)
        assert [h.name for h in resp_jpn.result.holidays] == ["Culture Day", "NY"]

        # Full path matches Forex\* and "*"
        resp_fx = service.GetHolidays(SimpleNamespace(year=0, symbol="Forex\\EURUSD"), None)
        assert [h.name for h in resp_fx.result.holidays] == ["Xmas", "NY"]

    def test_delete_holiday_by_name_removes_all_days(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        _seed_holiday(api, 2026, 12, 25, "Xmas")
        _seed_holiday(api, 2026, 12, 26, "Xmas")
        _seed_holiday(api, 2027, 1, 1, "NY")

        resp = service.DeleteHoliday(SimpleNamespace(holiday_id="Xmas"), None)
        assert resp.ret_code == 0
        assert resp.deleted_count == 2
        assert api.batch_delete_calls == 1
        assert len(api.holidays) == 1
        assert api.holidays[0].Description == "NY"

    def test_delete_holiday_by_position_including_unnamed_and_out_of_range(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        _seed_holiday(api, 2026, 10, 28, "", symbols=["Forex\\Forex Minor\\EURCHF"])
        resp = service.DeleteHoliday(SimpleNamespace(holiday_id="0"), None)
        assert resp.ret_code == 0
        assert resp.deleted_count == 1
        assert len(api.holidays) == 0

        missing = service.DeleteHoliday(SimpleNamespace(holiday_id="0"), None)
        assert missing.ret_code != 0

    def test_delete_holiday_not_found(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        resp = service.DeleteHoliday(SimpleNamespace(holiday_id="Nope"), None)
        assert resp.ret_code != 0


class TestHolidayHttpRouter:

    def test_http_endpoints_full_lifecycle(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from http_routers.config import router

        api = FakeHolidayAPI()
        service = _make_service(api)
        app = FastAPI()
        app.state.config_service = service
        app.include_router(router, prefix="/api/v1/config")
        client = TestClient(app)

        post_resp = client.post(
            "/api/v1/config/holidays",
            json={
                "name": "HTTP Multi",
                "start_date": "2026-12-24",
                "end_date": "2026-12-25",
                "start_time": "09:00",
                "end_time": "15:30",
                "symbols": ["Index\\US500", "Forex\\*"],
                "enabled": True,
                "annual": False,
            },
        )
        assert post_resp.status_code == 200
        body = post_resp.json()
        assert body["ret_code"] == 0
        assert body["created_count"] == 2

        get_resp = client.get("/api/v1/config/holidays", params={"year": 2026, "symbol": "US500"})
        assert get_resp.status_code == 200
        items = get_resp.json()["data"]
        assert len(items) == 2
        assert items[0]["name"] == "HTTP Multi"
        assert items[0]["date_str"] == "2026-12-24"
        assert items[0]["full_day"] is False
        assert int(items[0]["start_time"]) == 540
        assert int(items[0]["end_time"]) == 930
        assert items[0]["symbols"] == ["Index\\US500", "Forex\\*"]
        assert items[0]["enabled"] is True
        assert items[0]["annual"] is False
        assert items[0]["index"] == 0

        del_resp = client.delete("/api/v1/config/holidays/HTTP Multi")
        assert del_resp.status_code == 200
        assert del_resp.json()["ret_code"] == 0
        assert del_resp.json()["deleted_count"] == 2
        assert client.get("/api/v1/config/holidays").json()["data"] == []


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
        assert "LimitAccounts" in resp.ret_msg

    def test_update_rejects_all_readonly(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        req = SimpleNamespace(config_json=json.dumps({"LimitAccounts": 999}), section="")
        resp = service.UpdateServerConfig(req, None)
        assert resp.ret_code != 0
        assert api.common_set_calls == 0

    def test_update_invalid_json(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        resp = service.UpdateServerConfig(SimpleNamespace(config_json="not json", section=""), None)
        assert resp.ret_code != 0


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

        req = SimpleNamespace(route_name="myroute", enabled=False)
        resp = service.UpdateRoute(req, None)

        assert resp.ret_code == 0
        assert route.Mode == mt5manager.MTConRoute.EnRouteMode.MODE_DISABLED

    def test_route_not_found(self):
        api = FakeHolidayAPI()
        service = _make_service(api)
        req = SimpleNamespace(route_name="nope", enabled=True)
        resp = service.UpdateRoute(req, None)
        assert resp.ret_code != 0

    def test_empty_route_name_rejected(self):
        api = FakeHolidayAPI()
        self._add_route(api)
        service = _make_service(api)
        req = SimpleNamespace(route_name="", enabled=True)
        resp = service.UpdateRoute(req, None)
        assert resp.ret_code != 0

    def test_get_routes_lists_names(self):
        api = FakeHolidayAPI()
        self._add_route(api, "r1")
        service = _make_service(api)
        resp = service.GetRoutes(SimpleNamespace(), None)
        assert resp.ret_code == 0
        assert [r.name for r in resp.result.routes] == ["r1"]
        assert resp.result.routes[0].enabled is True


class TestHolidayCache:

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

    def test_get_holidays_cache_hit_with_symbol_filter_preserves_cache(self):
        import pb2 as pb

        api = FakeHolidayAPI()
        cached_response = pb.GetHolidaysResponse(
            ret_code=0,
            ret_msg="Holidays retrieved: 2",
            result=pb.GetHolidaysResponse.Result(holidays=[
                pb.GetHolidaysResponse.Holiday(name="JP", symbols=["Index\\JPN225"]),
                pb.GetHolidaysResponse.Holiday(name="FX", symbols=["Forex\\*"]),
            ]),
        )
        cache = Mock()
        cache.enabled = True
        cache.get.return_value = cached_response
        service = _make_service(api, cache=cache)

        resp = service.GetHolidays(SimpleNamespace(year=0, symbol="JPN225"), None)

        assert [h.name for h in resp.result.holidays] == ["JP"]
        assert len(cached_response.result.holidays) == 2

    def test_delete_holiday_invalidates_cache(self):
        api = FakeHolidayAPI()
        self._seed(api)
        cache = Mock()
        cache.enabled = True
        service = _make_service(api, cache=cache)

        resp = service.DeleteHoliday(SimpleNamespace(holiday_id="0"), None)

        assert resp.ret_code == 0
        cache.delete_pattern.assert_called_once_with("holidays:*")
