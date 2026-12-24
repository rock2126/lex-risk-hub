from concurrent.futures import Future
from contextlib import nullcontext
import json
import threading
from types import SimpleNamespace as Row
from unittest.mock import Mock

import pytest

from dealer_batch import (
    MAX_DEALER_BATCH,
    build_dealer_request_fields,
    enrich_close_deal_settlements,
    execute_dealer_batch,
)
from execution_journal import match_deal
from mt5_constants import (
    ORDER_TYPE_SELL,
    TA_DEALER_ORD_MODIFY,
    TA_DEALER_ORD_REMOVE,
    TA_DEALER_POS_EXECUTE,
    TA_DEALER_POS_MODIFY,
)
from trade_dispatch import (
    TradeDispatcher,
    build_local_dealer_request,
    build_trade_command,
    trade_result_to_proto,
)


def test_multisend_preserves_mapping_when_callbacks_arrive_out_of_order(monkeypatch):
    import dealer_batch

    class Request:
        def __init__(self, api):
            self.Action = TA_DEALER_POS_EXECUTE

    monkeypatch.setattr(dealer_batch, "mt5", Row(MTRequest=Request))
    api = Mock()
    sinks = []

    def submit(req, sink):
        sinks.append(sink)
        if len(sinks) == 2:
            for i in [1, 0]:
                sinks[i].OnDealerAnswer(
                    Row(
                        ResultOrder=100 + i,
                        ResultDeal=101 + i,
                        ResultRetcode=10009,
                        ResultVolumeExt=1000000,
                        ResultPrice=1.25,
                    )
                )
        return True

    api.DealerSend.side_effect = submit
    result = execute_dealer_batch(api, [dict(op="SendOrder", login=i, fields={"Login": i}) for i in [7, 8]], 0.1)
    assert [(x["login"], x["order_ticket"]) for x in result] == [(7, 100), (8, 101)]
    assert api.DealerSend.call_count == 2


def test_oversize_batch_rejected_before_sdk():
    api = Mock()
    with pytest.raises(ValueError):
        execute_dealer_batch(api, [{}] * (MAX_DEALER_BATCH + 1))
    api.DealerSend.assert_not_called()


def test_wrong_owner_rejected_before_submit():
    with pytest.raises(ValueError, match="account"):
        build_dealer_request_fields(dict(op="ClosePosition", login=7, position_ticket=31), {31: Row(Login=9)}, {})


def test_close_requires_matching_deal_and_volume():
    api = Mock()
    row = dict(login=7, deal_ticket=88, order_ticket=99, volume_ext=1000000)
    deal = Row(Login=7, Order=99, Deal=88, Entry=1, VolumeExt=500000, Profit=-4, Time=100)
    api.DealRequestByTickets.return_value = [deal]
    enrich_close_deal_settlements(api, [row])
    assert not row.get("profit_confirmed")
    deal.VolumeExt = 1000000
    enrich_close_deal_settlements(api, [row])
    reply = trade_result_to_proto("ClosePosition", dict(row, code=0, message="ok"))
    assert reply.result.profit_confirmed and reply.result.profit == -4 and reply.result.deal_ticket == 88


def test_recovery_requires_unique_evidence():
    cmd = dict(op="ClosePosition", kind="trade", login=7, position_ticket=5, reference="unique", volume_lots=0.01)
    deal = Row(
        Login=7,
        Deal=11,
        Order=9,
        Entry=1,
        VolumeExt=1000000,
        Comment="unique",
        PositionID=5,
        Price=1,
        Profit=-1,
        Time=100,
    )
    assert match_deal(cmd, []) is None
    assert match_deal(cmd, [deal, deal]) is None
    assert match_deal(cmd, [deal])["deal_ticket"] == 11
    assert match_deal(dict(cmd, login=8), [deal]) is None
    assert match_deal(dict(cmd, volume_lots=0.02), [deal]) is None


def test_balance_recovery_checks_exact_amount():
    cmd = dict(kind="balance", login=7, action=2, amount=12, tag="A")
    deal = Row(Login=7, Action=2, Profit=-12, Comment="A", Deal=777)
    assert match_deal(cmd, [deal]) is None
    deal.Profit = 12
    assert match_deal(cmd, [deal]) == dict(deal_ticket=777)


@pytest.mark.parametrize("state,expected", [("pending", 9), ("resolved", 0), ("conflict", 3)])
def test_previous_request_never_resubmitted(monkeypatch, state, expected):
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    pool = Mock(max_connections=1)
    req = Row(login=1, position_ticket=77, volume_lots=0.01)
    payload = build_trade_command("ClosePosition", req, "id")
    if state == "conflict":
        payload["position_ticket"] = 78
    journal.reserve.return_value = [dict(state=state, payload=payload, result={"code": 0})]
    dispatcher = TradeDispatcher(pool, 1, Mock())
    try:
        assert dispatcher.submit("ClosePosition", req, "id").result(timeout=2)["code"] == expected
        pool.get_connection.assert_not_called()
    finally:
        dispatcher.shutdown()


def test_uncertain_batch_never_retried(monkeypatch):
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.reserve.return_value = [None]
    api = Mock()
    api.dealer_batch.side_effect = TimeoutError()
    pool = Mock(max_connections=1)
    pool.get_connection.return_value = nullcontext(Row(api=api))
    dispatcher = TradeDispatcher(pool, 1, Mock())
    try:
        reply = dispatcher.submit("ClosePosition", Row(login=1, position_ticket=77, volume_lots=0.01), "id").result(timeout=2)
        assert reply["code"] == 9
        api.dealer_batch.assert_called_once()
        journal.resolve.assert_not_called()
    finally:
        dispatcher.shutdown()


def test_build_local_dealer_request_hits_and_fallbacks():
    pumping = Mock()
    pumping.get_order_fields.side_effect = lambda t: (
        {
            "Login": 7,
            "Symbol": "EURUSD",
            "Order": 10,
            "Type": 2,
            "PriceOrder": 1.05,
            "PriceTrigger": 0.0,
            "PriceSL": 0.0,
            "PriceTP": 0.0,
            "TypeTime": 0,
            "TimeExpiration": 0,
            "VolumeCurrent": 100,
            "Comment": "c",
        }
        if t == 10
        else None
    )
    pumping.get_position_fields.side_effect = lambda t: (
        {
            "Login": 7,
            "Symbol": "EURUSD",
            "Position": 20,
            "Action": 0,
            "Volume": 100,
            "VolumeExt": 1000000,
            "PriceOpen": 1.08,
            "PriceSL": 0.0,
            "PriceTP": 0.0,
        }
        if t == 20
        else None
    )

    fields = build_local_dealer_request(dict(op="CancelOrder", login=7, order_ticket=10, reference="r"), pumping)
    assert fields == {"Login": 7, "Symbol": "EURUSD", "Action": TA_DEALER_ORD_REMOVE, "Order": 10, "Type": 2}

    ord_mod = build_local_dealer_request(
        dict(op="ModifyOrder", login=7, order_ticket=10, price_order=1.04, price_sl=1.02, reference="r"),
        pumping,
    )
    assert ord_mod["Action"] == TA_DEALER_ORD_MODIFY and ord_mod["Order"] == 10 and ord_mod["PriceOrder"] == 1.04 and ord_mod["PriceSL"] == 1.02

    pos_mod = build_local_dealer_request(
        dict(op="ModifyPosition", login=7, position_ticket=20, price_sl=1.06, reference="r"),
        pumping,
    )
    assert pos_mod["Action"] == TA_DEALER_POS_MODIFY and pos_mod["Position"] == 20 and pos_mod["PriceSL"] == 1.06

    close_f = build_local_dealer_request(
        dict(op="ClosePosition", login=7, position_ticket=20, volume_lots=0.01, reference="r"),
        pumping,
    )
    assert close_f["Action"] == TA_DEALER_POS_EXECUTE and close_f["Type"] == ORDER_TYPE_SELL and close_f["VolumeExt"] == 1000000

    assert build_local_dealer_request(dict(op="CancelOrder", login=7, order_ticket=999, reference="r"), pumping) is None

    with pytest.raises(ValueError, match="account"):
        build_local_dealer_request(dict(op="CancelOrder", login=8, order_ticket=10, reference="r"), pumping)


def test_streaming_no_hol_blocking_and_close_deal_push(monkeypatch):
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))
    journal.reserve.side_effect = lambda recs: [None] * len(recs)

    inflight = {}
    submitted = threading.Event()

    class FakeStreamPool:
        def submit(self, cmd, pre_fields=None):
            f = Future()
            inflight[cmd["login"]] = (f, pre_fields)
            if len(inflight) == 2:
                submitted.set()
            return f

        def shutdown(self):
            pass

    pumping = Mock()
    pumping.get_order_fields.return_value = None
    pumping.get_position_fields.return_value = None
    pumping.wait_deal.return_value = {
        "deal_ticket": 88,
        "order_ticket": 99,
        "login": 2,
        "entry": 1,
        "volume_ext": 1000000,
        "profit": -3.5,
        "time": 123456,
    }
    pool = Mock(max_connections=2)
    dispatcher = TradeDispatcher(pool, 2, Mock(), pumping=pumping, stream_pool=FakeStreamPool())
    try:
        f1 = dispatcher.submit("CancelOrder", Row(login=1, order_ticket=101), "ref1")
        f2 = dispatcher.submit("ClosePosition", Row(login=2, position_ticket=202, volume_lots=0.01), "ref2")
        assert submitted.wait(timeout=2)

        inflight[2][0].set_result(
            dict(code=0, message="OK", login=2, order_ticket=99, deal_ticket=88, volume_ext=1000000, price=1.1)
        )
        r2 = f2.result(timeout=2)
        assert r2["code"] == 0 and r2["profit_confirmed"] is True and r2["profit"] == -3.5
        assert not f1.done()
        pool.get_connection.assert_not_called()

        inflight[1][0].set_result(dict(code=0, message="OK", login=1, order_ticket=101))
        assert f1.result(timeout=2)["code"] == 0
    finally:
        dispatcher.shutdown()


def test_streaming_same_login_serialized_and_unknown_never_resolved(monkeypatch):
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))
    journal.reserve.side_effect = lambda recs: [None] * len(recs)

    calls = []
    first_seen = threading.Event()
    second_seen = threading.Event()

    class FakeStreamPool:
        def submit(self, cmd, pre_fields=None):
            f = Future()
            calls.append((cmd["reference"], f))
            if len(calls) == 1:
                first_seen.set()
            elif len(calls) == 2:
                second_seen.set()
            return f

        def shutdown(self):
            pass

    pool = Mock(max_connections=2)
    dispatcher = TradeDispatcher(pool, 2, Mock(), stream_pool=FakeStreamPool())
    try:
        f1 = dispatcher.submit("CancelOrder", Row(login=7, order_ticket=101), "first")
        f2 = dispatcher.submit("CancelOrder", Row(login=7, order_ticket=102), "second")
        assert first_seen.wait(timeout=2)
        assert not second_seen.wait(timeout=0.05)

        calls[0][1].set_result(dict(code=9, message="Outcome unknown", unknown=True))
        assert f1.result(timeout=2)["code"] == 9
        journal.resolve.assert_not_called()

        assert second_seen.wait(timeout=2)
        calls[1][1].set_result(dict(code=0, message="OK", login=7, order_ticket=102))
        assert f2.result(timeout=2)["code"] == 0
        assert journal.resolve.call_count == 1
    finally:
        dispatcher.shutdown()


def test_streaming_close_settlement_uses_fast_fetch_when_push_misses(monkeypatch):
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))
    journal.reserve.side_effect = lambda recs: [None] * len(recs)
    monkeypatch.setenv("MT5_CLOSE_DEAL_WAIT_MS", "0")

    class FakeStreamPool:
        def submit(self, cmd, pre_fields=None):
            f = Future()
            f.set_result(dict(code=0, message="OK", login=7, order_ticket=99, deal_ticket=88, volume_ext=1000000, price=1.1))
            return f

        def fetch_deals(self, ids):
            assert ids == [88]
            return {
                88: {
                    "deal_ticket": 88,
                    "login": 7,
                    "order_ticket": 99,
                    "entry": 1,
                    "volume_ext": 1000000,
                    "profit": 1.25,
                    "time": 555,
                }
            }

        def shutdown(self):
            pass

    pumping = Mock()
    pumping.get_position_fields.return_value = None
    pumping.wait_deal.return_value = None
    pool = Mock(max_connections=2)
    dispatcher = TradeDispatcher(pool, 2, Mock(), pumping=pumping, stream_pool=FakeStreamPool())
    try:
        res = dispatcher.submit("ClosePosition", Row(login=7, position_ticket=202, volume_lots=0.01), "c1").result(timeout=2)
        assert res["code"] == 0 and res["profit_confirmed"] is True and res["profit"] == 1.25
        pool.get_connection.assert_not_called()
    finally:
        dispatcher.shutdown()


def test_streaming_batch_cancel_and_request_close_deals(monkeypatch):
    monkeypatch.setenv("MT5_ORDER_CANCEL_COALESCE_MS", "2")
    monkeypatch.setenv("MT5_CLOSE_DEAL_WAIT_MS", "0")
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))
    journal.reserve.side_effect = lambda recs: [None] * len(recs)

    pumping = Mock()
    pumping.get_order_fields.side_effect = lambda t: (
        {"Login": 7 if t == 10 else 8, "Symbol": "EURUSD", "Order": t, "Type": 2} if t in (10, 11) else None
    )
    pumping.get_position_fields.return_value = None
    pumping.wait_deal.return_value = None

    api = Mock()
    api.has_real_method.side_effect = lambda m: m in ("request_close_deals", "order_cancel_batch")
    api.order_cancel_batch.side_effect = lambda tickets, _timeout=15: [0 for _ in tickets]
    api.request_close_deals.return_value = [(88, 7, 99, 1, 1000000, -2.5, 999)]

    pool = Mock(max_connections=4)
    pool.get_connection.return_value = nullcontext(Row(api=api))

    class FakeStreamPool:
        def submit(self, cmd, pre_fields=None):
            f = Future()
            f.set_result(dict(code=0, message="OK", login=7, order_ticket=99, deal_ticket=88, volume_ext=1000000, price=1.1))
            return f

        def shutdown(self):
            pass

    dispatcher = TradeDispatcher(pool, 4, Mock(), pumping=pumping, stream_pool=FakeStreamPool())
    try:
        f1 = dispatcher.submit("CancelOrder", Row(login=7, order_ticket=10), "can1")
        f2 = dispatcher.submit("CancelOrder", Row(login=8, order_ticket=11), "can2")
        assert f1.result(timeout=2)["code"] == 0
        assert f2.result(timeout=2)["code"] == 0
        assert api.order_cancel_batch.called

        fc = dispatcher.submit("ClosePosition", Row(login=7, position_ticket=202, volume_lots=0.01), "cls1")
        rc = fc.result(timeout=2)
        assert rc["code"] == 0 and rc["profit_confirmed"] is True and rc["profit"] == -2.5
        api.request_close_deals.assert_called_once()
    finally:
        dispatcher.shutdown()


def test_pumping_cache_skips_sdk_orderget_for_known_positions():
    from pumping import PumpingManager

    pm = PumpingManager("127.0.0.1:443", 1000, "pw", pump_mode="orders")
    pm._connected = True
    pm._api = Mock()
    pm._order_sink = object()
    pm._position_sink = object()
    pm._cache_position_raw(
        Row(Position=5001, Login=7, Symbol="EURUSD", Action=0, Volume=100, VolumeExt=1000000, PriceOpen=1.08, PriceSL=0.0, PriceTP=0.0)
    )

    assert pm.get_order_fields(5001) is None
    pos = pm.get_position_fields(5001)
    assert pos is not None and pos["Login"] == 7 and pos["Position"] == 5001
    pm._api.OrderGet.assert_not_called()
    pm._api.PositionGetByTicket.assert_not_called()


def test_trade_command_matches_build_trade_command_and_routes():
    from http_utils import RpcRequestProxy
    from trade_command import build_command_from_http, encode_trade_response, match_trade_route

    body = {
        "login": 90820000,
        "symbol": "EURUSD",
        "order_type": "buy_limit",
        "price_order": 1.01,
        "volume_lots": 0.01,
        "comment": "tag1",
    }
    c_http = build_command_from_http("SendOrder", body, "ref1")
    c_rpc = build_trade_command(
        "SendOrder",
        RpcRequestProxy(**body, price_trigger=0.0, price_sl=0.0, price_tp=0.0, type_time="", expiration=""),
        "ref1",
    )
    assert c_http == c_rpc

    o_http = build_command_from_http("ModifyOrder", {"login": 7, "price_order": 1.04, "price_sl": 1.02}, "ref2", ticket=55)
    o_rpc = build_trade_command(
        "ModifyOrder",
        RpcRequestProxy(
            login=7, order_ticket=55, price_order=1.04, price_trigger=None,
            price_sl=1.02, price_tp=None, time_expiration=0, type_time="", comment="",
        ),
        "ref2",
    )
    assert o_http == o_rpc

    p_http = build_command_from_http("ModifyPosition", {"login": 7, "price_sl": 1.05}, "ref3", ticket=66)
    p_rpc = build_trade_command(
        "ModifyPosition",
        RpcRequestProxy(login=7, position_ticket=66, price_sl=1.05, price_tp=None),
        "ref3",
    )
    assert p_http == p_rpc

    assert match_trade_route("POST", "/api/v1/trade/orders") == ("SendOrder", 0)
    assert match_trade_route("PATCH", "/api/v1/trade/orders/12345") == ("ModifyOrder", 12345)
    assert match_trade_route("PATCH", "/api/v1/trade/positions/54321") == ("ModifyPosition", 54321)
    assert match_trade_route("DELETE", "/api/v1/trade/orders/12345") == ("CancelOrder", 12345)
    assert match_trade_route("POST", "/api/v1/trade/positions/999/close") == ("ClosePosition", 999)
    assert match_trade_route("GET", "/api/v1/trade/orders") is None

    raw = encode_trade_response(
        "ClosePosition",
        {"code": 0, "message": "OK", "order_ticket": 1, "deal_ticket": 2, "price": 1.1, "close_time": 1700000000, "profit": -0.5, "profit_confirmed": True},
    )
    parsed = json.loads(raw)
    assert parsed["ret_code"] == 0 and parsed["order_ticket"] == 1 and parsed["deal_ticket"] == 2
    assert parsed["profit_confirmed"] is True and parsed["profit"] == -0.5 and "dealer_ms" not in parsed


def test_bridge_roundtrip_and_disconnect_marks_unknown(monkeypatch):
    import asyncio
    from trade_bridge import TradeBridgeServer
    from native_edge import _BridgeClient, _EdgeWork

    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))

    in_flight = {}

    class FakeStreamPool:
        def submit(self, cmd, pre_fields=None):
            f = Future()
            if cmd["reference"] == "fast":
                f.set_result(dict(code=0, message="OK", login=cmd["login"], order_ticket=777, deal_ticket=888))
            else:
                in_flight[cmd["reference"]] = f
            return f

        def shutdown(self):
            pass

    invalidate = Mock()
    pool = Mock(max_connections=2)
    dispatcher = TradeDispatcher(pool, 2, invalidate, stream_pool=FakeStreamPool())
    bridge = TradeBridgeServer("127.0.0.1", 0, dispatcher, auth_enabled=True, auth_token="secret-tok")
    bridge.start()
    port = bridge._srv.getsockname()[1]

    async def _run():
        client = _BridgeClient("127.0.0.1", port, "secret-tok")
        replies = []

        def on_reply(pairs):
            for w, row in pairs:
                replies.append((w.cmd["reference"], row))
                if not w.future.done():
                    w.future.set_result(row)

        client.set_reply_handler(on_reply)
        assert await client.ensure_connected()

        loop = asyncio.get_running_loop()
        w1 = _EdgeWork("k1", dict(kind="trade", op="SendOrder", login=1, reference="fast", fields={"Login": 1}), loop.create_future(), 0.0)
        w2 = _EdgeWork("k2", dict(kind="trade", op="SendOrder", login=2, reference="hang", fields={"Login": 2}), loop.create_future(), 0.0)
        await client.send_batch([w1, w2])
        r1 = await asyncio.wait_for(w1.future, timeout=2.0)
        assert r1["code"] == 0 and r1["order_ticket"] == 777

        bridge.shutdown()
        r2 = await asyncio.wait_for(w2.future, timeout=2.0)
        assert r2["code"] == 9 and r2.get("unknown") is True
        await client.close()

    try:
        asyncio.run(_run())
        invalidate.assert_any_call(1)
        journal.reserve.assert_not_called()
        journal.resolve.assert_not_called()
    finally:
        bridge.shutdown()
        dispatcher.shutdown()


def test_cancel_wave_splitting_dispatches_parallel_chunks(monkeypatch):
    monkeypatch.setenv("MT5_ORDER_CANCEL_COALESCE_MS", "5")
    monkeypatch.setenv("MT5_ORDER_CANCEL_WORKERS", "4")
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))
    journal.reserve.side_effect = lambda recs: [None] * len(recs)

    pumping = Mock()
    pumping.get_order_fields.side_effect = lambda t: {"Login": t, "Symbol": "EURUSD", "Order": t, "Type": 2}
    pumping.get_position_fields.return_value = None

    chunk_sizes = []
    lock = threading.Lock()
    api = Mock()

    def _cancel(tickets, _timeout=15):
        with lock:
            chunk_sizes.append(len(tickets))
        return [0 for _ in tickets]

    api.order_cancel_batch.side_effect = _cancel
    pool = Mock(max_connections=4)
    pool.get_connection.return_value = nullcontext(Row(api=api))

    class FakeStreamPool:
        def submit(self, cmd, pre_fields=None):
            raise AssertionError("Batch cancel should not hit DealerSend")

        def shutdown(self):
            pass

    dispatcher = TradeDispatcher(pool, 4, Mock(), pumping=pumping, stream_pool=FakeStreamPool())
    try:
        futs = [dispatcher.submit("CancelOrder", Row(login=i, order_ticket=i), f"c{i}") for i in range(1, 201)]
        results = [f.result(timeout=3) for f in futs]
        assert all(r["code"] == 0 for r in results)
        assert sum(chunk_sizes) == 200
        assert max(chunk_sizes) <= 125
        assert len(chunk_sizes) >= 2
    finally:
        dispatcher.shutdown()


def test_pumping_write_through_seed_and_netting_safety():
    from pumping import PumpingManager

    pm = PumpingManager("127.0.0.1:443", 1000, "pw", pump_mode="orders")
    pm._connected = True
    pm._api = Mock()
    pm._order_sink = object()
    pm._position_sink = object()

    pm.seed_position_fields(
        1001,
        {"Login": 7, "Symbol": "EURUSD", "Position": 1001, "Action": 0, "Volume": 100, "VolumeExt": 1000000, "PriceOpen": 1.08, "PriceSL": 0.0, "PriceTP": 0.0},
    )
    assert pm.get_position_fields(1001)["PriceOpen"] == 1.08

    pm.seed_position_fields(
        1002,
        {"Login": 7, "Symbol": "EURUSD", "Position": 1002, "Action": 0, "Volume": 100, "VolumeExt": 1000000, "PriceOpen": 1.09, "PriceSL": 0.0, "PriceTP": 0.0},
    )
    assert pm.get_position_fields(1002) is None

    pm._cache_position_raw(Row(Position=1001), delete=True)
    assert pm.get_position_fields(1001) is None
    pm.seed_position_fields(
        1003,
        {"Login": 7, "Symbol": "EURUSD", "Position": 1003, "Action": 0, "Volume": 100, "VolumeExt": 1000000, "PriceOpen": 1.10, "PriceSL": 0.0, "PriceTP": 0.0},
    )
    assert pm.get_position_fields(1003)["PriceOpen"] == 1.10

    pm._cache_order_raw(
        Row(Order=1003, Login=7, Symbol="EURUSD", Type=0, PriceOrder=1.10, PriceTrigger=0.0, PriceSL=0.0, PriceTP=0.0, TypeTime=0, TimeExpiration=0, VolumeCurrent=100, Comment="")
    )
    assert pm.get_order_fields(1003) is None
    assert pm.get_position_fields(1003)["PriceOpen"] == 1.10


def test_batch_miss_lookup_batches_all_misses_in_one_call(monkeypatch):
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))
    journal.reserve.side_effect = lambda recs: [None] * len(recs)

    pumping = Mock()
    pumping.get_order_fields.return_value = None
    pumping.get_position_fields.return_value = None

    batch_calls = []

    class FakeRpcPool:
        def call(self, method_name, args, timeout=15.0):
            assert method_name == "build_dealer_requests_batch"
            cmds = args[0]
            batch_calls.append(len(cmds))
            return [
                ("ok", [("Login", c["login"]), ("Symbol", "EURUSD"), ("Action", TA_DEALER_POS_MODIFY), ("Position", c["position_ticket"])])
                for c in cmds
            ]

        def shutdown(self):
            pass

    class FakeStreamPool:
        def submit(self, cmd, pre_fields=None):
            f = Future()
            f.set_result(dict(code=0, message="OK", login=cmd["login"], order_ticket=cmd["position_ticket"]))
            return f

        def submit_many(self, items):
            return [self.submit(c, pf) for c, pf in items]

        def shutdown(self):
            pass

    pool = Mock(max_connections=4)
    dispatcher = TradeDispatcher(pool, 4, Mock(), pumping=pumping, stream_pool=FakeStreamPool())
    dispatcher._inprocess_dealer = True
    dispatcher._rpc_worker_pool = FakeRpcPool()
    try:
        from http_utils import RpcRequestProxy

        futs = [
            dispatcher.submit(
                "ModifyPosition",
                RpcRequestProxy(login=i, position_ticket=i, price_sl=1.05, price_tp=None),
                f"u{i}",
            )
            for i in range(1, 51)
        ]
        results = [f.result(timeout=3) for f in futs]
        assert all(r["code"] == 0 for r in results)
        assert sum(batch_calls) == 50
        assert len(batch_calls) <= 3
    finally:
        dispatcher.shutdown()


def test_close_settlement_coalesces_burst_into_parallel_chunks(monkeypatch):
    monkeypatch.setenv("MT5_CLOSE_DEAL_WAIT_MS", "8")
    monkeypatch.setenv("MT5_CLOSE_DEAL_WORKERS", "4")
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))
    journal.reserve.side_effect = lambda recs: [None] * len(recs)

    pumping = Mock()
    pumping.get_position_fields.side_effect = lambda t: {
        "Login": t,
        "Symbol": "EURUSD",
        "Position": t,
        "Action": 0,
        "Volume": 100,
        "VolumeExt": 1000000,
        "PriceOpen": 1.1,
        "PriceSL": 0.0,
        "PriceTP": 0.0,
    }
    pumping.wait_deal.return_value = None

    chunk_sizes = []
    lock = threading.Lock()
    api = Mock()
    api.has_real_method.side_effect = lambda m: m == "request_close_deals"

    def _fetch_deals(tickets, _timeout=15):
        with lock:
            chunk_sizes.append(len(tickets))
        return [(t, t, t, 1, 1000000, -1.25, 1700000000) for t in tickets]

    api.request_close_deals.side_effect = _fetch_deals
    pool = Mock(max_connections=4)
    pool.get_connection.return_value = nullcontext(Row(api=api))

    class FakeStreamPool:
        def submit(self, cmd, pre_fields=None):
            f = Future()
            t = cmd["login"]
            f.set_result(dict(code=0, message="OK", login=t, order_ticket=t, deal_ticket=t, volume_ext=1000000, price=1.1))
            return f

        def submit_many(self, items):
            return [self.submit(c, pf) for c, pf in items]

        def shutdown(self):
            pass

    dispatcher = TradeDispatcher(pool, 4, Mock(), pumping=pumping, stream_pool=FakeStreamPool())
    try:
        futs = [
            dispatcher.submit("ClosePosition", Row(login=i, position_ticket=i, volume_lots=0.01), f"cls{i}")
            for i in range(1, 201)
        ]
        results = [f.result(timeout=3) for f in futs]
        assert all(r["code"] == 0 and r["profit_confirmed"] is True and r["profit"] == -1.25 for r in results)
        assert sum(chunk_sizes) == 200
        assert max(chunk_sizes) <= 125
        assert len(chunk_sizes) <= 6
    finally:
        dispatcher.shutdown()


def test_close_settlement_races_on_deal_add_against_slow_rpc(monkeypatch):
    import time
    from pumping import PumpingManager

    monkeypatch.setenv("MT5_CLOSE_DEAL_WAIT_MS", "0")
    monkeypatch.setenv("MT5_CLOSE_DEAL_WORKERS", "2")
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.key.side_effect = lambda *parts: ":".join(map(str, parts))
    journal.reserve.side_effect = lambda recs: [None] * len(recs)

    pm = PumpingManager(server="localhost:443", login=1000, password="t", pump_mode="orders")
    pm._connected = True
    pm._deal_sink = object()
    pm.seed_position_fields(
        501,
        {
            "Login": 7,
            "Symbol": "EURUSD",
            "Position": 501,
            "Action": 0,
            "Volume": 100,
            "VolumeExt": 1000000,
            "PriceOpen": 1.1,
            "PriceSL": 0.0,
            "PriceTP": 0.0,
        },
    )

    rpc_entered = threading.Event()
    rpc_release = threading.Event()
    api = Mock()
    api.has_real_method.side_effect = lambda m: m == "request_close_deals"

    def _slow_fetch(tickets, _timeout=15):
        rpc_entered.set()
        rpc_release.wait(timeout=3.0)
        return [(888, 7, 999, 1, 1000000, -3.75, 1700000100)]

    api.request_close_deals.side_effect = _slow_fetch
    pool = Mock(max_connections=4)
    pool.get_connection.return_value = nullcontext(Row(api=api))

    class FakeStreamPool:
        def submit_many_cb(self, items):
            for cmd, _pf, cb in items:
                cb(
                    dict(
                        code=0,
                        message="OK",
                        login=cmd["login"],
                        order_ticket=999,
                        deal_ticket=888,
                        volume_ext=1000000,
                        price=1.105,
                    )
                )

        def shutdown(self):
            pass

    delivered = []
    done_ev = threading.Event()

    def _bridge_cb(seq, row):
        delivered.append((seq, row))
        done_ev.set()

    dispatcher = TradeDispatcher(pool, 4, Mock(), pumping=pm, stream_pool=FakeStreamPool())
    try:
        cmd = dict(kind="trade", op="ClosePosition", reference="race1", login=7, position_ticket=501, volume_lots=0.01)
        dispatcher.submit_claimed_batch([(42, cmd)], _bridge_cb)
        assert rpc_entered.wait(timeout=2.0)

        # Push OnDealAdd while DealRequestByTickets RPC is still blocked -> must resolve immediately!
        pm._record_deal_settlement(
            {
                "deal_ticket": 888,
                "login": 7,
                "order_ticket": 999,
                "entry": 1,
                "volume_ext": 1000000,
                "profit": -3.75,
                "time": 1700000100,
            }
        )
        assert done_ev.wait(timeout=1.0)
        assert len(delivered) == 1
        assert delivered[0][0] == 42
        assert delivered[0][1]["profit_confirmed"] is True
        assert delivered[0][1]["profit"] == -3.75

        # Release the slow RPC and confirm zero duplicate callback delivery
        rpc_release.set()
        time.sleep(0.05)
        assert len(delivered) == 1
        journal.resolve.assert_not_called()
    finally:
        rpc_release.set()
        dispatcher.shutdown()
        pm.dispatcher.stop()
