# -*- coding: utf-8 -*-
import os
import sys
import threading
import time

import pytest
from google.protobuf.json_format import MessageToDict

_server_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "server")
_pb2_dir = os.path.join(_server_dir, "pb2")
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)
if _pb2_dir not in sys.path:
    sys.path.insert(0, _pb2_dir)

from pb2 import admin_pb2, balance_pb2, common_pb2, query_pb2, quotes_pb2, trade_pb2
from pb2 import mt5_service_pb2_grpc as rpc  # noqa: F401

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.requires_mt5,
    pytest.mark.timeout(60),
]


@pytest.fixture(scope="module")
def test_login():
    return int(os.environ.get("TEST_LOGIN", "90994021"))


@pytest.fixture(scope="module")
def test_group():
    return os.environ.get("TEST_GROUP", "demo\\TEST\\COPY\\DEV\\USD")


@pytest.fixture(scope="module")
def test_symbol():
    return os.environ.get("TEST_SYMBOL", "BTCUSD")


class TestUserAPI:
    def test_get_user(self, grpc_stub, test_login):
        request = query_pb2.GetUserRequest(login=test_login)
        response = grpc_stub.GetUser(request, timeout=10)
        assert response is not None
        result = MessageToDict(response, preserving_proto_field_name=True)
        assert "ret_code" in result or "result" in result

    def test_get_users_by_group(self, grpc_stub, test_group):
        request = query_pb2.GetUsersByGroupRequest(group=test_group)
        response = grpc_stub.GetUsersByGroup(request, timeout=10)
        assert response is not None

    def test_get_users_total(self, grpc_stub):
        request = query_pb2.GetUsersTotalRequest()
        response = grpc_stub.GetUsersTotal(request, timeout=10)
        assert response is not None
        result = MessageToDict(response, preserving_proto_field_name=True)
        assert "result" in result or "ret_code" in result


class TestAccountAPI:
    def test_get_account(self, grpc_stub, test_login):
        request = query_pb2.GetAccountRequest(login=test_login, force_refresh=False)
        response = grpc_stub.GetAccount(request, timeout=10)
        assert response is not None

    def test_get_accounts(self, grpc_stub, test_group):
        request = query_pb2.GetAccountsRequest(group=test_group, filter="All")
        response = grpc_stub.GetAccounts(request, timeout=10)
        assert response is not None


class TestPositionAPI:
    def test_get_positions(self, grpc_stub, test_login):
        request = query_pb2.GetPositionsRequest(login=test_login)
        response = grpc_stub.GetPositions(request, timeout=10)
        assert response is not None

    def test_get_all_positions(self, grpc_stub):
        request = query_pb2.GetPositionsRequest(login=0)
        response = grpc_stub.GetPositions(request, timeout=10)
        assert response is not None


class TestDealAPI:
    def test_get_deals(self, grpc_stub, test_login):
        to_time = int(time.time())
        from_time = to_time - 86400
        request = query_pb2.GetDealsRequest(login=test_login, from_time=from_time, to_time=to_time)
        response = grpc_stub.GetDeals(request, timeout=10)
        assert response is not None


class TestOrderAPI:
    def test_get_open_orders(self, grpc_stub, test_login):
        request = query_pb2.GetOpenOrdersRequest(login=test_login)
        response = grpc_stub.GetOpenOrders(request, timeout=10)
        assert response is not None

    def test_get_order(self, grpc_stub, test_login, test_symbol):
        current_bid = 0.0
        try:
            quote_response = grpc_stub.GetLatestQuote(quotes_pb2.GetLatestQuoteRequest(symbol=test_symbol), timeout=10)
            quote_result = MessageToDict(quote_response, preserving_proto_field_name=True)
            current_bid = quote_result.get("result", {}).get("bid", 0)
        except Exception:
            pass

        if not current_bid:
            try:
                to_time = int(time.time())
                from_time = to_time - 3600
                ticks_response = grpc_stub.GetTicks(
                    quotes_pb2.GetTicksRequest(symbol=test_symbol, from_time=from_time, to_time=to_time, limit=1),
                    timeout=10,
                )
                ticks_result = MessageToDict(ticks_response, preserving_proto_field_name=True)
                ticks = ticks_result.get("result", {}).get("data", [])
                if ticks:
                    current_bid = ticks[-1].get("bid", 0)
            except Exception:
                pass

        if not current_bid:
            current_bid = 1.05 if test_symbol == "EURUSD" else 1.0

        limit_price = round(current_bid * 0.95, 5)

        order_response = grpc_stub.SendOrder(
            trade_pb2.SendOrderRequest(
                login=test_login,
                symbol=test_symbol,
                volume_lots=0.01,
                order_type="buy_limit",
                price_order=limit_price,
                price_sl=0.0,
                price_tp=0.0,
                comment="E2E test pending order",
            ),
            timeout=30,
        )
        new_order_ticket = order_response.result.order_ticket if order_response.ret_code == 0 else 0
        if not new_order_ticket:
            orders_response = grpc_stub.GetOpenOrders(query_pb2.GetOpenOrdersRequest(login=test_login), timeout=10)
            if orders_response.result and orders_response.result.data:
                new_order_ticket = int(orders_response.result.data[0].order)

        if not new_order_ticket:
            pytest.skip("无法创建或获取挂单")

        response = grpc_stub.GetOrder(query_pb2.GetOrderRequest(order_ticket=int(new_order_ticket)), timeout=10)
        assert response is not None

        try:
            grpc_stub.CancelOrder(
                trade_pb2.CancelOrderRequest(login=test_login, order_ticket=int(new_order_ticket)), timeout=10
            )
        except Exception:
            pass

    def test_get_history_orders(self, grpc_stub, test_login):
        to_time = int(time.time())
        from_time = to_time - 7 * 86400
        request = query_pb2.GetHistoryOrdersRequest(login=test_login, from_time=from_time, to_time=to_time)
        response = grpc_stub.GetHistoryOrders(request, timeout=10)
        assert response is not None


class TestSymbolAPI:
    def test_get_all_symbols(self, grpc_stub):
        response = grpc_stub.GetAllSymbols(query_pb2.GetAllSymbolsRequest(), timeout=30)
        assert response is not None
        result = MessageToDict(response, preserving_proto_field_name=True)
        assert "result" in result or "ret_code" in result

    def test_get_symbol(self, grpc_stub, test_symbol):
        response = grpc_stub.GetSymbol(query_pb2.GetSymbolRequest(symbol=test_symbol), timeout=10)
        assert response is not None


class TestQuotesAPI:
    def test_get_ticks(self, grpc_stub, test_symbol):
        to_time = int(time.time())
        from_time = to_time - 3600
        response = grpc_stub.GetTicks(
            quotes_pb2.GetTicksRequest(symbol=test_symbol, from_time=from_time, to_time=to_time, raw=False),
            timeout=10,
        )
        assert response is not None


class TestDealerAPI:
    def test_get_dealer_requests(self, grpc_stub):
        response = grpc_stub.GetDealerRequests(query_pb2.GetDealerRequestsRequest(), timeout=10)
        assert response is not None

    def test_get_dealer_request(self, grpc_stub, test_login, test_symbol):
        all_response = grpc_stub.GetDealerRequests(query_pb2.GetDealerRequestsRequest(), timeout=10)
        result = MessageToDict(all_response, preserving_proto_field_name=True)
        data = result.get("result", {}).get("data", [])

        if data:
            request_id = int(data[0].get("id", 0))
            if request_id:
                response = grpc_stub.GetDealerRequest(
                    query_pb2.GetDealerRequestRequest(request_id=request_id), timeout=10
                )
                assert response is not None
                return

        captured_request_id = None
        stop_event = threading.Event()

        def poll_requests():
            nonlocal captured_request_id
            for _ in range(50):
                if stop_event.is_set():
                    break
                try:
                    poll_response = grpc_stub.GetDealerRequests(query_pb2.GetDealerRequestsRequest(), timeout=5)
                    poll_result = MessageToDict(poll_response, preserving_proto_field_name=True)
                    poll_data = poll_result.get("result", {}).get("data", [])
                    if poll_data:
                        captured_request_id = int(poll_data[0].get("id", 0))
                        if captured_request_id:
                            break
                except Exception:
                    pass
                time.sleep(0.01)

        poll_thread = threading.Thread(target=poll_requests)
        poll_thread.start()
        try:
            grpc_stub.SendOrder(
                trade_pb2.SendOrderRequest(
                    login=test_login,
                    symbol=test_symbol,
                    volume_lots=0.01,
                    order_type="BUY",
                    price_order=0.0,
                    price_sl=0.0,
                    price_tp=0.0,
                    comment="E2E request capture test",
                ),
                timeout=30,
            )
        except Exception:
            pass
        stop_event.set()
        poll_thread.join(timeout=2)

        if captured_request_id:
            response = grpc_stub.GetDealerRequest(
                query_pb2.GetDealerRequestRequest(request_id=captured_request_id), timeout=10
            )
            assert response is not None
        else:
            pytest.skip("交易请求处理太快，无法捕获（正常情况）")

    def test_get_dealer_requests_total(self, grpc_stub):
        response = grpc_stub.GetDealerRequestsTotal(query_pb2.GetDealerRequestsTotalRequest(), timeout=10)
        assert response is not None

    def test_dealer_get_request(self, grpc_stub):
        response = grpc_stub.DealerGetRequest(trade_pb2.DealerGetRequestRequest(), timeout=10)
        assert response is not None


def _positions_of(grpc_stub, login, symbol):
    resp = grpc_stub.GetPositions(query_pb2.GetPositionsRequest(login=login, force_refresh=True), timeout=30)
    return [p.position for p in resp.result.data if p.symbol == symbol]


MARKET_CLOSED_RETCODES = {10018}


@pytest.mark.skipif(
    os.environ.get("RUN_WRITE_TESTS", "true").lower() == "false",
    reason="写操作测试已禁用，设置 RUN_WRITE_TESTS=true 启用",
)
class TestWriteOperations:
    @pytest.fixture(scope="class", autouse=True)
    def sweep_positions(self, grpc_stub, test_login, test_symbol):
        yield
        time.sleep(3)
        for pid in _positions_of(grpc_stub, test_login, test_symbol):
            grpc_stub.ClosePosition(
                trade_pb2.ClosePositionRequest(login=test_login, position_ticket=pid, volume_lots=0), timeout=30
            )

    def test_add_user(self, grpc_stub, test_group):
        new_login = int(time.time())
        request = admin_pb2.AddUserRequest(
            login=new_login,
            group=test_group,
            name="Test User",
            email="test@example.com",
            first_name="Test",
            last_name="User",
            leverage=100,
            master_password="Test123!",
            investor_password="Test123!",
        )
        response = grpc_stub.AddUser(request, timeout=10)
        assert response is not None

    def test_update_user(self, grpc_stub, test_login):
        original = grpc_stub.GetUser(query_pb2.GetUserRequest(login=test_login), timeout=10)
        assert original.ret_code == 0, f"读取原始用户失败: {original.ret_msg}"
        orig = original.result

        response = grpc_stub.UpdateUser(
            admin_pb2.UpdateUserRequest(
                login=test_login,
                first_name="E2EUpdated",
                last_name=orig.last_name,
                email=orig.email,
                leverage=orig.leverage,
            ),
            timeout=10,
        )
        assert response.ret_code == 0, f"更新失败: {response.ret_msg}"

        try:
            updated = grpc_stub.GetUser(query_pb2.GetUserRequest(login=test_login), timeout=10)
            assert "E2EUpdated" in updated.result.first_name
        finally:
            grpc_stub.UpdateUser(
                admin_pb2.UpdateUserRequest(
                    login=test_login,
                    first_name=orig.first_name,
                    last_name=orig.last_name,
                    email=orig.email,
                    leverage=orig.leverage,
                ),
                timeout=10,
            )

    def test_deposit(self, grpc_stub, test_login):
        response = grpc_stub.Deposit(
            balance_pb2.DepositRequest(login=test_login, amount=1.0, comment="E2E test deposit"), timeout=10
        )
        assert response.ret_code == 0, f"入金失败: {response.ret_msg}"
        grpc_stub.Withdraw(
            balance_pb2.WithdrawRequest(login=test_login, amount=1.0, comment="E2E test deposit offset"), timeout=10
        )

    def test_withdraw(self, grpc_stub, test_login):
        grpc_stub.Deposit(
            balance_pb2.DepositRequest(login=test_login, amount=1.0, comment="E2E test withdraw funding"), timeout=10
        )
        response = grpc_stub.Withdraw(
            balance_pb2.WithdrawRequest(login=test_login, amount=1.0, comment="E2E test withdraw"), timeout=10
        )
        assert response.ret_code == 0, f"出金失败: {response.ret_msg}"

    def test_credit_deposit(self, grpc_stub, test_login):
        response = grpc_stub.CreditDeposit(
            balance_pb2.CreditDepositRequest(login=test_login, amount=1.0, comment="E2E credit deposit test"),
            timeout=10,
        )
        assert response.ret_code == 0, f"信用入金失败: {response.ret_msg}"
        grpc_stub.CreditWithdraw(
            balance_pb2.CreditWithdrawRequest(login=test_login, amount=1.0, comment="E2E credit deposit offset"),
            timeout=10,
        )

    def test_credit_withdraw(self, grpc_stub, test_login):
        grpc_stub.CreditDeposit(
            balance_pb2.CreditDepositRequest(login=test_login, amount=1.0, comment="E2E credit withdraw funding"),
            timeout=10,
        )
        response = grpc_stub.CreditWithdraw(
            balance_pb2.CreditWithdrawRequest(login=test_login, amount=1.0, comment="E2E credit withdraw test"),
            timeout=10,
        )
        assert response.ret_code == 0, f"信用出金失败: {response.ret_msg}"

    def test_send_order(self, grpc_stub, test_login, test_symbol):
        before = set(_positions_of(grpc_stub, test_login, test_symbol))
        response = grpc_stub.SendOrder(
            trade_pb2.SendOrderRequest(
                login=test_login,
                symbol=test_symbol,
                volume_lots=0.01,
                order_type="BUY",
                price_order=0.0,
                price_sl=0.0,
                price_tp=0.0,
                comment="E2E test order",
            ),
            timeout=30,
        )
        if response.ret_code in MARKET_CLOSED_RETCODES:
            pytest.skip(f"{test_symbol} 休市，跳过真实下单: {response.ret_msg}")
        assert response.ret_code == 0, f"下单失败: {response.ret_msg}"

        time.sleep(1.5)
        new_pids = [pid for pid in _positions_of(grpc_stub, test_login, test_symbol) if pid not in before]
        assert new_pids, "下单成功但未生成持仓"
        for pid in new_pids:
            close = grpc_stub.ClosePosition(
                trade_pb2.ClosePositionRequest(login=test_login, position_ticket=pid, volume_lots=0), timeout=30
            )
            assert close.ret_code == 0, f"平仓失败 position_ticket={pid}: {close.ret_msg}"

    def test_upsert_symbol(self, grpc_stub):
        request = admin_pb2.UpsertSymbolRequest(
            symbol=common_pb2.MTConSymbol(
                symbol="TESTUSD",
                description="Test Symbol",
                currency_base="USD",
                currency_profit="USD",
                currency_margin="USD",
                digits=5,
                point=0.00001,
                contract_size=100000.0,
                volume_min=0.01,
                volume_max=100.0,
                volume_step=0.01,
                spread=10,
            )
        )
        response = grpc_stub.UpsertSymbol(request, timeout=10)
        assert response is not None

    def test_delete_symbol(self, grpc_stub):
        response = grpc_stub.DeleteSymbol(admin_pb2.DeleteSymbolRequest(symbol="TESTUSD"), timeout=10)
        assert response is not None
