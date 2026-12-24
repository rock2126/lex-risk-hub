from contextlib import nullcontext
from types import SimpleNamespace as Row
from unittest.mock import Mock

import pb2 as pb
import pytest
from http_server import create_app
from mt5_worker import WorkerConnection, _enable_trading, _serve_calls
from services.batch_trade_service import BatchTradeService
from services.balance_service import BalanceService
from services.query_service import QueryService


def test_http_reuses_the_registered_service_and_subset():
    pool = Mock()
    balance = BalanceService(pool)
    app = create_app(pool, services=[balance], subset={"Deposit"})
    assert app.state.balance_service is balance
    assert set(app.openapi()["paths"]) == {"/health", "/api/v1/balance/deposit"}


def test_query_only_cannot_mount_unrelated_writes():
    service = QueryService.__new__(QueryService)
    paths = create_app(None, services=[service]).openapi()["paths"]
    assert "/api/v1/query/source-snapshot" in paths
    assert all(list(methods) == ["get"] for methods in paths.values())


def test_worker_disposes_mismatched_reply():
    worker = WorkerConnection.__new__(WorkerConnection)
    worker._process = Mock()
    worker._req_counter = 0
    worker._parent_conn = Mock()
    worker._parent_conn.recv.return_value = (99, "ok", 777, None)
    worker._kill = Mock()
    with pytest.raises(RuntimeError, match="Unexpected worker reply"):
        worker._call_inner("UserRequest", (17,), {}, 1)
    worker._kill.assert_called_once()


def test_worker_reads_last_error_before_serializing(monkeypatch):
    events = []
    monkeypatch.setattr("mt5_worker.mt5manager", Row(LastError=lambda: events.append("last_error")))
    monkeypatch.setattr("mt5_worker._serialize_result", lambda v: events.append("serialize"))
    pipe = Mock()
    pipe.recv.side_effect = [(1, "UserRequest", (9,), {}), None]
    _serve_calls(Mock(), pipe)
    assert events == ["last_error", "serialize", "serialize"]


def test_enabling_trading_preserves_unrelated_rights(monkeypatch):
    rights = Row(USER_RIGHT_ENABLED=1, USER_RIGHT_TRADE_DISABLED=4)
    monkeypatch.setattr("mt5_worker.mt5manager", Row(MTUser=Row(EnUsersRights=rights)))
    api = Mock()
    user = Row(Rights=4 | 1024)
    api.UserRequest.return_value = user
    assert _enable_trading(api, 7)
    assert user.Rights == 1025


@pytest.fixture
def batch():
    pool = Mock(max_connections=2)
    pool.get_connection.side_effect = lambda **kw: nullcontext(Row(api=Mock()))
    service = BatchTradeService(pool)
    service._trade = Mock()
    yield service
    service.shutdown()


def test_unconfirmed_copy_never_resubmitted(batch):
    batch._trade.SendOrder.side_effect = TimeoutError("no answer")
    request = pb.CopyTradeRequest(master_login=10, follower_logins=[11], symbol="EURUSD", fixed_volume_lots=0.01)
    response = batch.CopyTrade(request, None)
    assert response.ret_code and not response.result.results[0].success
    batch._trade.SendOrder.assert_called_once()


@pytest.mark.parametrize("followers", [[10], [11, 11], [-1]])
def test_copy_rejects_bad_followers_before_dealer_send(batch, followers):
    req = pb.CopyTradeRequest(master_login=10, follower_logins=followers, symbol="EURUSD", fixed_volume_lots=0.01)
    assert batch.CopyTrade(req, None).ret_code
    batch._trade.SendOrder.assert_not_called()


def test_missing_master_does_not_fall_back_to_buy(batch):
    batch._positions = Mock(return_value=[])
    req = pb.CopyTradeRequest(master_login=10, master_position_ticket=12, follower_logins=[11], symbol="EURUSD")
    assert batch.CopyTrade(req, None).ret_code
    batch._trade.SendOrder.assert_not_called()


def test_partial_copy_close_failure_does_not_repeat_the_first_close(batch):
    batch._positions = Mock(return_value=[Row(Position=i, Comment="copy:10:8") for i in (11, 12, 13)])
    batch._trade.ClosePosition.side_effect = [
        pb.ClosePositionResponse(result=pb.ClosePositionResponse.Result(order_ticket=81)),
        pb.ClosePositionResponse(ret_code=9, ret_msg="unknown"),
    ]
    req = pb.CopyCloseRequest(master_login=10, master_position_ticket=8, follower_logins=[20])
    response = batch.CopyClose(req, None)
    assert response.ret_code != 0
    assert response.result.results[0].order_ticket == 81
    assert [c.args[0].position_ticket for c in batch._trade.ClosePosition.call_args_list] == [11, 12]


def test_local_time_is_not_substituted_when_mt5_clock_is_unavailable():
    from services.monitoring_service import MonitoringService

    pool = Mock()
    api = Mock()
    api.has_real_method.return_value = False
    pool.get_connection.side_effect = lambda **kw: nullcontext(Row(api=api))
    result = MonitoringService(pool).GetServerTime(pb.GetServerTimeRequest(), None)
    assert result.ret_code != 0 and not result.HasField("result")
