"""MonitoringService 单元测试"""
import pytest
from unittest.mock import Mock, patch, MagicMock
import time


class TestMonitoringServiceInit:
    """MonitoringService 初始化测试"""
    
    def test_init_with_pool_only(self):
        """测试仅使用连接池初始化"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = MonitoringService(mock_pool)
            
            assert service._pool is mock_pool
            assert service.pumping_manager is None
            assert service.notification_service is None

    def test_init_with_all_services(self):
        """测试使用所有服务初始化"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pumping = Mock()
            mock_notification = Mock()
            mock_quotes = Mock()
            mock_async_trade = Mock()
            
            service = MonitoringService(
                mock_pool,
                pumping_manager=mock_pumping,
                notification_service=mock_notification,
                quotes_service=mock_quotes,
                async_trade_service=mock_async_trade,
            )
            
            assert service._pool is mock_pool
            assert service.pumping_manager is mock_pumping
            assert service.notification_service is mock_notification
            assert service.quotes_service is mock_quotes
            assert service.async_trade_service is mock_async_trade

    def test_methods_list(self):
        """测试 METHODS 列表定义"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            expected_methods = [
                "GetOnlineUsers",
                "GetSystemMetrics",
                "GetConnectionPoolStats",
                "GetSubscriberStats",
                "HealthCheck",
                "GetServerTime",
            ]
            
            assert MonitoringService.METHODS == expected_methods

    def test_metrics_initialized(self):
        """测试指标初始化"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = MonitoringService(mock_pool)
            
            assert 'requests_total' in service._metrics
            assert 'requests_success' in service._metrics
            assert 'requests_error' in service._metrics
            assert 'start_time' in service._metrics
            assert service._metrics['requests_total'] == 0


class TestHealthCheck:
    """HealthCheck 方法测试"""
    
    def test_health_check_success(self):
        """测试健康检查成功"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            with patch('services.monitoring_service.get_current_timestamp', return_value=1704067200):
                from services.monitoring_service import MonitoringService, SUCCESS
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {'total': 10, 'available': 5}
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=Mock())
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = MonitoringService(mock_pool)
                service.simulate_timeout = False
                
                response = service.HealthCheck(Mock(), Mock())
                
                assert response.ret_code == SUCCESS
                assert response.time_now == 1704067200


class TestGetConnectionPoolStats:
    """GetConnectionPoolStats 方法测试"""
    
    def test_get_pool_stats_success(self):
        """测试获取连接池统计成功"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            with patch('services.monitoring_service.get_current_timestamp', return_value=1704067200):
                from services.monitoring_service import MonitoringService, SUCCESS
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {
                    'total_connections': 10,
                    'available_connections': 5,
                    'in_use_connections': 5,
                    'min_connections': 5,
                    'max_connections': 20,
                }
                mock_pool.min_connections = 5
                mock_pool.max_connections = 20
                
                # 创建正确的 context manager mock
                mock_conn = Mock()
                mock_context = MagicMock()
                mock_context.__enter__ = Mock(return_value=mock_conn)
                mock_context.__exit__ = Mock(return_value=False)
                mock_pool.get_connection.return_value = mock_context
                
                service = MonitoringService(mock_pool)
                service.simulate_timeout = False
                
                response = service.GetConnectionPoolStats(Mock(), Mock())
                
                assert response.ret_code == SUCCESS


class TestGetSystemMetrics:
    """GetSystemMetrics 方法测试"""
    
    def test_get_system_metrics_success(self):
        """测试获取系统指标成功"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            with patch('services.monitoring_service.get_current_timestamp', return_value=1704067200):
                from services.monitoring_service import MonitoringService, SUCCESS
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {'total': 10, 'available': 5}
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=Mock())
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = MonitoringService(mock_pool)
                service.simulate_timeout = False
                
                response = service.GetSystemMetrics(Mock(), Mock())
                
                assert response.ret_code == SUCCESS


class TestErrorResponses:
    """错误响应测试"""
    
    def test_timeout_error_response(self):
        """测试超时错误响应"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = MonitoringService(mock_pool)
            
            # 测试各方法的超时错误响应
            for method in ["GetOnlineUsers", "GetSystemMetrics", "GetConnectionPoolStats", "HealthCheck"]:
                response = service._timeout_error_response(method, "Timeout error")
                assert response is not None
                assert "超时" in response.ret_msg

    def test_unknown_error_response(self):
        """测试未知错误响应"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = MonitoringService(mock_pool)
            
            # 测试各方法的未知错误响应
            for method in ["GetOnlineUsers", "GetSystemMetrics", "GetConnectionPoolStats", "HealthCheck"]:
                response = service._unknown_error_response(method, "Unknown error")
                assert response is not None
                assert "异常" in response.ret_msg
