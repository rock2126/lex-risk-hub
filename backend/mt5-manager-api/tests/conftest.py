"""pytest全局配置和fixtures

提供共享的测试fixture和配置
"""
import os
import sys
import pytest
from unittest.mock import MagicMock

# Mock MT5Manager before any imports that might use it
mock_mt5manager = MagicMock()
mock_mt5manager.ManagerAPI = MagicMock
sys.modules['MT5Manager'] = mock_mt5manager

# 添加server目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'server'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'server', 'pb2'))


def pytest_configure(config):
    """注册自定义markers"""
    config.addinivalue_line("markers", "requires_redis: requires Redis connection")
    config.addinivalue_line("markers", "requires_mt5: requires MT5 server")
    config.addinivalue_line("markers", "requires_mq: requires Message Queue")


_session_exitstatus = 0


def pytest_sessionfinish(session, exitstatus):
    global _session_exitstatus
    _session_exitstatus = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    """强制退出，绕过解释器终结阶段的挂死。

    部分测试会创建带后台 daemon 线程的对象（连接池健康检查、TickSink flush、
    EventDispatcher 僵尸清理等），全量套件跑完后这些线程会卡死 CPython 的
    解释器终结（表现为 pytest 打完 summary 后进程不退出，CI 300s 超时 exit 124，
    faulthandler 显示主线程停在 <no Python frame> 的原生终结代码里）。
    走到 unconfigure(trylast) 时 junit xml、coverage 报告、终端 summary 均已
    写完，os._exit 是安全的。
    """
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_session_exitstatus)


def pytest_collection_modifyitems(config, items):
    """根据环境变量跳过某些测试
    
    默认启用 MT5 测试，设置 MT5_AVAILABLE=false 可禁用
    """
    skip_integration = pytest.mark.skip(reason="Set RUN_INTEGRATION=true to run")
    skip_mt5 = pytest.mark.skip(reason="Set MT5_AVAILABLE=true to run")
    skip_redis = pytest.mark.skip(reason="Set REDIS_AVAILABLE=false 已禁用 Redis 测试")
    skip_stress = pytest.mark.skip(reason="Set RUN_STRESS=true to run")
    
    for item in items:
        # 跳过集成测试
        if "integration" in item.keywords and not os.environ.get("RUN_INTEGRATION"):
            item.add_marker(skip_integration)
        
        # MT5 测试默认启用，设置 MT5_AVAILABLE=false 禁用
        if "requires_mt5" in item.keywords and os.environ.get("MT5_AVAILABLE", "true").lower() == "false":
            item.add_marker(skip_mt5)
        
        # Redis 测试默认启用（integration/conftest.py 内置 fakeredis 兜底），
        # 设置 REDIS_AVAILABLE=false 可禁用
        if "requires_redis" in item.keywords and os.environ.get("REDIS_AVAILABLE", "true").lower() == "false":
            item.add_marker(skip_redis)
        
        # 跳过压力测试
        if "stress" in item.keywords and not os.environ.get("RUN_STRESS"):
            item.add_marker(skip_stress)


# ============== 共享 Fixtures ==============

# 默认连接远程 MT5 服务器
DEFAULT_MT5_HOST = "127.0.0.1"
DEFAULT_MT5_PORT = 9001

@pytest.fixture(scope="session")
def grpc_host():
    """gRPC服务器地址"""
    return os.environ.get("MT5_HOST", DEFAULT_MT5_HOST)


@pytest.fixture(scope="session")
def grpc_port():
    """gRPC服务器端口"""
    return int(os.environ.get("MT5_PORT", DEFAULT_MT5_PORT))


def _endpoint_reachable(host: str, port: int, timeout: float = 5.0) -> bool:
    """DNS 解析 + TCP 连接预检"""
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session")
def grpc_channel(grpc_host, grpc_port):
    """共享的gRPC channel

    端点不可达（DNS 失败/无法建连）时整体 skip 而不是让每个用例报
    UNAVAILABLE —— GitHub 托管 runner 不在 VPC 内，且默认 ELB 域名
    可能随基础设施变更失效；提供可达的 MT5_HOST 时照常执行。
    """
    if not _endpoint_reachable(grpc_host, grpc_port):
        pytest.skip(f"MT5 gRPC 端点 {grpc_host}:{grpc_port} 不可达（DNS/TCP 预检失败），"
                    f"跳过 E2E；设置可达的 MT5_HOST/MT5_PORT 后可执行")
    import grpc
    channel = grpc.insecure_channel(f"{grpc_host}:{grpc_port}")
    yield channel
    channel.close()


@pytest.fixture(scope="session")
def grpc_stub(grpc_channel):
    """共享的gRPC stub"""
    try:
        import mt5_service_pb2_grpc as rpc
    except ImportError:
        from pb2 import mt5_service_pb2_grpc as rpc
    return rpc.MT5ManagerStub(grpc_channel)


@pytest.fixture(scope="session")
def redis_client():
    """Redis客户端fixture"""
    import redis
    host = os.environ.get("REDIS_HOST", "localhost")
    port = int(os.environ.get("REDIS_PORT", "6379"))
    db = int(os.environ.get("REDIS_TEST_DB", "15"))  # 使用db=15做测试
    
    client = redis.Redis(host=host, port=port, db=db, decode_responses=True)
    yield client
    
    # 清理测试数据
    client.flushdb()
    client.close()


@pytest.fixture
def mock_mt5_api():
    """Mock的MT5 API"""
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
    """Mock的连接池"""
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
