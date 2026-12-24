from types import SimpleNamespace as Row
from unittest.mock import Mock

import pytest
from dealer import DealerSink, send_dealer_request


def answer(code=10009):
    return Row(
        ResultRetcode=code,
        ResultOrder=101,
        ResultDeal=102,
        ResultPrice=1.20,
        ResultVolumeExt=1_000_000,
        Order=77,
        Position=78,
    )


@pytest.mark.parametrize("legacy_first", [False, True])
def test_answer_can_arrive_before_send_returns(legacy_first):
    api = Mock()

    def send(order, sink):
        if legacy_first:
            sink.OnDealerResult(Row(Retcode=10006))
        sink.OnDealerAnswer(answer())
        sink.OnDealerAnswer(answer(10006))
        return True

    api.DealerSend.side_effect = send
    result = send_dealer_request(api, {"Action": 202}, wait_timeout=0)
    assert result == dict(status="ok", retcode=10009, order_ticket=101, deal_ticket=102, price=1.20, volume_ext=1_000_000)


def test_legacy_callback_alone_does_not_confirm_execution():
    api = Mock()
    api.DealerSend.side_effect = lambda order, sink: sink.OnDealerResult(Row(Retcode=10009)) or True
    assert send_dealer_request(api, {"Action": 202}, 0)["status"] == "wait_timeout"
    api.DealerSend.assert_called_once()
    api.DealerUnsubscribe.assert_called_once()


def test_sink_does_not_retain_sdk_object():
    req = answer()
    sink = DealerSink()
    sink.OnDealerAnswer(req)
    req.ResultOrder = 0
    assert sink.wait(0).order_ticket == 101


def test_send_failure_is_not_a_timeout():
    api = Mock()
    api.DealerSend.return_value = False
    assert send_dealer_request(api, {}, 0)["status"] == "send_failed"
    api.DealerUnsubscribe.assert_not_called()


@pytest.mark.parametrize(
    ("code", "pending", "status"),
    [
        (10008, True, "ok"),
        (10008, False, "sink_exception"),
        (10010, False, "sink_exception"),
        (10006, True, "sink_exception"),
        (10036, False, "sink_exception"),
        (10039, False, "sink_exception"),
    ],
)
def test_result_states_are_not_interchangeable(code, pending, status):
    sink = DealerSink()
    sink.OnDealerAnswer(answer(code))
    result = sink.wait(0).outcome(pending=pending)
    assert result["status"] == status and result["retcode"] == code
