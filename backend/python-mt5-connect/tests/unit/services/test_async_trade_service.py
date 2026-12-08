"""AsyncTradeService 单元测试"""
import pytest
from unittest.mock import Mock, patch, MagicMock
from concurrent.futures import ThreadPoolExecutor


def test_copy_trade_volumes_share_exact_native_conversion():
    from services.async_trade_service import copy_close_volume_int, copy_follower_volume_int

    assert copy_close_volume_int(10000, 0.57) == 5700
    assert copy_follower_volume_int(0.57, 1.0, 0) == 5700
    assert copy_follower_volume_int(1.0, 1.0, 0.57) == 5700


class TestAsyncTradeServiceInit:
    """AsyncTradeService 初始化测试"""
    
    def test_init_with_pool_only(self):
        """测试仅使用连接池初始化"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.max_connections = 20
            
            service = AsyncTradeService(mock_pool)
            
            assert service._pool is mock_pool
            assert service.executor is not None
            
            # 清理
            service.shutdown()

    def test_init_with_custom_max_workers(self):
        """测试自定义 max_workers 初始化"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.max_connections = 20
            
            service = AsyncTradeService(mock_pool, max_workers=5)
            
            assert service.executor._max_workers == 5
            
            service.shutdown()

    def test_max_workers_auto_calculation(self):
        """测试 max_workers 自动计算"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.max_connections = 20
            
            # max_workers 应为 min(10, max(2, pool_size // 2))
            # 20 // 2 = 10, min(10, max(2, 10)) = 10
            service = AsyncTradeService(mock_pool)
            
            assert service.executor._max_workers == 10
            
            service.shutdown()

    def test_methods_list(self):
        """测试 METHODS 列表定义"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            expected_methods = [
                "BatchClosePositions",
                "CopyTrade",
                "CopyClose",
                "BatchSendOrders",
                "BatchDeleteOrders",
            ]
            
            assert AsyncTradeService.METHODS == expected_methods


class TestShutdown:
    """shutdown 方法测试"""
    
    def test_shutdown_cleans_up_executor(self):
        """测试关闭时清理线程池"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.max_connections = 20
            
            service = AsyncTradeService(mock_pool)
            executor = service.executor
            
            service.shutdown()
            
            # 线程池应该已经关闭
            # ThreadPoolExecutor shutdown 后不能提交新任务
            with pytest.raises(RuntimeError):
                executor.submit(lambda: None)


class TestErrorResponses:
    """错误响应测试"""
    
    def test_timeout_error_response_batch_close(self):
        """测试 BatchClosePositions 超时错误响应"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.max_connections = 20
            
            service = AsyncTradeService(mock_pool)
            
            response = service._timeout_error_response("BatchClosePositions", "Timeout")
            assert response is not None
            assert "超时" in response.ret_msg
            
            service.shutdown()

    def test_timeout_error_response_copy_trade(self):
        """测试 CopyTrade 超时错误响应"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.max_connections = 20
            
            service = AsyncTradeService(mock_pool)
            
            response = service._timeout_error_response("CopyTrade", "Timeout")
            assert response is not None
            assert "超时" in response.ret_msg
            
            service.shutdown()

    def test_timeout_error_response_batch_send_orders(self):
        """测试 BatchSendOrders 超时错误响应"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.max_connections = 20
            
            service = AsyncTradeService(mock_pool)
            
            response = service._timeout_error_response("BatchSendOrders", "Timeout")
            assert response is not None
            assert "超时" in response.ret_msg
            
            service.shutdown()

    def test_timeout_error_response_batch_delete_orders(self):
        """测试 BatchDeleteOrders 超时错误响应"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.max_connections = 20
            
            service = AsyncTradeService(mock_pool)
            
            response = service._timeout_error_response("BatchDeleteOrders", "Timeout")
            assert response is not None
            assert "超时" in response.ret_msg
            
            service.shutdown()


class TestConstants:
    """常量测试"""
    
    def test_default_timeout(self):
        """测试默认超时常量"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            assert AsyncTradeService.DEFAULT_TIMEOUT > 0

    def test_max_retries(self):
        """测试最大重试次数常量"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            assert AsyncTradeService.MAX_RETRIES >= 0

    def test_retry_delay(self):
        """测试重试延迟常量"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            from services.async_trade_service import AsyncTradeService
            
            assert AsyncTradeService.RETRY_DELAY >= 0


class TestBatchClosePositions:
    """BatchClosePositions 方法测试"""
    
    def test_batch_close_empty_positions(self):
        """测试批量平仓 - 空持仓列表返回参数错误"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            with patch('services.async_trade_service.get_current_timestamp', return_value=1704067200):
                from services.async_trade_service import AsyncTradeService
                from mt5_utils import ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                # 创建正确的 context manager mock
                mock_conn = MagicMock()
                mock_context = MagicMock()
                mock_context.__enter__ = Mock(return_value=mock_conn)
                mock_context.__exit__ = Mock(return_value=False)
                mock_pool.get_connection.return_value = mock_context
                
                service = AsyncTradeService(mock_pool)
                
                class EmptyRequest:
                    positions = []
                    reason = "test"
                
                response = service.BatchClosePositions(EmptyRequest(), Mock())
                
                # 空列表返回参数错误
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "positions" in response.ret_msg.lower() or "为空" in response.ret_msg
                
                service.shutdown()


class TestBatchSendOrders:
    """BatchSendOrders 方法测试"""
    
    def test_batch_send_empty_orders(self):
        """测试批量下单 - 空订单列表返回参数错误"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            with patch('services.async_trade_service.get_current_timestamp', return_value=1704067200):
                from services.async_trade_service import AsyncTradeService
                from mt5_utils import ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                # 创建正确的 context manager mock
                mock_conn = MagicMock()
                mock_context = MagicMock()
                mock_context.__enter__ = Mock(return_value=mock_conn)
                mock_context.__exit__ = Mock(return_value=False)
                mock_pool.get_connection.return_value = mock_context
                
                service = AsyncTradeService(mock_pool)
                
                class EmptyRequest:
                    orders = []
                
                response = service.BatchSendOrders(EmptyRequest(), Mock())
                
                # 空列表返回参数错误
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "orders" in response.ret_msg.lower() or "为空" in response.ret_msg
                
                service.shutdown()


class TestBatchDeleteOrders:
    """BatchDeleteOrders 方法测试"""
    
    def test_batch_delete_empty_orders(self):
        """测试批量删除订单 - 空订单列表返回参数错误"""
        with patch('services.async_trade_service.MT5ConnectionPool'):
            with patch('services.async_trade_service.get_current_timestamp', return_value=1704067200):
                from services.async_trade_service import AsyncTradeService
                from mt5_utils import ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                # 创建正确的 context manager mock
                mock_conn = MagicMock()
                mock_context = MagicMock()
                mock_context.__enter__ = Mock(return_value=mock_conn)
                mock_context.__exit__ = Mock(return_value=False)
                mock_pool.get_connection.return_value = mock_context
                
                service = AsyncTradeService(mock_pool)
                
                class EmptyRequest:
                    order_ids = []
                    login = 12345
                
                response = service.BatchDeleteOrders(EmptyRequest(), Mock())
                
                # 空列表返回参数错误
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "order_ids" in response.ret_msg.lower() or "为空" in response.ret_msg
                
                service.shutdown()


class TestCopyFollowerVolume:
    """copy_follower_volume_int:lots 固定手数与倍数模式的换算"""

    def test_multiplier_mode(self):
        from services.async_trade_service import copy_follower_volume_int
        assert copy_follower_volume_int(0.10, 2.0, 0.0) == 2000   # 0.2 lot
        assert copy_follower_volume_int(0.10, 0.5, 0.0) == 500    # 0.05 lot

    def test_lots_overrides_multiplier(self):
        from services.async_trade_service import copy_follower_volume_int
        assert copy_follower_volume_int(0.10, 2.0, 0.05) == 500   # 固定 0.05 lot
        assert copy_follower_volume_int(1.00, 0.0, 1.5) == 15000  # 固定 1.5 lot

    def test_minimum_clamp(self):
        from services.async_trade_service import copy_follower_volume_int
        assert copy_follower_volume_int(0.01, 0.1, 0.0) == 100    # 倍数模式下限 0.01 lot
        assert copy_follower_volume_int(0.10, 1.0, 0.001) == 100  # lots 模式下限 0.01 lot


class TestCopyCloseHelpers:
    """copy_comment / copy_close_volume_int 契约"""

    def test_copy_comment_within_mt5_limit(self):
        from services.async_trade_service import copy_comment
        c = copy_comment(90994021, 1073451)
        assert c == "copy:90994021:1073451"
        assert len(c) <= 31  # MT5 comment 上限

    def test_close_volume_full(self):
        from services.async_trade_service import copy_close_volume_int
        assert copy_close_volume_int(200, 0.0) == 200      # 全平

    def test_close_volume_partial_capped(self):
        from services.async_trade_service import copy_close_volume_int
        assert copy_close_volume_int(200, 0.01) == 100     # 部分平 0.01
        assert copy_close_volume_int(200, 9.99) == 200     # 超持仓量取持仓量
        assert copy_close_volume_int(200, 0.001) == 100    # 下限 0.01 lot


class TestIdempotencyWindow:
    """balance_service.idempotency_window:窗口必须换算到 MT5 服务器时间轴"""

    def test_window_uses_server_timezone(self):
        from services.balance_service import idempotency_window
        from mt5_utils import get_mt5_tz
        offset = int(get_mt5_tz().utcoffset(None).total_seconds())
        now = 1_784_788_171
        from_t, to_t = idempotency_window(now)
        assert to_t == now + offset + 60
        assert to_t - from_t == 660
        # 实测:deal.time = host_epoch + offset,必须落在窗口内
        deal_time = now + offset
        assert from_t <= deal_time <= to_t


class TestIdempotencyDirection:
    """_check_deal_exists_by_comment 的资金方向校验:
    入金/出金同为 DEAL_BALANCE,同 comment 跨方向不得互相误判"""

    def _make_service(self, deals):
        from unittest.mock import Mock, patch
        with patch('services.balance_service.MT5ConnectionPool'):
            from services.balance_service import BalanceService
            pool = Mock(); pool.stats.return_value = {}
            svc = BalanceService(pool)
        api = Mock()
        api.DealRequest.return_value = deals
        return svc, api

    def _deal(self, comment, action, profit):
        from unittest.mock import Mock
        d = Mock()
        d.Comment = comment
        d.Action = action
        d.Profit = profit
        d.Deal = 555
        return d

    def test_withdraw_not_matched_by_deposit_deal(self):
        svc, api = self._make_service([self._deal("x", 2, +0.01)])  # 入金 deal
        assert svc._check_deal_exists_by_comment(api, 1, "x", 2, negative=True) is None

    def test_deposit_not_matched_by_withdraw_deal(self):
        svc, api = self._make_service([self._deal("x", 2, -0.01)])  # 出金 deal
        assert svc._check_deal_exists_by_comment(api, 1, "x", 2, negative=False) is None

    def test_same_direction_matches(self):
        svc, api = self._make_service([self._deal("x", 2, +0.01)])
        assert svc._check_deal_exists_by_comment(api, 1, "x", 2, negative=False) == 555
        svc2, api2 = self._make_service([self._deal("x", 2, -0.01)])
        assert svc2._check_deal_exists_by_comment(api2, 1, "x", 2, negative=True) == 555
