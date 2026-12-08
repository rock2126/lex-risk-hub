"""MT5工具函数单元测试

测试 mt5_utils.py 中的工具函数:
- 密码验证
- 错误码转换
- Protobuf消息构建
- 时间戳处理
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock, patch

# 添加server路径
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestPasswordValidation(unittest.TestCase):
    """测试密码验证函数"""
    
    def test_valid_password(self):
        """测试有效密码"""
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
        """测试空密码"""
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("")
        self.assertFalse(is_valid)
        self.assertIn("空", msg)
        
        is_valid, msg = validate_password(None)
        self.assertFalse(is_valid)
    
    def test_too_short_password(self):
        """测试过短密码"""
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("Ab1!")
        self.assertFalse(is_valid)
        self.assertIn("8", msg)
    
    def test_too_long_password(self):
        """测试过长密码"""
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("A" * 17 + "1!")
        self.assertFalse(is_valid)
        self.assertIn("16", msg)
    
    def test_missing_lowercase(self):
        """测试缺少小写字母"""
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("ABCDEFG1!")
        self.assertFalse(is_valid)
        self.assertIn("小写", msg)
    
    def test_missing_uppercase(self):
        """测试缺少大写字母"""
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("abcdefg1!")
        self.assertFalse(is_valid)
        self.assertIn("大写", msg)
    
    def test_missing_digit(self):
        """测试缺少数字"""
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("Abcdefgh!")
        self.assertFalse(is_valid)
        self.assertIn("数字", msg)
    
    def test_missing_special_char(self):
        """测试缺少特殊字符"""
        from mt5_utils import validate_password
        
        is_valid, msg = validate_password("Abcdefg1")
        self.assertFalse(is_valid)
        self.assertIn("特殊字符", msg)


class TestErrorCodes(unittest.TestCase):
    """测试错误码相关函数"""
    
    def test_error_code_constants(self):
        """测试错误码常量定义"""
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
        """测试已知MT5返回码描述（英文 + 中文，两者保持同步）"""
        from mt5_utils import get_mt5_retcode_desc

        self.assertEqual(get_mt5_retcode_desc(10009), "Request completed (请求已完成)")
        self.assertEqual(get_mt5_retcode_desc(10019), "Not enough money (余额不足)")
        self.assertEqual(get_mt5_retcode_desc(10018), "Market is closed (市场已关闭)")
    
    def test_get_mt5_retcode_desc_unknown(self):
        """测试未知MT5返回码"""
        from mt5_utils import get_mt5_retcode_desc
        
        result = get_mt5_retcode_desc(99999)
        self.assertIn("Unknown", result)
        self.assertIn("99999", result)


class TestTimestamp(unittest.TestCase):
    """测试时间戳函数"""
    
    def test_get_current_timestamp(self):
        """测试获取当前时间戳"""
        import time
        from mt5_utils import get_current_timestamp
        
        before = int(time.time())
        result = get_current_timestamp()
        after = int(time.time())
        
        self.assertGreaterEqual(result, before)
        self.assertLessEqual(result, after)
    
    def test_timestamp_is_integer(self):
        """时间戳应为整数"""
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
        self.assertEqual(deal.volume, 1.0)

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


class TestBuildUserDetail(unittest.TestCase):
    """测试构建用户详情函数"""
    
    def test_build_user_detail_full(self):
        """测试完整用户数据构建"""
        from mt5_utils import build_user_detail
        
        # 模拟MT5用户对象
        mock_user = MagicMock()
        mock_user.Login = 1001
        mock_user.Group = "demo"
        mock_user.Balance = 10000.0
        mock_user.FirstName = "John"
        mock_user.LastName = "Doe"
        mock_user.Email = "john@example.com"
        
        result = build_user_detail(mock_user)
        
        self.assertEqual(result.login, 1001)
        self.assertEqual(result.group, "demo")
        self.assertEqual(result.balance, 10000.0)
        self.assertIn("John", result.name)
        self.assertIn("Doe", result.name)
        self.assertEqual(result.email, "john@example.com")
    
    def test_build_user_detail_missing_fields(self):
        """测试缺少字段时的默认值处理"""
        from mt5_utils import build_user_detail
        
        # 模拟只有部分字段的用户
        mock_user = MagicMock(spec=[])  # 空spec
        
        result = build_user_detail(mock_user)
        
        # 应使用默认值
        self.assertEqual(result.login, 0)
        self.assertEqual(result.group, "")
        self.assertEqual(result.balance, 0.0)


class TestMT5ErrorHandling(unittest.TestCase):
    """测试MT5错误处理"""
    
    @patch('mt5_utils.mt5manager')
    def test_get_mt5_error_code_known(self, mock_mt5):
        """测试已知错误码转换 - 直接透传MT5原始错误码"""
        from mt5_utils import get_mt5_error_code
        
        # MT5 错误码直接透传
        mt5_error = ("Error message", 100)
        
        result = get_mt5_error_code(mt5_error)
        
        # 直接返回原始 MT5 错误码 100
        self.assertEqual(result, 100)
    
    def test_get_mt5_error_code_empty(self):
        """测试空错误"""
        from mt5_utils import get_mt5_error_code, ERROR_GENERIC
        
        result = get_mt5_error_code(None)
        self.assertEqual(result, ERROR_GENERIC)
        
        result = get_mt5_error_code(())
        self.assertEqual(result, ERROR_GENERIC)
    
    @patch('mt5_utils.mt5manager')
    def test_get_mt5_error_message_known(self, mock_mt5):
        """测试已知错误消息获取 - 使用 3004 测试用户已存在错误"""
        from mt5_utils import get_mt5_error_message
        
        # 使用 3004 (MT_RET_USR_LOGIN_EXIST) 测试
        mt5_error = ("Error", 3004)
        
        result = get_mt5_error_message(mt5_error)
        
        # 3004 对应 "该登录账号已存在" 或包含 MT5 错误信息
        self.assertIn("登录账号已存在", result)
    
    def test_get_mt5_error_message_empty(self):
        """测试空错误消息"""
        from mt5_utils import get_mt5_error_message
        
        result = get_mt5_error_message(None)
        self.assertIn("MT5", result)


class TestGoodRetCodes(unittest.TestCase):
    """测试成功返回码列表"""
    
    def test_good_ret_codes_contains_10009(self):
        """10009应在成功码列表中"""
        from mt5_utils import GOOD_RET_CODES
        
        self.assertIn(10009, GOOD_RET_CODES)


class TestRetcodeHints(unittest.TestCase):
    """测试拒单 retcode 排查提示"""

    def test_known_retcode_has_hint(self):
        """常见拒单码应返回可操作提示"""
        from mt5_utils import get_mt5_retcode_hint

        self.assertIn("账户不存在", get_mt5_retcode_hint(10013))
        self.assertIn("休市", get_mt5_retcode_hint(10018))
        self.assertIn("资金不足", get_mt5_retcode_hint(10019))

    def test_unknown_or_invalid_retcode_returns_empty(self):
        """未知/非法 retcode 返回空串而不是抛异常"""
        from mt5_utils import get_mt5_retcode_hint

        self.assertEqual(get_mt5_retcode_hint(99999), "")
        self.assertEqual(get_mt5_retcode_hint(None), "")
        self.assertEqual(get_mt5_retcode_hint("abc"), "")


if __name__ == '__main__':
    unittest.main()
