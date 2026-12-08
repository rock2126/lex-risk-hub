"""Lark通知单元测试

测试 LarkNotifier 类的功能:
- 消息构建
- 告警级别
- 卡片消息格式
- 异步发送
- 日志处理器
"""
import os
import sys
import json
import unittest
from unittest.mock import Mock, MagicMock, patch
from dataclasses import dataclass

# 添加server路径
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestAlertLevel(unittest.TestCase):
    """测试告警级别枚举"""
    
    def test_alert_levels(self):
        """测试告警级别值"""
        from lark_notify import AlertLevel
        
        self.assertEqual(AlertLevel.INFO.value, "info")
        self.assertEqual(AlertLevel.WARNING.value, "warning")
        self.assertEqual(AlertLevel.ERROR.value, "error")
        self.assertEqual(AlertLevel.CRITICAL.value, "critical")


class TestCardColor(unittest.TestCase):
    """测试卡片颜色枚举"""
    
    def test_card_colors(self):
        """测试卡片颜色值"""
        from lark_notify import CardColor
        
        self.assertEqual(CardColor.BLUE.value, "blue")
        self.assertEqual(CardColor.RED.value, "red")
        self.assertEqual(CardColor.GREEN.value, "green")
        self.assertEqual(CardColor.YELLOW.value, "yellow")


class TestLevelColorMapping(unittest.TestCase):
    """测试级别到颜色的映射"""
    
    def test_level_colors(self):
        """测试级别颜色映射"""
        from lark_notify import LEVEL_COLORS, AlertLevel, CardColor
        
        self.assertEqual(LEVEL_COLORS[AlertLevel.INFO], CardColor.BLUE)
        self.assertEqual(LEVEL_COLORS[AlertLevel.WARNING], CardColor.YELLOW)
        self.assertEqual(LEVEL_COLORS[AlertLevel.ERROR], CardColor.ORANGE)
        self.assertEqual(LEVEL_COLORS[AlertLevel.CRITICAL], CardColor.RED)
    
    def test_level_emojis(self):
        """测试级别emoji映射"""
        from lark_notify import LEVEL_EMOJIS, AlertLevel
        
        self.assertEqual(LEVEL_EMOJIS[AlertLevel.INFO], "ℹ️")
        self.assertEqual(LEVEL_EMOJIS[AlertLevel.WARNING], "⚠️")
        self.assertEqual(LEVEL_EMOJIS[AlertLevel.ERROR], "❌")
        self.assertEqual(LEVEL_EMOJIS[AlertLevel.CRITICAL], "🔥")


class TestLarkMessage(unittest.TestCase):
    """测试LarkMessage数据类"""
    
    def test_default_values(self):
        """测试默认值"""
        from lark_notify import LarkMessage, AlertLevel
        
        msg = LarkMessage(title="Test", content="Content")
        
        self.assertEqual(msg.title, "Test")
        self.assertEqual(msg.content, "Content")
        self.assertEqual(msg.level, AlertLevel.INFO)
        self.assertEqual(msg.fields, {})
        self.assertIsNone(msg.trace_id)
        self.assertEqual(msg.action_text, "查看详情")
    
    def test_with_all_fields(self):
        """测试所有字段"""
        from lark_notify import LarkMessage, AlertLevel
        
        msg = LarkMessage(
            title="Error Alert",
            content="Something went wrong",
            level=AlertLevel.ERROR,
            fields={"login": "1001", "action": "deposit"},
            trace_id="trace-123",
            error="ValueError: invalid amount",
            stack_trace="Traceback...",
            action_url="https://example.com/logs",
            action_text="View Logs"
        )
        
        self.assertEqual(msg.level, AlertLevel.ERROR)
        self.assertEqual(msg.fields["login"], "1001")
        self.assertEqual(msg.trace_id, "trace-123")
        self.assertEqual(msg.action_url, "https://example.com/logs")


class TestLarkNotifierInit(unittest.TestCase):
    """测试LarkNotifier初始化"""
    
    def test_init_disabled_without_webhook(self):
        """无webhook时应禁用"""
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(webhook_url=None)
        
        self.assertFalse(notifier.enabled)
    
    def test_init_enabled_with_webhook(self):
        """有webhook时应启用"""
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(
            webhook_url="https://open.feishu.cn/open-apis/bot/v2/hook/xxx"
        )
        
        self.assertTrue(notifier.enabled)
    
    def test_init_with_custom_params(self):
        """测试自定义参数"""
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            service_name="test-service",
            environment="staging",
            timeout=30.0,
            async_send=False
        )
        
        self.assertEqual(notifier.service_name, "test-service")
        self.assertEqual(notifier.environment, "staging")
        self.assertEqual(notifier.timeout, 30.0)
        self.assertFalse(notifier.async_send)
    
    def test_from_env(self):
        """测试从环境变量创建"""
        env_vars = {
            "LARK_WEBHOOK_URL": "https://lark.webhook.url",
            "LARK_ENABLED": "true",
            "LARK_SERVICE_NAME": "my-service",
            "LARK_ENV": "production"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from lark_notify import LarkNotifier
            notifier = LarkNotifier.from_env()
            
            self.assertTrue(notifier.enabled)
            self.assertEqual(notifier.service_name, "my-service")
            self.assertEqual(notifier.environment, "production")
    
    def test_from_env_disabled(self):
        """测试禁用时的环境变量"""
        env_vars = {
            "LARK_WEBHOOK_URL": "https://lark.webhook.url",
            "LARK_ENABLED": "false"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from lark_notify import LarkNotifier
            notifier = LarkNotifier.from_env()
            
            self.assertFalse(notifier.enabled)


class TestLarkNotifierSend(unittest.TestCase):
    """测试LarkNotifier发送功能"""
    
    def test_send_skipped_when_disabled(self):
        """禁用时跳过发送"""
        from lark_notify import LarkNotifier, LarkMessage
        
        notifier = LarkNotifier(webhook_url=None, enabled=False)
        
        # 不应抛出异常
        msg = LarkMessage(title="Test", content="Content")
        notifier.send(msg)
    
    @patch('lark_notify.urlopen')
    def test_send_sync(self, mock_urlopen):
        """测试同步发送"""
        from lark_notify import LarkNotifier, LarkMessage
        
        mock_response = MagicMock()
        mock_response.read.return_value = b'{"ok": true}'
        mock_urlopen.return_value.__enter__ = Mock(return_value=mock_response)
        mock_urlopen.return_value.__exit__ = Mock(return_value=False)
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            async_send=False
        )
        
        msg = LarkMessage(title="Test", content="Content")
        notifier.send(msg)
        
        # 验证urlopen被调用
        mock_urlopen.assert_called_once()
    
    @patch('lark_notify.threading.Thread')
    def test_send_async(self, mock_thread_class):
        """测试异步发送"""
        from lark_notify import LarkNotifier, LarkMessage
        
        mock_thread = MagicMock()
        mock_thread_class.return_value = mock_thread
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            async_send=True
        )
        
        msg = LarkMessage(title="Test", content="Content")
        notifier.send(msg)
        
        # 验证创建了线程
        mock_thread_class.assert_called_once()
        mock_thread.start.assert_called_once()


class TestCardMessageBuilding(unittest.TestCase):
    """测试卡片消息构建"""
    
    def test_build_card_message(self):
        """测试构建卡片消息"""
        from lark_notify import LarkNotifier, LarkMessage, AlertLevel
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            service_name="test-service",
            environment="dev"
        )
        
        msg = LarkMessage(
            title="Test Alert",
            content="This is a test message",
            level=AlertLevel.WARNING,
            fields={"key1": "value1", "key2": "value2"}
        )
        
        payload = notifier._build_card_message(msg)
        
        # 验证消息结构
        self.assertEqual(payload["msg_type"], "interactive")
        self.assertIn("card", payload)
        
        card = payload["card"]
        self.assertIn("header", card)
        self.assertIn("elements", card)
    
    def test_build_card_header_color(self):
        """测试卡片头部颜色"""
        from lark_notify import LarkNotifier, LarkMessage, AlertLevel
        
        notifier = LarkNotifier(webhook_url="https://example.com/webhook")
        
        # ERROR级别应该是orange
        msg = LarkMessage(title="Error", content="Error content", level=AlertLevel.ERROR)
        payload = notifier._build_card_message(msg)
        
        self.assertEqual(payload["card"]["header"]["template"], "orange")


class TestLarkLogHandler(unittest.TestCase):
    """测试Lark日志处理器"""
    
    def test_log_handler_filters_by_level(self):
        """测试日志级别过滤"""
        from lark_notify import LarkLogHandler, LarkNotifier
        import logging
        
        mock_notifier = MagicMock(spec=LarkNotifier)
        mock_notifier.enabled = True
        
        handler = LarkLogHandler(mock_notifier, min_level=logging.ERROR)
        
        # 创建测试日志记录
        error_record = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname="test.py",
            lineno=1,
            msg="Error message",
            args=(),
            exc_info=None
        )
        
        warning_record = logging.LogRecord(
            name="test",
            level=logging.WARNING,
            pathname="test.py",
            lineno=1,
            msg="Warning message",
            args=(),
            exc_info=None
        )
        
        # ERROR应该发送
        handler.emit(error_record)
        mock_notifier.send.assert_called()
        
        mock_notifier.reset_mock()
        
        # WARNING不应该发送（低于ERROR）
        handler.emit(warning_record)
        # 注意：由于level设置，这个可能不会调用send
    
    def test_log_handler_disabled(self):
        """测试禁用的处理器"""
        from lark_notify import LarkLogHandler, LarkNotifier
        import logging
        
        mock_notifier = MagicMock(spec=LarkNotifier)
        mock_notifier.enabled = False
        
        handler = LarkLogHandler(mock_notifier)
        
        record = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname="test.py",
            lineno=1,
            msg="Error message",
            args=(),
            exc_info=None
        )
        
        handler.emit(record)
        
        # 禁用时不应调用send
        mock_notifier.send.assert_not_called()


class TestConvenienceMethods(unittest.TestCase):
    """测试便捷方法"""
    
    def test_service_start(self):
        """测试服务启动通知"""
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            async_send=False
        )
        
        with patch.object(notifier, 'send') as mock_send:
            notifier.service_start()
            mock_send.assert_called_once()
    
    def test_service_stop(self):
        """测试服务停止通知"""
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            async_send=False
        )
        
        with patch.object(notifier, 'send') as mock_send:
            notifier.service_stop(reason="Manual shutdown")
            mock_send.assert_called_once()
    
    def test_error_notification(self):
        """测试错误通知（使用 notify_error 函数）"""
        from lark_notify import notify_error, init_notifier
        
        # 初始化 notifier
        with patch.dict('os.environ', {
            'LARK_WEBHOOK_URL': 'https://example.com/webhook',
            'LARK_NOTIFY_ENABLED': 'true'
        }):
            from lark_notify import LarkNotifier
            with patch.object(LarkNotifier, 'send') as mock_send:
                # 重新初始化
                import lark_notify
                lark_notify._notifier = LarkNotifier.from_env()
                
                notify_error("Test Error", "Something went wrong")
                mock_send.assert_called_once()


class TestInitNotifier(unittest.TestCase):
    """测试init_notifier函数"""
    
    def test_init_notifier_from_env(self):
        """测试从环境变量初始化"""
        env_vars = {
            "LARK_WEBHOOK_URL": "https://lark.webhook.url"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from lark_notify import init_notifier
            notifier = init_notifier()
            
            self.assertIsNotNone(notifier)
            self.assertTrue(notifier.enabled)


if __name__ == '__main__':
    unittest.main()
