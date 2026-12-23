# -*- coding: utf-8 -*-
import os
import sys
import pytest
from unittest.mock import Mock, MagicMock, patch, PropertyMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


class TestBaseServiceInit:
    
    def test_init_with_pool(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch('connection_pool.MT5ConnectionPool'):
                from services.base_service import BaseService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {'total': 5, 'available': 5}
                
                service = BaseService(mock_pool)
                
                assert service._pool == mock_pool
                assert hasattr(service, '_thread_local')


class TestBaseServiceErrorCodes:
    
    def test_error_code_constants(self):
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            from mt5_utils import SUCCESS, ERROR_TIMEOUT, ERROR_GENERIC
            
            assert SUCCESS == 0
            assert ERROR_TIMEOUT == 9
            assert ERROR_GENERIC == 2


class TestBaseServiceApiProperty:
    
    def test_api_property_with_connection(self):
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = BaseService(mock_pool)
            mock_conn = Mock()
            mock_conn.api = Mock()
            service._thread_local.current_conn = mock_conn
            
            assert service.api == mock_conn.api
    
    def test_api_property_without_connection(self):
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = BaseService(mock_pool)
            service._thread_local.current_conn = None
            
            with pytest.raises(RuntimeError, match="No active connection"):
                _ = service.api


class TestWithPoolConnectionDecorator:
    
    def test_decorator_gets_and_releases_connection(self):
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService, with_pool_connection
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_conn = Mock()
            
            mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
            mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
            
            class TestService(BaseService):
                @with_pool_connection
                def test_method(self, request, context):
                    assert getattr(self._thread_local, 'current_conn', None) == mock_conn
                    return "success"
            
            service = TestService(mock_pool)
            result = service.test_method(Mock(), Mock())
            
            assert result == "success"
            assert getattr(service._thread_local, 'current_conn', None) is None
    
    def test_decorator_handles_timeout_error(self):
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService, with_pool_connection
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pool.get_connection.side_effect = TimeoutError("Pool exhausted")
            
            class TestService(BaseService):
                @with_pool_connection
                def test_method(self, request, context):
                    return "success"
                
                def _timeout_error_response(self, method_name, error_msg):
                    return {"error": "timeout", "method": method_name}
            
            service = TestService(mock_pool)
            result = service.test_method(Mock(), Mock())
            
            assert result == {"error": "timeout", "method": "test_method"}
    
    def test_decorator_handles_generic_exception(self):
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService, with_pool_connection
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            mock_conn = Mock()
            mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
            mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
            
            class TestService(BaseService):
                @with_pool_connection
                def test_method(self, request, context):
                    raise ValueError("Something went wrong")
                
                def _unknown_error_response(self, method_name, error_msg):
                    return {"error": "unknown", "method": method_name, "msg": error_msg}
            
            service = TestService(mock_pool)
            result = service.test_method(Mock(), Mock())
            
            assert result["error"] == "unknown"
            assert result["method"] == "test_method"
            assert "Something went wrong" in result["msg"]


class TestBaseServiceHelperMethods:
    
    def test_get_current_timestamp(self):
        with patch('services.base_service.get_current_timestamp') as mock_ts:
            mock_ts.return_value = 1704067200
            
            from services.base_service import get_current_timestamp
            result = get_current_timestamp()
            
            assert result == 1704067200
    
    def test_timeout_error_response_not_implemented(self):
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = BaseService(mock_pool)
            
            with pytest.raises(NotImplementedError):
                service._timeout_error_response("unknown_method", "error")
    
    def test_unknown_error_response_not_implemented(self):
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = BaseService(mock_pool)
            
            with pytest.raises(NotImplementedError):
                service._unknown_error_response("unknown_method", "error")
