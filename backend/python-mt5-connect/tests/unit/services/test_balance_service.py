from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from types import SimpleNamespace as Row
from unittest.mock import Mock

import pytest
from mt5_utils import ERROR_INVALID_PARAM, ERROR_TIMEOUT
from services.balance_service import BalanceService


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(
        "services.balance_service.mt5manager", Row(MTDeal=Row(EnDealAction=Row(DEAL_BALANCE=2, DEAL_CREDIT=3)))
    )
    api = Mock()
    api.DealRequest.return_value = []
    api.DealerBalance.return_value = 41
    pool = Mock()
    pool.get_connection.side_effect = lambda: nullcontext(Row(api=api))
    req = Row(login=7, amount=5.0, comment="invoice-1 description", enable_trading=False)
    return BalanceService(pool), api, req


@pytest.mark.parametrize(
    "method, amount, action",
    [("Deposit", 5, 2), ("Withdraw", -5, 2), ("CreditDeposit", 5, 3), ("CreditWithdraw", -5, 3)],
)
def test_concurrent_replay_has_one_native_call(setup, method, amount, action):
    service, api, req = setup
    with ThreadPoolExecutor(4) as executor:
        responses = list(executor.map(lambda _: getattr(service, method)(req, None), range(8)))
    assert all(r.ret_code == 0 and r.result.deal_ticket == 41 and "41" in r.ret_msg for r in responses)
    api.DealerBalance.assert_called_once_with(7, amount, action, "invoice-1")


def test_stored_reference_uses_same_normalization_as_write(setup):
    service, api, req = setup
    api.DealRequest.return_value = [Row(Comment="invoice-1", Action=2, Profit=5, Deal=43)]
    assert "43" in service.Deposit(req, None).ret_msg
    req.amount = 6
    assert service.Deposit(req, None).ret_code == ERROR_INVALID_PARAM
    api.DealerBalance.assert_not_called()


@pytest.mark.parametrize("amount", [0, -2, float("inf"), float("nan"), 1_000_000_001])
def test_invalid_money_never_reaches_sdk(setup, amount):
    service, api, req = setup
    req.amount = amount
    assert service.Withdraw(req, None).ret_code == ERROR_INVALID_PARAM
    api.DealerBalance.assert_not_called()


def test_broken_history_is_not_a_cache_miss(setup):
    service, api, req = setup
    api.DealRequest.side_effect = RuntimeError("worker lost")
    assert service.Deposit(req, None).ret_code != 0
    api.DealerBalance.assert_not_called()


def test_timeout_requires_reconciliation(setup):
    service, api, req = setup
    api.DealerBalance.side_effect = TimeoutError()
    assert service.Deposit(req, None).ret_code == ERROR_TIMEOUT
    assert service.Deposit(req, None).ret_code == ERROR_TIMEOUT
    api.DealRequest.return_value = [Row(Comment="invoice-1", Action=2, Profit=5, Deal=88)]
    assert "88" in service.Deposit(req, None).ret_msg
    api.DealerBalance.assert_called_once()
