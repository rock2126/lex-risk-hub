import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestPasswordValidation(unittest.TestCase):
    
    def test_valid_password(self):
        from mt5_utils import validate_password
        
        valid_passwords = [
            "Test123!",
            "Password1@",
            "Abc12345#",
            "SecureP@ss1",
            "MyP@ssw0rd",
        ]
        
        for pwd in valid_passwords:
            is_valid, msg = validate_password(pwd)
            self.assertTrue(is_valid, f"Password '{pwd}' should be valid, got: {msg}")
    
    def test_empty_password(self):
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("")
        self.assertFalse(is_valid)
        self.assertIn("空", msg)
        
        is_valid, msg = validate_password(None)
        self.assertFalse(is_valid)
    
    def test_too_short_password(self):
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("Ab1!")
        self.assertFalse(is_valid)
        self.assertIn("8", msg)
    
    def test_too_long_password(self):
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("A" * 17 + "1!")
        self.assertFalse(is_valid)
        self.assertIn("16", msg)
    
    def test_missing_lowercase(self):
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("ABCDEFG1!")
        self.assertFalse(is_valid)
        self.assertIn("小写", msg)
    
    def test_missing_uppercase(self):
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("abcdefg1!")
        self.assertFalse(is_valid)
        self.assertIn("大写", msg)
    
    def test_missing_digit(self):
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("Abcdefgh!")
        self.assertFalse(is_valid)
        self.assertIn("数字", msg)
    
    def test_missing_special_char(self):
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("Abcdefg1")
        self.assertFalse(is_valid)
        self.assertIn("特殊字符", msg)


class TestErrorCodes(unittest.TestCase):
    
    def test_error_code_constants(self):
        from mt5_utils import (
            SUCCESS, ERROR_GENERIC, ERROR_INVALID_PARAM, ERROR_TIMEOUT,
            ERROR_NOT_FOUND, ERROR_USER_EXISTS, ERROR_INSUFFICIENT_BALANCE
        )
        
        self.assertEqual(SUCCESS, 0)
        self.assertEqual(ERROR_GENERIC, 2)
        self.assertEqual(ERROR_INVALID_PARAM, 3)
        self.assertEqual(ERROR_TIMEOUT, 9)
        self.assertEqual(ERROR_NOT_FOUND, 13)
        self.assertEqual(ERROR_USER_EXISTS, 3004)
        self.assertEqual(ERROR_INSUFFICIENT_BALANCE, 10019)
    
    def test_get_mt5_retcode_desc_known(self):
        from mt5_utils import get_mt5_retcode_desc

        self.assertEqual(get_mt5_retcode_desc(10009), "Request completed (请求已完成)")
        self.assertEqual(get_mt5_retcode_desc(10019), "Not enough money (余额不足)")
        self.assertEqual(get_mt5_retcode_desc(10018), "Market is closed (市场已关闭)")
    
    def test_get_mt5_retcode_desc_unknown(self):
        from mt5_utils import get_mt5_retcode_desc
        
        result = get_mt5_retcode_desc(99999)
        self.assertIn("Unknown", result)
        self.assertIn("99999", result)


class TestTimestamp(unittest.TestCase):
    
    def test_get_current_timestamp(self):
        import time
        from mt5_utils import get_current_timestamp
        
        before = int(time.time())
        result = get_current_timestamp()
        after = int(time.time())
        
        self.assertGreaterEqual(result, before)
        self.assertLessEqual(result, after)
    
    def test_timestamp_is_integer(self):
        from mt5_utils import get_current_timestamp
        
        result = get_current_timestamp()
        self.assertIsInstance(result, int)


class TestVolumeUnits(unittest.TestCase):
    def test_extended_units_and_explicit_lots_match_across_entities(self):
        from mt5_utils import build_mt_deal, build_mt_position

        native = SimpleNamespace(
            Volume=10000, VolumeExt=100000000,
            VolumeClosed=5000, VolumeClosedExt=50000000,
        )
        deal = build_mt_deal(native)
        position = build_mt_position(native)
        self.assertEqual(deal.volume_ext, position.volume_ext)
        self.assertEqual(deal.volume_ext, 100000000)
        self.assertEqual(deal.volume_closed_ext, 50000000)
        self.assertEqual(deal.volume_lots, position.volume_lots)
        self.assertEqual(deal.volume_lots, 1.0)
        self.assertEqual(deal.volume_closed_lots, 0.5)
        self.assertEqual(deal.volume, 10000)
        self.assertEqual(deal.volume_closed, 5000)

    def test_lots_fall_back_to_standard_native_volume(self):
        from mt5_utils import build_mt_deal, build_mt_position

        native = SimpleNamespace(Volume=5700, VolumeClosed=3000)
        self.assertEqual(build_mt_deal(native).volume_lots, 0.57)
        self.assertEqual(build_mt_deal(native).volume_closed_lots, 0.3)
        self.assertEqual(build_mt_position(native).volume_lots, 0.57)

    def test_streamed_deal_uses_the_same_extended_units(self):
        from pumping import _deal_to_dict
        from services.notification_service import NotificationService

        data = _deal_to_dict(SimpleNamespace(
            Volume=10000, VolumeExt=100000000,
            VolumeClosed=5000, VolumeClosedExt=50000000,
        ))
        event = SimpleNamespace(data=data, timestamp=1)
        notification = NotificationService._convert_deal_event_to_notification(Mock(), event)
        self.assertEqual(notification.deal.volume_ext, 100000000)
        self.assertEqual(notification.deal.volume_closed_ext, 50000000)
        self.assertEqual(notification.deal.volume_lots, 1.0)
        self.assertEqual(notification.deal.volume_closed_lots, 0.5)

    def test_decimal_conversion_and_invalid_volumes(self):
        from mt5_utils import lots_to_volume

        for lots, scale, expected in (
            (0.57, 10000, 5700), (1.001, 10000, 10010),
            (0.0003, 10000, 3), (0.00000057, 100000000, 57),
        ):
            with self.subTest(lots=lots, scale=scale):
                self.assertEqual(lots_to_volume(lots, scale), expected)
        for invalid in (float("nan"), float("inf"), -0.01):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                lots_to_volume(invalid)


class TestBuildMTUser(unittest.TestCase):
    
    def test_build_mt_user_full(self):
        from mt5_utils import build_mt_user
        
        mock_user = MagicMock()
        mock_user.Login = 1001
        mock_user.Group = "demo"
        mock_user.Balance = 10000.0
        mock_user.FirstName = "John"
        mock_user.LastName = "Doe"
        mock_user.Email = "john@example.com"
        
        result = build_mt_user(mock_user)
        
        self.assertEqual(result.login, 1001)
        self.assertEqual(result.group, "demo")
        self.assertEqual(result.balance, 10000.0)
        self.assertIn("John", result.name)
        self.assertIn("Doe", result.name)
        self.assertEqual(result.email, "john@example.com")
    
    def test_build_mt_user_missing_fields(self):
        from mt5_utils import build_mt_user
        
        mock_user = MagicMock(spec=[])
        
        result = build_mt_user(mock_user)
        
        self.assertEqual(result.login, 0)
        self.assertEqual(result.group, "")
        self.assertEqual(result.balance, 0.0)


class TestMT5ErrorHandling(unittest.TestCase):
    
    @patch('mt5_utils.mt5manager')
    def test_get_mt5_error_code_known(self, mock_mt5):
        from mt5_utils import get_mt5_error_code
        
        mt5_error = ("Error message", 100)
        
        result = get_mt5_error_code(mt5_error)
        
        self.assertEqual(result, 100)
    
    def test_get_mt5_error_code_empty(self):
        from mt5_utils import get_mt5_error_code, ERROR_GENERIC
        
        result = get_mt5_error_code(None)
        self.assertEqual(result, ERROR_GENERIC)
        
        result = get_mt5_error_code(())
        self.assertEqual(result, ERROR_GENERIC)
    
    @patch('mt5_utils.mt5manager')
    def test_get_mt5_error_message_known(self, mock_mt5):
        from mt5_utils import get_mt5_error_message
        
        mt5_error = ("Error", 3004)
        
        result = get_mt5_error_message(mt5_error)
        
        self.assertIn("登录账号已存在", result)
    
    def test_get_mt5_error_message_empty(self):
        from mt5_utils import get_mt5_error_message
        
        result = get_mt5_error_message(None)
        self.assertIn("MT5", result)


class TestGoodRetCodes(unittest.TestCase):
    
    def test_good_ret_codes_contains_10009(self):
        from mt5_utils import GOOD_RET_CODES
        
        self.assertIn(10009, GOOD_RET_CODES)


class TestRetcodeHints(unittest.TestCase):

    def test_known_retcode_has_hint(self):
        from mt5_utils import get_mt5_retcode_hint

        self.assertIn("账户不存在", get_mt5_retcode_hint(10013))
        self.assertIn("休市", get_mt5_retcode_hint(10018))
        self.assertIn("资金不足", get_mt5_retcode_hint(10019))

    def test_unknown_or_invalid_retcode_returns_empty(self):
        from mt5_utils import get_mt5_retcode_hint

        self.assertEqual(get_mt5_retcode_hint(99999), "")
        self.assertEqual(get_mt5_retcode_hint(None), "")
        self.assertEqual(get_mt5_retcode_hint("abc"), "")


if __name__ == '__main__':
    unittest.main()
