# -*- coding: utf-8 -*-
import os
import sys
import time
import pytest
from google.protobuf.json_format import MessageToDict

_server_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server')
_pb2_dir = os.path.join(_server_dir, 'pb2')
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)
if _pb2_dir not in sys.path:
    sys.path.insert(0, _pb2_dir)

from pb2 import admin_pb2
from pb2 import trade_pb2
from pb2 import query_pb2
from pb2 import quotes_pb2
from pb2 import common_pb2
from pb2 import mt5_service_pb2_grpc as rpc

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.requires_mt5,
    pytest.mark.timeout(60)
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
        request = admin_pb2.GetUserRequest(login=test_login)
        response = grpc_stub.GetUser(request, timeout=10)
        
        assert response is not None
        result = MessageToDict(response, preserving_proto_field_name=True)
        assert "ret_code" in result or "result" in result
    
    def test_get_users_from_group(self, grpc_stub, test_group):
        request = admin_pb2.GetUsersFromGroupRequest(group=test_group)
        response = grpc_stub.GetUsersFromGroup(request, timeout=10)
        
        assert response is not None
    
    def test_get_users_total(self, grpc_stub):
        request = admin_pb2.GetUsersTotalRequest()
        response = grpc_stub.GetUsersTotal(request, timeout=10)
        
        assert response is not None
        result = MessageToDict(response, preserving_proto_field_name=True)
        assert "result" in result or "ret_code" in result


class TestAccountAPI:
    
    def test_get_account(self, grpc_stub, test_login):
        request = query_pb2.GetAccountRequest(login=test_login, force_request=False)
        response = grpc_stub.GetAccount(request, timeout=10)
        
        assert response is not None
    
    def test_get_all_accounts(self, grpc_stub, test_group):
        request = query_pb2.GetAllAccountsRequest(group=test_group, filter="All")
        response = grpc_stub.GetAllAccounts(request, timeout=10)
        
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
        to_time = int(time.time() * 1000)
        from_time = to_time - 86400000
        
        request = query_pb2.GetDealsRequest(login=test_login)
        setattr(request, 'from', from_time)
        request.to = to_time
        response = grpc_stub.GetDeals(request, timeout=10)
        
        assert response is not None


class TestOrderAPI:
    
    def test_get_all_orders(self, grpc_stub, test_login):
        request = query_pb2.GetAllOrdersRequest()
        request.login = test_login
        setattr(request, 'from', 0)
        request.to = 0
        request.type = "Opened"
        response = grpc_stub.GetAllOrders(request, timeout=10)
        
        assert response is not None
    
    def test_get_order(self, grpc_stub, test_login, test_symbol):
        import time as time_module
        
        current_bid = 0.0
        
        try:
            quote_request = quotes_pb2.GetLatestQuoteRequest(symbol=test_symbol)
            quote_response = grpc_stub.GetLatestQuote(quote_request, timeout=10)
            quote_result = MessageToDict(quote_response, preserving_proto_field_name=True)
            current_bid = quote_result.get("quote", {}).get("bid", 0) or quote_result.get("result", {}).get("bid", 0)
        except Exception:
            pass
        
        if not current_bid:
            try:
                to_time = int(time_module.time() * 1000)
                from_time = to_time - 3600000
                ticks_request = quotes_pb2.GetTicksRequest(
                    symbol=test_symbol,
                    from_timestamp=from_time,
                    to_timestamp=to_time,
                    limit=1
                )
                ticks_response = grpc_stub.GetTicks(ticks_request, timeout=10)
                ticks_result = MessageToDict(ticks_response, preserving_proto_field_name=True)
                ticks = ticks_result.get("result", {}).get("ticks", [])
                if ticks:
                    current_bid = ticks[-1].get("bid", 0)
            except Exception:
                pass
        
        if not current_bid:
            if test_symbol == "EURUSD":
                current_bid = 1.05
            else:
                current_bid = 1.0
        
        limit_price = round(current_bid * 0.95, 5)
        
        order_request = trade_pb2.SendOrderRequest(
            login=test_login,
            symbol=test_symbol,
            volume=0.01,
            type="buyLimit",
            price=limit_price,
            sl=0.0,
            tp=0.0,
            comment="E2E test pending order"
        )
        order_response = grpc_stub.SendOrder(order_request, timeout=30)
        order_result = MessageToDict(order_response, preserving_proto_field_name=True)
        
        new_order_id = order_result.get("result", {}).get("order", 0)
        if not new_order_id:
            request = query_pb2.GetAllOrdersRequest()
            request.login = test_login
            setattr(request, 'from', 0)
            request.to = 0
            request.type = "Opened"
            orders_response = grpc_stub.GetAllOrders(request, timeout=10)
            
            result = MessageToDict(orders_response, preserving_proto_field_name=True)
            data = result.get("result", {}).get("data", [])
            
            if data:
                new_order_id = int(data[0].get("order", 0))
        
        if not new_order_id:
            pytest.skip("无法创建或获取挂单")
        
        get_request = query_pb2.GetOrderRequest(order_id=int(new_order_id))
        response = grpc_stub.GetOrder(get_request, timeout=10)
        assert response is not None
        
        try:
            cancel_request = trade_pb2.CancelOrderRequest(order_id=int(new_order_id))
            grpc_stub.CancelOrder(cancel_request, timeout=10)
        except Exception:
            pass
    
    def test_get_history_orders(self, grpc_stub, test_login):
        to_time = int(time.time() * 1000)
        from_time = to_time - 7 * 86400000
        
        request = query_pb2.GetAllOrdersRequest()
        request.login = test_login
        setattr(request, 'from', from_time)
        request.to = to_time
        request.type = "History"
        response = grpc_stub.GetAllOrders(request, timeout=10)
        
        assert response is not None


class TestSymbolAPI:
    
    def test_get_all_symbols(self, grpc_stub):
        request = query_pb2.GetAllSymbolsRequest()
        response = grpc_stub.GetAllSymbols(request, timeout=30)
        
        assert response is not None
        result = MessageToDict(response, preserving_proto_field_name=True)
        assert "result" in result or "ret_code" in result
    
    def test_get_symbol(self, grpc_stub, test_symbol):
        request = query_pb2.GetSymbolRequest(name=test_symbol)
        response = grpc_stub.GetSymbol(request, timeout=10)
        
        assert response is not None


class TestQuotesAPI:
    
    def test_get_ticks(self, grpc_stub, test_symbol):
        to_time = int(time.time() * 1000)
        from_time = to_time - 3600000
        
        request = quotes_pb2.GetTicksRequest(
            symbol=test_symbol,
            from_timestamp=from_time,
            to_timestamp=to_time,
            raw=False
        )
        response = grpc_stub.GetTicks(request, timeout=10)
        
        assert response is not None


class TestDealerAPI:
    
    def test_get_all_requests(self, grpc_stub):
        request = query_pb2.GetAllRequestsRequest()
        response = grpc_stub.GetAllRequests(request, timeout=10)
        
        assert response is not None
    
    def test_get_request(self, grpc_stub, test_login, test_symbol):
        import threading
        import time as time_module
        
        all_req = query_pb2.GetAllRequestsRequest()
        all_response = grpc_stub.GetAllRequests(all_req, timeout=10)
        
        result = MessageToDict(all_response, preserving_proto_field_name=True)
        data = result.get("result", {}).get("data", [])
        
        if data:
            request_id = int(data[0].get("id", 0))
            if request_id:
                request = query_pb2.GetRequestRequest(id=request_id)
                response = grpc_stub.GetRequest(request, timeout=10)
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
                    poll_req = query_pb2.GetAllRequestsRequest()
                    poll_response = grpc_stub.GetAllRequests(poll_req, timeout=5)
                    poll_result = MessageToDict(poll_response, preserving_proto_field_name=True)
                    poll_data = poll_result.get("result", {}).get("data", [])
                    if poll_data:
                        captured_request_id = int(poll_data[0].get("id", 0))
                        if captured_request_id:
                            break
                except Exception:
                    pass
                time_module.sleep(0.01)
        
        poll_thread = threading.Thread(target=poll_requests)
        poll_thread.start()
        
        try:
            order_request = trade_pb2.SendOrderRequest(
                login=test_login,
                symbol=test_symbol,
                volume=0.01,
                type="BUY",
                price=0.0,
                sl=0.0,
                tp=0.0,
                comment="E2E request capture test"
            )
            grpc_stub.SendOrder(order_request, timeout=30)
        except Exception:
            pass
        
        stop_event.set()
        poll_thread.join(timeout=2)
        
        if captured_request_id:
            request = query_pb2.GetRequestRequest(id=captured_request_id)
            response = grpc_stub.GetRequest(request, timeout=10)
            assert response is not None
        else:
            pytest.skip("交易请求处理太快，无法捕获（正常情况）")
    
    def test_total_request(self, grpc_stub):
        request = query_pb2.TotalRequestRequest()
        response = grpc_stub.TotalRequest(request, timeout=10)
        
        assert response is not None
    
    def test_request_first(self, grpc_stub):
        request = trade_pb2.RequestFirstRequest()
        response = grpc_stub.RequestFirst(request, timeout=10)
        
        assert response is not None


def _positions_of(grpc_stub, login, symbol):
    resp = grpc_stub.GetPositions(
        query_pb2.GetPositionsRequest(login=login, force_refresh=True), timeout=30)
    return [p.position for p in resp.result.data if p.symbol == symbol]


MARKET_CLOSED_RETCODES = {10018}


@pytest.mark.skipif(
    os.environ.get("RUN_WRITE_TESTS", "true").lower() == "false",
    reason="写操作测试已禁用，设置 RUN_WRITE_TESTS=true 启用"
)
class TestWriteOperations:

    @pytest.fixture(scope="class", autouse=True)
    def sweep_positions(self, grpc_stub, test_login, test_symbol):
        yield
        time.sleep(3)
        for pid in _positions_of(grpc_stub, test_login, test_symbol):
            grpc_stub.ClosePosition(trade_pb2.ClosePositionRequest(
                login=test_login, position=pid, volume=0), timeout=30)

    def test_add_user(self, grpc_stub, test_group):
        new_login = int(time.time())
        request = admin_pb2.AddUserRequest(
            login=new_login,
            group=test_group,
            balance=10000.0,
            name="Test User",
            email="test@example.com",
            first_name="Test",
            last_name="User",
            leverage=100,
            master_password="Test123!",
            investor_password="Test123!"
        )
        response = grpc_stub.AddUser(request, timeout=10)
        assert response is not None

    def test_update_user(self, grpc_stub, test_login):
        original = grpc_stub.GetUser(
            admin_pb2.GetUserRequest(login=test_login), timeout=10)
        assert original.ret_code == 0, f"读取原始用户失败: {original.ret_msg}"
        orig = original.result

        response = grpc_stub.UpdateUser(admin_pb2.UpdateUserRequest(
            login=test_login,
            first_name="E2EUpdated",
            last_name=orig.last_name,
            email=orig.email,
            leverage=orig.leverage,
        ), timeout=10)
        assert response.ret_code == 0, f"更新失败: {response.ret_msg}"

        try:
            updated = grpc_stub.GetUser(
                admin_pb2.GetUserRequest(login=test_login), timeout=10)
            assert "E2EUpdated" in updated.result.first_name
        finally:
            grpc_stub.UpdateUser(admin_pb2.UpdateUserRequest(
                login=test_login,
                first_name=orig.first_name,
                last_name=orig.last_name,
                email=orig.email,
                leverage=orig.leverage,
            ), timeout=10)

    def test_deposit(self, grpc_stub, test_login):
        response = grpc_stub.Deposit(trade_pb2.DepositRequest(
            login=test_login, amount=1.0, currency="USD",
            comment="E2E test deposit"), timeout=10)
        assert response.ret_code == 0, f"入金失败: {response.ret_msg}"
        grpc_stub.Withdraw(trade_pb2.WithdrawRequest(
            login=test_login, amount=1.0, currency="USD",
            comment="E2E test deposit offset"), timeout=10)

    def test_withdraw(self, grpc_stub, test_login):
        grpc_stub.Deposit(trade_pb2.DepositRequest(
            login=test_login, amount=1.0, currency="USD",
            comment="E2E test withdraw funding"), timeout=10)
        response = grpc_stub.Withdraw(trade_pb2.WithdrawRequest(
            login=test_login, amount=1.0, currency="USD",
            comment="E2E test withdraw"), timeout=10)
        assert response.ret_code == 0, f"出金失败: {response.ret_msg}"

    def test_credit_deposit(self, grpc_stub, test_login):
        response = grpc_stub.CreditDeposit(trade_pb2.CreditDepositRequest(
            login=test_login, amount=1.0,
            comment="E2E credit deposit test"), timeout=10)
        assert response.ret_code == 0, f"信用入金失败: {response.ret_msg}"
        grpc_stub.CreditWithdraw(trade_pb2.CreditWithdrawRequest(
            login=test_login, amount=1.0,
            comment="E2E credit deposit offset"), timeout=10)

    def test_credit_withdraw(self, grpc_stub, test_login):
        grpc_stub.CreditDeposit(trade_pb2.CreditDepositRequest(
            login=test_login, amount=1.0,
            comment="E2E credit withdraw funding"), timeout=10)
        response = grpc_stub.CreditWithdraw(trade_pb2.CreditWithdrawRequest(
            login=test_login, amount=1.0,
            comment="E2E credit withdraw test"), timeout=10)
        assert response.ret_code == 0, f"信用出金失败: {response.ret_msg}"

    def test_send_order(self, grpc_stub, test_login, test_symbol):
        before = set(_positions_of(grpc_stub, test_login, test_symbol))

        response = grpc_stub.SendOrder(trade_pb2.SendOrderRequest(
            login=test_login,
            symbol=test_symbol,
            volume=0.01,
            type="BUY",
            price=0.0,
            sl=0.0,
            tp=0.0,
            comment="E2E test order"
        ), timeout=30)

        if response.ret_code in MARKET_CLOSED_RETCODES:
            pytest.skip(f"{test_symbol} 休市，跳过真实下单: {response.ret_msg}")
        assert response.ret_code == 0, f"下单失败: {response.ret_msg}"

        time.sleep(1.5)
        new_pids = [pid for pid in _positions_of(grpc_stub, test_login, test_symbol)
                    if pid not in before]
        assert new_pids, "下单成功但未生成持仓"
        for pid in new_pids:
            close = grpc_stub.ClosePosition(trade_pb2.ClosePositionRequest(
                login=test_login, position=pid, volume=0), timeout=30)
            assert close.ret_code == 0, f"平仓失败 position={pid}: {close.ret_msg}"
    
    def test_create_or_update_symbol(self, grpc_stub):
        request = admin_pb2.CreateOrUpdateSymbolRequest(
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
        response = grpc_stub.CreateOrUpdateSymbol(request, timeout=10)
        assert response is not None
    
    def test_delete_symbol(self, grpc_stub):
        request = admin_pb2.DeleteSymbolRequest(symbol="TESTUSD")
        response = grpc_stub.DeleteSymbol(request, timeout=10)
        assert response is not None
    
    def test_request_send(self, grpc_stub, test_login, test_symbol):
        before = set(_positions_of(grpc_stub, test_login, test_symbol))

        response = grpc_stub.RequestSend(trade_pb2.RequestSendRequest(
            request=common_pb2.DealerRequest(
                login=test_login,
                symbol=test_symbol,
                type="BUY",
                volume=0.01,
                price=0.0,
                sl=0.0,
                tp=0.0,
                comment="E2E dealer request test"
            )
        ), timeout=30)

        if response.ret_code in MARKET_CLOSED_RETCODES:
            pytest.skip(f"{test_symbol} 休市，跳过 dealer 请求: {response.ret_msg}")

        if response.ret_code == 0:
            time.sleep(1.5)
            new_pids = [pid for pid in _positions_of(grpc_stub, test_login, test_symbol)
                        if pid not in before]
            for pid in new_pids:
                grpc_stub.ClosePosition(trade_pb2.ClosePositionRequest(
                    login=test_login, position=pid, volume=0), timeout=30)
        else:
            assert response.ret_msg, "业务失败但 ret_msg 为空"
