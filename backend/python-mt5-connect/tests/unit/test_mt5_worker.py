"""mt5_worker.py 单元测试

覆盖子进程隔离改造里新增的纯 Python 逻辑（不需要真的 spawn 子进程/
依赖 MT5Manager DLL 的部分）：
- _serialize_result: 原生对象 -> 可跨进程 pickle 的 SimpleNamespace
- register_compound_op / _COMPOUND_OPS 注册表
- RemoteAPI.__getattr__ 透明转发 + _timeout 覆盖
- mt5manager.LastError() 转发 shim（按线程读取当前 worker 连接的 last_error）

WorkerConnection/_worker_main 本身依赖真实 multiprocessing.Process +
MT5Manager DLL，无法在这个开发环境里单元测试，其行为已经在真实 dev
环境的连接池卡死隔离验证里跑通（人为制造 worker 卡死，确认超时+kill+
不影响并发流量），这里不重复用 mock 模拟一遍等价行为。
"""
import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mt5_worker


class FakeMTObject:
    """模拟一个原生 MT5 SDK 对象：公开属性 + 一些应该被反射逻辑跳过的东西"""

    def __init__(self, **fields):
        for k, v in fields.items():
            setattr(self, k, v)
        self._private_field = "should be skipped"

    def SomeMethod(self):
        """应该被 _serialize_result 跳过——它是可调用对象，不是数据字段"""
        return "not a field"


class TestSerializeResult(unittest.TestCase):
    def test_primitives_pass_through_unchanged(self):
        for value in (None, True, False, 1, 1.5, "s", b"bytes"):
            self.assertEqual(mt5_worker._serialize_result(value), value)

    def test_list_and_tuple_recurse(self):
        result = mt5_worker._serialize_result([1, "a", None])
        self.assertEqual(result, [1, "a", None])

        result = mt5_worker._serialize_result((1, 2))
        self.assertEqual(result, [1, 2])

    def test_dict_becomes_namespace(self):
        result = mt5_worker._serialize_result({"Login": 1001, "Balance": 100.0})

        self.assertIsInstance(result, SimpleNamespace)
        self.assertEqual(result.Login, 1001)
        self.assertEqual(result.Balance, 100.0)
        # 关键性质：getattr 对 SimpleNamespace 生效（对 plain dict 不会）
        self.assertEqual(getattr(result, "Login", 0), 1001)
        self.assertEqual(getattr(result, "Missing", "default"), "default")

    def test_native_object_reflected_into_namespace(self):
        obj = FakeMTObject(Login=1001, Group="demo", Balance=500.0)

        result = mt5_worker._serialize_result(obj)

        self.assertIsInstance(result, SimpleNamespace)
        self.assertEqual(result.Login, 1001)
        self.assertEqual(result.Group, "demo")
        self.assertEqual(result.Balance, 500.0)
        # 私有属性和方法都不应该出现
        self.assertFalse(hasattr(result, "_private_field"))
        self.assertFalse(hasattr(result, "SomeMethod"))

    def test_nested_object_and_list_of_objects(self):
        account = FakeMTObject(Currency="USD")
        user = FakeMTObject(Login=1001, Account=account)
        positions = [FakeMTObject(Position=1, Symbol="EURUSD"),
                     FakeMTObject(Position=2, Symbol="GBPUSD")]

        user_result = mt5_worker._serialize_result(user)
        positions_result = mt5_worker._serialize_result(positions)

        self.assertIsInstance(user_result.Account, SimpleNamespace)
        self.assertEqual(user_result.Account.Currency, "USD")
        self.assertEqual(len(positions_result), 2)
        self.assertEqual(positions_result[0].Symbol, "EURUSD")
        self.assertEqual(positions_result[1].Position, 2)

    def test_attribute_serialization_failure_is_skipped_not_fatal(self):
        class Broken:
            @property
            def BadField(self):
                raise RuntimeError("boom")

        obj = Broken()
        # 不应该抛异常，只是跳过这个字段
        result = mt5_worker._serialize_result(obj)
        self.assertIsInstance(result, SimpleNamespace)
        self.assertFalse(hasattr(result, "BadField"))


class TestCompoundOpRegistry(unittest.TestCase):
    def test_register_and_lookup(self):
        name = "test_op_for_unit_test"
        try:
            @mt5_worker.register_compound_op(name)
            def _op(api, x):
                return x * 2

            self.assertIn(name, mt5_worker._COMPOUND_OPS)
            self.assertEqual(mt5_worker._COMPOUND_OPS[name](Mock(), 21), 42)
        finally:
            mt5_worker._COMPOUND_OPS.pop(name, None)

    def test_real_compound_ops_are_registered(self):
        for name in ("dealer_send", "dealer_answer", "user_add", "user_update", "order_update"):
            self.assertIn(name, mt5_worker._COMPOUND_OPS)


class TestRemoteAPI(unittest.TestCase):
    def test_getattr_forwards_to_worker_conn_call(self):
        worker_conn = Mock()
        worker_conn.call.return_value = 42
        api = mt5_worker.RemoteAPI(worker_conn, default_timeout=10)

        result = api.UserTotal()

        self.assertEqual(result, 42)
        worker_conn.call.assert_called_once_with("UserTotal", (), {}, timeout=10)

    def test_getattr_passes_args_and_kwargs(self):
        worker_conn = Mock()
        worker_conn.call.return_value = "ok"
        api = mt5_worker.RemoteAPI(worker_conn, default_timeout=10)

        result = api.UserGet(1001, extra="x")

        self.assertEqual(result, "ok")
        worker_conn.call.assert_called_once_with("UserGet", (1001,), {"extra": "x"}, timeout=10)

    def test_timeout_kwarg_overrides_default_and_is_not_forwarded(self):
        worker_conn = Mock()
        worker_conn.call.return_value = None
        api = mt5_worker.RemoteAPI(worker_conn, default_timeout=10)

        api.SlowMethod(_timeout=30)

        worker_conn.call.assert_called_once_with("SlowMethod", (), {}, timeout=30)

    def test_each_attribute_access_is_independent(self):
        """api.MethodA 和 api.MethodB 应该各自转发成对应的 method_name"""
        worker_conn = Mock()
        worker_conn.call.return_value = None
        api = mt5_worker.RemoteAPI(worker_conn)

        api.MethodA()
        api.MethodB()

        self.assertEqual(
            [c.args[0] for c in worker_conn.call.call_args_list],
            ["MethodA", "MethodB"],
        )


class TestLastErrorShim(unittest.TestCase):
    def setUp(self):
        # 每个用例后恢复到干净状态，避免线程本地状态串到别的测试
        mt5_worker.clear_current_worker_conn()

    def tearDown(self):
        mt5_worker.clear_current_worker_conn()

    def test_shim_falls_back_when_no_active_connection(self):
        import MT5Manager as mt5manager

        mt5_worker.install_last_error_shim()
        mt5_worker.clear_current_worker_conn()

        # 没有设置 current_worker_conn 时，应该退回真实（这里是 mock）实现
        result = mt5manager.LastError()
        self.assertIsNotNone(result)  # conftest 里的 MagicMock 调用不会是 None

    def test_shim_reads_from_current_worker_conn(self):
        import MT5Manager as mt5manager

        mt5_worker.install_last_error_shim()

        fake_conn = Mock()
        fake_conn.last_error = (1, 2, "mock error from worker")
        mt5_worker.set_current_worker_conn(fake_conn)

        self.assertEqual(mt5manager.LastError(), (1, 2, "mock error from worker"))

        mt5_worker.clear_current_worker_conn()

    def test_shim_is_thread_local(self):
        """set_current_worker_conn 只影响当前线程，不应该串到其它线程"""
        import MT5Manager as mt5manager

        mt5_worker.install_last_error_shim()

        main_conn = Mock()
        main_conn.last_error = "main-thread-error"
        mt5_worker.set_current_worker_conn(main_conn)

        other_thread_result = {}

        def other_thread_body():
            # 这个线程从没调用过 set_current_worker_conn，应该看不到主线程设置的值
            other_thread_result["conn"] = getattr(mt5_worker._current_worker_conn, 'conn', None)

        t = threading.Thread(target=other_thread_body)
        t.start()
        t.join(timeout=5)

        self.assertIsNone(other_thread_result["conn"])
        # 主线程自己的值应该还在
        self.assertEqual(mt5manager.LastError(), "main-thread-error")

        mt5_worker.clear_current_worker_conn()

    def test_install_is_idempotent(self):
        """多次调用 install_last_error_shim 不应该重复包裹/出错"""
        mt5_worker.install_last_error_shim()
        mt5_worker.install_last_error_shim()
        mt5_worker.install_last_error_shim()
        # 不抛异常即视为通过；shim 内部用 _last_error_shim_installed 保证幂等


if __name__ == '__main__':
    unittest.main(verbosity=2)
