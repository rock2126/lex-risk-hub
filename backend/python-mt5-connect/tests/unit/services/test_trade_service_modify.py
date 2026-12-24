# -*- coding: utf-8 -*-
import asyncio
import os
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


@pytest.mark.parametrize("transport", ["grpc", "http"])
@pytest.mark.parametrize("sl", [None, 0.0, 1.075])
def test_modify_position_sltp_presence_matches_http_and_grpc(monkeypatch, transport, sl):
    import pb2 as pb
    from http_routers.trade import ModifyPositionReq, modify_position
    from mt5_constants import TA_DEALER_POS_MODIFY
    from services.trade_service import TradeService

    api = Mock()
    target = SimpleNamespace(
        Login=101, Position=1001, Symbol="EURUSD", Action=0, Volume=10000,
        VolumeExt=100000000, PriceOpen=1.1, PriceSL=1.05, PriceTP=1.3,
    )
    api.PositionRequestByTickets.return_value = [target]
    api.dealer_send.return_value = SimpleNamespace(status="ok", retcode=10009)
    pool = Mock()
    pool.stats.return_value = {}
    pool.get_connection.side_effect = lambda: nullcontext(SimpleNamespace(api=api))
    monkeypatch.setattr("services.trade_service.mt5_call_with_timeout", lambda fn, **kwargs: fn())
    service = TradeService(pool)

    if transport == "grpc":
        request = pb.ModifyPositionRequest(login=101, position_ticket=1001)
        if sl is not None:
            request.price_sl = sl
        request = pb.ModifyPositionRequest.FromString(request.SerializeToString())
        assert request.HasField("price_sl") == (sl is not None)
        response = service.ModifyPosition(request, Mock())
    else:
        values = {"login": 101}
        if sl is not None:
            values["price_sl"] = sl
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(trade_service=service)))
        response = asyncio.run(modify_position(1001, ModifyPositionReq(**values), request))

    assert response.ret_code == 0
    fields = api.dealer_send.call_args.args[0]
    assert fields["Action"] == TA_DEALER_POS_MODIFY
    assert fields["Position"] == 1001
    assert fields["PriceSL"] == (target.PriceSL if sl is None else sl)
    assert fields["PriceTP"] == target.PriceTP


@pytest.mark.parametrize("transport", ["grpc", "http"])
@pytest.mark.parametrize("sl", [None, 0.0, 1.075])
def test_modify_order_sltp_presence_matches_http_and_grpc(monkeypatch, transport, sl):
    import pb2 as pb
    from http_routers.trade import ModifyOrderReq, modify_order
    from mt5_constants import ORDER_STATE_PLACED, ORDER_TYPE_BUY_LIMIT, TA_DEALER_ORD_MODIFY
    from services.trade_service import TradeService

    api = Mock()
    order = SimpleNamespace(
        Order=2001, Login=101, Symbol="EURUSD", Type=ORDER_TYPE_BUY_LIMIT,
        State=ORDER_STATE_PLACED, PriceOrder=1.1, PriceTrigger=0.0,
        PriceSL=1.05, PriceTP=1.3, TypeTime=0, TimeExpiration=0,
    )
    api.OrderRequest.return_value = order
    api.dealer_send.return_value = SimpleNamespace(status="ok", retcode=10009)
    pool = Mock()
    pool.stats.return_value = {}
    pool.get_connection.side_effect = lambda: nullcontext(SimpleNamespace(api=api))
    monkeypatch.setattr("services.trade_service.mt5_call_with_timeout", lambda fn, **kwargs: fn())
    service = TradeService(pool)

    if transport == "grpc":
        request = pb.ModifyOrderRequest(login=101, order_ticket=2001, price_order=1.09)
        if sl is not None:
            request.price_sl = sl
        request = pb.ModifyOrderRequest.FromString(request.SerializeToString())
        assert request.HasField("price_sl") == (sl is not None)
        response = service.ModifyOrder(request, Mock())
    else:
        values = {"login": 101, "price_order": 1.09}
        if sl is not None:
            values["price_sl"] = sl
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(trade_service=service)))
        response = asyncio.run(modify_order(2001, ModifyOrderReq(**values), request))

    assert response.ret_code == 0
    fields = api.dealer_send.call_args.args[0]
    assert fields["Action"] == TA_DEALER_ORD_MODIFY
    assert fields["Order"] == 2001
    assert fields["PriceOrder"] == 1.09
    assert fields["PriceSL"] == (order.PriceSL if sl is None else sl)
    assert fields["PriceTP"] == order.PriceTP


def test_modify_order_rejects_filled_order(monkeypatch):
    import pb2 as pb
    from mt5_constants import ORDER_STATE_FILLED, ORDER_TYPE_BUY_LIMIT
    from mt5_utils import ERROR_INVALID_PARAM
    from services.trade_service import TradeService

    api = Mock()
    api.OrderRequest.return_value = SimpleNamespace(
        Order=2002, Login=101, Symbol="EURUSD", Type=ORDER_TYPE_BUY_LIMIT,
        State=ORDER_STATE_FILLED, PriceOrder=1.1, PriceTrigger=0.0,
        PriceSL=1.05, PriceTP=1.3, TypeTime=0, TimeExpiration=0,
    )
    pool = Mock()
    pool.stats.return_value = {}
    pool.get_connection.side_effect = lambda: nullcontext(SimpleNamespace(api=api))
    monkeypatch.setattr("services.trade_service.mt5_call_with_timeout", lambda fn, **kwargs: fn())
    service = TradeService(pool)

    response = service.ModifyOrder(pb.ModifyOrderRequest(login=101, order_ticket=2002, price_sl=1.04), Mock())

    assert response.ret_code == ERROR_INVALID_PARAM
    assert "ModifyPosition" in response.ret_msg
    api.dealer_send.assert_not_called()


class TestModifyOrderExpiration:

    def setup_method(self):
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}
        self.mock_conn = Mock()
        self.mock_conn.api = Mock()
        self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=self.mock_conn)
        self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

    def test_modify_order_gtc_clears_expiration(self):
        import pb2 as pb
        from mt5_constants import ORDER_STATE_PLACED, ORDER_TIME_GTC, ORDER_TYPE_BUY_LIMIT, TA_DEALER_ORD_MODIFY

        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.mt5_call_with_timeout', side_effect=lambda fn, **kw: fn()):
                    from services.trade_service import TradeService, SUCCESS

                    self.mock_conn.api.OrderRequest.return_value = SimpleNamespace(
                        Order=1001,
                        Login=123456,
                        Symbol="EURUSD",
                        Type=ORDER_TYPE_BUY_LIMIT,
                        State=ORDER_STATE_PLACED,
                        PriceOrder=1.1,
                        PriceTrigger=0.0,
                        PriceSL=0.0,
                        PriceTP=0.0,
                        TimeExpiration=1710000000,
                        TypeTime=2,
                        Comment="old",
                    )
                    self.mock_conn.api.dealer_send.return_value = SimpleNamespace(status="ok", retcode=10009)

                    service = TradeService(self.mock_pool)
                    request = pb.ModifyOrderRequest(
                        login=123456,
                        order_ticket=1001,
                        type_time="GTC",
                    )

                    response = service.ModifyOrder(request, Mock())

                    assert response.ret_code == SUCCESS
                    fields = self.mock_conn.api.dealer_send.call_args.args[0]
                    assert fields["Action"] == TA_DEALER_ORD_MODIFY
                    assert fields["TypeTime"] == ORDER_TIME_GTC
                    assert fields["TimeExpiration"] == 0

    def test_modify_order_specified_requires_expiration(self):
        import pb2 as pb
        from mt5_constants import ORDER_STATE_PLACED, ORDER_TYPE_BUY_LIMIT

        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.mt5_call_with_timeout', side_effect=lambda fn, **kw: fn()):
                    from services.trade_service import TradeService, ERROR_INVALID_PARAM

                    self.mock_conn.api.OrderRequest.return_value = SimpleNamespace(
                        Order=1002,
                        Login=123456,
                        Symbol="EURUSD",
                        Type=ORDER_TYPE_BUY_LIMIT,
                        State=ORDER_STATE_PLACED,
                        PriceOrder=1.1,
                        PriceTrigger=0.0,
                        PriceSL=0.0,
                        PriceTP=0.0,
                        TimeExpiration=1710000000,
                        TypeTime=2,
                        Comment="old",
                    )

                    service = TradeService(self.mock_pool)
                    request = pb.ModifyOrderRequest(
                        login=123456,
                        order_ticket=1002,
                        type_time="SPECIFIED",
                        time_expiration=0,
                    )

                    response = service.ModifyOrder(request, Mock())

                    assert response.ret_code == ERROR_INVALID_PARAM
                    assert "time_expiration" in response.ret_msg
                    self.mock_conn.api.dealer_send.assert_not_called()

    def test_modify_order_with_expiration_sets_specified(self):
        import pb2 as pb
        from mt5_constants import ORDER_STATE_PLACED, ORDER_TIME_SPECIFIED, ORDER_TYPE_BUY_LIMIT

        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.mt5_call_with_timeout', side_effect=lambda fn, **kw: fn()):
                    from services.trade_service import TradeService, SUCCESS

                    self.mock_conn.api.OrderRequest.return_value = SimpleNamespace(
                        Order=1003,
                        Login=123456,
                        Symbol="EURUSD",
                        Type=ORDER_TYPE_BUY_LIMIT,
                        State=ORDER_STATE_PLACED,
                        PriceOrder=1.1,
                        PriceTrigger=0.0,
                        PriceSL=0.0,
                        PriceTP=0.0,
                        TimeExpiration=0,
                        TypeTime=0,
                        Comment="old",
                    )
                    self.mock_conn.api.dealer_send.return_value = SimpleNamespace(status="ok", retcode=10009)

                    service = TradeService(self.mock_pool)
                    request = pb.ModifyOrderRequest(
                        login=123456,
                        order_ticket=1003,
                        time_expiration=1712345678,
                    )

                    response = service.ModifyOrder(request, Mock())

                    assert response.ret_code == SUCCESS
                    fields = self.mock_conn.api.dealer_send.call_args.args[0]
                    assert fields["TypeTime"] == ORDER_TIME_SPECIFIED
                    assert fields["TimeExpiration"] == 1712345678
