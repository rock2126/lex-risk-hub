import json
from contextlib import nullcontext
from types import SimpleNamespace as Row
from unittest.mock import Mock

import pytest

import pb2 as pb
from http_routers.batch_trade import (
    BatchClosePositionsReq,
    BatchSendOrdersReq,
    batch_close_positions,
    batch_send_orders,
)
from services.batch_trade_service import BatchTradeService
from services.notification_service import NotificationService
from services.quotes_service import QuotesService
from services.reports_service import ReportsService
from services.trade_service import TradeService


def pool_for(api):
    pool = Mock(max_connections=2)
    pool.get_connection.side_effect = lambda **kw: nullcontext(Row(api=api))
    return pool


def test_http_batch_orders_keep_input_order_and_do_not_retry():
    service = BatchTradeService(pool_for(Mock()))
    try:
        service._trade.SendOrder = Mock(side_effect=lambda order, ctx: pb.SendOrderResponse(
            ret_code=0 if order.login == 7 else 3, ret_msg="rejected",
            result=pb.SendOrderResponse.Result(order_ticket=order.login),
        ))
        request = Row(app=Row(state=Row(batch_trade_service=service)))
        body = BatchSendOrdersReq(orders=[
            dict(login=i, symbol="EURUSD", order_type="buy_limit", price_order=1, volume_lots=0.01)
            for i in [7, 8]
        ])
        result = batch_send_orders(body, request)
        assert [(x["order_ticket"], x["success"]) for x in result.results] == [("7", True), ("8", False)]
        assert service._trade.SendOrder.call_count == 2
    finally:
        service.shutdown()


def test_http_batch_close_matches_volume_to_owner():
    api = Mock()
    api.PositionRequestByTickets.side_effect = lambda ids: [
        Row(Position=k, Login=k, Action=0, Symbol="EURUSD", Volume=200, VolumeExt=2000000) for k in ids
    ]
    api.dealer_send.return_value = Row(status="ok", retcode=10009, order_ticket=900, deal_ticket=901)
    service = BatchTradeService(pool_for(api))
    try:
        request = Row(app=Row(state=Row(batch_trade_service=service)))
        body = BatchClosePositionsReq(positions=[
            dict(login=1, position_ticket=1, volume_lots=0.01),
            dict(login=2, position_ticket=2),
            dict(login=4, position_ticket=3),
        ])
        result = batch_close_positions(body, request)
        assert [x["success"] for x in result.results] == [True, True, False]
        assert [(c.args[0]["Login"], c.args[0]["VolumeExt"]) for c in api.dealer_send.call_args_list] == [
            (1, 1000000), (2, 2000000)
        ]
        duplicate = BatchClosePositionsReq(positions=[body.positions[0]] * 2)
        assert batch_close_positions(duplicate, request).ret_code != 0
        assert api.dealer_send.call_count == 2
    finally:
        service.shutdown()


def test_missing_dealer_request_is_not_confirmed():
    api = Mock()
    api.RequestGet.return_value = False
    response = TradeService(pool_for(api)).DealerAnswerRequest(pb.DealerAnswerRequestRequest(request_id=99), None)
    assert response.ret_code != 0
    api.dealer_answer.assert_not_called()


@pytest.mark.parametrize("method", ["Subscribe" + t + "Notifications" for t in
                                    ("Order", "Deal", "Position", "MarginCall", "User")] + ["SubscribeQuotes"])
def test_cancel_on_first_message_releases_stream(method):
    cls = QuotesService if method == "SubscribeQuotes" else NotificationService
    service = cls.__new__(cls)
    service.pumping_manager = Mock()
    service._register_stream = Mock(return_value=True)
    service._unregister_stream = Mock()
    stream = getattr(service, method)(Row(login=1, symbols=["EURUSD"], event_types=[]), Mock())
    next(stream)
    stream.close()
    service._unregister_stream.assert_called_once_with(service._register_stream.call_args.args[0])


def test_day_and_generated_report_exclude_balance_from_trade_profit():
    api = Mock()
    api.DealRequestByGroup.return_value = [
        Row(Login=7, Action=0, Profit=-4, Commission=-1, VolumeExt=1000000),
        Row(Login=7, Action=2, Profit=100), Row(Login=8, Action=2, Profit=-25),
    ]
    api.HistoryRequestByGroup.return_value = [Row(Order=30)]
    api.UserRequestByGroup.return_value = [Row(Registration=86401)]
    svc = ReportsService(pool_for(api))
    response = svc.GetDailyReport(pb.GetDailyReportRequest(group="demo", date=86500), None)
    assert response.ret_code == 0
    api.DealRequestByGroup.assert_called_with("demo", 86400, 172799)
    result = pb.GetDailyReportResponse.FromString(response.SerializeToString()).result
    assert (result.total_deals, result.total_orders, result.new_accounts) == (3, 1, 1)
    assert (result.total_profit, result.total_deposit, result.total_withdrawal) == (-4, 100, 25)
    assert result.total_volume_lots == 0.01
    req = pb.GenerateReportRequest(report_type="profit_loss", group="demo", from_time=86400, to_time=172799)
    report = svc.GenerateReport(req, None)
    assert json.loads(report.result.data)[0]["total_profit"] == -4
    api.DealRequestByGroup.side_effect = RuntimeError("SDK failure")
    assert svc.GenerateReport(req, None).ret_code != 0
    assert svc.GetDailyReport(pb.GetDailyReportRequest(group="other", date=86500), None).ret_code != 0


def test_journal_limit_and_level():
    api = Mock()
    api.LoggerServerRequest.return_value = [
        Row(code=k, datetime_msc=i, source="sdk", message=str(i)) for i, k in enumerate([2, 2, 1], 1)
    ]
    req = pb.GetJournalLogsRequest(limit=1, level="error", from_time=100, to_time=120)
    response = ReportsService(pool_for(api)).GetJournalLogs(req, None)
    assert response.ret_code == 0
    assert [entry.message for entry in response.result.entries] == ["2"]


def test_tick_query_limits_rows_and_propagates_timeout():
    import threading
    service = QuotesService.__new__(QuotesService)
    service.redis_cache = None
    service._inflight_ticks_lock = threading.Lock()
    service._inflight_ticks = {}
    service._get_ticks_from_mt5 = Mock(return_value=[pb.MTTickShort(time=i) for i in [1, 2, 3]])
    request = pb.GetTicksRequest(symbol="EURUSD", from_time=1, to_time=4, limit=2)
    assert [t.time for t in service.GetTicks(request, None).result.data] == [2, 3]
    service._get_ticks_from_mt5.side_effect = TimeoutError("timeout")
    assert service.GetTicks(request, None).ret_code != 0
    assert not service._inflight_ticks


def test_tick_history_uses_unix_seconds_and_does_not_swallow_worker_failure():
    api = Mock()
    service = QuotesService.__new__(QuotesService)
    service.redis_cache = None
    service._pool = pool_for(api)
    api.TickHistoryRequest.return_value = [Row(datetime=101, bid=1, ask=2)]
    ticks = service._get_ticks_from_mt5("EURUSD", 100, 120)
    api.TickHistoryRequest.assert_called_once_with("EURUSD", 100, 120)
    assert ticks[0].time == 101
    api.TickHistoryRequest.side_effect = RuntimeError("SDK failure")
    with pytest.raises(RuntimeError, match="SDK failure"):
        service._get_ticks_from_mt5("EURUSD", 100, 120)


def test_users_total_falls_back_from_empty_userlogins_and_prefers_pumping():
    from services.query_service import QueryService

    api = Mock()
    api.has_real_method.side_effect = lambda name: name in ("UserLogins", "UserRequestByGroup")
    api.UserLogins.return_value = False
    api.UserRequestByGroup.return_value = [Row(Login=1), Row(Login=2), Row(Login=3)]
    svc = QueryService(pool_for(api))
    resp = svc.GetUsersTotal(pb.GetUsersTotalRequest(), None)
    assert resp.ret_code == 0
    assert resp.result.total == 3
    api.UserRequestByGroup.assert_called_once_with("*")

    pumping = Mock()
    pumping.get_users_total.return_value = 3585
    svc_pump = QueryService(pool_for(Mock()), pumping_manager=pumping)
    resp_pump = svc_pump.GetUsersTotal(pb.GetUsersTotalRequest(), None)
    assert resp_pump.ret_code == 0
    assert resp_pump.result.total == 3585


def test_currency_summary_uses_remote_account_request_array_on_non_pumping_pool():
    api = Mock()
    api.has_real_method.side_effect = lambda name: name in (
        "UserRequestByGroup",
        "UserAccountRequestArray",
        "UserAccountGetByLogins",
    )
    api.UserRequestByGroup.return_value = [Row(Login=1, Group="demo\\forex-usd"), Row(Login=2, Group="demo\\forex-eur")]
    api.UserAccountRequestArray.return_value = [Row(Login=1, Balance=125.5), Row(Login=2, Balance=250.0)]
    api.UserAccountGetByLogins.return_value = []
    resp = ReportsService(pool_for(api)).GetCurrencySummary(pb.GetCurrencySummaryRequest(group="demo\\*"), None)
    assert resp.ret_code == 0
    by_ccy = {s.currency: s for s in resp.result.stats}
    assert by_ccy["USD"].total_balance == 125.5
    assert by_ccy["EUR"].total_balance == 250.0
    api.UserAccountRequestArray.assert_called_once_with("demo\\*", 0)


def test_update_server_config_rejects_readonly_fields_and_catches_system_error():
    from mt5_utils import ERROR_INVALID_PARAM
    from services.config_service import ConfigService

    class ReadonlyCommon:
        AccountURL = ""
        OwnerEmail = ""

        def __setattr__(self, key, value):
            if key == "AccountURL":
                raise SystemError("error return without exception set")
            super().__setattr__(key, value)

    admin_api = Mock()
    admin_api.CommonGet.return_value = ReadonlyCommon()
    admin_svc = Mock()
    admin_svc._get_admin_connection.side_effect = lambda: nullcontext(admin_api)
    svc = ConfigService(pool_for(Mock()), admin_service=admin_svc)

    # OwnerEmail is no longer in COMMON_WRITABLE -> rejected cleanly
    r1 = svc.UpdateServerConfig(pb.UpdateServerConfigRequest(config_json='{"OwnerEmail": ""}'), None)
    assert r1.ret_code == ERROR_INVALID_PARAM
    admin_api.CommonSet.assert_not_called()

    # Even if a writable C setter raises SystemError, it is handled cleanly
    r2 = svc.UpdateServerConfig(pb.UpdateServerConfigRequest(config_json='{"AccountURL": "https://x"}'), None)
    assert r2.ret_code == ERROR_INVALID_PARAM
    admin_api.CommonSet.assert_not_called()


def test_get_dealer_request_missing_returns_not_found():
    from mt5_utils import ERROR_NOT_FOUND
    from services.query_service import QueryService

    api = Mock()
    api.RequestGet.return_value = False
    resp = QueryService(pool_for(api)).GetDealerRequest(pb.GetDealerRequestRequest(request_id=999), None)
    assert resp.ret_code == ERROR_NOT_FOUND


def test_get_online_users_prefers_pumping_and_filters_group():
    from services.monitoring_service import MonitoringService

    pumping = Mock()
    pumping.get_online_users.return_value = [
        Row(Login=1000, Group="managers\\administrators", Address="1.2.3.4", Time=1700000001),
        Row(Login=90820000, Group="demo\\forex-hedge-usd-01", Address="5.6.7.8", Time=1700000002),
    ]
    pool = Mock()
    svc = MonitoringService(pool, pumping_manager=pumping)

    r_all = svc.GetOnlineUsers(pb.GetOnlineUsersRequest(group=""), None)
    assert r_all.ret_code == 0 and r_all.result.total == 2
    pool.get_connection.assert_not_called()

    r_demo = svc.GetOnlineUsers(pb.GetOnlineUsersRequest(group="demo\\*"), None)
    assert r_demo.ret_code == 0 and r_demo.result.total == 1
    assert r_demo.result.users[0].login == 90820000


def test_get_system_metrics_reports_real_counters_and_pending_orders():
    import threading
    import metrics
    from services.monitoring_service import MonitoringService

    pool = Mock()
    pool.stats.return_value = {"total_connections": 4, "available_connections": 3}
    pumping = Mock()
    pumping.is_connected = True
    pumping.dispatcher.subscriber_count.return_value = 2
    pumping.dispatcher.get_stats.return_value = {"subscribers": {}}
    pumping._snapshot_lock = threading.Lock()
    pumping._last_orders = {101: {}, 102: {}}

    metrics.record_request()
    svc = MonitoringService(pool, pumping_manager=pumping)
    svc._metrics["start_time"] -= 10
    resp = svc.GetSystemMetrics(pb.GetSystemMetricsRequest(), None)
    assert resp.ret_code == 0
    assert resp.result.pending_orders == 2
    assert resp.result.active_connections == 4
    assert resp.result.orders_per_second > 0.0
    assert resp.result.cpu_usage >= 0.0
    assert resp.result.memory_usage >= 0.0


def test_update_spread_resets_zero_balance_and_checks_return_value():
    from mt5_utils import ERROR_GENERIC
    from services.admin_service import AdminService

    sym = Row(Spread=15, SpreadBalance=5)
    admin_api = Mock()
    admin_api.SymbolGet.return_value = sym
    admin_api.SymbolUpdate.return_value = True

    svc = AdminService(pool_for(Mock()))
    svc._get_admin_connection = lambda: nullcontext(admin_api)

    r_ok = svc.UpdateSpread(pb.UpdateSpreadRequest(symbol="EURUSD", spread=10, spread_balance=0), None)
    assert r_ok.ret_code == 0
    assert sym.Spread == 10
    assert sym.SpreadBalance == 0

    admin_api.SymbolUpdate.return_value = False
    r_fail = svc.UpdateSpread(pb.UpdateSpreadRequest(symbol="EURUSD", spread=10, spread_balance=0), None)
    assert r_fail.ret_code == ERROR_GENERIC


def test_http_routers_preserve_zero_and_false_proto3_fields():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from http_routers.admin import router as admin_router
    from http_routers.config import router as config_router
    from http_routers.monitoring import router as mon_router
    from http_utils import require_auth

    app = FastAPI()
    app.dependency_overrides[require_auth] = lambda: None

    admin_svc = Mock()
    admin_svc.GetSpreadConfig.return_value = pb.GetSpreadConfigResponse(
        ret_code=0,
        ret_msg="ok",
        result=pb.GetSpreadConfigResponse.Result(
            spreads=[pb.GetSpreadConfigResponse.SpreadConfig(symbol="EURUSD", spread=0, spread_balance=0)]
        ),
    )
    cfg_svc = Mock()
    cfg_svc.GetRoutes.return_value = pb.GetRoutesResponse(
        ret_code=0,
        ret_msg="ok",
        result=pb.GetRoutesResponse.Result(
            routes=[pb.GetRoutesResponse.Route(name="Large Trade", action="1001", type="3", enabled=False)]
        ),
    )
    mon_svc = Mock()
    mon_svc.GetSystemMetrics.return_value = pb.GetSystemMetricsResponse(
        ret_code=0,
        ret_msg="ok",
        result=pb.GetSystemMetricsResponse.Result(
            cpu_usage=0.0, memory_usage=0.0, active_connections=2, pending_orders=0, orders_per_second=0.0, uptime_seconds=10
        ),
    )
    app.state.admin_service = admin_svc
    app.state.config_service = cfg_svc
    app.state.monitoring_service = mon_svc
    app.include_router(admin_router, prefix="/api/v1/admin")
    app.include_router(config_router, prefix="/api/v1/config")
    app.include_router(mon_router, prefix="/api/v1/monitoring")

    with TestClient(app) as client:
        s_body = client.get("/api/v1/admin/spreads?symbol=EURUSD").json()
        assert s_body["result"]["spreads"][0] == {"symbol": "EURUSD", "spread": 0, "spread_balance": 0}
        r_body = client.get("/api/v1/config/routes").json()
        assert r_body["data"][0]["enabled"] is False
        m_body = client.get("/api/v1/monitoring/system-metrics").json()
        assert "cpu_usage" in m_body["result"] and "pending_orders" in m_body["result"]


def test_native_edge_proxy_ws_propagates_4401_close_code(monkeypatch):
    import asyncio
    import websockets
    from websockets.frames import Close
    import native_edge

    class FakeUpstream:
        close_code = 4401
        close_reason = ""

        def __init__(self):
            self._msgs = ['{"type":"error","message":"Unauthorized"}']

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._msgs:
                return self._msgs.pop(0)
            raise websockets.exceptions.ConnectionClosedError(Close(4401, ""), Close(4401, ""), True)

        async def close(self):
            pass

    monkeypatch.setattr(native_edge.websockets, "connect", lambda *a, **kw: FakeUpstream())
    edge = native_edge.NativeEdgeApp(
        wine_http_port=18184, bridge_port=18185, auth_enabled=False, auth_mode="all", auth_token=""
    )
    sent = []

    async def fake_receive():
        await asyncio.sleep(10)
        return {"type": "websocket.disconnect"}

    async def fake_send(msg):
        sent.append(msg)

    asyncio.run(edge._proxy_ws({"type": "websocket", "path": "/api/v1/ws/events", "headers": []}, fake_receive, fake_send))
    assert sent[0] == {"type": "websocket.accept"}
    assert json.loads(sent[1]["text"]) == {"type": "error", "message": "Unauthorized"}
    assert sent[-1] == {"type": "websocket.close", "code": 4401, "reason": ""}


def test_stream_events_continues_past_100_frames_and_filters_symbols():
    from pumping import EventDispatcher, PumpingEvent

    dispatcher = EventDispatcher(max_queue_size=1024)
    pumping = Row(dispatcher=dispatcher)
    svc = NotificationService(pool_for(Mock()), pumping_manager=pumping)

    class Ctx:
        def __init__(self, limit):
            self.n = 0
            self.limit = limit

        def is_active(self):
            return self.n < self.limit

    ctx = Ctx(150)
    req = pb.StreamEventsRequest(event_types=["order.add"], symbols=["EURUSD"])
    stream = svc.StreamEvents(req, ctx)

    # First register subscriber by priming generator via background producer after slight delay
    import threading

    def producer():
        import time

        deadline = time.time() + 2.0
        while dispatcher.subscriber_count() == 0 and time.time() < deadline:
            time.sleep(0.005)
        for i in range(150):
            dispatcher.dispatch(PumpingEvent.now("order.add", {"order_ticket": i + 1, "symbol": "GBPUSD"}))
            dispatcher.dispatch(PumpingEvent.now("order.add", {"order_ticket": 1000 + i, "symbol": "EURUSD"}))

    t = threading.Thread(target=producer, daemon=True)
    t.start()
    got = []
    try:
        for item in stream:
            if item.event_type == "order.add":
                got.append(json.loads(item.data_json))
                ctx.n += 1
                if len(got) >= 150:
                    break
    finally:
        stream.close()
        t.join(timeout=2)
        dispatcher.stop()

    assert len(got) == 150
    assert all(ev["data"]["symbol"] == "EURUSD" for ev in got)
    assert svc.get_active_stream_count() == 0


def test_order_notification_populates_mt_order_payload():
    from pumping import EventType, PumpingEvent

    svc = NotificationService(pool_for(Mock()))
    ev = PumpingEvent.now(
        EventType.ORDER_UPDATE,
        {
            "order_ticket": 12345,
            "login": 90820000,
            "symbol": "EURUSD",
            "type": 2,
            "price_order": 1.08123,
            "price_sl": 1.07,
            "price_tp": 1.12,
            "volume_initial_lots": 0.05,
            "volume_current_lots": 0.05,
            "state": 1,
            "comment": "test-order",
        },
    )
    msg = svc._convert_order_event_to_notification(ev)
    assert msg.HasField("order")
    assert msg.order.order == 12345
    assert msg.order.price_order == pytest.approx(1.08123)
    assert msg.order.price_sl == pytest.approx(1.07)
    assert msg.order.volume_initial_lots == pytest.approx(0.05)
    assert msg.order.comment == "test-order"


def test_fast_proto_to_dict_matches_message_to_dict():
    from google.protobuf.json_format import MessageToDict
    from mt5_utils import (
        account_pb_to_dict,
        deal_pb_to_dict,
        order_pb_to_dict,
        position_pb_to_dict,
        symbol_pb_to_dict,
        user_pb_to_dict,
    )

    acc = pb.MTAccount(login=90820000, balance=10000.5, equity=10005.25, floating=4.75, margin_leverage=100, so_time=1700000001)
    usr = pb.MTUser(login=90820000, group="demo\\usd", name="Alice", registration=1700000000, account=acc)
    pos = pb.MTPosition(position=77, login=90820000, symbol="EURUSD", action="POSITION_BUY", volume_ext=1000000, volume_lots=0.01, profit=3.5)
    order = pb.MTOrder(order=88, login=90820000, symbol="EURUSD", price_order=1.08, price_sl=0.0, state="1")
    deal = pb.MTDeal(deal=99, order=88, login=90820000, symbol="EURUSD", price=1.09, profit=-1.2, volume_lots=0.01)
    sym = pb.MTConSymbol(symbol="EURUSD", digits=5, point=0.00001, contract_size=100000.0, path="Forex\\EURUSD")

    for msg, fn in (
        (acc, account_pb_to_dict),
        (usr, user_pb_to_dict),
        (pos, position_pb_to_dict),
        (order, order_pb_to_dict),
        (deal, deal_pb_to_dict),
        (sym, symbol_pb_to_dict),
    ):
        expected = MessageToDict(msg, preserving_proto_field_name=True, always_print_fields_with_no_presence=False)
        assert fn(msg) == expected


def test_ws_direct_callback_no_relay_thread_and_disconnects_slow_trade_consumer():
    import asyncio
    from http_routers.ws import _DirectSubscriptionHandle, _make_dispatcher_thread
    from pumping import EventDispatcher, EventType, PumpingEvent

    dispatcher = EventDispatcher(max_queue_size=16)
    pumping = Row(dispatcher=dispatcher, get_login_snapshot=lambda login: ([], [], None))

    async def exercise():
        loop = asyncio.get_running_loop()

        # 1. Coalescing: 50 burst events trigger only a single call_soon_threadsafe wakeup
        q_ok = asyncio.Queue(maxsize=64)
        orig_cs = loop.call_soon_threadsafe
        wakeups = []

        def spy_cs(*args, **kwargs):
            wakeups.append(1)
            return orig_cs(*args, **kwargs)

        loop.call_soon_threadsafe = spy_cs
        try:
            h_ok, stop_ok = _make_dispatcher_thread(pumping, ["deal.add"], loop, q_ok, login=7)
            assert isinstance(h_ok, _DirectSubscriptionHandle)
            h_ok.start()
            for i in range(50):
                dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"deal_ticket": i + 1, "login": 7}))
            # Non-matching login must not wake or enqueue
            dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"deal_ticket": 999, "login": 8}))
            assert len(wakeups) == 1
            await asyncio.sleep(0.02)
            assert q_ok.qsize() == 50
            stop_ok.set()
        finally:
            loop.call_soon_threadsafe = orig_cs

        # 2. Slow trade consumer overflow in pending -> close sentinel 4008 & auto-unsubscribe
        q = asyncio.Queue(maxsize=2)
        handle, stop = _make_dispatcher_thread(pumping, ["deal.add"], loop, q, login=0)
        handle.start()
        assert dispatcher.subscriber_count() == 1
        try:
            dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"deal_ticket": 1, "login": 7}))
            dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"deal_ticket": 2, "login": 7}))
            dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"deal_ticket": 3, "login": 7}))
            await asyncio.sleep(0.05)
            msg = await asyncio.wait_for(q.get(), 1.0)
            assert msg["type"] == "__close__"
            assert msg["code"] == 4008
            assert dispatcher.subscriber_count() == 0
        finally:
            stop.set()

        # 3. Slow trade consumer overflow in asyncio.Queue after prior drain -> close sentinel 4008
        q2 = asyncio.Queue(maxsize=2)
        handle2, stop2 = _make_dispatcher_thread(pumping, ["deal.add"], loop, q2, login=0)
        handle2.start()
        try:
            dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"deal_ticket": 10, "login": 7}))
            dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"deal_ticket": 11, "login": 7}))
            await asyncio.sleep(0.02)
            assert q2.qsize() == 2
            dispatcher.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"deal_ticket": 12, "login": 7}))
            await asyncio.sleep(0.02)
            msg2 = await asyncio.wait_for(q2.get(), 1.0)
            assert msg2["type"] == "__close__"
            assert msg2["code"] == 4008
            assert dispatcher.subscriber_count() == 0
        finally:
            stop2.set()

        # 4. Quote stream overflows by dropping oldest (never disconnects)
        q_quote = asyncio.Queue(maxsize=2)
        h_q, stop_q = _make_dispatcher_thread(pumping, ["tick"], loop, q_quote, symbols={"EURUSD"})
        h_q.start()
        try:
            for bid in (1.01, 1.02, 1.03, 1.04):
                dispatcher.dispatch(PumpingEvent.now(EventType.TICK, {"symbol": "EURUSD", "bid": bid}))
            await asyncio.sleep(0.02)
            assert dispatcher.subscriber_count() == 1
            got = [q_quote.get_nowait()["data"]["bid"], q_quote.get_nowait()["data"]["bid"]]
            assert got == [1.03, 1.04]
        finally:
            stop_q.set()

    try:
        asyncio.run(exercise())
    finally:
        dispatcher.stop()


def test_query_service_skips_cache_invalidator_when_redis_disabled():
    from pumping import EventDispatcher
    from services.query_service import QueryService

    dispatcher = EventDispatcher()
    pumping = Row(dispatcher=dispatcher)
    try:
        svc_off = QueryService(pool_for(Mock()), cache=Row(enabled=False), pumping_manager=pumping)
        assert svc_off._cache_invalidation_thread is None
        assert dispatcher.subscriber_count() == 0
        svc_off.shutdown()

        svc_on = QueryService(pool_for(Mock()), cache=Row(enabled=True, delete_many=Mock()), pumping_manager=pumping)
        assert svc_on._cache_invalidation_thread is not None
        svc_on.shutdown()
    finally:
        dispatcher.stop()
