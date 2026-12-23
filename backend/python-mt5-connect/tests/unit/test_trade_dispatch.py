from contextlib import nullcontext
from types import SimpleNamespace as Row
from unittest.mock import Mock

import pytest

from dealer_batch import MAX_BATCH, close_evidence, execute_batch, _fields
from reconciliation import match_deal
from trade_dispatch import TradeDispatcher, command_for, to_proto


def test_multisend_preserves_mapping_when_callbacks_arrive_out_of_order(monkeypatch):
    import dealer_batch

    class Request:
        EnTradeActions = Row(TA_DEALER_ORD_PENDING=201)

        def __init__(self, api):
            self.Action = 200

    monkeypatch.setattr(dealer_batch, "mt5", Row(MTRequest=Request))
    api = Mock()
    sinks = []

    def submit(req, sink):
        sinks.append(sink)
        if len(sinks) == 2:
            for i in [1, 0]:
                sinks[i].OnDealerAnswer(
                    Row(
                        ResultOrder=100 + i,
                        ResultDeal=101 + i,
                        ResultRetcode=10009,
                        ResultVolumeExt=1000000,
                        ResultPrice=1.25,
                    )
                )
        return True

    api.DealerSend.side_effect = submit
    result = execute_batch(api, [dict(op="SendOrder", login=i, fields={"Login": i}) for i in [7, 8]], 0.1)
    assert [(x["login"], x["order_id"]) for x in result] == [(7, 100), (8, 101)]
    assert api.DealerSend.call_count == 2


def test_oversize_batch_rejected_before_sdk():
    api = Mock()
    with pytest.raises(ValueError):
        execute_batch(api, [{}] * (MAX_BATCH + 1))
    api.DealerSend.assert_not_called()


def test_wrong_owner_rejected_before_submit():
    with pytest.raises(ValueError, match="account"):
        _fields(dict(op="ClosePosition", login=7, ticket=31), {31: Row(Login=9)}, {})


def test_close_requires_matching_deal_and_volume():
    api = Mock()
    row = dict(login=7, deal_id=88, order_id=99, volume_ext=1000000)
    deal = Row(Login=7, Order=99, Deal=88, Entry=1, VolumeExt=500000, Profit=-4, Time=100)
    api.DealRequestByTickets.return_value = [deal]
    close_evidence(api, [row])
    assert not row.get("profit_confirmed")
    deal.VolumeExt = 1000000
    close_evidence(api, [row])
    reply = to_proto("ClosePosition", dict(row, code=0, message="ok"))
    assert reply.result.profit_confirmed and reply.result.profit == -4 and reply.result.deal_id == 88


def test_recovery_requires_unique_evidence():
    cmd = dict(op="ClosePosition", kind="trade", login=7, ticket=5, reference="unique", volume=0.01)
    deal = Row(
        Login=7,
        Deal=11,
        Order=9,
        Entry=1,
        VolumeExt=1000000,
        Comment="unique",
        PositionID=5,
        Price=1,
        Profit=-1,
        Time=100,
    )
    assert match_deal(cmd, []) is None
    assert match_deal(cmd, [deal, deal]) is None
    assert match_deal(cmd, [deal])["deal_id"] == 11
    assert match_deal(dict(cmd, login=8), [deal]) is None
    assert match_deal(dict(cmd, volume=0.02), [deal]) is None


def test_balance_recovery_checks_exact_amount():
    cmd = dict(kind="balance", login=7, action=2, amount=12, tag="A")
    deal = Row(Login=7, Action=2, Profit=-12, Comment="A", Deal=777)
    assert match_deal(cmd, [deal]) is None
    deal.Profit = 12
    assert match_deal(cmd, [deal]) == dict(deal_id=777)


@pytest.mark.parametrize("state,expected", [("pending", 9), ("resolved", 0), ("conflict", 3)])
def test_previous_request_never_resubmitted(monkeypatch, state, expected):
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    pool = Mock(max_connections=1)
    req = Row(login=1, position=77, volume=0.01)
    payload = command_for("ClosePosition", req, "id")
    if state == "conflict":
        payload["ticket"] = 78
    journal.reserve.return_value = [dict(state=state, payload=payload, result={"code": 0})]
    dispatcher = TradeDispatcher(pool, 1, Mock())
    try:
        assert dispatcher.submit("ClosePosition", req, "id").result(timeout=2)["code"] == expected
        pool.get_connection.assert_not_called()
    finally:
        dispatcher.shutdown()


def test_uncertain_batch_never_retried(monkeypatch):
    journal = Mock()
    monkeypatch.setattr("trade_dispatch.configured_journal", lambda: journal)
    journal.reserve.return_value = [None]
    api = Mock()
    api.dealer_batch.side_effect = TimeoutError()
    pool = Mock(max_connections=1)
    pool.get_connection.return_value = nullcontext(Row(api=api))
    dispatcher = TradeDispatcher(pool, 1, Mock())
    try:
        reply = dispatcher.submit("ClosePosition", Row(login=1, position=77, volume=0.01), "id").result(timeout=2)
        assert reply["code"] == 9
        api.dealer_batch.assert_called_once()
        journal.resolve.assert_not_called()
    finally:
        dispatcher.shutdown()
