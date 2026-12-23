from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from source_snapshot import read_source_snapshot


@pytest.fixture
def connection():
    api = Mock()
    api.NetworkServer.return_value = "Broker-Live"
    api.UserRequestByGroup.return_value = [SimpleNamespace(Login=101, Group="real", Name="A", Leverage=100)]
    api.UserAccountRequestArray.return_value = [SimpleNamespace(Login=101, Balance=100)]
    for operation in ("PositionRequestByGroup", "OrderRequestByGroup", "GroupRequestArray",
                      "SymbolRequestArray", "DealRequestByGroup"):
        getattr(api, operation).return_value = []
    conn = Mock(api=api)
    pool = Mock()
    pool.get_connection.side_effect = lambda: nullcontext(conn)
    return pool, conn


def test_group_wide_baseline_uses_one_connection_without_per_account_reads(connection):
    pool, conn = connection
    result = read_source_snapshot(pool)
    assert result["server_name"] == "Broker-Live"
    assert result["accounts"][0]["login"] == "101"
    assert result["positions"] == [] and result["deals"] == []
    pool.get_connection.assert_called_once_with()
    conn.api.UserAccountRequest.assert_not_called()
    conn.api.PositionRequestByGroup.assert_called_once_with("*")
    conn.api.DealRequestByGroup.assert_not_called()


def test_failed_collection_does_not_become_empty_success(connection):
    pool, conn = connection
    conn.api.OrderRequestByGroup.return_value = False
    with pytest.raises(ValueError):
        read_source_snapshot(pool)


def test_source_keeps_country_and_a_zero_floating_separate_from_profit(connection):
    pool, conn = connection
    conn.api.UserRequestByGroup.return_value[0].Country = "Test"
    account = conn.api.UserAccountRequestArray.return_value[0]
    account.Floating = 0
    account.Profit = 75
    result = read_source_snapshot(pool)
    assert result["users"][0]["country"] == "Test"
    assert result["accounts"][0]["floating"] == 0
    assert result["accounts"][0]["profit"] == 75


def test_timeout_marks_connection_and_delta_window_is_bounded(connection):
    pool, conn = connection
    conn.api.PositionRequestByGroup.side_effect = TimeoutError("worker timeout")
    with pytest.raises(TimeoutError):
        read_source_snapshot(pool)
    conn.mark_poisoned.assert_called_once_with("SourceSnapshot")
    pool.reset_mock()
    with pytest.raises(ValueError):
        read_source_snapshot(pool, from_time=1, to_time=90000)
    pool.get_connection.assert_not_called()


def test_user_created_between_calls_is_reconciled_once(connection):
    pool, conn = connection
    original = conn.api.UserRequestByGroup.return_value
    new = SimpleNamespace(Login=102, Group="real", Name="B", Leverage=100)
    conn.api.UserRequestByGroup.side_effect = [original, [*original, new]]
    conn.api.UserAccountRequestArray.return_value.append(SimpleNamespace(Login=102, Balance=0))
    assert len(read_source_snapshot(pool)["users"]) == 2
    assert conn.api.UserRequestByGroup.call_count == 2


def test_mismatched_logins_never_publish_a_snapshot(connection):
    pool, conn = connection
    conn.api.UserAccountRequestArray.return_value[0].Login = 102
    with pytest.raises(ValueError, match="users and accounts differ"):
        read_source_snapshot(pool)
    assert conn.api.UserRequestByGroup.call_count == 2


def test_worker_only_returns_snapshot_columns():
    from mt5_worker import _snapshot_rows
    api = Mock()
    api.UserRequestByGroup.return_value = [
        SimpleNamespace(Login=7, Group="demo", Name="A", Leverage=50, EMail="not-needed")
    ]
    assert _snapshot_rows(api, "UserRequestByGroup", "*") == [
        dict(Login=7, Group="demo", Name="A", Leverage=50, Country="")
    ]
    with pytest.raises(KeyError):
        _snapshot_rows(api, "UnknownMethod")
    api.UnknownMethod.assert_not_called()


def test_full_snapshot_prefers_synced_symbols_and_falls_back_on_empty():
    from mt5_worker import RemoteAPI, _snapshot_rows
    worker = Mock(pump_mode=0x200, available_methods={"SymbolGetArray"})
    RemoteAPI(worker).snapshot_call("SymbolRequestArray", ("*", ""), 12)
    worker.call.assert_called_once_with("snapshot_rows", ("SymbolGetArray",), timeout=12)
    api = Mock()
    api.SymbolGetArray.return_value = []
    api.SymbolRequestArray.return_value = []
    assert _snapshot_rows(api, "SymbolGetArray") == []
    api.SymbolRequestArray.assert_called_once_with("*", "")
