"""NotificationService 单元测试"""
import pytest
from unittest.mock import Mock, patch, MagicMock
import threading


class TestNotificationServiceInit:
    """NotificationService 初始化测试"""
    
    def test_init_with_pool_only(self):
        """测试仅使用连接池初始化"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = NotificationService(mock_pool)
                
                assert service._pool is mock_pool
                assert service.pumping_manager is None
                assert service.websocket_manager is None
                assert service.mq_manager is None

    def test_init_with_pumping_manager(self):
        """测试使用 Pumping Manager 初始化"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pumping = Mock()
                
                service = NotificationService(mock_pool, pumping_manager=mock_pumping)
                
                assert service.pumping_manager is mock_pumping

    def test_init_with_websocket_manager(self):
        """测试使用 WebSocket Manager 初始化"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_ws = Mock()
                
                service = NotificationService(mock_pool, websocket_manager=mock_ws)
                
                assert service.websocket_manager is mock_ws

    def test_methods_list(self):
        """测试 METHODS 列表定义"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                expected_methods = [
                    "SubscribeOrderNotifications",
                    "SubscribeDealNotifications",
                    "SubscribePositionNotifications",
                    "SubscribeMarginCallNotifications",
                    "SubscribeConfigNotifications",
                    "StreamEvents",
                ]
                
                assert NotificationService.METHODS == expected_methods


class TestStreamManagement:
    """流式连接管理测试"""
    
    def test_register_stream(self):
        """测试注册流式连接"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = NotificationService(mock_pool)
                
                # 注册流
                result = service._register_stream("stream-1")
                assert result is True
                assert service.get_active_stream_count() == 1
                
                # 重复注册应返回 False
                result = service._register_stream("stream-1")
                assert result is False
                assert service.get_active_stream_count() == 1

    def test_unregister_stream(self):
        """测试注销流式连接"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = NotificationService(mock_pool)
                
                # 注册然后注销
                service._register_stream("stream-1")
                service._register_stream("stream-2")
                assert service.get_active_stream_count() == 2
                
                service._unregister_stream("stream-1")
                assert service.get_active_stream_count() == 1
                
                # 注销不存在的流应该不报错
                service._unregister_stream("stream-nonexistent")
                assert service.get_active_stream_count() == 1

    def test_get_active_stream_count(self):
        """测试获取活跃流数量"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = NotificationService(mock_pool)
                
                assert service.get_active_stream_count() == 0
                
                service._register_stream("stream-1")
                service._register_stream("stream-2")
                service._register_stream("stream-3")
                
                assert service.get_active_stream_count() == 3


class TestSendNotification:
    """发送通知测试"""
    
    def test_send_notification_with_callback(self):
        """测试使用回调函数发送通知"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                callback_called = []
                
                def mock_callback(notification_type, data):
                    callback_called.append((notification_type, data))
                
                service = NotificationService(mock_pool, notification_callback=mock_callback)
                
                service._send_notification("order_update", {"login": 12345, "order_id": 100})
                
                assert len(callback_called) == 1
                assert callback_called[0][0] == "order_update"
                assert callback_called[0][1]["login"] == 12345

    def test_send_notification_with_websocket(self):
        """测试通过 WebSocket 发送通知"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_ws = Mock()
                
                service = NotificationService(mock_pool, websocket_manager=mock_ws)
                
                service._send_notification("quote_update", {"symbol": "EURUSD", "bid": 1.08550})
                
                mock_ws.broadcast.assert_called_once()

    def test_send_notification_with_mq(self):
        """测试通过消息队列发送通知"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_mq = Mock()
                
                service = NotificationService(mock_pool, mq_manager=mock_mq)
                
                service._send_notification("position_update", {"login": 12345, "position_id": 200})
                
                mock_mq.publish.assert_called_once()


class TestConstants:
    """常量测试"""
    
    def test_stream_timeout_defined(self):
        """测试流超时常量定义"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                assert NotificationService.STREAM_TIMEOUT > 0

    def test_heartbeat_interval_defined(self):
        """测试心跳间隔常量定义"""
        with patch('services.notification_service.MT5ConnectionPool'):
            with patch('services.notification_service.PUMPING_AVAILABLE', False):
                from services.notification_service import NotificationService
                
                assert NotificationService.HEARTBEAT_INTERVAL > 0
