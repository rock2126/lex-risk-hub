import os
import sys
import unittest
from unittest.mock import Mock, MagicMock, patch, PropertyMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

mock_pb = MagicMock()
mock_rpc = MagicMock()

class MockServicer:
    pass

mock_rpc.MT5ManagerServicer = MockServicer


class MockConnection:
    
    def __init__(self):
        self.api = MockManagerAPI()


class MockManagerAPI:
    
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
    
    def __init__(self):
        self._connection = MockConnection()
        self._shutdown = False
    
    def get_connection(self, timeout=30):
        return MockConnectionContext(self._connection)
    
    def shutdown(self):
        self._shutdown = True


class MockConnectionContext:
    
    def __init__(self, connection):
        self._connection = connection
    
    def __enter__(self):
        return self._connection
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


class TestBaseServiceDirect(unittest.TestCase):
    
    def test_base_service_pattern(self):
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
    
    def test_decorator_pattern(self):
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
        
        self.assertIsNone(service._current_conn)


class TestServiceMethodsExist(unittest.TestCase):
    
    def test_trade_service_has_methods(self):
        service_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services', 'trade_service.py'
        )
        
        with open(service_file, 'r') as f:
            content = f.read()
        
        expected_methods = [
            'SendOrder', 'ModifyOrder', 'ModifyPosition', 'CancelOrder', 'ClosePosition',
            'DealerGetRequest', 'DealerLockRequest', 'DealerAnswerRequest',
        ]
        
        for method in expected_methods:
            self.assertIn(f'def {method}', content, 
                         f"Method {method} not found in trade_service.py")

    def test_balance_service_has_methods(self):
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
        service_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services', 'query_service.py'
        )
        
        with open(service_file, 'r') as f:
            content = f.read()
        
        expected_methods = ['GetUser', 'GetAccount', 'GetPositions',
                           'GetDeals', 'GetOpenOrders', 'GetHistoryOrders']
        
        for method in expected_methods:
            self.assertIn(f'def {method}', content,
                         f"Method {method} not found in query_service.py")
    
    def test_admin_service_has_methods(self):
        service_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services', 'admin_service.py'
        )
        
        with open(service_file, 'r') as f:
            content = f.read()
        
        expected_methods = ['AddUser', 'UpdateUser',
                           'UpsertSymbol', 'DeleteSymbol']
        
        for method in expected_methods:
            self.assertIn(f'def {method}', content,
                         f"Method {method} not found in admin_service.py")


class TestServiceStructure(unittest.TestCase):
    
    def test_services_directory_exists(self):
        services_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'server', 'services'
        )
        self.assertTrue(os.path.isdir(services_dir))
    
    def test_all_service_files_exist(self):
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
