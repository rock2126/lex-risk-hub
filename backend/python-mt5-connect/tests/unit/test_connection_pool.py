import itertools
import os
import sys
import time
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FakeWorkerConnection:
    _pid_counter = itertools.count(1000)
    instances = []

    def __init__(self, host, port, login, password, pump_mode=0, timeout_ms=120000,
                 api_type="manager", connect_timeout=20.0):
        self.host = host
        self.port = port
        self.login = login
        self.password = password
        self.api_type = api_type
        self.pid = next(FakeWorkerConnection._pid_counter)
        self._process = Mock(pid=self.pid)
        self._alive = True
        self.last_error = None
        self.healthy = True
        self.should_hang = False
        self.call_log = []
        FakeWorkerConnection.instances.append(self)

    def call(self, method_name, args=(), kwargs=None, timeout=10):
        kwargs = kwargs or {}
        self.call_log.append((method_name, args, kwargs))
        if not self._alive:
            raise RuntimeError("Worker process is not alive")
        if self.should_hang:
            self._alive = False
            raise TimeoutError(f"Worker call '{method_name}' timed out after {timeout}s (worker killed)")
        if not self.healthy:
            raise RuntimeError(f"Worker call '{method_name}' failed: mock unhealthy")
        if method_name == "UserTotal":
            return 100
        return None

    def is_alive(self):
        return self._alive

    def close(self):
        self._alive = False


def _reset_fakes():
    FakeWorkerConnection.instances = []


class TestMT5Connection(unittest.TestCase):

    def setUp(self):
        _reset_fakes()
        self.worker_patcher = patch('mt5_worker.WorkerConnection', FakeWorkerConnection)
        self.worker_patcher.start()
        from connection_pool import MT5Connection
        self.MT5Connection = MT5Connection

    def tearDown(self):
        self.worker_patcher.stop()

    def _make_conn(self, pool=None):
        worker_conn = FakeWorkerConnection("test.server.com", 443, 1000, "pw")
        return self.MT5Connection(worker_conn, pool or Mock()), worker_conn

    def test_connection_creation(self):
        from mt5_worker import RemoteAPI
        conn, worker_conn = self._make_conn()

        self.assertIsNotNone(conn.created_at)
        self.assertEqual(conn.use_count, 0)
        self.assertIs(conn._worker_conn, worker_conn)
        self.assertIsInstance(conn.api, RemoteAPI)

    def test_api_forwards_calls_through_worker_conn(self):
        conn, worker_conn = self._make_conn()

        result = conn.api.UserTotal()

        self.assertEqual(result, 100)
        self.assertEqual(worker_conn.call_log[-1][0], "UserTotal")

    def test_connection_touch(self):
        conn, _ = self._make_conn()

        old_last_used = conn.last_used_at
        time.sleep(0.01)
        conn.touch()

        self.assertEqual(conn.use_count, 1)
        self.assertGreater(conn.last_used_at, old_last_used)

    def test_connection_is_healthy(self):
        conn, worker_conn = self._make_conn()

        self.assertTrue(conn.is_healthy())

        worker_conn.healthy = False
        self.assertFalse(conn.is_healthy())

    def test_connection_is_healthy_dead_worker(self):
        conn, worker_conn = self._make_conn()
        worker_conn._alive = False

        self.assertFalse(conn.is_healthy())
        self.assertEqual(len(worker_conn.call_log), 0)

    def test_connection_is_expired(self):
        conn, _ = self._make_conn()

        self.assertFalse(conn.is_expired(max_age=10))

        time.sleep(0.02)
        self.assertTrue(conn.is_expired(max_age=0.01))

    def test_connection_is_idle_too_long(self):
        conn, _ = self._make_conn()

        self.assertFalse(conn.is_idle_too_long(max_idle=10))

        time.sleep(0.02)
        self.assertTrue(conn.is_idle_too_long(max_idle=0.01))

    def test_mark_poisoned(self):
        conn, _ = self._make_conn()

        self.assertFalse(conn._poisoned)
        conn.mark_poisoned("timeout")
        self.assertTrue(conn._poisoned)


class TestMT5ConnectionPool(unittest.TestCase):

    def setUp(self):
        _reset_fakes()
        os.environ['MT5_POOL_METRICS_ENABLED'] = 'false'

        self.worker_patcher = patch('mt5_worker.WorkerConnection', FakeWorkerConnection)
        self.worker_patcher.start()

        import importlib
        import connection_pool
        importlib.reload(connection_pool)
        self.connection_pool = connection_pool
        self.MT5ConnectionPool = connection_pool.MT5ConnectionPool

    def tearDown(self):
        self.worker_patcher.stop()
        if 'MT5_POOL_METRICS_ENABLED' in os.environ:
            del os.environ['MT5_POOL_METRICS_ENABLED']

    def test_pool_initialization(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=2, max_connections=5,
        )
        try:
            stats = pool.stats()
            self.assertEqual(stats['min_connections'], 2)
            self.assertEqual(stats['max_connections'], 5)
            self.assertEqual(stats['total_connections'], 2)
        finally:
            pool.shutdown()

    def test_acquire_and_release(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=1, max_connections=3,
        )
        try:
            conn = pool.acquire(timeout=5)
            self.assertIsNotNone(conn)

            initial_available = pool.stats()['available_connections']
            pool.release(conn)

            self.assertGreater(pool.stats()['available_connections'], initial_available)
        finally:
            pool.shutdown()

    def test_context_manager(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=1, max_connections=3,
        )
        try:
            with pool.get_connection(timeout=5) as conn:
                self.assertIsNotNone(conn)
                self.assertIsNotNone(conn.api)

            stats = pool.stats()
            self.assertGreater(stats['available_connections'], 0)
        finally:
            pool.shutdown()

    def test_concurrent_access(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=2, max_connections=5,
        )

        results = []
        errors = []

        def worker(worker_id):
            try:
                with pool.get_connection(timeout=10) as conn:
                    time.sleep(0.05)
                    results.append(worker_id)
            except Exception as e:
                errors.append(str(e))

        try:
            threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=30)

            self.assertEqual(len(results), 10)
            self.assertEqual(len(errors), 0)
        finally:
            pool.shutdown()

    def test_acquire_timeout(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=1, max_connections=1,
        )
        try:
            conn = pool.acquire(timeout=5)

            with self.assertRaises(TimeoutError):
                pool.acquire(timeout=0.5)

            pool.release(conn)
        finally:
            pool.shutdown()

    def test_shutdown(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=3, max_connections=5,
        )

        conn1 = pool.acquire(timeout=5)
        conn2 = pool.acquire(timeout=5)
        pool.release(conn1)
        pool.release(conn2)

        pool.shutdown()

        with self.assertRaises(RuntimeError):
            pool.acquire(timeout=1)

        stats = pool.stats()
        self.assertEqual(stats['total_connections'], 0)
        self.assertTrue(stats['shutdown'])
        self.assertTrue(all(not w.is_alive() for w in FakeWorkerConnection.instances))

    def test_lifo_reuses_hot_connection(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=3, max_connections=5,
        )
        try:
            first = pool.acquire(timeout=5)
            pool.release(first)
            second = pool.acquire(timeout=5)
            pool.release(second)
            third = pool.acquire(timeout=5)
            pool.release(third)
            self.assertIs(first, second)
            self.assertIs(second, third)
        finally:
            pool.shutdown()

    def test_stats(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=2, max_connections=5,
        )
        try:
            with pool.get_connection(timeout=5) as conn:
                pass

            stats = pool.stats()
            self.assertIn('total_connections', stats)
            self.assertIn('available_connections', stats)
            self.assertIn('connections_created', stats)
            self.assertIn('acquire_count', stats)
            self.assertGreaterEqual(stats['acquire_count'], 1)
        finally:
            pool.shutdown()


    def test_acquire_skips_unhealthy_connection_and_spawns_new(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=1, max_connections=2,
        )
        try:
            stale = pool.acquire(timeout=5)
            stale_pid = stale._worker_conn.pid
            stale._worker_conn.healthy = False
            pool.release(stale)

            fresh = pool.acquire(timeout=5)

            self.assertNotEqual(fresh._worker_conn.pid, stale_pid)
            self.assertTrue(fresh._worker_conn.is_alive())
            self.assertFalse(stale._worker_conn.is_alive())
            pool.release(fresh)
        finally:
            pool.shutdown()

    def test_worker_hang_discards_connection_not_release(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=1, max_connections=2,
        )
        try:
            stats_before = pool.stats()

            with self.assertRaises(TimeoutError):
                with pool.get_connection(timeout=5) as conn:
                    conn._worker_conn.should_hang = True
                    conn.api.SomeSlowMethod(_timeout=1)

            stats_after = pool.stats()
            self.assertEqual(
                stats_after['connections_closed'],
                stats_before['connections_closed'] + 1,
            )

            with pool.get_connection(timeout=5) as conn2:
                self.assertTrue(conn2._worker_conn.is_alive())
        finally:
            pool.shutdown()

    def test_concurrent_connections_unaffected_by_one_hang(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=3, max_connections=5,
        )
        try:
            concurrent_results = {"success": 0, "failed": 0}
            stop_flag = threading.Event()

            def hammer():
                while not stop_flag.is_set():
                    try:
                        with pool.get_connection(timeout=2) as conn:
                            conn.api.UserTotal()
                        concurrent_results["success"] += 1
                    except Exception:
                        concurrent_results["failed"] += 1
                    time.sleep(0.01)

            threads = [threading.Thread(target=hammer, daemon=True) for _ in range(3)]
            for t in threads:
                t.start()
            time.sleep(0.1)

            try:
                with pool.get_connection(timeout=5) as conn:
                    conn._worker_conn.should_hang = True
                    conn.api.SomeSlowMethod(_timeout=0.5)
            except TimeoutError:
                pass

            time.sleep(0.3)
            stop_flag.set()
            for t in threads:
                t.join(timeout=2)

            self.assertGreater(concurrent_results["success"], 0)
            self.assertEqual(concurrent_results["failed"], 0)
        finally:
            pool.shutdown()

    def test_release_discards_dead_worker_instead_of_pooling(self):
        pool = self.MT5ConnectionPool(
            host="test.server.com", port=443, login=1000, password="test",
            min_connections=1, max_connections=2,
        )
        try:
            conn = pool.acquire(timeout=5)
            conn._worker_conn.close()

            stats_before_release = pool.stats()
            pool.release(conn)
            stats_after_release = pool.stats()

            self.assertEqual(
                stats_after_release['connections_closed'],
                stats_before_release['connections_closed'] + 1,
            )
            self.assertTrue(all(w.is_alive() for w in FakeWorkerConnection.instances
                                 if w is not conn._worker_conn))
        finally:
            pool.shutdown()


class TestPoolMetrics(unittest.TestCase):

    def test_metrics_disabled(self):
        os.environ['MT5_POOL_METRICS_ENABLED'] = 'false'
        try:
            with patch('mt5_worker.WorkerConnection', FakeWorkerConnection):
                import importlib
                import connection_pool
                importlib.reload(connection_pool)

                metrics = connection_pool.PoolMetrics("test")
                self.assertFalse(metrics.enabled)

                metrics.inc_acquire()
                metrics.inc_connections_created()
                metrics.update_connection_counts(1, 1, 1, 5)
        finally:
            del os.environ['MT5_POOL_METRICS_ENABLED']


class TestCreatePoolFromEnv(unittest.TestCase):

    def setUp(self):
        _reset_fakes()
        os.environ['MT5_POOL_METRICS_ENABLED'] = 'false'
        self.worker_patcher = patch('mt5_worker.WorkerConnection', FakeWorkerConnection)
        self.worker_patcher.start()

    def tearDown(self):
        self.worker_patcher.stop()
        for key in list(os.environ.keys()):
            if key.startswith('MT5_POOL_'):
                del os.environ[key]

    def test_create_with_defaults(self):
        import importlib
        import connection_pool
        importlib.reload(connection_pool)

        pool = connection_pool.create_pool_from_env(
            host="test.server.com", port=443, login=1000, password="test",
        )
        try:
            self.assertGreaterEqual(pool.min_connections, 5)
            self.assertGreaterEqual(pool.max_connections, pool.min_connections)
        finally:
            pool.shutdown()

    def test_create_with_env_vars(self):
        os.environ['MT5_POOL_MIN_CONNECTIONS'] = '3'
        os.environ['MT5_POOL_MAX_CONNECTIONS'] = '10'
        os.environ['MT5_POOL_MAX_AGE'] = '1800'

        import importlib
        import connection_pool
        importlib.reload(connection_pool)

        pool = connection_pool.create_pool_from_env(
            host="test.server.com", port=443, login=1000, password="test",
        )
        try:
            self.assertEqual(pool.min_connections, 3)
            self.assertEqual(pool.max_connections, 10)
            self.assertEqual(pool.max_connection_age, 1800)
        finally:
            pool.shutdown()


if __name__ == '__main__':
    unittest.main(verbosity=2)
