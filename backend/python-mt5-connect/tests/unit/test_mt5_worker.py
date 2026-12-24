import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mt5_worker


class FakeMTObject:

    def __init__(self, **fields):
        for k, v in fields.items():
            setattr(self, k, v)
        self._private_field = "should be skipped"

    def SomeMethod(self):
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
        self.assertEqual(getattr(result, "Login", 0), 1001)
        self.assertEqual(getattr(result, "Missing", "default"), "default")

    def test_native_object_reflected_into_namespace(self):
        obj = FakeMTObject(Login=1001, Group="demo", Balance=500.0)

        result = mt5_worker._serialize_result(obj)

        self.assertIsInstance(result, SimpleNamespace)
        self.assertEqual(result.Login, 1001)
        self.assertEqual(result.Group, "demo")
        self.assertEqual(result.Balance, 500.0)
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
        for name in (
            "dealer_send",
            "dealer_answer",
            "user_add",
            "user_update",
            "request_close_deals",
            "order_cancel_batch",
            "build_dealer_request",
            "build_dealer_requests_batch",
        ):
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
        mt5_worker.clear_current_worker_conn()

    def tearDown(self):
        mt5_worker.clear_current_worker_conn()

    def test_shim_falls_back_when_no_active_connection(self):
        import MT5Manager as mt5manager

        mt5_worker.install_last_error_shim()
        mt5_worker.clear_current_worker_conn()

        result = mt5manager.LastError()
        self.assertIsNotNone(result)

    def test_shim_reads_from_current_worker_conn(self):
        import MT5Manager as mt5manager

        mt5_worker.install_last_error_shim()

        fake_conn = Mock()
        fake_conn.last_error = (1, 2, "mock error from worker")
        mt5_worker.set_current_worker_conn(fake_conn)

        self.assertEqual(mt5manager.LastError(), (1, 2, "mock error from worker"))

        mt5_worker.clear_current_worker_conn()

    def test_shim_is_thread_local(self):
        import MT5Manager as mt5manager

        mt5_worker.install_last_error_shim()

        main_conn = Mock()
        main_conn.last_error = "main-thread-error"
        mt5_worker.set_current_worker_conn(main_conn)

        other_thread_result = {}

        def other_thread_body():
            other_thread_result["conn"] = getattr(mt5_worker._current_worker_conn, 'conn', None)

        t = threading.Thread(target=other_thread_body)
        t.start()
        t.join(timeout=5)

        self.assertIsNone(other_thread_result["conn"])
        self.assertEqual(mt5manager.LastError(), "main-thread-error")

        mt5_worker.clear_current_worker_conn()

    def test_install_is_idempotent(self):
        mt5_worker.install_last_error_shim()
        mt5_worker.install_last_error_shim()
        mt5_worker.install_last_error_shim()


if __name__ == '__main__':
    unittest.main(verbosity=2)
