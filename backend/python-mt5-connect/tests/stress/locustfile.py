# -*- coding: utf-8 -*-
import os
import sys

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_server_dir = os.path.join(_project_root, 'server')
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)

import gevent.monkey
gevent.monkey.patch_all()

import grpc.experimental.gevent as grpc_gevent
grpc_gevent.init_gevent()

import time
import random
import grpc
from locust import User, task, between, events
from locust.exception import StopUser

from pb2 import mt5_service_pb2_grpc
import pb2 as pb2_module

import pytest
pytestmark = [pytest.mark.stress]


class GrpcClient:
    
    def __init__(self, host):
        self.host = host
        self._channel = None
        self._stub = None
    
    def connect(self):
        self._channel = grpc.insecure_channel(self.host)
        try:
            grpc.channel_ready_future(self._channel).result(timeout=10)
        except grpc.FutureTimeoutError:
            raise Exception(f"Failed to connect to {self.host}")
        
        self._stub = mt5_service_pb2_grpc.MT5ManagerStub(self._channel)
        return self
    
    def close(self):
        if self._channel:
            self._channel.close()
    
    @property
    def stub(self):
        if self._stub is None:
            raise Exception("Not connected. Call connect() first.")
        return self._stub


class MT5User(User):
    
    wait_time = between(0.1, 0.5)
    
    weight = 8
    
    LOGIN_START = 9527
    LOGIN_END = 9527
    
    SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD", "ETHUSD"]
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.client = None
        self._pb2 = None
    
    def on_start(self):
        grpc_host = (self.host or "").strip()
        if not grpc_host or grpc_host.startswith(("http://", "https://", "ws://", "wss://")):
            grpc_host = "127.0.0.1:9001"
        self.client = GrpcClient(grpc_host)
        try:
            self.client.connect()
            self._pb2 = pb2_module
            
        except Exception as e:
            events.request.fire(
                request_type="gRPC",
                name="connect",
                response_time=0,
                response_length=0,
                exception=e,
            )
            raise StopUser()
    
    def on_stop(self):
        if self.client:
            self.client.close()
    
    def _random_login(self):
        return random.randint(self.LOGIN_START, self.LOGIN_END)
    
    def _random_symbol(self):
        return random.choice(self.SYMBOLS)
    
    def _record_request(self, name, start_time, response=None, exception=None):
        response_time = (time.time() - start_time) * 1000
        response_length = 0
        
        if response and hasattr(response, 'ByteSize'):
            response_length = response.ByteSize()
        
        events.request.fire(
            request_type="gRPC",
            name=name,
            response_time=response_time,
            response_length=response_length,
            exception=exception,
        )
    
    @task(10)
    def get_user(self):
        login = self._random_login()
        start_time = time.time()
        
        try:
            request = self._pb2.GetUserRequest(login=login)
            response = self.client.stub.GetUser(request, timeout=5)
            self._record_request("GetUser", start_time, response)
        except Exception as e:
            self._record_request("GetUser", start_time, exception=e)
    
    @task(8)
    def get_account(self):
        login = self._random_login()
        start_time = time.time()
        
        try:
            request = self._pb2.GetAccountRequest(login=login)
            response = self.client.stub.GetAccount(request, timeout=5)
            self._record_request("GetAccount", start_time, response)
        except Exception as e:
            self._record_request("GetAccount", start_time, exception=e)
    
    @task(6)
    def get_positions(self):
        login = self._random_login()
        start_time = time.time()
        
        try:
            request = self._pb2.GetPositionsRequest(login=login)
            response = self.client.stub.GetPositions(request, timeout=5)
            self._record_request("GetPositions", start_time, response)
        except Exception as e:
            self._record_request("GetPositions", start_time, exception=e)
    
    @task(4)
    def get_open_orders(self):
        login = self._random_login()
        start_time = time.time()
        
        try:
            request = self._pb2.GetOpenOrdersRequest(login=login)
            response = self.client.stub.GetOpenOrders(request, timeout=10)
            self._record_request("GetOpenOrders", start_time, response)
        except Exception as e:
            self._record_request("GetOpenOrders", start_time, exception=e)
    
    @task(1)
    def get_symbol(self):
        symbol = self._random_symbol()
        start_time = time.time()
        
        try:
            request = self._pb2.GetSymbolRequest(symbol=symbol)
            response = self.client.stub.GetSymbol(request, timeout=5)
            self._record_request("GetSymbol", start_time, response)
        except Exception as e:
            self._record_request("GetSymbol", start_time, exception=e)
    
    @task(1)
    def get_all_symbols(self):
        start_time = time.time()
        
        try:
            request = self._pb2.GetAllSymbolsRequest()
            response = self.client.stub.GetAllSymbols(request, timeout=30)
            self._record_request("GetAllSymbols", start_time, response)
        except Exception as e:
            self._record_request("GetAllSymbols", start_time, exception=e)
    
    @task(1)
    def get_deals(self):
        login = self._random_login()
        time_to = int(time.time())
        time_from = time_to - 86400
        start_time = time.time()
        try:
            request = self._pb2.GetDealsRequest(
                login=login,
                from_time=time_from,
                to_time=time_to,
            )
            response = self.client.stub.GetDeals(request, timeout=30)
            self._record_request("Query/GetDeals", start_time, response)
        except Exception as e:
            self._record_request("Query/GetDeals", start_time, exception=e)

    @task(2)
    def get_order(self):
        order_ticket = random.randint(1, 10000)
        start_time = time.time()
        try:
            request = self._pb2.GetOrderRequest(order_ticket=order_ticket)
            response = self.client.stub.GetOrder(request, timeout=5)
            self._record_request("Query/GetOrder", start_time, response)
        except Exception as e:
            self._record_request("Query/GetOrder", start_time, exception=e)

    @task(1)
    def get_accounts(self):
        start_time = time.time()
        try:
            request = self._pb2.GetAccountsRequest(group="")
            response = self.client.stub.GetAccounts(request, timeout=30)
            self._record_request("Query/GetAccounts", start_time, response)
        except Exception as e:
            self._record_request("Query/GetAccounts", start_time, exception=e)

    @task(1)
    def get_dealer_requests(self):
        start_time = time.time()
        try:
            request = self._pb2.GetDealerRequestsRequest()
            response = self.client.stub.GetDealerRequests(request, timeout=10)
            self._record_request("Query/GetDealerRequests", start_time, response)
        except Exception as e:
            self._record_request("Query/GetDealerRequests", start_time, exception=e)

    @task(1)
    def get_dealer_requests_total(self):
        start_time = time.time()
        try:
            request = self._pb2.GetDealerRequestsTotalRequest()
            response = self.client.stub.GetDealerRequestsTotal(request, timeout=5)
            self._record_request("Query/GetDealerRequestsTotal", start_time, response)
        except Exception as e:
            self._record_request("Query/GetDealerRequestsTotal", start_time, exception=e)

    @task(1)
    def get_history_orders_by_tickets(self):
        ticket = random.randint(1, 10000)
        start_time = time.time()
        try:
            request = self._pb2.GetHistoryOrdersByTicketsRequest(order_tickets=[ticket])
            response = self.client.stub.GetHistoryOrdersByTickets(request, timeout=10)
            self._record_request("Query/GetHistoryOrdersByTickets", start_time, response)
        except Exception as e:
            self._record_request("Query/GetHistoryOrdersByTickets", start_time, exception=e)

    @task(1)
    def get_dealer_request(self):
        req_id = random.randint(1, 100)
        start_time = time.time()
        try:
            request = self._pb2.GetDealerRequestRequest(request_id=req_id)
            response = self.client.stub.GetDealerRequest(request, timeout=5)
            self._record_request("Query/GetDealerRequest", start_time, response)
        except Exception as e:
            self._record_request("Query/GetDealerRequest", start_time, exception=e)


class TraderUser(MT5User):
    
    wait_time = between(0.5, 2.0)
    
    weight = 2
    
    @task(2)
    def send_order(self):
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buy", "sell"])
        volume_lots = random.choice([0.01, 0.1, 0.5, 1.0])
        
        start_time = time.time()
        
        try:
            request = self._pb2.SendOrderRequest(
                login=login,
                symbol=symbol,
                order_type=order_type,
                volume_lots=volume_lots,
                price_order=0,
            )
            response = self.client.stub.SendOrder(request, timeout=30)
            self._record_request("Trade/SendOrder", start_time, response)
        except Exception as e:
            self._record_request("Trade/SendOrder", start_time, exception=e)

    @task(1)
    def cancel_order(self):
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buy_limit", "sell_limit"])
        volume_lots = 0.01
        price_order = 0.01 if "buy" in order_type else 99999.0
        
        start_time = time.time()
        try:
            create_request = self._pb2.SendOrderRequest(
                login=login,
                symbol=symbol,
                order_type=order_type,
                volume_lots=volume_lots,
                price_order=price_order,
            )
            create_response = self.client.stub.SendOrder(create_request, timeout=30)
            
            if (create_response.ret_code == 0 and 
                hasattr(create_response, 'result') and 
                create_response.result and 
                create_response.result.order_ticket > 0):
                order_ticket = create_response.result.order_ticket
                cancel_request = self._pb2.CancelOrderRequest(login=login, order_ticket=order_ticket)
                cancel_response = self.client.stub.CancelOrder(cancel_request, timeout=10)
                self._record_request("Trade/CancelOrder", start_time, cancel_response)
            else:
                self._record_request("Trade/CancelOrder", start_time, create_response)
        except Exception as e:
            self._record_request("Trade/CancelOrder", start_time, exception=e)

    @task(1)
    def close_position(self):
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buy", "sell"])
        volume_lots = 0.01
        
        start_time = time.time()
        try:
            open_request = self._pb2.SendOrderRequest(
                login=login,
                symbol=symbol,
                order_type=order_type,
                volume_lots=volume_lots,
                price_order=0,
            )
            open_response = self.client.stub.SendOrder(open_request, timeout=30)
            
            if open_response.ret_code != 0:
                self._record_request("Trade/ClosePosition", start_time, open_response)
                return
            
            time.sleep(0.5)
            
            positions = []
            positions_response = None
            confirmed_empty = False
            lookup_error = None
            for _ in range(3):
                try:
                    positions_request = self._pb2.GetPositionsRequest(login=login)
                    positions_response = self.client.stub.GetPositions(positions_request, timeout=10)
                    if positions_response.ret_code == 0:
                        lookup_error = None
                        if len(positions_response.result.data) > 0:
                            positions = list(positions_response.result.data)
                            break
                        confirmed_empty = True
                    else:
                        lookup_error = Exception(f"GetPositions business error: ret_code={positions_response.ret_code}")
                    time.sleep(0.3)
                except Exception as e:
                    lookup_error = e
                    time.sleep(0.3)
                    continue

            if not positions:
                if confirmed_empty:
                    self._record_request("Trade/ClosePosition", start_time, positions_response)
                else:
                    self._record_request("Trade/ClosePosition", start_time, exception=lookup_error)
                return

            position = positions[-1]
            close_request = self._pb2.ClosePositionRequest(
                login=login,
                position_ticket=position.position,
                volume_lots=0,
            )
            close_response = self.client.stub.ClosePosition(close_request, timeout=30)
            self._record_request("Trade/ClosePosition", start_time, close_response)
        except Exception as e:
            self._record_request("Trade/ClosePosition", start_time, exception=e)

    @task(1)
    def batch_send_and_cancel_orders(self):
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buy_limit", "sell_limit"])
        price_order = 0.01 if "buy" in order_type else 99999.0

        start_time = time.time()
        try:
            orders = [
                self._pb2.SendOrderRequest(
                    login=login, symbol=symbol, order_type=order_type, volume_lots=0.01, price_order=price_order,
                )
                for _ in range(2)
            ]
            batch_request = self._pb2.BatchSendOrdersRequest(orders=orders)
            batch_response = self.client.stub.BatchSendOrders(batch_request, timeout=30)
            self._record_request("BatchTrade/BatchSendOrders", start_time, batch_response)
        except Exception as e:
            self._record_request("BatchTrade/BatchSendOrders", start_time, exception=e)
            return

        order_tickets = []
        if batch_response.ret_code == 0:
            order_tickets = [
                r.order_ticket for r in batch_response.result.results
                if r.success and r.order_ticket > 0
            ]
        if not order_tickets:
            order_tickets = [99999999]

        cancel_start = time.time()
        try:
            cancel_request = self._pb2.BatchCancelOrdersRequest(login=login, order_tickets=order_tickets)
            cancel_response = self.client.stub.BatchCancelOrders(cancel_request, timeout=15)
            self._record_request("BatchTrade/BatchCancelOrders", cancel_start, cancel_response)
        except Exception as e:
            self._record_request("BatchTrade/BatchCancelOrders", cancel_start, exception=e)

    @task(1)
    def batch_close_positions(self):
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buy", "sell"])
        volume_lots = 0.01

        start_time = time.time()
        try:
            open_request = self._pb2.SendOrderRequest(
                login=login, symbol=symbol, order_type=order_type, volume_lots=volume_lots, price_order=0,
            )
            open_response = self.client.stub.SendOrder(open_request, timeout=30)

            if open_response.ret_code != 0:
                self._record_request("BatchTrade/BatchClosePositions", start_time, open_response)
                return

            time.sleep(0.5)
            positions = []
            positions_response = None
            confirmed_empty = False
            lookup_error = None
            for _ in range(3):
                try:
                    positions_request = self._pb2.GetPositionsRequest(login=login)
                    positions_response = self.client.stub.GetPositions(positions_request, timeout=10)
                    if positions_response.ret_code == 0:
                        lookup_error = None
                        if len(positions_response.result.data) > 0:
                            positions = list(positions_response.result.data)
                            break
                        confirmed_empty = True
                    else:
                        lookup_error = Exception(f"GetPositions business error: ret_code={positions_response.ret_code}")
                    time.sleep(0.3)
                except Exception as e:
                    lookup_error = e
                    time.sleep(0.3)
                    continue

            if not positions:
                if confirmed_empty:
                    self._record_request("BatchTrade/BatchClosePositions", start_time, positions_response)
                else:
                    self._record_request("BatchTrade/BatchClosePositions", start_time, exception=lookup_error)
                return

            position = positions[-1]
            close_request = self._pb2.BatchClosePositionsRequest(
                login=login, position_tickets=[position.position], volume_lots=0,
            )
            close_response = self.client.stub.BatchClosePositions(close_request, timeout=30)
            self._record_request("BatchTrade/BatchClosePositions", start_time, close_response)
        except Exception as e:
            self._record_request("BatchTrade/BatchClosePositions", start_time, exception=e)

    @task(1)
    def copy_trade(self):
        login = self._random_login()
        start_time = time.time()
        try:
            request = self._pb2.CopyTradeRequest(
                master_login=login,
                follower_logins=[login],
                volume_multiplier=1.0,
                direction="same",
                master_position_ticket=99999999,
            )
            response = self.client.stub.CopyTrade(request, timeout=15)
            self._record_request("BatchTrade/CopyTrade", start_time, response)
        except Exception as e:
            self._record_request("BatchTrade/CopyTrade", start_time, exception=e)

    @task(1)
    def modify_order(self):
        login = self._random_login()
        start_time = time.time()
        try:
            request = self._pb2.ModifyOrderRequest(login=login, order_ticket=99999999)
            response = self.client.stub.ModifyOrder(request, timeout=10)
            self._record_request("Trade/ModifyOrder", start_time, response)
        except Exception as e:
            self._record_request("Trade/ModifyOrder", start_time, exception=e)

    @task(1)
    def modify_position(self):
        login = self._random_login()
        start_time = time.time()
        try:
            request = self._pb2.ModifyPositionRequest(login=login, position_ticket=99999999)
            response = self.client.stub.ModifyPosition(request, timeout=10)
            self._record_request("Trade/ModifyPosition", start_time, response)
        except Exception as e:
            self._record_request("Trade/ModifyPosition", start_time, exception=e)


class AdminUser(MT5User):
    
    wait_time = between(1.0, 3.0)
    
    weight = 1
    
    @task(3)
    def deposit(self):
        login = self._random_login()
        amount = random.choice([100.0, 500.0, 1000.0, 5000.0])
        
        start_time = time.time()
        
        try:
            request = self._pb2.DepositRequest(
                login=login,
                amount=amount,
                comment=f"Test deposit {time.time()}",
            )
            response = self.client.stub.Deposit(request, timeout=10)
            self._record_request("Trade/Deposit", start_time, response)
        except Exception as e:
            self._record_request("Trade/Deposit", start_time, exception=e)

    @task(2)
    def withdraw(self):
        login = self._random_login()
        amount = random.choice([50.0, 100.0, 200.0])
        start_time = time.time()
        try:
            request = self._pb2.WithdrawRequest(
                login=login,
                amount=amount,
                comment=f"Test withdraw {int(time.time())}",
            )
            response = self.client.stub.Withdraw(request, timeout=10)
            self._record_request("Trade/Withdraw", start_time, response)
        except Exception as e:
            self._record_request("Trade/Withdraw", start_time, exception=e)

    @task(1)
    def credit_deposit(self):
        login = self._random_login()
        amount = random.choice([100.0, 500.0])
        start_time = time.time()
        try:
            request = self._pb2.CreditDepositRequest(
                login=login,
                amount=amount,
                comment=f"Test credit {int(time.time())}",
            )
            response = self.client.stub.CreditDeposit(request, timeout=10)
            self._record_request("Trade/CreditDeposit", start_time, response)
        except Exception as e:
            self._record_request("Trade/CreditDeposit", start_time, exception=e)

    @task(1)
    def get_users_by_group(self):
        start_time = time.time()
        try:
            request = self._pb2.GetUsersByGroupRequest(group="demo")
            response = self.client.stub.GetUsersByGroup(request, timeout=30)
            self._record_request("Query/GetUsersByGroup", start_time, response)
        except Exception as e:
            self._record_request("Query/GetUsersByGroup", start_time, exception=e)

    @task(1)
    def get_users_total(self):
        start_time = time.time()
        try:
            request = self._pb2.GetUsersTotalRequest()
            response = self.client.stub.GetUsersTotal(request, timeout=10)
            self._record_request("Admin/GetUsersTotal", start_time, response)
        except Exception as e:
            self._record_request("Admin/GetUsersTotal", start_time, exception=e)

    @task(2)
    def get_all_groups(self):
        start_time = time.time()
        try:
            request = self._pb2.GetAllGroupsRequest()
            response = self.client.stub.GetAllGroups(request, timeout=15)
            self._record_request("Admin/GetAllGroups", start_time, response)
        except Exception as e:
            self._record_request("Admin/GetAllGroups", start_time, exception=e)

    @task(1)
    def add_user(self):
        login = random.randint(99600000, 99699999)
        start_time = time.time()
        try:
            request = self._pb2.AddUserRequest(
                login=login,
                group="demo\\TEST\\COPY\\DEV\\USD",
                name="StressTestUser",
                leverage=100,
                master_password=f"Test@{login}",
                investor_password=f"Invest@{login}",
            )
            response = self.client.stub.AddUser(request, timeout=15)
            self._record_request("Admin/AddUser", start_time, response)
        except Exception as e:
            self._record_request("Admin/AddUser", start_time, exception=e)

    @task(1)
    def create_and_delete_symbol(self):
        symbol_name = f"STRESS{random.randint(0, 999999)}"
        start_time = time.time()
        try:
            symbol = self._pb2.MTConSymbol(
                symbol=symbol_name,
                description="Locust Stress Symbol",
                currency_base="USD",
                currency_profit="USD",
                currency_margin="USD",
                digits=2,
                point=0.01,
                contract_size=1,
                volume_min=0.01,
                volume_max=100,
                volume_step=0.01,
            )
            create_request = self._pb2.UpsertSymbolRequest(symbol=symbol)
            create_response = self.client.stub.UpsertSymbol(create_request, timeout=15)
            self._record_request("Admin/UpsertSymbol", start_time, create_response)
        except Exception as e:
            self._record_request("Admin/UpsertSymbol", start_time, exception=e)
            return

        delete_start = time.time()
        try:
            delete_request = self._pb2.DeleteSymbolRequest(symbol=symbol_name)
            delete_response = self.client.stub.DeleteSymbol(delete_request, timeout=15)
            self._record_request("Admin/DeleteSymbol", delete_start, delete_response)
        except Exception as e:
            self._record_request("Admin/DeleteSymbol", delete_start, exception=e)

    @task(1)
    def dealer_get_request(self):
        start_time = time.time()
        try:
            request = self._pb2.DealerGetRequestRequest()
            response = self.client.stub.DealerGetRequest(request, timeout=10)
            self._record_request("Trade/DealerGetRequest", start_time, response)
        except Exception as e:
            self._record_request("Trade/DealerGetRequest", start_time, exception=e)

    @task(1)
    def dealer_lock_request(self):
        start_time = time.time()
        try:
            request = self._pb2.DealerLockRequestRequest(request_id=1)
            response = self.client.stub.DealerLockRequest(request, timeout=10)
            self._record_request("Trade/DealerLockRequest", start_time, response)
        except Exception as e:
            self._record_request("Trade/DealerLockRequest", start_time, exception=e)

    @task(1)
    def dealer_answer_request(self):
        start_time = time.time()
        try:
            request = self._pb2.DealerAnswerRequestRequest(request_id=1, confirm=self._pb2.MTConfirm())
            response = self.client.stub.DealerAnswerRequest(request, timeout=10)
            self._record_request("Trade/DealerAnswerRequest", start_time, response)
        except Exception as e:
            self._record_request("Trade/DealerAnswerRequest", start_time, exception=e)


class QuotesUser(MT5User):
    weight = 3
    wait_time = between(0.05, 0.2)

    @task(10)
    def get_latest_quote(self):
        symbol = self._random_symbol()
        start_time = time.time()
        try:
            request = self._pb2.GetLatestQuoteRequest(symbol=symbol)
            response = self.client.stub.GetLatestQuote(request, timeout=3)
            self._record_request("Quotes/GetLatestQuote", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetLatestQuote", start_time, exception=e)

    @task(5)
    def get_ticks(self):
        symbol = self._random_symbol()
        to_ts = int(time.time())
        from_ts = to_ts - 300
        start_time = time.time()
        try:
            request = self._pb2.GetTicksRequest(
                symbol=symbol,
                from_time=from_ts,
                to_time=to_ts,
                limit=50,
            )
            response = self.client.stub.GetTicks(request, timeout=30)
            self._record_request("Quotes/GetTicks", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetTicks", start_time, exception=e)

    @task(2)
    def get_chart_bars(self):
        symbol = self._random_symbol()
        timeframe = random.choice(["1m", "5m", "15m", "1h", "4h", "1d"])
        to_ts = int(time.time())
        from_ts = to_ts - 86400
        start_time = time.time()
        try:
            request = self._pb2.GetChartBarsRequest(
                symbol=symbol,
                timeframe=timeframe,
                from_time=from_ts,
                to_time=to_ts,
                limit=500,
            )
            response = self.client.stub.GetChartBars(request, timeout=10)
            self._record_request("Quotes/GetChartBars", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetChartBars", start_time, exception=e)

    @task(1)
    def get_history_bars(self):
        symbol = self._random_symbol()
        start_time = time.time()
        try:
            request = self._pb2.GetHistoryBarsRequest(
                symbol=symbol,
                timeframe="M1",
                from_time=1700000000,
                to_time=1700001000,
            )
            response = self.client.stub.GetHistoryBars(request, timeout=15)
            self._record_request("Quotes/GetHistoryBars", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetHistoryBars", start_time, exception=e)

    @task(3)
    def get_latest_quotes(self):
        symbols = random.sample(self.SYMBOLS, min(2, len(self.SYMBOLS)))
        start_time = time.time()
        try:
            request = self._pb2.GetLatestQuotesRequest(symbols=symbols)
            response = self.client.stub.GetLatestQuotes(request, timeout=5)
            self._record_request("Quotes/GetLatestQuotes", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetLatestQuotes", start_time, exception=e)

    @task(2)
    def get_tick_stat(self):
        symbol = self._random_symbol()
        start_time = time.time()
        try:
            request = self._pb2.GetTickStatRequest(symbol=symbol)
            response = self.client.stub.GetTickStat(request, timeout=5)
            self._record_request("Quotes/GetTickStat", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetTickStat", start_time, exception=e)


class MonitoringUser(MT5User):
    weight = 1
    wait_time = between(2.0, 5.0)

    @task(5)
    def health_check(self):
        start_time = time.time()
        try:
            request = self._pb2.HealthCheckRequest()
            response = self.client.stub.HealthCheck(request, timeout=5)
            self._record_request("Monitoring/HealthCheck", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/HealthCheck", start_time, exception=e)

    @task(3)
    def get_system_metrics(self):
        start_time = time.time()
        try:
            request = self._pb2.GetSystemMetricsRequest()
            response = self.client.stub.GetSystemMetrics(request, timeout=10)
            self._record_request("Monitoring/GetSystemMetrics", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetSystemMetrics", start_time, exception=e)

    @task(2)
    def get_connection_pool_stats(self):
        start_time = time.time()
        try:
            request = self._pb2.GetConnectionPoolStatsRequest()
            response = self.client.stub.GetConnectionPoolStats(request, timeout=5)
            self._record_request("Monitoring/GetConnectionPoolStats", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetConnectionPoolStats", start_time, exception=e)

    @task(2)
    def get_online_users(self):
        start_time = time.time()
        try:
            request = self._pb2.GetOnlineUsersRequest()
            response = self.client.stub.GetOnlineUsers(request, timeout=10)
            self._record_request("Monitoring/GetOnlineUsers", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetOnlineUsers", start_time, exception=e)

    @task(2)
    def get_server_time(self):
        start_time = time.time()
        try:
            request = self._pb2.GetServerTimeRequest()
            response = self.client.stub.GetServerTime(request, timeout=5)
            self._record_request("Monitoring/GetServerTime", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetServerTime", start_time, exception=e)

    @task(2)
    def get_subscriber_stats(self):
        start_time = time.time()
        try:
            request = self._pb2.GetSubscriberStatsRequest()
            response = self.client.stub.GetSubscriberStats(request, timeout=10)
            self._record_request("Monitoring/GetSubscriberStats", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetSubscriberStats", start_time, exception=e)


class ConfigUser(MT5User):
    weight = 1
    wait_time = between(3.0, 10.0)

    @task(3)
    def get_server_config(self):
        start_time = time.time()
        try:
            request = self._pb2.GetServerConfigRequest()
            response = self.client.stub.GetServerConfig(request, timeout=10)
            self._record_request("Config/GetServerConfig", start_time, response)
        except Exception as e:
            self._record_request("Config/GetServerConfig", start_time, exception=e)

    @task(2)
    def get_holidays(self):
        import datetime
        current_year = datetime.datetime.now().year
        start_time = time.time()
        try:
            request = self._pb2.GetHolidaysRequest(year=current_year)
            response = self.client.stub.GetHolidays(request, timeout=10)
            self._record_request("Config/GetHolidays", start_time, response)
        except Exception as e:
            self._record_request("Config/GetHolidays", start_time, exception=e)

    @task(2)
    def get_routes(self):
        start_time = time.time()
        try:
            request = self._pb2.GetRoutesRequest()
            response = self.client.stub.GetRoutes(request, timeout=10)
            self._record_request("Config/GetRoutes", start_time, response)
        except Exception as e:
            self._record_request("Config/GetRoutes", start_time, exception=e)

    @task(2)
    def get_feeders(self):
        start_time = time.time()
        try:
            request = self._pb2.GetFeedersRequest()
            response = self.client.stub.GetFeeders(request, timeout=10)
            self._record_request("Config/GetFeeders", start_time, response)
        except Exception as e:
            self._record_request("Config/GetFeeders", start_time, exception=e)

    @task(1)
    def add_and_delete_holiday(self):
        import datetime
        unique = random.randint(0, 999999)
        day = datetime.datetime.now() + datetime.timedelta(days=100 + (unique % 200))
        date_str = day.strftime("%Y-%m-%d")

        start_time = time.time()
        try:
            request = self._pb2.AddHolidayRequest(
                name=f"StressHoliday{unique}",
                start_date=date_str,
                end_date=date_str,
                full_day=True,
            )
            response = self.client.stub.AddHoliday(request, timeout=10)
            self._record_request("Config/AddHoliday", start_time, response)
        except Exception as e:
            self._record_request("Config/AddHoliday", start_time, exception=e)
            return

        delete_start = time.time()
        try:
            delete_request = self._pb2.DeleteHolidayRequest(holiday_id=f"stress-{unique}")
            delete_response = self.client.stub.DeleteHoliday(delete_request, timeout=10)
            self._record_request("Config/DeleteHoliday", delete_start, delete_response)
        except Exception as e:
            self._record_request("Config/DeleteHoliday", delete_start, exception=e)

    @task(1)
    def update_server_config(self):
        start_time = time.time()
        try:
            request = self._pb2.UpdateServerConfigRequest()
            response = self.client.stub.UpdateServerConfig(request, timeout=10)
            self._record_request("Config/UpdateServerConfig", start_time, response)
        except Exception as e:
            self._record_request("Config/UpdateServerConfig", start_time, exception=e)

    @task(1)
    def update_route(self):
        start_time = time.time()
        try:
            request = self._pb2.UpdateRouteRequest()
            response = self.client.stub.UpdateRoute(request, timeout=10)
            self._record_request("Config/UpdateRoute", start_time, response)
        except Exception as e:
            self._record_request("Config/UpdateRoute", start_time, exception=e)


class ReportsUser(MT5User):
    weight = 1
    wait_time = between(5.0, 15.0)

    @task(3)
    def get_account_summary(self):
        start_time = time.time()
        try:
            request = self._pb2.GetAccountSummaryRequest(group="")
            response = self.client.stub.GetAccountSummary(request, timeout=30)
            self._record_request("Reports/GetAccountSummary", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetAccountSummary", start_time, exception=e)

    @task(2)
    def get_currency_summary(self):
        start_time = time.time()
        try:
            request = self._pb2.GetCurrencySummaryRequest()
            response = self.client.stub.GetCurrencySummary(request, timeout=30)
            self._record_request("Reports/GetCurrencySummary", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetCurrencySummary", start_time, exception=e)

    @task(2)
    def get_daily_report(self):
        today = int(time.time()) - (int(time.time()) % 86400)
        start_time = time.time()
        try:
            request = self._pb2.GetDailyReportRequest(date=today)
            response = self.client.stub.GetDailyReport(request, timeout=30)
            self._record_request("Reports/GetDailyReport", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetDailyReport", start_time, exception=e)

    @task(1)
    def get_spread_config(self):
        symbol = self._random_symbol()
        start_time = time.time()
        try:
            request = self._pb2.GetSpreadConfigRequest(symbol=symbol)
            response = self.client.stub.GetSpreadConfig(request, timeout=10)
            self._record_request("Reports/GetSpreadConfig", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetSpreadConfig", start_time, exception=e)

    @task(1)
    def get_journal_logs(self):
        to_ts = int(time.time())
        from_ts = to_ts - 3600
        start_time = time.time()
        try:
            request = self._pb2.GetJournalLogsRequest(
                from_time=from_ts,
                to_time=to_ts,
                level="info",
                limit=100,
            )
            response = self.client.stub.GetJournalLogs(request, timeout=30)
            self._record_request("Reports/GetJournalLogs", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetJournalLogs", start_time, exception=e)

    @task(2)
    def get_market_summary(self):
        start_time = time.time()
        try:
            request = self._pb2.GetMarketSummaryRequest()
            response = self.client.stub.GetMarketSummary(request, timeout=15)
            self._record_request("Reports/GetMarketSummary", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetMarketSummary", start_time, exception=e)

    @task(1)
    def update_spread(self):
        start_time = time.time()
        try:
            request = self._pb2.UpdateSpreadRequest()
            response = self.client.stub.UpdateSpread(request, timeout=10)
            self._record_request("Reports/UpdateSpread", start_time, response)
        except Exception as e:
            self._record_request("Reports/UpdateSpread", start_time, exception=e)


class StreamUser(MT5User):
    weight = 1
    wait_time = between(2.0, 5.0)

    READ_WINDOW = 2.5
    MAX_MESSAGES = 3

    def _stream_task(self, name, method_name, request):
        start_time = time.time()
        call = None
        try:
            method = getattr(self.client.stub, method_name)
            call = method(request, timeout=self.READ_WINDOW)
            count = 0
            for _ in call:
                count += 1
                if count >= self.MAX_MESSAGES:
                    break
            self._record_request(name, start_time)
        except grpc.RpcError as e:
            code = e.code() if hasattr(e, "code") else None
            if code in (grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.CANCELLED):
                self._record_request(name, start_time)
            else:
                self._record_request(name, start_time, exception=e)
        except Exception as e:
            self._record_request(name, start_time, exception=e)
        finally:
            if call is not None:
                try:
                    call.cancel()
                except Exception:
                    pass

    @task(1)
    def stream_events(self):
        request = self._pb2.StreamEventsRequest()
        self._stream_task("Stream/StreamEvents", "StreamEvents", request)

    @task(1)
    def subscribe_order_notifications(self):
        request = self._pb2.SubscribeOrderNotificationsRequest(login=0)
        self._stream_task("Stream/SubscribeOrderNotifications", "SubscribeOrderNotifications", request)

    @task(1)
    def subscribe_deal_notifications(self):
        request = self._pb2.SubscribeDealNotificationsRequest(login=0)
        self._stream_task("Stream/SubscribeDealNotifications", "SubscribeDealNotifications", request)

    @task(1)
    def subscribe_position_notifications(self):
        request = self._pb2.SubscribePositionNotificationsRequest(login=0)
        self._stream_task("Stream/SubscribePositionNotifications", "SubscribePositionNotifications", request)

    @task(1)
    def subscribe_margin_call_notifications(self):
        request = self._pb2.SubscribeMarginCallNotificationsRequest(login=0)
        self._stream_task("Stream/SubscribeMarginCallNotifications", "SubscribeMarginCallNotifications", request)

    @task(1)
    def subscribe_user_notifications(self):
        request = self._pb2.SubscribeUserNotificationsRequest(event_types=["user.add", "user.update"])
        self._stream_task("Stream/SubscribeUserNotifications", "SubscribeUserNotifications", request)

    @task(1)
    def subscribe_quotes(self):
        request = self._pb2.SubscribeQuotesRequest(symbols=["EURUSD", "GBPUSD"])
        self._stream_task("Stream/SubscribeQuotes", "SubscribeQuotes", request)


@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    print(f"Load test starting on {environment.host}")


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs):
    print("Load test completed")
    
    stats = environment.stats
    print(f"\n=== Performance Summary ===")
    print(f"Total requests: {stats.total.num_requests}")
    print(f"Total failures: {stats.total.num_failures}")
    print(f"Average response time: {stats.total.avg_response_time:.2f}ms")
    print(f"Median response time: {stats.total.median_response_time:.2f}ms")
    print(f"99th percentile: {stats.total.get_response_time_percentile(0.99):.2f}ms")
    print(f"Requests per second: {stats.total.total_rps:.2f}")
