"""MonitoringService 单元测试"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext

import pytest
from unittest.mock import Mock, patch, MagicMock
import time


class TestMonitoringServiceInit:
    """MonitoringService 初始化测试"""
    
    def test_init_with_pool_only(self):
        """测试仅使用连接池初始化"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = MonitoringService(mock_pool)
            
            assert service._pool is mock_pool
            assert service.pumping_manager is None
            assert service.notification_service is None

    def test_init_with_all_services(self):
        """测试使用所有服务初始化"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            mock_pumping = Mock()
            mock_notification = Mock()
            mock_quotes = Mock()
            mock_async_trade = Mock()
            
            service = MonitoringService(
                mock_pool,
                pumping_manager=mock_pumping,
                notification_service=mock_notification,
                quotes_service=mock_quotes,
                async_trade_service=mock_async_trade,
            )
            
            assert service._pool is mock_pool
            assert service.pumping_manager is mock_pumping
            assert service.notification_service is mock_notification
            assert service.quotes_service is mock_quotes
            assert service.async_trade_service is mock_async_trade

    def test_methods_list(self):
        """测试 METHODS 列表定义"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            expected_methods = [
                "GetOnlineUsers",
                "GetSystemMetrics",
                "GetConnectionPoolStats",
                "GetSubscriberStats",
                "HealthCheck",
                "GetServerTime",
                "GetServerInfo",
            ]
            
            assert MonitoringService.METHODS == expected_methods

    def test_metrics_initialized(self):
        """测试指标初始化"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = MonitoringService(mock_pool)
            
            assert 'requests_total' in service._metrics
            assert 'requests_success' in service._metrics
            assert 'requests_error' in service._metrics
            assert 'start_time' in service._metrics
            assert service._metrics['requests_total'] == 0


class TestHealthCheck:
    """HealthCheck 方法测试"""
    
    def test_health_check_success(self):
        """测试健康检查成功"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            with patch('services.monitoring_service.get_current_timestamp', return_value=1704067200):
                from services.monitoring_service import MonitoringService, SUCCESS
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {'total': 10, 'available': 5}
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=Mock())
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = MonitoringService(mock_pool)
                service.simulate_timeout = False
                
                response = service.HealthCheck(Mock(), Mock())
                
                assert response.ret_code == SUCCESS
                assert response.time_now == 1704067200


class TestGetConnectionPoolStats:
    """GetConnectionPoolStats 方法测试"""
    
    def test_get_pool_stats_success(self):
        """测试获取连接池统计成功"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            with patch('services.monitoring_service.get_current_timestamp', return_value=1704067200):
                from services.monitoring_service import MonitoringService, SUCCESS
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {
                    'total_connections': 10,
                    'available_connections': 5,
                    'in_use_connections': 5,
                    'min_connections': 5,
                    'max_connections': 20,
                }
                mock_pool.min_connections = 5
                mock_pool.max_connections = 20
                
                # 创建正确的 context manager mock
                mock_conn = Mock()
                mock_context = MagicMock()
                mock_context.__enter__ = Mock(return_value=mock_conn)
                mock_context.__exit__ = Mock(return_value=False)
                mock_pool.get_connection.return_value = mock_context
                
                service = MonitoringService(mock_pool)
                service.simulate_timeout = False
                
                response = service.GetConnectionPoolStats(Mock(), Mock())
                
                assert response.ret_code == SUCCESS


class TestGetSystemMetrics:
    """GetSystemMetrics 方法测试"""
    
    def test_get_system_metrics_success(self):
        """测试获取系统指标成功"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            with patch('services.monitoring_service.get_current_timestamp', return_value=1704067200):
                from services.monitoring_service import MonitoringService, SUCCESS
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {'total': 10, 'available': 5}
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=Mock())
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = MonitoringService(mock_pool)
                service.simulate_timeout = False
                
                response = service.GetSystemMetrics(Mock(), Mock())
                
                assert response.ret_code == SUCCESS


class TestErrorResponses:
    """错误响应测试"""
    
    def test_timeout_error_response(self):
        """测试超时错误响应"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = MonitoringService(mock_pool)
            
            # 测试各方法的超时错误响应
            for method in ["GetOnlineUsers", "GetSystemMetrics", "GetConnectionPoolStats", "HealthCheck"]:
                response = service._timeout_error_response(method, "Timeout error")
                assert response is not None
                assert "超时" in response.ret_msg

    def test_unknown_error_response(self):
        """测试未知错误响应"""
        with patch('services.monitoring_service.MT5ConnectionPool'):
            from services.monitoring_service import MonitoringService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = MonitoringService(mock_pool)
            
            # 测试各方法的未知错误响应
            for method in ["GetOnlineUsers", "GetSystemMetrics", "GetConnectionPoolStats", "HealthCheck"]:
                response = service._unknown_error_response(method, "Unknown error")
                assert response is not None
                assert "异常" in response.ret_msg


@pytest.fixture
def server_info():
    from services.monitoring_service import MonitoringService

    api = Mock(spec=["NetworkServer", "NetworkAddress"])
    api.NetworkServer.return_value = "Broker-Trade"
    api.NetworkAddress.return_value = "192.0.2.10:443"
    connection = Mock(api=api)
    pool = Mock()
    pool.stats.return_value = {}
    pool.get_connection.side_effect = lambda: nullcontext(connection)
    return MonitoringService(pool), pool, connection


class TestGetServerInfo:
    def test_reads_connected_manager_identity(self, server_info):
        import pb2 as pb

        service, pool, connection = server_info
        response = service.GetServerInfo(pb.GetServerInfoRequest(), Mock())

        assert response.ret_code == 0
        assert response.result.server_name == "Broker-Trade"
        assert response.result.server_address == "192.0.2.10:443"
        pool.get_connection.assert_called_once_with()
        connection.api.NetworkServer.assert_called_once_with()
        connection.api.NetworkAddress.assert_called_once_with()

    @pytest.mark.parametrize(
        "operation, field",
        [("NetworkServer", "server_name"), ("NetworkAddress", "server_address")],
    )
    def test_blank_identity_is_absent_and_not_cached(self, server_info, operation, field):
        import pb2 as pb

        service, _, connection = server_info
        native = getattr(connection.api, operation)
        native.side_effect = [" \t", "Fresh value"]

        first = service.GetServerInfo(pb.GetServerInfoRequest(), Mock())
        second = service.GetServerInfo(pb.GetServerInfoRequest(), Mock())

        assert first.ret_code == second.ret_code == 0
        assert not first.result.HasField(field)
        assert getattr(second.result, field) == "Fresh value"
        assert native.call_count == 2

    @pytest.mark.parametrize(
        "operation, value",
        [("NetworkServer", None), ("NetworkServer", 123), ("NetworkAddress", False)],
    )
    def test_invalid_sdk_result_returns_error_without_partial_identity(
        self, server_info, operation, value, caplog
    ):
        import pb2 as pb
        from mt5_utils import ERROR_GENERIC

        service, _, connection = server_info
        getattr(connection.api, operation).return_value = value
        response = service.GetServerInfo(pb.GetServerInfoRequest(), Mock())

        assert response.ret_code == ERROR_GENERIC
        assert not response.HasField("result")
        assert operation in response.ret_msg
        assert "GetServerInfo" in caplog.text

    @pytest.mark.parametrize("operation", ["NetworkServer", "NetworkAddress"])
    def test_timeout_discards_connection_and_returns_no_identity(self, server_info, operation):
        import pb2 as pb
        from mt5_timeout import MT5TimeoutError
        from mt5_utils import ERROR_TIMEOUT

        service, _, connection = server_info
        getattr(connection.api, operation).side_effect = MT5TimeoutError(operation, 5)
        response = service.GetServerInfo(pb.GetServerInfoRequest(), Mock())

        assert response.ret_code == ERROR_TIMEOUT
        assert not response.HasField("result")
        connection.mark_poisoned.assert_called_once_with("GetServerInfo")

    def test_pool_timeout_does_not_call_sdk(self, server_info):
        import pb2 as pb
        from mt5_utils import ERROR_TIMEOUT

        service, pool, connection = server_info
        pool.get_connection.side_effect = TimeoutError("pool unavailable")
        response = service.GetServerInfo(pb.GetServerInfoRequest(), Mock())

        assert response.ret_code == ERROR_TIMEOUT
        assert not response.HasField("result")
        assert connection.api.mock_calls == []

    @pytest.mark.parametrize("blank", [False, True])
    def test_http_and_both_grpc_contracts(self, server_info, blank):
        import grpc
        import pb2 as pb
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from http_routers.monitoring import router
        from http_utils import require_auth
        from pb2 import monitoring_pb2_grpc, mt5_service_pb2_grpc

        service, _, connection = server_info
        if blank:
            connection.api.NetworkServer.return_value = ""
            connection.api.NetworkAddress.return_value = " \t"
        app = FastAPI()
        app.state.monitoring_service = service
        app.include_router(router, prefix="/api/v1/monitoring")
        app.dependency_overrides[require_auth] = lambda: None
        with TestClient(app) as client:
            response = client.get("/api/v1/monitoring/server-info")
            assert response.status_code == 200
            assert response.json()["ret_code"] == 0
            assert response.json()["result"] == {
                "server_name": None if blank else "Broker-Trade",
                "server_address": None if blank else "192.0.2.10:443",
            }
            assert "/api/v1/monitoring/server-info" in client.get("/openapi.json").json()["paths"]

        with ThreadPoolExecutor(max_workers=2) as executor:
            server = grpc.server(executor)
            mt5_service_pb2_grpc.add_MT5ManagerServicer_to_server(service, server)
            monitoring_pb2_grpc.add_MonitoringServiceServicer_to_server(service, server)
            port = server.add_insecure_port("127.0.0.1:0")
            assert port > 0
            server.start()
            try:
                with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
                    for stub_type in (
                        mt5_service_pb2_grpc.MT5ManagerStub,
                        monitoring_pb2_grpc.MonitoringServiceStub,
                    ):
                        result = stub_type(channel).GetServerInfo(pb.GetServerInfoRequest(), timeout=5)
                        assert result.ret_code == 0
                        assert result.result.HasField("server_name") == (not blank)
                        assert result.result.HasField("server_address") == (not blank)
                        if not blank:
                            assert result.result.server_name == "Broker-Trade"
                            assert result.result.server_address == "192.0.2.10:443"
            finally:
                server.stop(0).wait()

    def test_http_error_does_not_expose_success_shaped_identity(self, server_info):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from http_routers.monitoring import router
        from http_utils import require_auth
        from mt5_utils import ERROR_GENERIC

        service, _, connection = server_info
        connection.api.NetworkServer.return_value = None
        app = FastAPI()
        app.state.monitoring_service = service
        app.include_router(router, prefix="/api/v1/monitoring")
        app.dependency_overrides[require_auth] = lambda: None
        with TestClient(app) as client:
            response = client.get("/api/v1/monitoring/server-info")
            assert response.json()["ret_code"] == ERROR_GENERIC
            assert response.json()["result"] is None
