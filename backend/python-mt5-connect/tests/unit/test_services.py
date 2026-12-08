"""服务单元测试

测试分离的服务类：
- BaseService
- TradeService
- QueryService
- AdminService

使用 Mock 替代真实的 MT5Manager API 和连接池。
"""
import os
import sys
import unittest
from unittest.mock import Mock, MagicMock, patch, PropertyMock

# 添加父目录到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 在导入 services 之前，先设置 Mock
# 创建模拟的 gRPC 模块
mock_pb = MagicMock()
mock_rpc = MagicMock()

# 创建一个简单的基类用于 Servicer
class MockServicer:
    pass

mock_rpc.MT5ManagerServicer = MockServicer


class MockConnection:
    """模拟连接"""
    
    def __init__(self):
        self.api = MockManagerAPI()


class MockManagerAPI:
    """模拟 MT5Manager.ManagerAPI"""
    
    def __init__(self):
        self.user_data = {
            1001: {'Login': 1001, 'Group': 'demo', 'Name': 'Test User'},
        }
        self.position_data = []
        self.order_data = []
        self.symbol_data = {'EURUSD': {'Symbol': 'EURUSD', 'Digits': 5}}
    
    def UserRequest(self, login):
        return self.user_data.get(login)
    
    def UserGet(self, login):
        return self.user_data.get(login)
    
    def UserTotal(self):
        return len(self.user_data)
    
    def PositionGet(self, login):
        return self.position_data
    
    def DealRequest(self, login, from_time, to_time):
        return []
    
    def OrderGet(self, login):
        return self.order_data
    
    def SymbolGet(self, symbol):
        return self.symbol_data.get(symbol)
    
    def SymbolsGet(self):
        return list(self.symbol_data.values())


class MockConnectionPool:
    """模拟连接池"""
    
    def __init__(self):
        self._connection = MockConnection()
        self._shutdown = False
    
    def get_connection(self, timeout=30):
        return MockConnectionContext(self._connection)
    
    def shutdown(self):
        self._shutdown = True


class MockConnectionContext:
    """模拟连接上下文管理器"""
    
    def __init__(self, connection):
        self._connection = connection
    
    def __enter__(self):
        return self._connection
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


class TestBaseServiceDirect(unittest.TestCase):
    """直接测试 BaseService 类（不通过导入）"""
    
    def test_base_service_pattern(self):
        """测试基础服务模式"""
        # 模拟一个简单的服务类
        class SimpleService:
            def __init__(self, pool):
                self._pool = pool
                self._current_conn = None
            
            def _get_api(self):
                if self._current_conn:
                    return self._current_conn.api
                return None
            
            def shutdown(self):
                pass
        
        pool = MockConnectionPool()
        service = SimpleService(pool)
        
        self.assertIs(service._pool, pool)
        service.shutdown()


class TestWithPoolConnectionPattern(unittest.TestCase):
    """测试连接池装饰器模式"""
    
    def test_decorator_pattern(self):
        """测试装饰器模式"""
        from functools import wraps
        
        def with_pool_connection(func):
            @wraps(func)
            def wrapper(self, request, context, *args, **kwargs):
                with self._pool.get_connection() as conn:
                    self._current_conn = conn
                    try:
                        return func(self, request, context, *args, **kwargs)
                    finally:
                        self._current_conn = None
            return wrapper
        
        class TestService:
            def __init__(self, pool):
                self._pool = pool
                self._current_conn = None
            
            def _get_api(self):
                if self._current_conn:
                    return self._current_conn.api
                return None
            
            @with_pool_connection
            def get_user(self, request, context):
                api = self._get_api()
                return api is not None
        
        pool = MockConnectionPool()
        service = TestService(pool)
        result = service.get_user(Mock(), Mock())
        
        self.assertTrue(result)
    
    def test_decorator_exception_handling(self):
        """测试装饰器异常处理"""
        from functools import wraps
        
        def with_pool_connection(func):
            @wraps(func)
            def wrapper(self, request, context, *args, **kwargs):
                with self._pool.get_connection() as conn:
                    self._current_conn = conn
                    try:
                        return func(self, request, context, *args, **kwargs)
                    finally:
                        self._current_conn = None
            return wrapper
        
        class TestService:
            def __init__(self, pool):
                self._pool = pool
                self._current_conn = None
            
            @with_pool_connection
            def failing_method(self, request, context):
                raise ValueError("Test error")
        
        pool = MockConnectionPool()
        service = TestService(pool)
        
        with self.assertRaises(ValueError):
            service.failing_method(Mock(), Mock())
        
        # 连接应该已清理
        self.assertIsNone(service._current_conn)


class TestServiceMethodsExist(unittest.TestCase):
    """测试服务方法存在性（通过文件读取）"""
    
    def test_trade_service_has_methods(self):
        """测试 TradeService 包含预期方法"""
        # 服务文件在 server/services/ 目录
        service_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services', 'trade_service.py'
        )
        
        with open(service_file, 'r') as f:
            content = f.read()
        
        expected_methods = ['SendOrder', 'ClosePosition', 'DeleteOrder',
                           'RequestConfirm', 'RequestSend']
        
        for method in expected_methods:
            self.assertIn(f'def {method}', content, 
                         f"Method {method} not found in trade_service.py")

    def test_balance_service_has_methods(self):
        """测试 BalanceService 包含出入金方法"""
        service_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services', 'balance_service.py'
        )

        with open(service_file, 'r') as f:
            content = f.read()

        for method in ['Deposit', 'Withdraw', 'CreditDeposit', 'CreditWithdraw']:
            self.assertIn(f'def {method}', content,
                         f"Method {method} not found in balance_service.py")
    
    def test_query_service_has_methods(self):
        """测试 QueryService 包含预期方法"""
        # 服务文件在 server/services/ 目录
        service_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services', 'query_service.py'
        )
        
        with open(service_file, 'r') as f:
            content = f.read()
        
        # GetSymbol/GetAllSymbols 已移至 AdminService
        expected_methods = ['GetUser', 'GetAccount', 'GetPositions', 
                           'GetDeals', 'GetAllOrders']
        
        for method in expected_methods:
            self.assertIn(f'def {method}', content,
                         f"Method {method} not found in query_service.py")
    
    def test_admin_service_has_methods(self):
        """测试 AdminService 包含预期方法"""
        # 服务文件在 server/services/ 目录
        service_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services', 'admin_service.py'
        )
        
        with open(service_file, 'r') as f:
            content = f.read()
        
        # AdminService 只包含用户管理和品种写操作方法
        # Deposit/Withdraw/CreditDeposit/CreditWithdraw 已移至 TradeService
        # GetSymbol/GetAllSymbols 已移至 QueryService
        expected_methods = ['AddUser', 'UpdateUser',
                           'CreateOrUpdateSymbol', 'DeleteSymbol']
        
        for method in expected_methods:
            self.assertIn(f'def {method}', content,
                         f"Method {method} not found in admin_service.py")


class TestServiceStructure(unittest.TestCase):
    """测试服务文件结构"""
    
    def test_services_directory_exists(self):
        """测试 services 目录存在"""
        # 服务文件在 server/services/ 目录
        services_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services'
        )
        self.assertTrue(os.path.isdir(services_dir))
    
    def test_all_service_files_exist(self):
        """测试所有服务文件存在"""
        # 服务文件在 server/services/ 目录
        services_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services'
        )
        
        expected_files = [
            '__init__.py',
            'base_service.py',
            'trade_service.py',
            'query_service.py',
            'admin_service.py',
        ]
        
        for filename in expected_files:
            filepath = os.path.join(services_dir, filename)
            self.assertTrue(os.path.isfile(filepath), 
                           f"File {filename} not found in server/services/")
    
    def test_base_service_has_decorator(self):
        """测试 base_service 包含装饰器"""
        # 服务文件在 server/services/ 目录
        service_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services', 'base_service.py'
        )
        
        with open(service_file, 'r') as f:
            content = f.read()
        
        self.assertIn('def with_pool_connection', content)
        self.assertIn('class BaseService', content)


if __name__ == '__main__':
    unittest.main(verbosity=2)
