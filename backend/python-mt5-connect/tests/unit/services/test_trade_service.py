# -*- coding: utf-8 -*-
import os
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


class TestTradeServiceInit:

    def test_init_with_pool(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.BaseService.__init__'):
                from services.trade_service import TradeService

                mock_pool = Mock()
                mock_pool.stats.return_value = {}

                service = TradeService(mock_pool)

                assert len(service.METHODS) == 8
                assert "SendOrder" in service.METHODS
                assert "ModifyOrder" in service.METHODS
                assert "ModifyPosition" in service.METHODS
                assert "CancelOrder" in service.METHODS
                assert "ClosePosition" in service.METHODS
                assert "DealerGetRequest" in service.METHODS
                assert "DealerLockRequest" in service.METHODS
                assert "DealerAnswerRequest" in service.METHODS
                for m in ("Deposit", "Withdraw", "CreditDeposit", "CreditWithdraw", "UpdateOrder", "DeleteOrder"):
                    assert m not in service.METHODS


class TestTradeServiceErrorResponses:

    def setup_method(self):
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}

    def test_timeout_error_response_send_order(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService

                service = TradeService(self.mock_pool)
                response = service._timeout_error_response("SendOrder", "Pool timeout")

                assert response.ret_code == 9
                assert "连接池超时" in response.ret_msg

    def test_timeout_error_response_close_position(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService

                service = TradeService(self.mock_pool)
                response = service._timeout_error_response("ClosePosition", "Pool timeout")

                assert response.ret_code == 9

    def test_unknown_error_response_send_order(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from mt5_utils import ERROR_GENERIC
                from services.trade_service import TradeService

                service = TradeService(self.mock_pool)
                response = service._unknown_error_response("SendOrder", "System error")

                assert response.ret_code == ERROR_GENERIC
                assert "系统异常" in response.ret_msg


@pytest.mark.parametrize("lots, expected", [(0.57, 5700), (1.001, 10010), (0.0003, 3)])
def test_trade_volume_does_not_truncate_float(lots, expected):
    import pb2 as pb
    from services.trade_service import TradeService

    api = Mock()
    api.dealer_send.return_value = SimpleNamespace(status="ok", order_ticket=42, deal_ticket=43)
    pool = Mock()
    pool.stats.return_value = {}
    pool.get_connection.side_effect = lambda: nullcontext(SimpleNamespace(api=api))
    service = TradeService(pool)
    request = pb.SendOrderRequest(login=101, symbol="EURUSD", volume_lots=lots, order_type="buy")

    response = service.SendOrder(request, Mock())

    assert response.ret_code == 0
    assert response.result.order_ticket == 42
    assert response.result.deal_ticket == 43
    assert api.dealer_send.call_args.args[0]["Volume"] == expected


class TestSendOrder:

    def setup_method(self):
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}

    def test_send_order_invalid_params_no_login(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService

                mock_conn = Mock()
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

                service = TradeService(self.mock_pool)
                request = SimpleNamespace(
                    login=0, symbol="EURUSD", volume_lots=0.1, order_type="buy",
                    price_order=0.0, price_trigger=0.0, price_sl=0.0, price_tp=0.0,
                    type_time="", expiration="", comment="",
                )

                response = service.SendOrder(request, Mock())

                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Login" in response.ret_msg or "login" in response.ret_msg.lower()

    def test_send_order_invalid_params_no_symbol(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService

                mock_conn = Mock()
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

                service = TradeService(self.mock_pool)
                request = SimpleNamespace(
                    login=12345, symbol="", volume_lots=0.1, order_type="buy",
                    price_order=0.0, price_trigger=0.0, price_sl=0.0, price_tp=0.0,
                    type_time="", expiration="", comment="",
                )

                response = service.SendOrder(request, Mock())

                assert response.ret_code == ERROR_INVALID_PARAM
                assert "symbol" in response.ret_msg.lower()

    def test_send_order_invalid_params_zero_volume(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService

                mock_conn = Mock()
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

                service = TradeService(self.mock_pool)
                request = SimpleNamespace(
                    login=12345, symbol="EURUSD", volume_lots=0.0, order_type="buy",
                    price_order=0.0, price_trigger=0.0, price_sl=0.0, price_tp=0.0,
                    type_time="", expiration="", comment="",
                )

                response = service.SendOrder(request, Mock())

                assert response.ret_code == ERROR_INVALID_PARAM
                assert "volume_lots" in response.ret_msg

    def test_send_order_invalid_order_type(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService

                mock_conn = Mock()
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

                service = TradeService(self.mock_pool)
                request = SimpleNamespace(
                    login=12345, symbol="EURUSD", volume_lots=0.1, order_type="INVALID_TYPE",
                    price_order=1.1234, price_trigger=0.0, price_sl=1.1200, price_tp=1.1300,
                    type_time="", expiration="", comment="",
                )

                response = service.SendOrder(request, Mock())

                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Unsupported order type" in response.ret_msg


class TestClosePosition:

    def test_close_position_invalid_params(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService

                mock_pool = Mock()
                mock_pool.stats.return_value = {}

                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

                service = TradeService(mock_pool)
                request = SimpleNamespace(login=0, position_ticket=0, volume_lots=0.0)

                response = service.ClosePosition(request, Mock())

                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Login" in response.ret_msg or "position_ticket" in response.ret_msg


class TestCancelOrder:

    def test_cancel_order_invalid_params(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService

                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

                service = TradeService(mock_pool)
                request = SimpleNamespace(login=0, order_ticket=0)

                response = service.CancelOrder(request, Mock())

                assert response.ret_code == 3


class TestDealerAnswerRequest:

    def test_dealer_answer_request_invalid_params(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService

                mock_pool = Mock()
                mock_pool.stats.return_value = {}

                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

                service = TradeService(mock_pool)
                request = SimpleNamespace(request_id=0, confirm=None)

                response = service.DealerAnswerRequest(request, Mock())

                assert response.ret_code == ERROR_INVALID_PARAM
