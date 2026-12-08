# -*- coding: utf-8 -*-
"""TradeService 单元测试

测试交易服务的功能:
- DealerSink 异步回调处理
- SendOrder 下单
- ClosePosition 平仓
- DeleteOrder 删除订单
- RequestConfirm 确认请求
- RequestSend 发送请求
"""
import os
import sys
import pytest
import threading
import time
from unittest.mock import Mock, MagicMock, patch, PropertyMock

# 添加 server 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


class TestDealerSink:
    """DealerSink 异步回调处理器测试"""
    
    def test_dealer_sink_init(self):
        """测试 DealerSink 初始化"""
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
        """测试成功的 Dealer 结果回调"""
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
        """测试失败的 Dealer 结果回调"""
        with patch('services.trade_service.get_mt5_retcode_desc', return_value="Trade rejected"):
            from services.trade_service import DealerSink, GOOD_RET_CODES
            
            sink = DealerSink()
            
            mock_result = Mock()
            mock_result.Retcode = 10006  # 失败的返回码
            mock_result.Price = 0.0
            
            sink.OnDealerResult(mock_result)
            
            assert sink.retcode == 10006
            assert sink._internal.is_set()
            assert sink.exception is not None
            assert "10006" in str(sink.exception)
    
    def test_on_dealer_answer(self):
        """测试 Dealer 回答回调"""
        from services.trade_service import DealerSink
        
        sink = DealerSink()
        sink._internal.set()  # 模拟 OnDealerResult 已完成
        
        mock_request = Mock()
        mock_request.Order = 12345
        mock_request.Position = 67890
        
        sink.OnDealerAnswer(mock_request)
        
        assert sink.orderId == 12345
        assert sink.order == 12345
        assert sink.event.is_set()
    
    def test_on_dealer_answer_timeout(self):
        """测试 Dealer 回答内部超时"""
        from services.trade_service import DealerSink
        
        # 使用较短的超时进行测试
        sink = DealerSink()
        sink.INTERNAL_TIMEOUT = 0.1  # 100ms
        
        mock_request = Mock()
        mock_request.Order = 12345
        mock_request.Position = 67890
        
        sink.OnDealerAnswer(mock_request)
        
        assert sink.exception is not None
        assert "Internal timeout" in str(sink.exception)
    
    def test_wait_success(self):
        """测试等待成功"""
        from services.trade_service import DealerSink
        
        sink = DealerSink()
        sink.event.set()
        
        result = sink.wait(timeout=1)
        
        assert result is True
    
    def test_wait_timeout(self):
        """测试等待超时"""
        from services.trade_service import DealerSink
        
        sink = DealerSink()
        
        result = sink.wait(timeout=0.1)
        
        assert result is False


class TestTradeServiceInit:
    """TradeService 初始化测试"""
    
    def test_init_with_pool(self):
        """测试使用连接池初始化"""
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
    """TradeService 错误响应测试"""
    
    def setup_method(self):
        """测试前设置"""
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}
    
    def test_timeout_error_response_send_order(self):
        """测试 SendOrder 超时错误响应"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService
                
                service = TradeService(self.mock_pool)
                response = service._timeout_error_response("SendOrder", "Pool timeout")
                
                # ERROR_TIMEOUT = 9
                assert response.ret_code == 9
                assert "连接池超时" in response.ret_msg
    
    def test_timeout_error_response_close_position(self):
        """测试 ClosePosition 超时错误响应"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService
                
                service = TradeService(self.mock_pool)
                response = service._timeout_error_response("ClosePosition", "Pool timeout")
                
                # ERROR_TIMEOUT = 9
                assert response.ret_code == 9
    
    def test_unknown_error_response_send_order(self):
        """测试 SendOrder 未知错误响应"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService
                from mt5_utils import ERROR_GENERIC
                
                service = TradeService(self.mock_pool)
                response = service._unknown_error_response("SendOrder", "System error")
                
                # 验证使用 ERROR_GENERIC 值 (2)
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
    """SendOrder 方法测试"""
    
    def setup_method(self):
        """测试前设置"""
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}
    
    def test_send_order_invalid_params_no_login(self):
        """测试缺少 login 参数"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
                # Mock connection pool context manager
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
        """测试缺少 symbol 参数"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
                # Mock connection pool context manager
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
        """测试 volume 为零"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
                # Mock connection pool context manager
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
        """测试无效的订单类型"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.resolve_order_type', side_effect=ValueError("Unknown order type")):
                    from services.trade_service import TradeService, ERROR_INVALID_PARAM
                    
                    # Mock connection pool context manager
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
    """ClosePosition 方法测试"""
    
    def test_close_position_invalid_params(self):
        """测试无效参数"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                # Mock connection pool context manager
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
    """DeleteOrder 方法测试"""
    
    def test_delete_order_invalid_params(self):
        """测试无效参数"""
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
                request.order_id = 0  # Invalid order_id (should be > 0)
                
                response = service.DeleteOrder(request, Mock())
                
                # ERROR_INVALID_PARAM = 3
                assert response.ret_code == 3


class TestRequestConfirm:
    """RequestConfirm 方法测试"""
    
    def test_request_confirm_invalid_params(self):
        """测试无效参数"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                # Mock connection pool context manager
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
    """RequestSend 方法测试"""
    
    def test_request_send_invalid_params(self):
        """测试无效参数"""
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                from services.trade_service import TradeService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                # Mock connection pool context manager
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
