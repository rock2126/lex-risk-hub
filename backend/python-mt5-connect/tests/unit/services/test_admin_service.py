# -*- coding: utf-8 -*-
import os
import sys
import pytest
from unittest.mock import Mock, MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


class TestAdminServiceInit:
    
    def test_init_with_pool_only(self):
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(mock_pool)
                
                assert len(service.METHODS) > 0
                assert "AddUser" in service.METHODS
                assert "UpdateUser" in service.METHODS
                assert "UpsertSymbol" in service.METHODS
                assert "DeleteSymbol" in service.METHODS
                assert "GetSpreadConfig" in service.METHODS
                assert "UpdateSpread" in service.METHODS
                assert "Deposit" not in service.METHODS
                assert "Withdraw" not in service.METHODS
    
    def test_init_with_cache(self):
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
    
    def test_invalidate_user_cache(self):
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
                    service._invalidate_symbol_cache()
                    
                    mock_cache.delete.assert_called_once_with("symbols:all")


class TestAdminServiceGetAdminConnection:
    
    def test_get_admin_connection_with_pool(self):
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
                
                assert service._admin_lock is not None
    
    def test_get_admin_connection_without_config(self):
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                from services.admin_service import AdminService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(mock_pool)
                
                with pytest.raises(Exception, match="AdminAPI not configured"):
                    with service._get_admin_connection():
                        pass

    def test_admin_connect_passes_five_args_and_shutdown_disconnects(self):
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                with patch('services.admin_service.mt5manager') as mock_mt5:
                    from services.admin_service import AdminService

                    mock_api = Mock()
                    mock_api.Connect.return_value = True
                    mock_mt5.AdminAPI.return_value = mock_api

                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}

                    service = AdminService(
                        mock_pool,
                        admin_host="10.18.208.241",
                        admin_port=443,
                        admin_login=1000,
                        admin_password="secret",
                        admin_timeout_ms=30000,
                    )

                    with service._get_admin_connection() as api:
                        assert api is mock_api

                    mock_api.Connect.assert_called_once_with(
                        "10.18.208.241:443",
                        1000,
                        "secret",
                        0,
                        30000,
                    )

                    service.shutdown()
                    mock_api.Disconnect.assert_called_once()
                    assert service._admin_api is None


class TestParseRights:
    
    def test_parse_rights_empty(self):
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
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.BaseService.__init__'):
                with patch('services.admin_service.mt5manager') as mock_mt5:
                    from services.admin_service import AdminService
                    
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
                    
                    enum_value = MockEnUsersRights.USER_RIGHT_ENABLED
                    result = service._parse_rights(enum_value)
                    
                    assert result == MockEnUsersRights.USER_RIGHT_DEFAULT


class TestAddUser:
    
    def test_add_user_invalid_group(self):
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = AdminService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 12345
                request.group = ""
                request.name = "Test User"
                
                response = service.AddUser(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Group" in response.ret_msg


class TestUpdateUser:
    
    def test_update_user_invalid_login(self):
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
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


class TestUpsertSymbol:
    
    def test_upsert_symbol_invalid_name(self):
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
                
                response = service.UpsertSymbol(request, Mock())
                
                assert response.ret_code == 3


class TestDeleteSymbol:
    
    def test_delete_symbol_invalid_name(self):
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
                
                assert response.ret_code == 3


class TestAdminServiceErrorResponses:
    
    def test_timeout_error_response_add_user(self):
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService
                from mt5_utils import ERROR_TIMEOUT
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(mock_pool)
                response = service._timeout_error_response("AddUser", "Pool timeout")
                
                assert response.ret_code == ERROR_TIMEOUT
                assert "timeout" in response.ret_msg.lower() or "Pool timeout" in response.ret_msg
    
    def test_unknown_error_response_update_user(self):
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                from services.admin_service import AdminService
                from mt5_utils import ERROR_GENERIC
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = AdminService(mock_pool)
                response = service._unknown_error_response("UpdateUser", "System error")
                
                assert response.ret_code == ERROR_GENERIC
                assert "System error" in response.ret_msg or "系统异常" in response.ret_msg
