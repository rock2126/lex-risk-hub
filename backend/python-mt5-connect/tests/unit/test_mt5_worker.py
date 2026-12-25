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

    def test_mt_log_record_tuple_subclass_is_serialized_and_picklable(self):
        import pickle
        from collections import namedtuple

        MTLogRecordPy = namedtuple("MTLogRecordPy", ["code", "datetime", "datetime_msc", "source", "message"])
        records = (
            MTLogRecordPy(0, 1700000000, 1700000000123, "Server", "started"),
            MTLogRecordPy(2, 1700000001, 1700000001456, "Trade", "error"),
        )
        result = mt5_worker._serialize_result(records)
        self.assertEqual(len(result), 2)
        self.assertIsInstance(result[0], SimpleNamespace)
        self.assertEqual(result[0].source, "Server")
        self.assertEqual(result[1].code, 2)
        # Must be picklable across multiprocessing Pipe
        self.assertTrue(len(pickle.dumps(result)) > 0)

    def test_remote_api_inherits_timeout_from_mt5_call_with_timeout(self):
        from mt5_timeout import mt5_call_with_timeout

        worker_conn = Mock()
        worker_conn.call.return_value = ["EURUSD"]
        api = mt5_worker.RemoteAPI(worker_conn, default_timeout=10)

        out = mt5_call_with_timeout(
            lambda: api.SymbolRequestArray("*", ""),
            timeout=30,
            operation="SymbolRequestArray",
        )
        self.assertEqual(out, ["EURUSD"])
        worker_conn.call.assert_called_once_with("SymbolRequestArray", ("*", ""), {}, timeout=30)
        self.assertIsNone(getattr(mt5_worker._current_worker_conn, "timeout", None))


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
            "users_total",
            "online_users_rows",
            "daily_report_stats",
        ):
            self.assertIn(name, mt5_worker._COMPOUND_OPS)

    def test_new_compound_ops_aggregate_inside_worker(self):
        api = Mock()
        api.UserLogins.return_value = False
        api.UserRequestByGroup.return_value = [SimpleNamespace(Registration=86450), SimpleNamespace(Registration=10)]
        self.assertEqual(mt5_worker._COMPOUND_OPS["users_total"](api), 2)

        api.OnlineGetArray.return_value = [
            SimpleNamespace(Login=1000, Group="managers\\administrators", Address="1.2.3.4", Time=1700000000)
        ]
        online = mt5_worker._COMPOUND_OPS["online_users_rows"](api)
        self.assertEqual(online, [{"Login": 1000, "Group": "managers\\administrators", "Address": "1.2.3.4", "Time": 1700000000}])

        api.DealRequestByGroup.return_value = [
            SimpleNamespace(Action=0, Profit=-5.0, Volume=100, VolumeExt=1000000),
            SimpleNamespace(Action=2, Profit=200.0, Volume=0, VolumeExt=0),
            SimpleNamespace(Action=2, Profit=-30.0, Volume=0, VolumeExt=0),
        ]
        api.HistoryRequestByGroup.return_value = [SimpleNamespace(Order=1), SimpleNamespace(Order=2)]
        stats = mt5_worker._COMPOUND_OPS["daily_report_stats"](api, "demo", 86400, 172799)
        self.assertEqual(stats["total_orders"], 2)
        self.assertEqual(stats["total_deals"], 3)
        self.assertEqual(stats["total_profit"], -5.0)
        self.assertEqual(stats["total_deposit"], 200.0)
        self.assertEqual(stats["total_withdrawal"], 30.0)
        self.assertEqual(stats["new_accounts"], 1)
        self.assertEqual(stats["total_volume_lots"], 0.01)

    def test_projection_and_aggregation_compound_ops(self):
        api = Mock()
        api.TickHistoryRequest.return_value = [
            SimpleNamespace(datetime=100 + i, bid=1.1 + i * 0.001, ask=1.101 + i * 0.001, volume=10, flags=2)
            for i in range(5)
        ]
        ticks = mt5_worker._COMPOUND_OPS["tick_history_rows"](api, "EURUSD", 100, 200, 2)
        self.assertEqual(len(ticks), 2)
        self.assertEqual(ticks[0][0], 103)
        self.assertEqual(ticks[1][0], 104)

        api.UserRequestByGroup.return_value = [
            SimpleNamespace(Login=1, Group="demo\\USD", Balance=50.0, FirstName="A", LastName="B", Registration=100),
            SimpleNamespace(Login=2, Group="demo\\EUR", Balance=80.0, FirstName="C", LastName="D", Registration=200),
        ]
        api.UserAccountRequestArray.return_value = [
            SimpleNamespace(Login=1, Balance=50.0, Equity=55.0, Profit=5.0, Margin=10.0, MarginFree=45.0),
            SimpleNamespace(Login=2, Balance=80.0, Equity=78.0, Profit=-2.0, Margin=20.0, MarginFree=58.0),
        ]
        api.PositionRequestByGroup.return_value = [
            SimpleNamespace(Login=1, Symbol="EURUSD", Action=0, Volume=100, VolumeExt=1000000, PriceOpen=1.1, Profit=5.0, Digits=5),
            SimpleNamespace(Login=2, Symbol="EURUSD", Action=1, Volume=200, VolumeExt=2000000, PriceOpen=1.2, Profit=-2.0, Digits=5),
        ]
        users = mt5_worker._COMPOUND_OPS["users_by_group_rows"](api, "demo\\*")
        self.assertEqual(len(users), 2)
        self.assertEqual(users[0]["Login"], 1)

        accs = mt5_worker._COMPOUND_OPS["accounts_by_group_rows"](api, "demo\\*", 0)
        self.assertEqual(len(accs), 2)
        self.assertEqual(accs[1]["Equity"], 78.0)

        acc_sum = mt5_worker._COMPOUND_OPS["account_summary_stats"](api, "demo\\*")
        self.assertEqual(acc_sum["total_accounts"], 2)
        self.assertEqual(acc_sum["active_positions"], 2)
        self.assertEqual(acc_sum["total_balance"], 130.0)

        ccy_sum = dict((c, (b, n)) for c, b, n in mt5_worker._COMPOUND_OPS["currency_summary_stats"](api, "demo\\*"))
        self.assertEqual(ccy_sum["USD"], (50.0, 1))
        self.assertEqual(ccy_sum["EUR"], (80.0, 1))

        mkt_sum = mt5_worker._COMPOUND_OPS["market_summary_stats"](api, "*", "EURUSD")
        self.assertEqual(len(mkt_sum), 1)
        self.assertEqual(mkt_sum[0][0], "EURUSD")
        self.assertEqual(mkt_sum[0][2], 2)  # 2 clients

        api.DealRequestByGroup.return_value = [
            SimpleNamespace(Login=1, Action=0, Profit=12.5, Commission=-1.5, Volume=100, VolumeExt=1000000),
            SimpleNamespace(Login=1, Action=2, Profit=500.0, Commission=0.0, Volume=0, VolumeExt=0),
        ]
        gen = mt5_worker._COMPOUND_OPS["generate_report_stats"](api, "profit_loss", "demo\\*", 0, 1000, 0)
        self.assertEqual(gen, {"total_deals": 1, "total_profit": 12.5, "total_commission": -1.5})

        d_stats = mt5_worker._COMPOUND_OPS["daily_deals_stats"](api, "demo\\*", 0, 1000)
        self.assertEqual(d_stats["total_deals"], 2)
        self.assertEqual(d_stats["total_deposit"], 500.0)
        self.assertEqual(d_stats["total_profit"], 12.5)
        self.assertEqual(mt5_worker._COMPOUND_OPS["daily_users_count"](api, "demo\\*", 90, 150), 1)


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


class TestWorkerMainAdminConnect(unittest.TestCase):
    def test_worker_main_admin_connect_passes_pump_mode_and_timeout(self):
        from unittest.mock import patch

        mock_api = Mock()
        mock_api.Connect.return_value = True
        mock_conn = Mock()
        mock_conn.recv.return_value = None

        with patch.object(mt5_worker.mt5manager, "AdminAPI", return_value=mock_api, create=True):
            mt5_worker._worker_main(
                mock_conn,
                "10.18.208.241",
                443,
                1000,
                "secret",
                0,
                15000,
                "admin",
            )

        mock_api.Connect.assert_called_once_with("10.18.208.241:443", 1000, "secret", 0, 15000)
        mock_api.Disconnect.assert_called_once()
        mock_conn.close.assert_called_once()


if __name__ == '__main__':
    unittest.main(verbosity=2)
