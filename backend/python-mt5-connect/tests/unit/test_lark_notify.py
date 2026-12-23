import os
import sys
import json
import unittest
from unittest.mock import Mock, MagicMock, patch
from dataclasses import dataclass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestAlertLevel(unittest.TestCase):
    
    def test_alert_levels(self):
        from lark_notify import AlertLevel
        
        self.assertEqual(AlertLevel.INFO.value, "info")
        self.assertEqual(AlertLevel.WARNING.value, "warning")
        self.assertEqual(AlertLevel.ERROR.value, "error")
        self.assertEqual(AlertLevel.CRITICAL.value, "critical")


class TestCardColor(unittest.TestCase):
    
    def test_card_colors(self):
        from lark_notify import CardColor
        
        self.assertEqual(CardColor.BLUE.value, "blue")
        self.assertEqual(CardColor.RED.value, "red")
        self.assertEqual(CardColor.GREEN.value, "green")
        self.assertEqual(CardColor.YELLOW.value, "yellow")


class TestLevelColorMapping(unittest.TestCase):
    
    def test_level_colors(self):
        from lark_notify import LEVEL_COLORS, AlertLevel, CardColor
        
        self.assertEqual(LEVEL_COLORS[AlertLevel.INFO], CardColor.BLUE)
        self.assertEqual(LEVEL_COLORS[AlertLevel.WARNING], CardColor.YELLOW)
        self.assertEqual(LEVEL_COLORS[AlertLevel.ERROR], CardColor.ORANGE)
        self.assertEqual(LEVEL_COLORS[AlertLevel.CRITICAL], CardColor.RED)
    
    def test_level_emojis(self):
        from lark_notify import LEVEL_EMOJIS, AlertLevel
        
        self.assertEqual(LEVEL_EMOJIS[AlertLevel.INFO], "ℹ️")
        self.assertEqual(LEVEL_EMOJIS[AlertLevel.WARNING], "⚠️")
        self.assertEqual(LEVEL_EMOJIS[AlertLevel.ERROR], "❌")
        self.assertEqual(LEVEL_EMOJIS[AlertLevel.CRITICAL], "🔥")


class TestLarkMessage(unittest.TestCase):
    
    def test_default_values(self):
        from lark_notify import LarkMessage, AlertLevel
        
        msg = LarkMessage(title="Test", content="Content")
        
        self.assertEqual(msg.title, "Test")
        self.assertEqual(msg.content, "Content")
        self.assertEqual(msg.level, AlertLevel.INFO)
        self.assertEqual(msg.fields, {})
        self.assertIsNone(msg.trace_id)
        self.assertEqual(msg.action_text, "查看详情")
    
    def test_with_all_fields(self):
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
    
    def test_init_disabled_without_webhook(self):
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(webhook_url=None)
        
        self.assertFalse(notifier.enabled)
    
    def test_init_enabled_with_webhook(self):
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(
            webhook_url="https://open.feishu.cn/open-apis/bot/v2/hook/xxx"
        )
        
        self.assertTrue(notifier.enabled)
    
    def test_init_with_custom_params(self):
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
        env_vars = {
            "LARK_WEBHOOK_URL": "https://lark.webhook.url",
            "LARK_ENABLED": "false"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from lark_notify import LarkNotifier
            notifier = LarkNotifier.from_env()
            
            self.assertFalse(notifier.enabled)


class TestLarkNotifierSend(unittest.TestCase):
    
    def test_send_skipped_when_disabled(self):
        from lark_notify import LarkNotifier, LarkMessage
        
        notifier = LarkNotifier(webhook_url=None, enabled=False)
        
        msg = LarkMessage(title="Test", content="Content")
        notifier.send(msg)
    
    @patch('lark_notify.urlopen')
    def test_send_sync(self, mock_urlopen):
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
        
        mock_urlopen.assert_called_once()
    
    @patch('lark_notify.threading.Thread')
    def test_send_async(self, mock_thread_class):
        from lark_notify import LarkNotifier, LarkMessage
        
        mock_thread = MagicMock()
        mock_thread_class.return_value = mock_thread
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            async_send=True
        )
        
        msg = LarkMessage(title="Test", content="Content")
        notifier.send(msg)
        
        mock_thread_class.assert_called_once()
        mock_thread.start.assert_called_once()


class TestCardMessageBuilding(unittest.TestCase):
    
    def test_build_card_message(self):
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
        
        self.assertEqual(payload["msg_type"], "interactive")
        self.assertIn("card", payload)
        
        card = payload["card"]
        self.assertIn("header", card)
        self.assertIn("elements", card)
    
    def test_build_card_header_color(self):
        from lark_notify import LarkNotifier, LarkMessage, AlertLevel
        
        notifier = LarkNotifier(webhook_url="https://example.com/webhook")
        
        msg = LarkMessage(title="Error", content="Error content", level=AlertLevel.ERROR)
        payload = notifier._build_card_message(msg)
        
        self.assertEqual(payload["card"]["header"]["template"], "orange")


class TestLarkLogHandler(unittest.TestCase):
    
    def test_log_handler_filters_by_level(self):
        from lark_notify import LarkLogHandler, LarkNotifier
        import logging
        
        mock_notifier = MagicMock(spec=LarkNotifier)
        mock_notifier.enabled = True
        
        handler = LarkLogHandler(mock_notifier, min_level=logging.ERROR)
        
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
        
        handler.emit(error_record)
        mock_notifier.send.assert_called()
        
        mock_notifier.reset_mock()
        
        handler.emit(warning_record)
    
    def test_log_handler_disabled(self):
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
        
        mock_notifier.send.assert_not_called()


class TestConvenienceMethods(unittest.TestCase):
    
    def test_service_start(self):
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            async_send=False
        )
        
        with patch.object(notifier, 'send') as mock_send:
            notifier.service_start()
            mock_send.assert_called_once()
    
    def test_service_stop(self):
        from lark_notify import LarkNotifier
        
        notifier = LarkNotifier(
            webhook_url="https://example.com/webhook",
            async_send=False
        )
        
        with patch.object(notifier, 'send') as mock_send:
            notifier.service_stop(reason="Manual shutdown")
            mock_send.assert_called_once()
    
    def test_error_notification(self):
        from lark_notify import notify_error, init_notifier
        
        with patch.dict('os.environ', {
            'LARK_WEBHOOK_URL': 'https://example.com/webhook',
            'LARK_NOTIFY_ENABLED': 'true'
        }):
            from lark_notify import LarkNotifier
            with patch.object(LarkNotifier, 'send') as mock_send:
                import lark_notify
                lark_notify._notifier = LarkNotifier.from_env()
                
                notify_error("Test Error", "Something went wrong")
                mock_send.assert_called_once()


class TestInitNotifier(unittest.TestCase):
    
    def test_init_notifier_from_env(self):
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
