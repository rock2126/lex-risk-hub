# -*- coding: utf-8 -*-
"""TradeService UpdateOrder 单元测试"""
import os
import sys
import asyncio
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


@pytest.mark.parametrize("transport", ["grpc", "http"])
@pytest.mark.parametrize("position", [False, True])
@pytest.mark.parametrize("sl", [None, 0.0, 1.075])
def test_sltp_presence_matches_for_http_and_grpc(monkeypatch, transport, position, sl):
    import pb2 as pb
    from http_routers.trade import UpdateOrderReq, update_order
    from services.trade_service import TradeService

    api = Mock()
    target = SimpleNamespace(
        Position=1001, Symbol="EURUSD", Action=0, Volume=10000,
        VolumeExt=100000000, PriceOpen=1.1, PriceSL=1.05, PriceTP=1.3,
    )
    api.OrderRequest.return_value = None if position else SimpleNamespace(State=1)
    api.PositionRequestByTickets.return_value = [target]
    api.order_update.return_value = SimpleNamespace(ok=True)
    api.dealer_send.return_value = SimpleNamespace(status="done", retcode=10009)
    pool = Mock()
    pool.stats.return_value = {}
    pool.get_connection.side_effect = lambda: nullcontext(SimpleNamespace(api=api))
    monkeypatch.setattr("services.trade_service.mt5_call_with_timeout", lambda fn, **kwargs: fn())
    service = TradeService(pool)

    if transport == "grpc":
        request = pb.UpdateOrderRequest(order_id=1001, order=pb.MTOrder(login=101, price_order=1.2))
        if sl is not None:
            request.order.price_sl = sl
        request = pb.UpdateOrderRequest.FromString(request.SerializeToString())
        assert request.order.HasField("price_sl") == (sl is not None)
        response = service.UpdateOrder(request, Mock())
    else:
        values = {"login": 101, "price": 1.2}
        if sl is not None:
            values["sl"] = sl
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(trade_service=service)))
        response = asyncio.run(update_order(1001, UpdateOrderReq(**values), request))

    assert response.ret_code == 0
    if position:
        fields = api.dealer_send.call_args.args[0]
        assert fields["PriceSL"] == (target.PriceSL if sl is None else sl)
        assert fields["PriceTP"] == target.PriceTP
    else:
        expected = {"PriceOrder": 1.2}
        if sl is not None:
            expected["PriceSL"] = sl
        api.order_update.assert_called_once_with(1001, expected)


class TestUpdateOrderExpiration:
    """UpdateOrder 对 expiration 的处理测试"""

    def setup_method(self):
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}
        self.mock_conn = Mock()
        self.mock_conn.api = Mock()
        self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=self.mock_conn)
        self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

    @staticmethod
    def _mock_mt5_call(existing_order):
        def _side_effect(fn, timeout, operation):
            if operation == "OrderRequest":
                return existing_order
            if operation == "OrderUpdate":
                return fn()
            raise AssertionError(f"unexpected operation: {operation}")
        return _side_effect

    def test_update_order_gtc_clears_expiration(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.mt5_call_with_timeout') as mock_mt5_call:
                    from services.trade_service import TradeService, SUCCESS

                    existing_order = SimpleNamespace(
                        State=1,
                        PriceOrder=1.1,
                        PriceSL=0.0,
                        PriceTP=0.0,
                        TimeExpiration=1710000000,
                        TypeTime="ORDER_TIME_SPECIFIED",
                        Comment="old",
                    )
                    self.mock_conn.api.order_update.return_value = SimpleNamespace(ok=True)
                    mock_mt5_call.side_effect = self._mock_mt5_call(existing_order)

                    service = TradeService(self.mock_pool)
                    request = Mock()
                    request.order_id = 1001
                    request.order = Mock()
                    request.order.login = 123456
                    request.order.price_order = 0
                    request.order.price_sl = -1
                    request.order.price_tp = -1
                    request.order.time_expiration = 0
                    request.order.type_time = "GTC"
                    request.order.comment = ""

                    response = service.UpdateOrder(request, Mock())

                    assert response.ret_code == SUCCESS
                    # fetch-mutate-submit 现在原子地发生在 worker 内的 order_update
                    # 复合操作里（取到的 MTOrder 绑定着 worker 进程里的连接，不能跨
                    # 进程传递去改字段再提交），服务层只构建 changes dict 传过去，
                    # 不再直接改 existing_order。
                    # MT5Manager 在这套单元测试里整体是 MagicMock()，枚举成员的
                    # int() 统一退化成 1（MagicMock.__int__ 的默认值）；这里只关心
                    # changes dict 的 key 和 TimeExpiration 是否正确，不关心具体
                    # 枚举整数值（那部分靠真实 dev 环境的回归验证）。
                    self.mock_conn.api.order_update.assert_called_once_with(
                        1001, {"TimeExpiration": 0, "TypeTime": 1}
                    )

    def test_update_order_specified_requires_expiration(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.mt5_call_with_timeout') as mock_mt5_call:
                    from services.trade_service import TradeService, ERROR_INVALID_PARAM

                    existing_order = SimpleNamespace(
                        State=1,
                        PriceOrder=1.1,
                        PriceSL=0.0,
                        PriceTP=0.0,
                        TimeExpiration=1710000000,
                        TypeTime="ORDER_TIME_SPECIFIED",
                        Comment="old",
                    )
                    mock_mt5_call.side_effect = self._mock_mt5_call(existing_order)

                    service = TradeService(self.mock_pool)
                    request = Mock()
                    request.order_id = 1002
                    request.order = Mock()
                    request.order.login = 123456
                    request.order.price_order = 0
                    request.order.price_sl = -1
                    request.order.price_tp = -1
                    request.order.time_expiration = 0
                    request.order.type_time = "SPECIFIED"
                    request.order.comment = ""

                    response = service.UpdateOrder(request, Mock())

                    assert response.ret_code == ERROR_INVALID_PARAM
                    assert "time_expiration" in response.ret_msg
                    self.mock_conn.api.OrderUpdate.assert_not_called()

    def test_update_order_without_type_time_keeps_legacy_specified_behavior(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.mt5_call_with_timeout') as mock_mt5_call:
                    from services.trade_service import TradeService, SUCCESS

                    existing_order = SimpleNamespace(
                        State=1,
                        PriceOrder=1.1,
                        PriceSL=0.0,
                        PriceTP=0.0,
                        TimeExpiration=0,
                        TypeTime="ORDER_TIME_GTC",
                        Comment="old",
                    )
                    self.mock_conn.api.order_update.return_value = SimpleNamespace(ok=True)
                    mock_mt5_call.side_effect = self._mock_mt5_call(existing_order)

                    service = TradeService(self.mock_pool)
                    request = Mock()
                    request.order_id = 1003
                    request.order = Mock()
                    request.order.login = 123456
                    request.order.price_order = 0
                    request.order.price_sl = -1
                    request.order.price_tp = -1
                    request.order.time_expiration = 1712345678
                    request.order.type_time = ""
                    request.order.comment = ""

                    response = service.UpdateOrder(request, Mock())

                    assert response.ret_code == SUCCESS
                    self.mock_conn.api.order_update.assert_called_once_with(
                        1003, {"TimeExpiration": 1712345678, "TypeTime": 1}
                    )
