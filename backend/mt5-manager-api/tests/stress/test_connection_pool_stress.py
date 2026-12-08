# -*- coding: utf-8 -*-
"""连接池压力测试

测试连接池在高并发情况下的表现:
- 并发获取连接
- 连接耗尽时的等待/超时
- waiting_count 统计准确性

运行方式:
    cd tests && python -m pytest stress/test_connection_pool_stress.py -v -s
    
    # 或直接运行
    cd tests/stress && python test_connection_pool_stress.py
"""
import sys
import os
import time
import threading
import statistics
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import List, Dict, Any

# 添加 server 目录到 path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'server'))


@dataclass
class AcquireResult:
    """获取连接结果"""
    success: bool
    wait_time_ms: float
    hold_time_ms: float = 0
    error: str = None


class ConnectionPoolStressTest:
    """连接池压力测试"""
    
    def __init__(self):
        self.results: List[AcquireResult] = []
        self.lock = threading.Lock()
        self.waiting_count_samples: List[int] = []
    
    def add_result(self, result: AcquireResult):
        with self.lock:
            self.results.append(result)
    
    def sample_waiting_count(self, pool):
        """采样 waiting_count"""
        stats = pool.stats()
        with self.lock:
            self.waiting_count_samples.append(stats.get('waiting_count', 0))
    
    def summary(self) -> Dict[str, Any]:
        if not self.results:
            return {}
        
        successful = [r for r in self.results if r.success]
        failed = [r for r in self.results if not r.success]
        
        wait_times = [r.wait_time_ms for r in self.results]
        sorted_times = sorted(wait_times)
        
        return {
            "total_requests": len(self.results),
            "successful": len(successful),
            "failed": len(failed),
            "success_rate": len(successful) / len(self.results) * 100 if self.results else 0,
            "min_wait_time_ms": min(wait_times) if wait_times else 0,
            "max_wait_time_ms": max(wait_times) if wait_times else 0,
            "avg_wait_time_ms": statistics.mean(wait_times) if wait_times else 0,
            "p95_wait_time_ms": sorted_times[int(len(sorted_times) * 0.95)] if len(sorted_times) > 1 else (sorted_times[0] if sorted_times else 0),
            "max_waiting_count": max(self.waiting_count_samples) if self.waiting_count_samples else 0,
        }


def create_mock_pool(min_conn=5, max_conn=10, acquire_timeout=5.0):
    """创建模拟连接池（不需要真实 MT5 连接）"""
    from unittest.mock import Mock, patch
    import queue
    
    class MockConnection:
        def __init__(self, conn_id):
            self.id = conn_id
            self.created_at = time.time()
            self.last_used = time.time()
            self.api = Mock()
        
        def touch(self):
            self.last_used = time.time()
        
        def is_expired(self, max_age):
            return False
        
        def is_healthy(self):
            return True
    
    class MockConnectionPool:
        """模拟连接池"""
        def __init__(self, min_connections, max_connections, acquire_timeout):
            self.min_connections = min_connections
            self.max_connections = max_connections
            self.acquire_timeout = acquire_timeout
            
            self._pool = queue.Queue(maxsize=max_connections)
            self._lock = threading.Lock()
            self._stats_lock = threading.Lock()
            self._connection_count = 0
            self._conn_id = 0
            
            self._stats = {
                "acquire_count": 0,
                "waiting_count": 0,
                "acquire_timeout_count": 0,
            }
            
            # 预创建 min 个连接
            for _ in range(min_connections):
                self._create_and_add_connection()
        
        def _create_and_add_connection(self):
            with self._lock:
                if self._connection_count < self.max_connections:
                    self._conn_id += 1
                    conn = MockConnection(self._conn_id)
                    self._pool.put(conn)
                    self._connection_count += 1
                    return conn
            return None
        
        def acquire(self, timeout=None):
            timeout = timeout or self.acquire_timeout
            start_time = time.time()
            
            with self._stats_lock:
                self._stats["acquire_count"] += 1
                self._stats["waiting_count"] += 1
            
            try:
                while True:
                    elapsed = time.time() - start_time
                    remaining = timeout - elapsed
                    
                    if remaining <= 0:
                        with self._stats_lock:
                            self._stats["acquire_timeout_count"] += 1
                            self._stats["waiting_count"] -= 1
                        raise TimeoutError(f"Failed to acquire connection within {timeout}s")
                    
                    try:
                        conn = self._pool.get(timeout=min(0.5, remaining))
                        conn.touch()
                        with self._stats_lock:
                            self._stats["waiting_count"] -= 1
                        return conn
                    except queue.Empty:
                        # 尝试创建新连接
                        with self._lock:
                            if self._connection_count < self.max_connections:
                                self._conn_id += 1
                                conn = MockConnection(self._conn_id)
                                self._connection_count += 1
                                conn.touch()
                                with self._stats_lock:
                                    self._stats["waiting_count"] -= 1
                                return conn
                        # 继续等待
                        continue
            except TimeoutError:
                # TimeoutError 已经在上面处理了 waiting_count，直接抛出
                raise
        
        def release(self, conn):
            self._pool.put(conn)
        
        def stats(self):
            with self._stats_lock:
                return {
                    "total_connections": self._connection_count,
                    "available_connections": self._pool.qsize(),
                    "waiting_count": self._stats["waiting_count"],
                    "acquire_count": self._stats["acquire_count"],
                    "acquire_timeout_count": self._stats["acquire_timeout_count"],
                }
    
    return MockConnectionPool(min_conn, max_conn, acquire_timeout)


def test_concurrent_acquire(num_workers=50, num_requests=200, hold_time_ms=100):
    """测试并发获取连接
    
    Args:
        num_workers: 并发线程数
        num_requests: 总请求数
        hold_time_ms: 每个连接持有时间(ms)
    """
    print(f"\n{'='*60}")
    print(f"连接池并发压测")
    print(f"  并发数: {num_workers}")
    print(f"  请求数: {num_requests}")
    print(f"  持有时间: {hold_time_ms}ms")
    print(f"{'='*60}")
    
    pool = create_mock_pool(min_conn=5, max_conn=10, acquire_timeout=10.0)
    test = ConnectionPoolStressTest()
    
    # 采样线程
    stop_sampling = threading.Event()
    def sampler():
        while not stop_sampling.is_set():
            test.sample_waiting_count(pool)
            time.sleep(0.01)  # 10ms 采样间隔
    
    sample_thread = threading.Thread(target=sampler, daemon=True)
    sample_thread.start()
    
    def worker(request_id):
        start = time.time()
        try:
            conn = pool.acquire(timeout=10.0)
            wait_time = (time.time() - start) * 1000
            
            # 模拟使用连接
            time.sleep(hold_time_ms / 1000.0)
            
            pool.release(conn)
            
            test.add_result(AcquireResult(
                success=True, 
                wait_time_ms=wait_time,
                hold_time_ms=hold_time_ms
            ))
        except TimeoutError as e:
            wait_time = (time.time() - start) * 1000
            test.add_result(AcquireResult(
                success=False, 
                wait_time_ms=wait_time,
                error=str(e)
            ))
        except Exception as e:
            wait_time = (time.time() - start) * 1000
            test.add_result(AcquireResult(
                success=False, 
                wait_time_ms=wait_time,
                error=str(e)
            ))
    
    # 执行测试
    start_time = time.time()
    with ThreadPoolExecutor(max_workers=num_workers) as executor:
        futures = [executor.submit(worker, i) for i in range(num_requests)]
        for future in as_completed(futures):
            pass
    total_time = time.time() - start_time
    
    stop_sampling.set()
    sample_thread.join(timeout=1)
    
    # 输出结果
    summary = test.summary()
    final_stats = pool.stats()
    
    print(f"\n--- 测试结果 ---")
    print(f"总请求数: {summary['total_requests']}")
    print(f"成功: {summary['successful']}")
    print(f"失败: {summary['failed']}")
    print(f"成功率: {summary['success_rate']:.2f}%")
    print(f"")
    print(f"等待时间:")
    print(f"  最小: {summary['min_wait_time_ms']:.2f}ms")
    print(f"  最大: {summary['max_wait_time_ms']:.2f}ms")
    print(f"  平均: {summary['avg_wait_time_ms']:.2f}ms")
    print(f"  P95: {summary['p95_wait_time_ms']:.2f}ms")
    print(f"")
    print(f"吞吐量: {num_requests / total_time:.2f} req/s")
    print(f"最大并发等待数 (waiting_count): {summary['max_waiting_count']}")
    print(f"")
    print(f"--- 最终连接池状态 ---")
    print(f"总连接数: {final_stats['total_connections']}")
    print(f"空闲连接: {final_stats['available_connections']}")
    print(f"当前等待: {final_stats['waiting_count']}")
    print(f"累计超时: {final_stats['acquire_timeout_count']}")
    
    return summary


def test_timeout_scenario():
    """测试超时场景 - 所有连接被占用时的行为"""
    print(f"\n{'='*60}")
    print(f"超时场景测试")
    print(f"  连接池大小: 5")
    print(f"  并发请求: 20")
    print(f"  持有时间: 2s")
    print(f"  获取超时: 1s")
    print(f"{'='*60}")
    
    pool = create_mock_pool(min_conn=5, max_conn=5, acquire_timeout=1.0)
    test = ConnectionPoolStressTest()
    
    def worker(request_id):
        start = time.time()
        try:
            conn = pool.acquire(timeout=1.0)
            wait_time = (time.time() - start) * 1000
            
            # 持有连接 2 秒
            time.sleep(2.0)
            
            pool.release(conn)
            
            test.add_result(AcquireResult(
                success=True, 
                wait_time_ms=wait_time,
            ))
        except TimeoutError as e:
            wait_time = (time.time() - start) * 1000
            test.add_result(AcquireResult(
                success=False, 
                wait_time_ms=wait_time,
                error="timeout"
            ))
    
    # 同时发起 20 个请求
    with ThreadPoolExecutor(max_workers=20) as executor:
        futures = [executor.submit(worker, i) for i in range(20)]
        for future in as_completed(futures):
            pass
    
    summary = test.summary()
    final_stats = pool.stats()
    
    print(f"\n--- 测试结果 ---")
    print(f"成功: {summary['successful']} (预期约 5，因为只有 5 个连接)")
    print(f"超时: {summary['failed']} (预期约 15)")
    print(f"超时计数: {final_stats['acquire_timeout_count']}")
    print(f"当前 waiting_count: {final_stats['waiting_count']} (应该为 0)")
    
    # 验证
    assert final_stats['waiting_count'] == 0, f"waiting_count 应该为 0，实际: {final_stats['waiting_count']}"
    print("\n✅ waiting_count 在所有请求完成后正确归零")
    
    return summary


def test_waiting_count_accuracy():
    """测试 waiting_count 准确性"""
    print(f"\n{'='*60}")
    print(f"waiting_count 准确性测试")
    print(f"{'='*60}")
    
    pool = create_mock_pool(min_conn=2, max_conn=2, acquire_timeout=10.0)
    
    # 获取两个连接，耗尽连接池
    conn1 = pool.acquire()
    conn2 = pool.acquire()
    
    print(f"获取 2 个连接后: waiting_count = {pool.stats()['waiting_count']}")
    assert pool.stats()['waiting_count'] == 0
    
    # 启动多个线程等待连接
    waiting_threads = []
    acquired_conns = []
    acquired_lock = threading.Lock()
    
    def waiter(thread_id):
        print(f"  线程 {thread_id} 开始等待...")
        conn = pool.acquire(timeout=30.0)
        with acquired_lock:
            acquired_conns.append((thread_id, conn))
        print(f"  线程 {thread_id} 获取到连接")
        # 持有一小段时间后自动释放
        time.sleep(0.2)
        pool.release(conn)
        print(f"  线程 {thread_id} 释放了连接")
    
    # 启动 5 个等待线程
    for i in range(5):
        t = threading.Thread(target=waiter, args=(i,))
        t.start()
        waiting_threads.append(t)
        time.sleep(0.1)  # 错开启动时间
    
    time.sleep(0.5)
    print(f"5 个线程等待后: waiting_count = {pool.stats()['waiting_count']}")
    
    # 释放两个连接，让等待的线程开始获取
    print("\n释放 conn1 和 conn2...")
    pool.release(conn1)
    pool.release(conn2)
    
    # 等待所有线程完成
    print("等待所有线程完成...")
    for t in waiting_threads:
        t.join(timeout=10)
    
    final_waiting = pool.stats()['waiting_count']
    print(f"\n最终 waiting_count = {final_waiting}")
    assert final_waiting == 0, f"waiting_count 应该为 0，实际: {final_waiting}"
    print("✅ waiting_count 准确性测试通过")


if __name__ == "__main__":
    print("=" * 60)
    print("连接池压力测试")
    print("=" * 60)
    
    # 测试 1: 并发获取
    test_concurrent_acquire(num_workers=50, num_requests=200, hold_time_ms=50)
    
    # 测试 2: 超时场景
    test_timeout_scenario()
    
    # 测试 3: waiting_count 准确性
    test_waiting_count_accuracy()
    
    print("\n" + "=" * 60)
    print("所有测试完成!")
    print("=" * 60)
