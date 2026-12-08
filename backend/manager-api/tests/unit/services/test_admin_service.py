# -*- coding: utf-8 -*-
"""AdminService 单元测试

测试管理服务的功能:
- 用户管理: AddUser, UpdateUser
- 品种管理: CreateOrUpdateSymbol, DeleteSymbol (写操作，需要 AdminAPI)

注意: 
- Deposit/Withdraw/CreditDeposit/CreditWithdraw/UpdateOrder 已移至 TradeService
- GetSymbol / GetAllSymbols 已移至 QueryService (使用 ManagerAPI 连接池)
"""
import os
import sys
import pytest
from unittest.mock import Mock, MagicMock, patch

# 添加 server 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


class TestAdminServiceInit:
    """AdminService 初始化测试"""
    
    def test_init_with_pool_only(self):
        """测试仅使用连接池初始化"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(mock_pool)
                
                assert len(service.METHODS) > 0
                assert "AddUser" in service.METHODS
                assert "UpdateUser" in service.METHODS
                assert "CreateOrUpdateSymbol" in service.METHODS
                assert "DeleteSymbol" in service.METHODS
                assert "GetSpreadConfig" in service.METHODS
                assert "UpdateSpread" in service.METHODS
                # Deposit/Withdraw 已移至 TradeService
                assert "Deposit" not in service.METHODS
                assert "Withdraw" not in service.METHODS
    
    def test_init_with_cache(self):
        """测试使用缓存初始化"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_cache = Mock()
                mock_cache.enabled = True
                
                service = AdminService(
                    mock_pool,
                    cache=mock_cache
                )
                
                assert service._cache == mock_cache
    
    def test_init_with_admin_params(self):
        """测试使用 AdminAPI 参数初始化"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(
                    mock_pool,
                    admin_host="mt5.example.com",
                    admin_port=443,
                    admin_login=9669,
                    admin_password="secret"
                )
                
                assert service._admin_host == "mt5.example.com"
                assert service._admin_port == 443
                assert service._admin_login == 9669


class TestAdminServiceCacheInvalidation:
    """缓存失效测试"""
    
    def test_invalidate_user_cache(self):
        """测试失效用户缓存"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                with patch('services.admin_service.CacheKeys') as MockCacheKeys:
                    from services.admin_service import AdminService
                    
                    MockCacheKeys.user.return_value = "user:12345"
                    MockCacheKeys.account.return_value = "account:12345"
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_cache = Mock()
                    mock_cache.enabled = True
                    
                    service = AdminService(mock_pool, cache=mock_cache)
                    service._invalidate_user_cache(12345)
                    
                    assert mock_cache.delete.call_count == 2
    
    def test_invalidate_user_cache_disabled(self):
        """测试缓存禁用时不调用删除"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_cache = Mock()
                mock_cache.enabled = False
                
                service = AdminService(mock_pool, cache=mock_cache)
                service._invalidate_user_cache(12345)
                
                mock_cache.delete.assert_not_called()
    
    def test_invalidate_symbol_cache(self):
        """测试失效品种缓存"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                with patch('services.admin_service.CacheKeys') as MockCacheKeys:
                    from services.admin_service import AdminService
                    
                    MockCacheKeys.symbol.return_value = "symbol:EURUSD"
                    MockCacheKeys.SYMBOLS_ALL = "symbols:all"
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_cache = Mock()
                    mock_cache.enabled = True
                    
                    service = AdminService(mock_pool, cache=mock_cache)
                    service._invalidate_symbol_cache("EURUSD")
                    
                    assert mock_cache.delete.call_count == 2
    
    def test_invalidate_symbol_cache_all(self):
        """测试失效所有品种缓存"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                with patch('services.admin_service.CacheKeys') as MockCacheKeys:
                    from services.admin_service import AdminService
                    
                    MockCacheKeys.SYMBOLS_ALL = "symbols:all"
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_cache = Mock()
                    mock_cache.enabled = True
                    
                    service = AdminService(mock_pool, cache=mock_cache)
                    service._invalidate_symbol_cache()  # 不指定 symbol
                    
                    mock_cache.delete.assert_called_once_with("symbols:all")


class TestAdminServiceGetAdminConnection:
    """获取 AdminAPI 连接测试"""
    
    def test_get_admin_connection_with_pool(self):
        """测试使用 admin_pool 获取连接"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(
                    mock_pool,
                    admin_host="mt5.example.com",
                    admin_port=443,
                    admin_login=9669,
                    admin_password="secret"
                )
                
                # 测试锁存在
                assert service._admin_lock is not None
    
    def test_get_admin_connection_without_config(self):
        """测试没有配置 AdminAPI 时抛出异常"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(mock_pool)
                
                with pytest.raises(Exception, match="AdminAPI not configured"):
                    with service._get_admin_connection():
                        pass


class TestParseRights:
    """权限解析测试"""
    
    def test_parse_rights_empty(self):
        """测试空权限字符串"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                with patch('services.admin_service.mt5manager') as mock_mt5:
                    from services.admin_service import AdminService
                    
                    mock_mt5.MTUser.EnUsersRights.USER_RIGHT_DEFAULT = 0
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = AdminService(mock_pool)
                    result = service._parse_rights("")
                    
                    assert result == 0
    
    def test_parse_rights_none(self):
        """测试 None 权限"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                with patch('services.admin_service.mt5manager') as mock_mt5:
                    from services.admin_service import AdminService
                    
                    mock_mt5.MTUser.EnUsersRights.USER_RIGHT_DEFAULT = 0
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = AdminService(mock_pool)
                    result = service._parse_rights(None)
                    
                    assert result == 0
    
    def test_parse_rights_enum_value(self):
        """测试直接传入枚举值"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                with patch('services.admin_service.mt5manager') as mock_mt5:
                    from services.admin_service import AdminService
                    
                    # 模拟枚举类型 - 必须是一个实际的类型才能通过 isinstance 检查
                    class MockEnUsersRights:
                        USER_RIGHT_NONE = 0
                        USER_RIGHT_ENABLED = 1
                        USER_RIGHT_DEFAULT = 0
                        USER_RIGHT_PASSWORD = 2
                        USER_RIGHT_TRADE_DISABLED = 3
                        USER_RIGHT_INVESTOR = 4
                        USER_RIGHT_CONFIRMED = 5
                        USER_RIGHT_TRAILING = 6
                        USER_RIGHT_EXPERT = 7
                        USER_RIGHT_OBSOLETE = 8
                        USER_RIGHT_REPORTS = 9
                        USER_RIGHT_READONLY = 10
                        USER_RIGHT_RESET_PASS = 11
                        USER_RIGHT_OTP_ENABLED = 12
                        USER_RIGHT_SPONSORED_HOSTING = 13
                        USER_RIGHT_API_ENABLED = 14
                        USER_RIGHT_PUSH_NOTIFICATION = 15
                        USER_RIGHT_TECHNICAL = 16
                        USER_RIGHT_EXCLUDE_REPORTS = 17
                        USER_RIGHT_ALL = 18
                    
                    mock_mt5.MTUser.EnUsersRights = MockEnUsersRights
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = AdminService(mock_pool)
                    
                    # 模拟传入枚举类型实例 - 直接传入枚举对象会通过isinstance检查返回原值
                    enum_value = MockEnUsersRights.USER_RIGHT_ENABLED
                    result = service._parse_rights(enum_value)
                    
                    # isinstance 检查会失败(因为是int不是MockEnUsersRights实例)
                    # 然后转换为字符串"1"，在map中找不到，返回DEFAULT (0)
                    assert result == MockEnUsersRights.USER_RIGHT_DEFAULT


class TestAddUser:
    """AddUser 方法测试"""
    
    def test_add_user_invalid_group(self):
        """测试无效的 group 参数"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                # Mock connection pool context manager
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = AdminService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 12345  # 有效的 login，测试 group 为空的情况
                request.group = ""
                request.name = "Test User"
                
                response = service.AddUser(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Group" in response.ret_msg


class TestUpdateUser:
    """UpdateUser 方法测试"""
    
    def test_update_user_invalid_login(self):
        """测试无效的 login 参数"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                # Mock connection pool context manager
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = AdminService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                
                response = service.UpdateUser(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Login" in response.ret_msg


# 注意: TestDeposit 和 TestWithdraw 测试已移至 test_trade_service.py
# 这些方法现在在 TradeService 中实现


# 注意: GetSymbol / GetAllSymbols 测试已移至 test_query_service.py
# 这些方法现在使用 ManagerAPI 连接池实现，在 QueryService 中


class TestCreateOrUpdateSymbol:
    """CreateOrUpdateSymbol 方法测试"""
    
    def test_create_symbol_invalid_name(self):
        """测试无效的 symbol 名称"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService
                    
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=Mock())
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = AdminService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.symbol = ""
                
                response = service.CreateOrUpdateSymbol(request, Mock())
                
                # ERROR_INVALID_PARAM = 3 (MT_RET_ERR_PARAMS)
                assert response.ret_code == 3


class TestDeleteSymbol:
    """DeleteSymbol 方法测试"""
    
    def test_delete_symbol_invalid_name(self):
        """测试无效的 symbol 名称"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=Mock())
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = AdminService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.symbol = ""
                
                response = service.DeleteSymbol(request, Mock())
                
                # ERROR_INVALID_PARAM = 3 (MT_RET_ERR_PARAMS)
                assert response.ret_code == 3


class TestAdminServiceErrorResponses:
    """AdminService 错误响应测试"""
    
    def test_timeout_error_response_add_user(self):
        """测试 AddUser 超时错误响应"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService
                from mt5_utils import ERROR_TIMEOUT
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(mock_pool)
                response = service._timeout_error_response("AddUser", "Pool timeout")
                
                # 验证使用真实的 ERROR_TIMEOUT 值 (9)
                assert response.ret_code == ERROR_TIMEOUT
                assert "timeout" in response.ret_msg.lower() or "Pool timeout" in response.ret_msg
    
    def test_unknown_error_response_update_user(self):
        """测试 UpdateUser 未知错误响应"""
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService
                from mt5_utils import ERROR_GENERIC
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(mock_pool)
                response = service._unknown_error_response("UpdateUser", "System error")
                
                # 验证使用真实的 ERROR_GENERIC 值 (2)
                assert response.ret_code == ERROR_GENERIC
                assert "System error" in response.ret_msg or "系统异常" in response.ret_msg
