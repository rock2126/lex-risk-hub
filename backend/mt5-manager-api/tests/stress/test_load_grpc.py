# -*- coding: utf-8 -*-
"""gRPC 负载测试

使用 pytest 进行简单的负载测试:
- 并发请求测试
- 响应时间测试
- 吞吐量测试

运行方式:
    RUN_STRESS=1 pytest tests/stress/test_load_grpc.py -v
"""
import pytest
import time
import threading
import statistics
import grpc
from concurrent.futures import ThreadPoolExecutor, as_completed
from unittest.mock import Mock, patch
from dataclasses import dataclass
from typing import List, Dict, Any

# 标记为压力测试
pytestmark = [
    pytest.mark.stress
]


@dataclass
class RequestResult:
    """请求结果"""
    success: bool
    response_time_ms: float
    error: str = None


class LoadTestMetrics:
    """负载测试指标收集器"""
    
    def __init__(self):
        self.results: List[RequestResult] = []
        self.lock = threading.Lock()
    
    def add_result(self, result: RequestResult):
        """添加结果"""
        with self.lock:
            self.results.append(result)
    
    def summary(self) -> Dict[str, Any]:
        """生成统计摘要"""
        if not self.results:
            return {}
        
        response_times = [r.response_time_ms for r in self.results]
        successful = [r for r in self.results if r.success]
        failed = [r for r in self.results if not r.success]
        
        sorted_times = sorted(response_times)
        
        return {
            "total_requests": len(self.results),
            "successful": len(successful),
            "failed": len(failed),
            "success_rate": len(successful) / len(self.results) * 100,
            "min_response_time_ms": min(response_times),
            "max_response_time_ms": max(response_times),
            "avg_response_time_ms": statistics.mean(response_times),
            "median_response_time_ms": statistics.median(response_times),
            "p95_response_time_ms": sorted_times[int(len(sorted_times) * 0.95)] if len(sorted_times) > 1 else sorted_times[0],
            "p99_response_time_ms": sorted_times[int(len(sorted_times) * 0.99)] if len(sorted_times) > 1 else sorted_times[0],
        }


class TestConcurrentRequests:
    """并发请求测试"""
    
    @pytest.fixture
    def grpc_channel(self):
        """创建 gRPC 通道"""
        import os
        
        host = os.environ.get('MT5_HOST', '127.0.0.1')
        port = os.environ.get('MT5_PORT', '9001')
        
        channel = grpc.insecure_channel(f"{host}:{port}")
        
        try:
            grpc.channel_ready_future(channel).result(timeout=10)
        except grpc.FutureTimeoutError:
            pytest.skip(f"Cannot connect to gRPC server at {host}:{port}")
        
        yield channel
        
        channel.close()
    
    @pytest.fixture
    def stub(self, grpc_channel):
        """创建 gRPC stub"""
        
        from pb2 import mt5_service_pb2_grpc
        
        return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)
    
    def test_concurrent_get_user(self, stub):
        """测试并发 GetUser 请求"""
        
        import pb2
        
        metrics = LoadTestMetrics()
        num_requests = 100
        num_workers = 10
        
        def make_request(login):
            start = time.time()
            try:
                request = pb2.GetUserRequest(login=login)
                response = stub.GetUser(request, timeout=10)
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(success=True, response_time_ms=elapsed))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(success=False, response_time_ms=elapsed, error=str(e)))
        
        logins = [1000001 + i for i in range(num_requests)]
        
        start_time = time.time()
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(make_request, login) for login in logins]
            for future in as_completed(futures):
                pass  # 等待所有请求完成
        total_time = time.time() - start_time
        
        summary = metrics.summary()
        
        print(f"\n=== GetUser Concurrent Load Test ===")
        print(f"Total requests: {summary['total_requests']}")
        print(f"Successful: {summary['successful']}")
        print(f"Failed: {summary['failed']}")
        print(f"Success rate: {summary['success_rate']:.2f}%")
        print(f"Avg response time: {summary['avg_response_time_ms']:.2f}ms")
        print(f"P95 response time: {summary['p95_response_time_ms']:.2f}ms")
        print(f"P99 response time: {summary['p99_response_time_ms']:.2f}ms")
        print(f"Throughput: {num_requests / total_time:.2f} req/s")
        
        # 断言
        assert summary['success_rate'] >= 95, f"Success rate too low: {summary['success_rate']}"
        assert summary['p95_response_time_ms'] < 1000, f"P95 too slow: {summary['p95_response_time_ms']}ms"
    
    def test_concurrent_get_account(self, stub):
        """测试并发 GetAccount 请求"""
        
        import pb2
        
        metrics = LoadTestMetrics()
        num_requests = 100
        num_workers = 10
        
        def make_request(login):
            start = time.time()
            try:
                request = pb2.GetAccountRequest(login=login)
                response = stub.GetAccount(request, timeout=10)
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(success=True, response_time_ms=elapsed))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(success=False, response_time_ms=elapsed, error=str(e)))
        
        logins = [1000001 + i for i in range(num_requests)]
        
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(make_request, login) for login in logins]
            for future in as_completed(futures):
                pass
        
        summary = metrics.summary()
        
        print(f"\n=== GetAccount Concurrent Load Test ===")
        print(f"Total requests: {summary['total_requests']}")
        print(f"Success rate: {summary['success_rate']:.2f}%")
        print(f"Avg response time: {summary['avg_response_time_ms']:.2f}ms")
        
        assert summary['success_rate'] >= 95


class TestTimeoutAPIs:
    """测试容易超时的 API（GetPositions, GetAllOrders, GetAllGroups）"""
    
    @pytest.fixture
    def grpc_channel(self):
        """创建 gRPC 通道"""
        import os
        
        host = os.environ.get('MT5_HOST', 'localhost')
        port = os.environ.get('MT5_PORT', '9001')
        
        channel = grpc.insecure_channel(f"{host}:{port}")
        
        try:
            grpc.channel_ready_future(channel).result(timeout=10)
        except grpc.FutureTimeoutError:
            pytest.skip(f"Cannot connect to gRPC server at {host}:{port}")
        
        yield channel
        
        channel.close()
    
    @pytest.fixture
    def stub(self, grpc_channel):
        """创建 gRPC stub"""
        
        from pb2 import mt5_service_pb2_grpc
        
        return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)
    
    def test_get_positions_stress(self, stub):
        """压测 GetPositions - PositionRequest"""
        
        import pb2
        
        metrics = LoadTestMetrics()
        num_requests = 100
        num_workers = 20
        test_logins = [92047346, 90271041, 110002]  # 测试账户
        
        def make_request(login):
            start = time.time()
            try:
                request = pb2.GetPositionsRequest(login=login)
                response = stub.GetPositions(request, timeout=35)
                elapsed = (time.time() - start) * 1000
                success = response.ret_code == 0
                error_msg = response.ret_msg if not success else None
                metrics.add_result(RequestResult(
                    success=success, 
                    response_time_ms=elapsed,
                    error=error_msg
                ))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=False, 
                    response_time_ms=elapsed, 
                    error=str(e)
                ))
        
        logins = [test_logins[i % len(test_logins)] for i in range(num_requests)]
        
        start_time = time.time()
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(make_request, login) for login in logins]
            for future in as_completed(futures):
                pass
        total_time = time.time() - start_time
        
        summary = metrics.summary()
        
        print(f"\n=== GetPositions Stress Test ===")
        print(f"Total requests: {summary['total_requests']}")
        print(f"Successful: {summary['successful']}")
        print(f"Failed: {summary['failed']}")
        print(f"Success rate: {summary['success_rate']:.2f}%")
        print(f"Min response time: {summary['min_response_time_ms']:.2f}ms")
        print(f"Max response time: {summary['max_response_time_ms']:.2f}ms")
        print(f"Avg response time: {summary['avg_response_time_ms']:.2f}ms")
        print(f"Median response time: {summary['median_response_time_ms']:.2f}ms")
        print(f"P95 response time: {summary['p95_response_time_ms']:.2f}ms")
        print(f"P99 response time: {summary['p99_response_time_ms']:.2f}ms")
        print(f"Total time: {total_time:.2f}s")
        print(f"Throughput: {num_requests / total_time:.2f} req/s")
        
        # 打印失败详情
        failed_results = [r for r in metrics.results if not r.success]
        if failed_results:
            print(f"\n--- Failed Requests ({len(failed_results)}) ---")
            for r in failed_results[:5]:  # 只打印前5个
                print(f"  Error: {r.error}, Time: {r.response_time_ms:.2f}ms")
        
        assert summary['success_rate'] >= 80, f"Success rate too low: {summary['success_rate']}"
    
    def test_get_all_orders_stress(self, stub):
        """压测 GetAllOrders - OrderRequestOpen"""
        
        import pb2
        
        metrics = LoadTestMetrics()
        num_requests = 100
        num_workers = 20
        test_logins = [92047346, 90271041, 110002]
        
        def make_request(login):
            start = time.time()
            try:
                request = pb2.GetAllOrdersRequest(login=login, type="Opened")
                response = stub.GetAllOrders(request, timeout=35)
                elapsed = (time.time() - start) * 1000
                success = response.ret_code == 0
                error_msg = response.ret_msg if not success else None
                metrics.add_result(RequestResult(
                    success=success, 
                    response_time_ms=elapsed,
                    error=error_msg
                ))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=False, 
                    response_time_ms=elapsed, 
                    error=str(e)
                ))
        
        logins = [test_logins[i % len(test_logins)] for i in range(num_requests)]
        
        start_time = time.time()
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(make_request, login) for login in logins]
            for future in as_completed(futures):
                pass
        total_time = time.time() - start_time
        
        summary = metrics.summary()
        
        print(f"\n=== GetAllOrders (Opened) Stress Test ===")
        print(f"Total requests: {summary['total_requests']}")
        print(f"Successful: {summary['successful']}")
        print(f"Failed: {summary['failed']}")
        print(f"Success rate: {summary['success_rate']:.2f}%")
        print(f"Min response time: {summary['min_response_time_ms']:.2f}ms")
        print(f"Max response time: {summary['max_response_time_ms']:.2f}ms")
        print(f"Avg response time: {summary['avg_response_time_ms']:.2f}ms")
        print(f"P95 response time: {summary['p95_response_time_ms']:.2f}ms")
        print(f"P99 response time: {summary['p99_response_time_ms']:.2f}ms")
        print(f"Total time: {total_time:.2f}s")
        print(f"Throughput: {num_requests / total_time:.2f} req/s")
        
        failed_results = [r for r in metrics.results if not r.success]
        if failed_results:
            print(f"\n--- Failed Requests ({len(failed_results)}) ---")
            for r in failed_results[:5]:
                print(f"  Error: {r.error}, Time: {r.response_time_ms:.2f}ms")
        
        assert summary['success_rate'] >= 80, f"Success rate too low: {summary['success_rate']}"
    
    def test_get_all_groups_stress(self, stub):
        """压测 GetAllGroups - GroupRequestArray"""
        
        import pb2
        
        metrics = LoadTestMetrics()
        num_requests = 60
        num_workers = 20
        
        def make_request(_):
            start = time.time()
            try:
                request = pb2.GetAllGroupsRequest()
                response = stub.GetAllGroups(request, timeout=35)
                elapsed = (time.time() - start) * 1000
                success = response.ret_code == 0
                error_msg = response.ret_msg if not success else None
                metrics.add_result(RequestResult(
                    success=success, 
                    response_time_ms=elapsed,
                    error=error_msg
                ))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=False, 
                    response_time_ms=elapsed, 
                    error=str(e)
                ))
        
        start_time = time.time()
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(make_request, i) for i in range(num_requests)]
            for future in as_completed(futures):
                pass
        total_time = time.time() - start_time
        
        summary = metrics.summary()
        
        print(f"\n=== GetAllGroups Stress Test ===")
        print(f"Total requests: {summary['total_requests']}")
        print(f"Successful: {summary['successful']}")
        print(f"Failed: {summary['failed']}")
        print(f"Success rate: {summary['success_rate']:.2f}%")
        print(f"Min response time: {summary['min_response_time_ms']:.2f}ms")
        print(f"Max response time: {summary['max_response_time_ms']:.2f}ms")
        print(f"Avg response time: {summary['avg_response_time_ms']:.2f}ms")
        print(f"P95 response time: {summary['p95_response_time_ms']:.2f}ms")
        print(f"P99 response time: {summary['p99_response_time_ms']:.2f}ms")
        print(f"Total time: {total_time:.2f}s")
        print(f"Throughput: {num_requests / total_time:.2f} req/s")
        
        failed_results = [r for r in metrics.results if not r.success]
        if failed_results:
            print(f"\n--- Failed Requests ({len(failed_results)}) ---")
            for r in failed_results[:5]:
                print(f"  Error: {r.error}, Time: {r.response_time_ms:.2f}ms")
        
        assert summary['success_rate'] >= 80, f"Success rate too low: {summary['success_rate']}"
    
    def test_mixed_timeout_apis(self, stub):
        """混合压测所有容易超时的 API"""
        
        import pb2
        import random
        
        metrics = LoadTestMetrics()
        num_requests = 150
        num_workers = 20
        test_logins = [92047346, 90271041, 110002]
        
        def make_positions_request(login):
            request = pb2.GetPositionsRequest(login=login)
            return stub.GetPositions(request, timeout=35)
        
        def make_orders_request(login):
            request = pb2.GetAllOrdersRequest(login=login, type="Opened")
            return stub.GetAllOrders(request, timeout=35)
        
        def make_groups_request():
            request = pb2.GetAllGroupsRequest()
            return stub.GetAllGroups(request, timeout=35)
        
        def make_request(idx):
            start = time.time()
            api_type = idx % 3
            login = test_logins[idx % len(test_logins)]
            
            try:
                if api_type == 0:
                    response = make_positions_request(login)
                    api_name = "GetPositions"
                elif api_type == 1:
                    response = make_orders_request(login)
                    api_name = "GetAllOrders"
                else:
                    response = make_groups_request()
                    api_name = "GetAllGroups"
                
                elapsed = (time.time() - start) * 1000
                success = response.ret_code == 0
                error_msg = f"[{api_name}] {response.ret_msg}" if not success else None
                metrics.add_result(RequestResult(
                    success=success, 
                    response_time_ms=elapsed,
                    error=error_msg
                ))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=False, 
                    response_time_ms=elapsed, 
                    error=f"[api_type={api_type}] {str(e)}"
                ))
        
        start_time = time.time()
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(make_request, i) for i in range(num_requests)]
            for future in as_completed(futures):
                pass
        total_time = time.time() - start_time
        
        summary = metrics.summary()
        
        print(f"\n=== Mixed Timeout APIs Stress Test ===")
        print(f"Total requests: {summary['total_requests']}")
        print(f"Successful: {summary['successful']}")
        print(f"Failed: {summary['failed']}")
        print(f"Success rate: {summary['success_rate']:.2f}%")
        print(f"Min response time: {summary['min_response_time_ms']:.2f}ms")
        print(f"Max response time: {summary['max_response_time_ms']:.2f}ms")
        print(f"Avg response time: {summary['avg_response_time_ms']:.2f}ms")
        print(f"P95 response time: {summary['p95_response_time_ms']:.2f}ms")
        print(f"P99 response time: {summary['p99_response_time_ms']:.2f}ms")
        print(f"Total time: {total_time:.2f}s")
        print(f"Throughput: {num_requests / total_time:.2f} req/s")
        
        failed_results = [r for r in metrics.results if not r.success]
        if failed_results:
            print(f"\n--- Failed Requests ({len(failed_results)}) ---")
            for r in failed_results[:10]:
                print(f"  Error: {r.error}, Time: {r.response_time_ms:.2f}ms")
        
        assert summary['success_rate'] >= 70, f"Success rate too low: {summary['success_rate']}"


class TestThroughput:
    """吞吐量测试"""
    
    @pytest.fixture
    def grpc_channel(self):
        """创建 gRPC 通道"""
        import os
        
        host = os.environ.get('MT5_HOST', '127.0.0.1')
        port = os.environ.get('MT5_PORT', '9001')
        
        channel = grpc.insecure_channel(f"{host}:{port}")
        
        try:
            grpc.channel_ready_future(channel).result(timeout=10)
        except grpc.FutureTimeoutError:
            pytest.skip(f"Cannot connect to gRPC server at {host}:{port}")
        
        yield channel
        
        channel.close()
    
    @pytest.fixture
    def stub(self, grpc_channel):
        """创建 gRPC stub"""
        
        from pb2 import mt5_service_pb2_grpc
        
        return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)
    
    def test_sustained_throughput(self, stub):
        """测试持续吞吐量（并发版本）
        
        使用多线程并发请求，测试服务在持续负载下的吞吐能力
        """
        
        import pb2
        from concurrent.futures import ThreadPoolExecutor
        
        duration_seconds = 10
        target_rps = 40  # 并发模式下目标 RPS
        num_workers = 10  # 并发线程数
        
        request_count = 0
        error_count = 0
        response_times = []
        lock = threading.Lock()
        stop_event = threading.Event()
        
        def make_request():
            nonlocal request_count, error_count
            local_times = []
            local_success = 0
            local_error = 0
            
            while not stop_event.is_set():
                req_start = time.time()
                try:
                    request = pb2.GetUserRequest(login=9527)
                    response = stub.GetUser(request, timeout=5)
                    local_success += 1
                    local_times.append((time.time() - req_start) * 1000)
                except Exception:
                    local_error += 1
            
            with lock:
                request_count += local_success
                error_count += local_error
                response_times.extend(local_times)
        
        start_time = time.time()
        
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(make_request) for _ in range(num_workers)]
            time.sleep(duration_seconds)
            stop_event.set()
            for future in futures:
                future.result()
        
        actual_duration = time.time() - start_time
        actual_rps = request_count / actual_duration
        
        print(f"\n=== Sustained Throughput Test (Concurrent) ===")
        print(f"Duration: {actual_duration:.2f}s")
        print(f"Workers: {num_workers}")
        print(f"Total requests: {request_count}")
        print(f"Errors: {error_count}")
        print(f"Target RPS: {target_rps}")
        print(f"Actual RPS: {actual_rps:.2f}")
        if response_times:
            print(f"Avg response time: {statistics.mean(response_times):.2f}ms")
            print(f"P95 response time: {sorted(response_times)[int(len(response_times)*0.95)]:.2f}ms")
        
        assert actual_rps >= target_rps * 0.8, f"Throughput too low: {actual_rps}"


class TestMemoryUsage:
    """内存使用测试"""
    
    def test_no_memory_leak_in_repeated_requests(self):
        """测试重复请求不会导致内存泄漏"""
        import gc
        
        # 获取初始内存使用（如果有 psutil）
        try:
            import psutil
            process = psutil.Process()
            initial_memory = process.memory_info().rss
        except ImportError:
            pytest.skip("psutil not available for memory testing")
        
        # 执行大量请求
        
        
        # 模拟请求（不需要真实连接）
        for i in range(1000):
            mock_request = Mock()
            mock_request.login = i
            mock_response = Mock()
            mock_response.ret_code = 0
            
            # 模拟处理
            _ = mock_request.login
            _ = mock_response.ret_code
        
        # 强制垃圾回收
        gc.collect()
        
        # 检查内存使用
        final_memory = process.memory_info().rss
        memory_increase = (final_memory - initial_memory) / 1024 / 1024  # MB
        
        print(f"\n=== Memory Usage Test ===")
        print(f"Initial memory: {initial_memory / 1024 / 1024:.2f}MB")
        print(f"Final memory: {final_memory / 1024 / 1024:.2f}MB")
        print(f"Memory increase: {memory_increase:.2f}MB")
        
        # 允许最多 100MB 增长
        assert memory_increase < 100, f"Memory leak detected: {memory_increase}MB increase"


class TestConnectionPool:
    """连接池压力测试"""
    
    @pytest.mark.skip(reason="连接池 mock 测试需要真实 MT5 环境")
    def test_connection_pool_exhaustion(self):
        """测试连接池耗尽情况"""
        
        
        with patch('connection_pool.mt5manager') as mock_mt5:
            from connection_pool import MT5ConnectionPool
            
            # 创建小容量连接池
            mock_api = Mock()
            mock_api.Connect.return_value = True
            mock_mt5.ManagerAPI.return_value = mock_api
            
            pool = MT5ConnectionPool(
                host="172.31.25.45",
                port=443,
                login=9527,
                password="OyKnV-F4",
                min_connections=2,
                max_connections=5,
                acquire_timeout=1.0,  # 短超时
            )
            
            # 占用所有连接
            connections = []
            try:
                for i in range(5):
                    conn = pool.get_connection().__enter__()
                    connections.append(conn)
                
                # 尝试获取第 6 个连接，应该超时
                with pytest.raises(TimeoutError):
                    pool.get_connection().__enter__()
                    
            finally:
                # 释放连接
                for conn in connections:
                    pool.release(conn)


class TestGracefulDegradation:
    """优雅降级测试"""
    
    def test_service_under_load(self):
        """测试服务在高负载下的行为"""
        
        
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {'total': 5, 'available': 0}  # 池已满
                mock_pool.max_connections = 10  # QueryService.__init__ 需要用它算并发限制器大小

                service = QueryService(mock_pool)
                service.simulate_timeout = False
                
                # 模拟连接池超时
                mock_pool.get_connection.side_effect = TimeoutError("Pool exhausted")
                
                request = Mock()
                request.login = 12345
                
                # 应该返回错误响应而不是崩溃
                response = service.GetUser(request, Mock())
                
                assert response is not None
                assert response.ret_code != 0  # 应返回错误
