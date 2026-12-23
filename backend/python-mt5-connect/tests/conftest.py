import os
import sys
import pytest
from unittest.mock import MagicMock

mock_mt5manager = MagicMock()
mock_mt5manager.ManagerAPI = MagicMock
sys.modules['MT5Manager'] = mock_mt5manager

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'server'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'server', 'pb2'))


def pytest_configure(config):
    config.addinivalue_line("markers", "requires_redis: requires Redis connection")
    config.addinivalue_line("markers", "requires_mt5: requires MT5 server")
    config.addinivalue_line("markers", "requires_mq: requires Message Queue")


_session_exitstatus = 0


def pytest_sessionfinish(session, exitstatus):
    global _session_exitstatus
    _session_exitstatus = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_session_exitstatus)


def pytest_collection_modifyitems(config, items):
    skip_integration = pytest.mark.skip(reason="Set RUN_INTEGRATION=true to run")
    skip_mt5 = pytest.mark.skip(reason="Set MT5_AVAILABLE=true to run")
    skip_redis = pytest.mark.skip(reason="Set REDIS_AVAILABLE=false 已禁用 Redis 测试")
    skip_stress = pytest.mark.skip(reason="Set RUN_STRESS=true to run")
    
    for item in items:
        if "integration" in item.keywords and not os.environ.get("RUN_INTEGRATION"):
            item.add_marker(skip_integration)
        
        if "requires_mt5" in item.keywords and os.environ.get("MT5_AVAILABLE", "true").lower() == "false":
            item.add_marker(skip_mt5)
        
        if "requires_redis" in item.keywords and os.environ.get("REDIS_AVAILABLE", "true").lower() == "false":
            item.add_marker(skip_redis)
        
        if "stress" in item.keywords and not os.environ.get("RUN_STRESS"):
            item.add_marker(skip_stress)


DEFAULT_MT5_HOST = "127.0.0.1"
DEFAULT_MT5_PORT = 9001

@pytest.fixture(scope="session")
def grpc_host():
    return os.environ.get("MT5_HOST", DEFAULT_MT5_HOST)


@pytest.fixture(scope="session")
def grpc_port():
    return int(os.environ.get("MT5_PORT", DEFAULT_MT5_PORT))


def _endpoint_reachable(host: str, port: int, timeout: float = 5.0) -> bool:
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session")
def grpc_channel(grpc_host, grpc_port):
    if not _endpoint_reachable(grpc_host, grpc_port):
        pytest.skip(f"MT5 gRPC 端点 {grpc_host}:{grpc_port} 不可达（DNS/TCP 预检失败），"
                    f"跳过 E2E；设置可达的 MT5_HOST/MT5_PORT 后可执行")
    import grpc
    channel = grpc.insecure_channel(f"{grpc_host}:{grpc_port}")
    yield channel
    channel.close()


@pytest.fixture(scope="session")
def grpc_stub(grpc_channel):
    try:
        import mt5_service_pb2_grpc as rpc
    except ImportError:
        from pb2 import mt5_service_pb2_grpc as rpc
    return rpc.MT5ManagerStub(grpc_channel)


@pytest.fixture(scope="session")
def redis_client():
    import redis
    host = os.environ.get("REDIS_HOST", "localhost")
    port = int(os.environ.get("REDIS_PORT", "6379"))
    db = int(os.environ.get("REDIS_TEST_DB", "15"))
    
    client = redis.Redis(host=host, port=port, db=db, decode_responses=True)
    yield client
    
    client.flushdb()
    client.close()


@pytest.fixture
def mock_mt5_api():
    from unittest.mock import MagicMock
    
    api = MagicMock()
    api.connected = True
    api.UserTotal.return_value = 100
    api.UserRequest.return_value = {
        'Login': 1001,
        'Group': 'demo',
        'Name': 'Test User',
        'Balance': 10000.0
    }
    api.SymbolsGet.return_value = [
        {'Symbol': 'EURUSD', 'Digits': 5},
        {'Symbol': 'GBPUSD', 'Digits': 5},
    ]
    
    return api


@pytest.fixture
def mock_connection_pool(mock_mt5_api):
    from unittest.mock import MagicMock
    
    class MockConnection:
        def __init__(self, api):
            self.api = api
    
    class MockConnectionContext:
        def __init__(self, conn):
            self._conn = conn
        
        def __enter__(self):
            return self._conn
        
        def __exit__(self, *args):
            return False
    
    pool = MagicMock()
    conn = MockConnection(mock_mt5_api)
    pool.get_connection.return_value = MockConnectionContext(conn)
    
    return pool
