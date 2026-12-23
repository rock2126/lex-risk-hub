# -*- coding: utf-8 -*-
import os
import sys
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
                assert "ClosePosition" in service.METHODS
                assert "DeleteOrder" in service.METHODS
                assert "UpdateOrder" in service.METHODS
                assert "RequestFirst" in service.METHODS
                assert "RequestLock" in service.METHODS
                assert "RequestConfirm" in service.METHODS
                assert "RequestSend" in service.METHODS
                for m in ("Deposit", "Withdraw", "CreditDeposit", "CreditWithdraw"):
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


@pytest.mark.parametrize("operation", ["SendOrder", "RequestSend"])
@pytest.mark.parametrize("lots, expected", [(0.57, 5700), (1.001, 10010), (0.0003, 3)])
def test_trade_volume_does_not_truncate_float(operation, lots, expected):
    from contextlib import nullcontext
    from types import SimpleNamespace

    import pb2 as pb
    from services.trade_service import TradeService

    api = Mock()
    api.dealer_send.return_value = SimpleNamespace(status="done", order_id=42)
    pool = Mock()
    pool.stats.return_value = {}
    pool.get_connection.side_effect = lambda: nullcontext(SimpleNamespace(api=api))
    service = TradeService(pool)
    if operation == "SendOrder":
        request = pb.SendOrderRequest(login=101, symbol="EURUSD", volume=lots, type="buy")
    else:
        request = pb.RequestSendRequest(
            request=pb.DealerRequest(login=101, symbol="EURUSD", volume=lots, type="buy")
        )

    response = getattr(service, operation)(request, Mock())

    assert response.ret_code == 0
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
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                request.symbol = "EURUSD"
                request.volume = 0.1
                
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
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 12345
                request.symbol = ""
                request.volume = 0.1
                
                response = service.SendOrder(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Symbol" in response.ret_msg
    
    def test_send_order_invalid_params_zero_volume(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService
                
                mock_conn = Mock()
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = TradeService(self.mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 12345
                request.symbol = "EURUSD"
                request.volume = 0
                
                response = service.SendOrder(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Volume" in response.ret_msg
    
    def test_send_order_invalid_order_type(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.resolve_order_type', side_effect=ValueError("Unknown order type")):
                    from services.trade_service import ERROR_INVALID_PARAM, TradeService
                    
                    mock_conn = Mock()
                    self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                    self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                    
                    service = TradeService(self.mock_pool)
                    service.simulate_timeout = False
                    
                    request = Mock()
                    request.login = 12345
                    request.symbol = "EURUSD"
                    request.volume = 0.1
                    request.type = "INVALID_TYPE"
                    request.expiration = ""
                    request.price = 1.1234
                    request.sl = 1.1200
                    request.tp = 1.1300
                    request.comment = ""
                    
                    with patch('services.trade_service.mt5manager.MTRequest', return_value=Mock()):
                        response = service.SendOrder(request, Mock())
                    
                    assert response.ret_code == ERROR_INVALID_PARAM
                    assert "Unknown order type" in response.ret_msg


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
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                request.position = 0
                
                response = service.ClosePosition(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Login" in response.ret_msg or "Position" in response.ret_msg


class TestDeleteOrder:
    
    def test_delete_order_invalid_params(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = TradeService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                request.order_id = 0
                
                response = service.DeleteOrder(request, Mock())
                
                assert response.ret_code == 3


class TestRequestConfirm:
    
    def test_request_confirm_invalid_params(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = TradeService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.id = 0
                request.retcode = 0
                
                response = service.RequestConfirm(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM


class TestRequestSend:
    
    def test_request_send_invalid_params(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import ERROR_INVALID_PARAM, TradeService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = TradeService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                request.symbol = "EURUSD"
                request.volume = 0.1
                
                response = service.SendOrder(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Login" in response.ret_msg
