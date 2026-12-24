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
