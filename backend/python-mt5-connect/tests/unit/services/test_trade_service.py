# -*- coding: utf-8 -*-
import os
import sys
import pytest
import threading
import time
from unittest.mock import Mock, MagicMock, patch, PropertyMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


class TestDealerSink:
    
    def test_dealer_sink_init(self):
        with patch('services.trade_service.MT5ConnectionPool'):
            from services.trade_service import DealerSink
            
            sink = DealerSink()
            
            assert sink.orderId == 0
            assert sink.order == 0
            assert sink.retcode == 0
            assert sink.price == 0.0
            assert sink.exception is None
            assert isinstance(sink.event, threading.Event)
            assert isinstance(sink._internal, threading.Event)
    
    def test_on_dealer_result_success(self):
        from services.trade_service import DealerSink, GOOD_RET_CODES
        
        sink = DealerSink()
        
        mock_result = Mock()
        mock_result.Retcode = 10009
        mock_result.Price = 1.2345
        
        sink.OnDealerResult(mock_result)
        
        assert sink.retcode == 10009
        assert sink.price == 1.2345
        assert sink._internal.is_set()
        assert sink.exception is None
    
    def test_on_dealer_result_failure(self):
        with patch('services.trade_service.get_mt5_retcode_desc', return_value="Trade rejected"):
            from services.trade_service import DealerSink, GOOD_RET_CODES
            
            sink = DealerSink()
            
            mock_result = Mock()
            mock_result.Retcode = 10006
            mock_result.Price = 0.0
            
            sink.OnDealerResult(mock_result)
            
            assert sink.retcode == 10006
            assert sink._internal.is_set()
            assert sink.exception is not None
            assert "10006" in str(sink.exception)
    
    def test_on_dealer_answer(self):
        from services.trade_service import DealerSink
        
        sink = DealerSink()
        sink._internal.set()
        
        mock_request = Mock()
        mock_request.Order = 12345
        mock_request.Position = 67890
        
        sink.OnDealerAnswer(mock_request)
        
        assert sink.orderId == 12345
        assert sink.order == 12345
        assert sink.event.is_set()
    
    def test_on_dealer_answer_timeout(self):
        from services.trade_service import DealerSink
        
        sink = DealerSink()
        sink.INTERNAL_TIMEOUT = 0.1
        
        mock_request = Mock()
        mock_request.Order = 12345
        mock_request.Position = 67890
        
        sink.OnDealerAnswer(mock_request)
        
        assert sink.exception is not None
        assert "Internal timeout" in str(sink.exception)
    
    def test_wait_success(self):
        from services.trade_service import DealerSink
        
        sink = DealerSink()
        sink.event.set()
        
        result = sink.wait(timeout=1)
        
        assert result is True
    
    def test_wait_timeout(self):
        from services.trade_service import DealerSink
        
        sink = DealerSink()
        
        result = sink.wait(timeout=0.1)
        
        assert result is False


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
                from services.trade_service import TradeService
                from mt5_utils import ERROR_GENERIC
                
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
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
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
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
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
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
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
                    from services.trade_service import TradeService, ERROR_INVALID_PARAM
                    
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
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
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
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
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
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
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
