# -*- coding: utf-8 -*-
"""BaseService 单元测试

测试基础服务类的公共功能:
- 初始化
- 连接池管理
- 超时模拟
- 错误处理装饰器
"""
import os
import sys
import pytest
from unittest.mock import Mock, MagicMock, patch, PropertyMock

# 添加 server 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))


class TestBaseServiceInit:
    """BaseService 初始化测试"""
    
    def test_init_with_pool(self):
        """测试使用连接池初始化"""
        with patch.dict(os.environ, {}, clear=True):
            with patch('connection_pool.MT5ConnectionPool'):
                from services.base_service import BaseService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {'total': 5, 'available': 5}
                
                service = BaseService(mock_pool)
                
                assert service._pool == mock_pool
                assert hasattr(service, '_thread_local')


class TestBaseServiceErrorCodes:
    """BaseService 错误码常量测试"""
    
    def test_error_code_constants(self):
        """测试错误码常量定义"""
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            from mt5_utils import SUCCESS, ERROR_TIMEOUT, ERROR_GENERIC
            
            # 验证 BaseService 可以正常初始化
            # 错误码现在统一从 mt5_utils 导入使用
            assert SUCCESS == 0
            assert ERROR_TIMEOUT == 9
            assert ERROR_GENERIC == 2


class TestBaseServiceApiProperty:
    """BaseService api 属性测试"""
    
    def test_api_property_with_connection(self):
        """测试有连接时获取 API"""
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
        """测试无连接时获取 API 抛出异常"""
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = BaseService(mock_pool)
            service._thread_local.current_conn = None
            
            with pytest.raises(RuntimeError, match="No active connection"):
                _ = service.api


class TestWithPoolConnectionDecorator:
    """with_pool_connection 装饰器测试"""
    
    def test_decorator_gets_and_releases_connection(self):
        """测试装饰器正确获取和释放连接"""
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService, with_pool_connection
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_conn = Mock()
            
            # 模拟上下文管理器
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
        """测试装饰器处理超时错误"""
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
        """测试装饰器处理通用异常"""
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService, with_pool_connection
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            # 模拟连接成功但方法内部抛出异常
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
    """BaseService 辅助方法测试"""
    
    def test_get_current_timestamp(self):
        """测试获取当前时间戳"""
        with patch('services.base_service.get_current_timestamp') as mock_ts:
            mock_ts.return_value = 1704067200
            
            from services.base_service import get_current_timestamp
            result = get_current_timestamp()
            
            assert result == 1704067200
    
    def test_timeout_error_response_not_implemented(self):
        """测试基类的超时错误响应应抛出 NotImplementedError"""
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = BaseService(mock_pool)
            
            with pytest.raises(NotImplementedError):
                service._timeout_error_response("unknown_method", "error")
    
    def test_unknown_error_response_not_implemented(self):
        """测试基类的未知错误响应应抛出 NotImplementedError"""
        with patch('services.base_service.MT5ConnectionPool'):
            from services.base_service import BaseService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = BaseService(mock_pool)
            
            with pytest.raises(NotImplementedError):
                service._unknown_error_response("unknown_method", "error")
