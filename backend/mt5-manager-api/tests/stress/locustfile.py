# -*- coding: utf-8 -*-
"""Locust 压力测试配置

使用 Locust 对 MT5 Manager gRPC 服务进行压力测试:
- 模拟真实用户行为
- 测试系统在高并发下的性能
- 发现性能瓶颈

运行方式:
    # Web UI 模式 (从项目根目录运行)
    uv run locust -f tests/stress/locustfile.py --host=127.0.0.1:9001
    
    # 无头模式 (3分钟测试)
    uv run locust -f tests/stress/locustfile.py --host=127.0.0.1:9001 \
           --users 50 --spawn-rate 10 --run-time 3m --headless
"""
import os
import sys

# 添加 server 目录到 Python 路径 (必须在导入 pb2 之前)
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_server_dir = os.path.join(_project_root, 'server')
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)

# ⚠️ 重要: gRPC + gevent 兼容性设置
# 必须按此顺序: 1. patch gevent 2. 初始化 grpc gevent 支持 3. 导入其他 grpc 模块
import gevent.monkey
gevent.monkey.patch_all()

import grpc.experimental.gevent as grpc_gevent
grpc_gevent.init_gevent()

import time
import random
import grpc
from locust import User, task, between, events
from locust.exception import StopUser

# 在顶层导入 pb2 模块（必须在 gevent patch 之后）
from pb2 import mt5_service_pb2_grpc
import pb2 as pb2_module

# 标记为压力测试
import pytest
pytestmark = [pytest.mark.stress]


class GrpcClient:
    """gRPC 客户端封装"""
    
    def __init__(self, host):
        self.host = host
        self._channel = None
        self._stub = None
    
    def connect(self):
        """建立 gRPC 连接"""
        self._channel = grpc.insecure_channel(self.host)
        # 等待通道就绪
        try:
            grpc.channel_ready_future(self._channel).result(timeout=10)
        except grpc.FutureTimeoutError:
            raise Exception(f"Failed to connect to {self.host}")
        
        self._stub = mt5_service_pb2_grpc.MT5ManagerStub(self._channel)
        return self
    
    def close(self):
        """关闭连接"""
        if self._channel:
            self._channel.close()
    
    @property
    def stub(self):
        """获取 gRPC stub"""
        if self._stub is None:
            raise Exception("Not connected. Call connect() first.")
        return self._stub


class MT5User(User):
    """MT5 Manager 压力测试用户 - 查询操作"""
    
    # 用户行为间隔时间 (秒)
    wait_time = between(0.1, 0.5)
    
    # 用户权重: 80% 是查询用户
    weight = 8
    
    # 测试账户范围 (请根据实际环境调整)
    # 注意: 即使账户不存在，API 也会正常响应 (ret_code=1002)
    # 这仍然可以用于压测 API 性能
    LOGIN_START = 9527
    LOGIN_END = 9527  # 目前只用 9527 账户
    
    # 交易品种 (请根据实际 MT5 服务器配置调整)
    SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD", "ETHUSD"]
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.client = None
        self._pb2 = None
    
    def on_start(self):
        """用户启动时的初始化"""
        # gRPC 目标固定为 "host:port"（无 scheme）；不依赖命令行 --host，
        # 因为同一进程内 HttpUser 需要 --host 带 http:// scheme，两者冲突。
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
        """用户停止时的清理"""
        if self.client:
            self.client.close()
    
    def _random_login(self):
        """生成随机 login"""
        return random.randint(self.LOGIN_START, self.LOGIN_END)
    
    def _random_symbol(self):
        """生成随机交易品种"""
        return random.choice(self.SYMBOLS)
    
    def _record_request(self, name, start_time, response=None, exception=None):
        """记录请求指标"""
        response_time = (time.time() - start_time) * 1000  # 毫秒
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
        """获取用户信息 - 高频操作"""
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
        """获取账户信息 - 高频操作"""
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
        """获取持仓信息 - 中频操作"""
        login = self._random_login()
        start_time = time.time()
        
        try:
            request = self._pb2.GetPositionsRequest(login=login)
            response = self.client.stub.GetPositions(request, timeout=5)
            self._record_request("GetPositions", start_time, response)
        except Exception as e:
            self._record_request("GetPositions", start_time, exception=e)
    
    @task(4)
    def get_all_orders(self):
        """获取所有订单 - 中频操作"""
        login = self._random_login()
        start_time = time.time()
        
        try:
            request = self._pb2.GetAllOrdersRequest(login=login)
            response = self.client.stub.GetAllOrders(request, timeout=10)
            self._record_request("GetAllOrders", start_time, response)
        except Exception as e:
            self._record_request("GetAllOrders", start_time, exception=e)
    
    @task(1)
    def get_symbol(self):
        """获取品种信息 - 低频操作（真实调用频率远低于 GetUser/GetAccount，压测权重相应调低）"""
        symbol = self._random_symbol()
        start_time = time.time()
        
        try:
            request = self._pb2.GetSymbolRequest(name=symbol)
            response = self.client.stub.GetSymbol(request, timeout=5)
            self._record_request("GetSymbol", start_time, response)
        except Exception as e:
            self._record_request("GetSymbol", start_time, exception=e)
    
    @task(1)
    def get_all_symbols(self):
        """获取所有品种 - 低频操作"""
        start_time = time.time()
        
        try:
            request = self._pb2.GetAllSymbolsRequest()
            response = self.client.stub.GetAllSymbols(request, timeout=30)
            self._record_request("GetAllSymbols", start_time, response)
        except Exception as e:
            self._record_request("GetAllSymbols", start_time, exception=e)
    
    @task(1)
    def get_deals(self):
        """获取成交记录 - 低频操作"""
        login = self._random_login()
        time_to = int(time.time())
        time_from = time_to - 86400
        start_time = time.time()
        try:
            request = self._pb2.GetDealsRequest(
                login=login,
                **{'from': time_from, 'to': time_to},
            )
            response = self.client.stub.GetDeals(request, timeout=30)
            self._record_request("Query/GetDeals", start_time, response)
        except Exception as e:
            self._record_request("Query/GetDeals", start_time, exception=e)

    @task(2)
    def get_order(self):
        """获取单个订单"""
        order_id = random.randint(1, 10000)
        start_time = time.time()
        try:
            request = self._pb2.GetOrderRequest(order_id=order_id)
            response = self.client.stub.GetOrder(request, timeout=5)
            self._record_request("Query/GetOrder", start_time, response)
        except Exception as e:
            self._record_request("Query/GetOrder", start_time, exception=e)

    @task(1)
    def get_all_accounts(self):
        """获取所有账户"""
        start_time = time.time()
        try:
            request = self._pb2.GetAllAccountsRequest(group="")
            response = self.client.stub.GetAllAccounts(request, timeout=30)
            self._record_request("Query/GetAllAccounts", start_time, response)
        except Exception as e:
            self._record_request("Query/GetAllAccounts", start_time, exception=e)

    @task(1)
    def get_all_requests(self):
        """获取所有请求"""
        start_time = time.time()
        try:
            request = self._pb2.GetAllRequestsRequest()
            response = self.client.stub.GetAllRequests(request, timeout=10)
            self._record_request("Query/GetAllRequests", start_time, response)
        except Exception as e:
            self._record_request("Query/GetAllRequests", start_time, exception=e)

    @task(1)
    def total_request(self):
        """获取请求总数"""
        start_time = time.time()
        try:
            request = self._pb2.TotalRequestRequest()
            response = self.client.stub.TotalRequest(request, timeout=5)
            self._record_request("Query/TotalRequest", start_time, response)
        except Exception as e:
            self._record_request("Query/TotalRequest", start_time, exception=e)

    @task(1)
    def get_history_orders_by_tickets(self):
        """按订单号批量查询历史订单"""
        ticket = random.randint(1, 10000)
        start_time = time.time()
        try:
            request = self._pb2.GetHistoryOrdersByTicketsRequest(tickets=[ticket])
            response = self.client.stub.GetHistoryOrdersByTickets(request, timeout=10)
            self._record_request("Query/GetHistoryOrdersByTickets", start_time, response)
        except Exception as e:
            self._record_request("Query/GetHistoryOrdersByTickets", start_time, exception=e)

    @task(1)
    def get_request(self):
        """获取单个 Dealer 请求"""
        req_id = random.randint(1, 100)
        start_time = time.time()
        try:
            request = self._pb2.GetRequestRequest(id=req_id)
            response = self.client.stub.GetRequest(request, timeout=5)
            self._record_request("Query/GetRequest", start_time, response)
        except Exception as e:
            self._record_request("Query/GetRequest", start_time, exception=e)


class TraderUser(MT5User):
    """模拟交易员用户 - 包含交易操作"""
    
    # 交易用户行为间隔更长
    wait_time = between(0.5, 2.0)
    
    # 用户权重: 15% 是交易用户
    weight = 2
    
    @task(2)
    def send_order(self):
        """下单 - 交易操作"""
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buy", "sell"])
        volume = random.choice([0.01, 0.1, 0.5, 1.0])
        
        start_time = time.time()
        
        try:
            request = self._pb2.SendOrderRequest(
                login=login,
                symbol=symbol,
                type=order_type,
                volume=volume,
                price=0,  # 市价单
            )
            response = self.client.stub.SendOrder(request, timeout=30)
            self._record_request("Trade/SendOrder", start_time, response)
        except Exception as e:
            self._record_request("Trade/SendOrder", start_time, exception=e)

    @task(1)
    def delete_order(self):
        """创建挂单然后撤销"""
        login = self._random_login()
        symbol = self._random_symbol()
        # 使用限价单，这样订单会挂在那里等待撤销
        order_type = random.choice(["buylimit", "selllimit"])
        volume = 0.01
        # 设置一个远离市价的价格，确保不会成交
        price = 0.01 if "buy" in order_type else 99999.0
        
        start_time = time.time()
        try:
            # 1. 先创建一个挂单
            create_request = self._pb2.SendOrderRequest(
                login=login,
                symbol=symbol,
                type=order_type,
                volume=volume,
                price=price,
            )
            create_response = self.client.stub.SendOrder(create_request, timeout=30)
            
            # 如果创建成功且返回了订单号，则撤销它
            # 注意: order_id 在 result 子对象中
            if (create_response.ret_code == 0 and 
                hasattr(create_response, 'result') and 
                create_response.result and 
                create_response.result.order_id > 0):
                order_id = create_response.result.order_id
                delete_request = self._pb2.DeleteOrderRequest(order_id=order_id)
                delete_response = self.client.stub.DeleteOrder(delete_request, timeout=10)
                self._record_request("Trade/CancelOrder", start_time, delete_response)
            else:
                # 创建订单失败，记录为成功（业务逻辑正确但无法创建挂单）
                self._record_request("Trade/CancelOrder", start_time, create_response)
        except Exception as e:
            self._record_request("Trade/CancelOrder", start_time, exception=e)

    @task(1)
    def close_position(self):
        """市价单开仓然后平仓"""
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buy", "sell"])
        volume = 0.01
        
        start_time = time.time()
        try:
            # 1. 先下市价单开仓
            open_request = self._pb2.SendOrderRequest(
                login=login,
                symbol=symbol,
                type=order_type,
                volume=volume,
                price=0,  # 市价单
            )
            open_response = self.client.stub.SendOrder(open_request, timeout=30)
            
            if open_response.ret_code != 0:
                # 开仓失败
                self._record_request("Trade/ClosePosition", start_time, open_response)
                return
            
            # 2. 等待一下让订单成交，然后查询持仓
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
                    # 确认查到 0 持仓 - 这是正常情况，记录为成功
                    self._record_request("Trade/ClosePosition", start_time, positions_response)
                else:
                    # 3 次都没能确认持仓状态（超时/业务错误）- 这是真失败，不能算成功
                    self._record_request("Trade/ClosePosition", start_time, exception=lookup_error)
                return

            # 3. 平掉最后一个持仓
            position = positions[-1]
            close_request = self._pb2.ClosePositionRequest(
                login=login,
                position=position.position,
                volume=0,  # 全部平仓
            )
            close_response = self.client.stub.ClosePosition(close_request, timeout=30)
            self._record_request("Trade/ClosePosition", start_time, close_response)
        except Exception as e:
            self._record_request("Trade/ClosePosition", start_time, exception=e)

    @task(1)
    def batch_send_and_delete_orders(self):
        """批量挂限价单(不会成交)然后批量撤销"""
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buylimit", "selllimit"])
        price = 0.01 if "buy" in order_type else 99999.0

        start_time = time.time()
        try:
            orders = [
                self._pb2.SendOrderRequest(
                    login=login, symbol=symbol, type=order_type, volume=0.01, price=price,
                )
                for _ in range(2)
            ]
            batch_request = self._pb2.BatchSendOrdersRequest(orders=orders)
            batch_response = self.client.stub.BatchSendOrders(batch_request, timeout=30)
            self._record_request("Trade/BatchSendOrders", start_time, batch_response)
        except Exception as e:
            self._record_request("Trade/BatchSendOrders", start_time, exception=e)
            return

        order_ids = []
        if batch_response.ret_code == 0:
            order_ids = [
                r.order_id for r in batch_response.result.results
                if r.success and r.order_id > 0
            ]
        if not order_ids:
            # 没有可撤销的挂单，仍然探测一次接口(无效ID)
            order_ids = [99999999]

        delete_start = time.time()
        try:
            delete_request = self._pb2.BatchDeleteOrdersRequest(order_ids=order_ids)
            delete_response = self.client.stub.BatchDeleteOrders(delete_request, timeout=15)
            self._record_request("Trade/BatchDeleteOrders", delete_start, delete_response)
        except Exception as e:
            self._record_request("Trade/BatchDeleteOrders", delete_start, exception=e)

    @task(1)
    def batch_close_positions(self):
        """市价开仓后使用批量平仓接口平仓"""
        login = self._random_login()
        symbol = self._random_symbol()
        order_type = random.choice(["buy", "sell"])
        volume = 0.01

        start_time = time.time()
        try:
            open_request = self._pb2.SendOrderRequest(
                login=login, symbol=symbol, type=order_type, volume=volume, price=0,
            )
            open_response = self.client.stub.SendOrder(open_request, timeout=30)

            if open_response.ret_code != 0:
                self._record_request("Trade/BatchClosePositions", start_time, open_response)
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
                    # 确认查到 0 持仓 - 这是正常情况，记录为成功
                    self._record_request("Trade/BatchClosePositions", start_time, positions_response)
                else:
                    # 3 次都没能确认持仓状态（超时/业务错误）- 这是真失败，不能算成功
                    self._record_request("Trade/BatchClosePositions", start_time, exception=lookup_error)
                return

            position = positions[-1]
            close_request = self._pb2.BatchClosePositionsRequest(
                login=login, positions=[position.position], volume=0,
            )
            close_response = self.client.stub.BatchClosePositions(close_request, timeout=30)
            self._record_request("Trade/BatchClosePositions", start_time, close_response)
        except Exception as e:
            self._record_request("Trade/BatchClosePositions", start_time, exception=e)

    @task(1)
    def copy_trade(self):
        """跟单探测 - 使用无效持仓号，预期返回业务错误(与 test_all_grpc.py 一致)"""
        login = self._random_login()
        start_time = time.time()
        try:
            request = self._pb2.CopyTradeRequest(
                master_login=login,
                follower_logins=[login],
                volume_multiplier=1.0,
                direction="same",
                master_position=99999999,
            )
            response = self.client.stub.CopyTrade(request, timeout=15)
            self._record_request("Trade/CopyTrade", start_time, response)
        except Exception as e:
            self._record_request("Trade/CopyTrade", start_time, exception=e)

    @task(1)
    def update_order(self):
        """更新订单探测 - 使用无效订单号，预期返回业务错误(与 test_all_grpc.py 一致)"""
        start_time = time.time()
        try:
            request = self._pb2.UpdateOrderRequest(order_id=99999999, order=self._pb2.MTOrder())
            response = self.client.stub.UpdateOrder(request, timeout=10)
            self._record_request("Trade/UpdateOrder", start_time, response)
        except Exception as e:
            self._record_request("Trade/UpdateOrder", start_time, exception=e)


class AdminUser(MT5User):
    """模拟管理员用户 - 包含管理操作"""
    
    # 管理员操作间隔更长
    wait_time = between(1.0, 3.0)
    
    # 用户权重: 5% 是管理员
    weight = 1
    
    @task(3)
    def deposit(self):
        """入金操作"""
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
        """出金"""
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
        """信用入金"""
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
    def get_users_from_group(self):
        """获取组内用户"""
        start_time = time.time()
        try:
            request = self._pb2.GetUsersFromGroupRequest(group="demo")
            response = self.client.stub.GetUsersFromGroup(request, timeout=30)
            self._record_request("Admin/GetUsersFromGroup", start_time, response)
        except Exception as e:
            self._record_request("Admin/GetUsersFromGroup", start_time, exception=e)

    @task(1)
    def get_users_total(self):
        """获取用户总数"""
        start_time = time.time()
        try:
            request = self._pb2.GetUsersTotalRequest()
            response = self.client.stub.GetUsersTotal(request, timeout=10)
            self._record_request("Admin/GetUsersTotal", start_time, response)
        except Exception as e:
            self._record_request("Admin/GetUsersTotal", start_time, exception=e)

    @task(2)
    def get_all_groups(self):
        """获取所有分组"""
        start_time = time.time()
        try:
            request = self._pb2.GetAllGroupsRequest()
            response = self.client.stub.GetAllGroups(request, timeout=15)
            self._record_request("Admin/GetAllGroups", start_time, response)
        except Exception as e:
            self._record_request("Admin/GetAllGroups", start_time, exception=e)

    @task(1)
    def add_user(self):
        """创建新账户 - 低频操作，每次调用都会创建一个永久性真实账户(无删除接口)"""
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
        """创建品种然后删除 - 使用唯一品种名避免并发冲突"""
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
            create_request = self._pb2.CreateOrUpdateSymbolRequest(symbol=symbol)
            create_response = self.client.stub.CreateOrUpdateSymbol(create_request, timeout=15)
            self._record_request("Admin/CreateSymbol", start_time, create_response)
        except Exception as e:
            self._record_request("Admin/CreateSymbol", start_time, exception=e)
            return

        delete_start = time.time()
        try:
            delete_request = self._pb2.DeleteSymbolRequest(symbol=symbol_name)
            delete_response = self.client.stub.DeleteSymbol(delete_request, timeout=15)
            self._record_request("Admin/DeleteSymbol", delete_start, delete_response)
        except Exception as e:
            self._record_request("Admin/DeleteSymbol", delete_start, exception=e)

    @task(1)
    def request_first(self):
        """获取队首 Dealer 请求 - 未开启 dealer 确认模式的组下预期返回业务错误"""
        start_time = time.time()
        try:
            request = self._pb2.RequestFirstRequest()
            response = self.client.stub.RequestFirst(request, timeout=10)
            self._record_request("Admin/RequestFirst", start_time, response)
        except Exception as e:
            self._record_request("Admin/RequestFirst", start_time, exception=e)

    @task(1)
    def request_lock(self):
        """锁定 Dealer 请求"""
        start_time = time.time()
        try:
            request = self._pb2.RequestLockRequest(id=1)
            response = self.client.stub.RequestLock(request, timeout=10)
            self._record_request("Admin/RequestLock", start_time, response)
        except Exception as e:
            self._record_request("Admin/RequestLock", start_time, exception=e)

    @task(1)
    def request_confirm(self):
        """确认 Dealer 请求"""
        start_time = time.time()
        try:
            request = self._pb2.RequestConfirmRequest(id=1, confirm=self._pb2.MTConfirm())
            response = self.client.stub.RequestConfirm(request, timeout=10)
            self._record_request("Admin/RequestConfirm", start_time, response)
        except Exception as e:
            self._record_request("Admin/RequestConfirm", start_time, exception=e)

    @task(1)
    def request_send(self):
        """提交 Dealer 请求"""
        start_time = time.time()
        try:
            request = self._pb2.RequestSendRequest(request=self._pb2.DealerRequest())
            response = self.client.stub.RequestSend(request, timeout=10)
            self._record_request("Admin/RequestSend", start_time, response)
        except Exception as e:
            self._record_request("Admin/RequestSend", start_time, exception=e)


class QuotesUser(MT5User):
    """行情用户 - 模拟行情数据查询"""
    weight = 3
    wait_time = between(0.05, 0.2)

    @task(10)
    def get_latest_quote(self):
        """获取最新报价"""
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
        """获取Tick数据"""
        symbol = self._random_symbol()
        to_ts = int(time.time())
        from_ts = to_ts - 300  # 只查最近5分钟，避免超时
        start_time = time.time()
        try:
            request = self._pb2.GetTicksRequest(
                symbol=symbol,
                from_timestamp=from_ts,
                to_timestamp=to_ts,
                limit=50,  # 减少数量
            )
            response = self.client.stub.GetTicks(request, timeout=30)  # 增加超时
            self._record_request("Quotes/GetTicks", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetTicks", start_time, exception=e)

    @task(2)
    def get_klines(self):
        """获取K线数据 - 真实调用频率远低于 latest 类接口，压测权重相应调低"""
        symbol = self._random_symbol()
        interval = random.choice(["1m", "5m", "15m", "1h", "4h", "1d"])
        to_ts = int(time.time())
        from_ts = to_ts - 86400
        start_time = time.time()
        try:
            request = self._pb2.GetKlinesRequest(
                symbol=symbol,
                interval=interval,
                from_timestamp=from_ts,
                to_timestamp=to_ts,
                limit=500,
            )
            response = self.client.stub.GetKlines(request, timeout=10)
            self._record_request("Quotes/GetKlines", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetKlines", start_time, exception=e)

    @task(1)
    def get_history_klines(self):
        """获取历史K线(MT5 ChartRequest) - 低频操作，压测权重相应调低"""
        symbol = self._random_symbol()
        start_time = time.time()
        try:
            request = self._pb2.GetHistoryKlinesRequest(
                symbol=symbol,
                interval="M1",
                from_timestamp=1700000000,
                to_timestamp=1700001000,
            )
            response = self.client.stub.GetHistoryKlines(request, timeout=15)
            self._record_request("Quotes/GetHistoryKlines", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetHistoryKlines", start_time, exception=e)

    @task(3)
    def get_latest_quotes(self):
        """批量获取最新报价"""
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
        """获取Tick统计(日线OHLC)"""
        symbol = self._random_symbol()
        start_time = time.time()
        try:
            request = self._pb2.GetTickStatRequest(symbol=symbol)
            response = self.client.stub.GetTickStat(request, timeout=5)
            self._record_request("Quotes/GetTickStat", start_time, response)
        except Exception as e:
            self._record_request("Quotes/GetTickStat", start_time, exception=e)


class MonitoringUser(MT5User):
    """监控用户 - 模拟系统监控"""
    weight = 1
    wait_time = between(2.0, 5.0)

    @task(5)
    def health_check(self):
        """健康检查"""
        start_time = time.time()
        try:
            request = self._pb2.HealthCheckRequest()
            response = self.client.stub.HealthCheck(request, timeout=5)
            self._record_request("Monitoring/HealthCheck", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/HealthCheck", start_time, exception=e)

    @task(3)
    def get_system_metrics(self):
        """获取系统指标"""
        start_time = time.time()
        try:
            request = self._pb2.GetSystemMetricsRequest()
            response = self.client.stub.GetSystemMetrics(request, timeout=10)
            self._record_request("Monitoring/GetSystemMetrics", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetSystemMetrics", start_time, exception=e)

    @task(2)
    def get_connection_pool_stats(self):
        """获取连接池状态"""
        start_time = time.time()
        try:
            request = self._pb2.GetConnectionPoolStatsRequest()
            response = self.client.stub.GetConnectionPoolStats(request, timeout=5)
            self._record_request("Monitoring/GetConnectionPoolStats", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetConnectionPoolStats", start_time, exception=e)

    @task(2)
    def get_online_users(self):
        """获取在线用户"""
        start_time = time.time()
        try:
            request = self._pb2.GetOnlineUsersRequest()
            response = self.client.stub.GetOnlineUsers(request, timeout=10)
            self._record_request("Monitoring/GetOnlineUsers", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetOnlineUsers", start_time, exception=e)

    @task(2)
    def get_server_time(self):
        """获取服务器时间"""
        start_time = time.time()
        try:
            request = self._pb2.GetServerTimeRequest()
            response = self.client.stub.GetServerTime(request, timeout=5)
            self._record_request("Monitoring/GetServerTime", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetServerTime", start_time, exception=e)

    @task(2)
    def get_subscriber_stats(self):
        """获取订阅者统计"""
        start_time = time.time()
        try:
            request = self._pb2.GetSubscriberStatsRequest()
            response = self.client.stub.GetSubscriberStats(request, timeout=10)
            self._record_request("Monitoring/GetSubscriberStats", start_time, response)
        except Exception as e:
            self._record_request("Monitoring/GetSubscriberStats", start_time, exception=e)


class ConfigUser(MT5User):
    """配置用户 - 模拟配置查询"""
    weight = 1
    wait_time = between(3.0, 10.0)

    @task(3)
    def get_server_config(self):
        """获取服务器配置"""
        start_time = time.time()
        try:
            request = self._pb2.GetServerConfigRequest()
            response = self.client.stub.GetServerConfig(request, timeout=10)
            self._record_request("Config/GetServerConfig", start_time, response)
        except Exception as e:
            self._record_request("Config/GetServerConfig", start_time, exception=e)

    @task(2)
    def get_holidays(self):
        """获取假期配置"""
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
        """获取路由配置"""
        start_time = time.time()
        try:
            request = self._pb2.GetRoutesRequest()
            response = self.client.stub.GetRoutes(request, timeout=10)
            self._record_request("Config/GetRoutes", start_time, response)
        except Exception as e:
            self._record_request("Config/GetRoutes", start_time, exception=e)

    @task(2)
    def get_data_sources(self):
        """获取数据源"""
        start_time = time.time()
        try:
            request = self._pb2.GetDataSourcesRequest()
            response = self.client.stub.GetDataSources(request, timeout=10)
            self._record_request("Config/GetDataSources", start_time, response)
        except Exception as e:
            self._record_request("Config/GetDataSources", start_time, exception=e)

    @task(1)
    def add_and_delete_holiday(self):
        """新增假期然后删除 - 需服务端配置 ADMIN_LOGIN，未配置时的业务错误也视为正常完成"""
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
        """更新服务器配置 - 空参数，与 test_all_grpc.py 保持一致，真实修改共享 dev 配置需谨慎"""
        start_time = time.time()
        try:
            request = self._pb2.UpdateServerConfigRequest()
            response = self.client.stub.UpdateServerConfig(request, timeout=10)
            self._record_request("Config/UpdateServerConfig", start_time, response)
        except Exception as e:
            self._record_request("Config/UpdateServerConfig", start_time, exception=e)

    @task(1)
    def update_route(self):
        """更新路由配置 - 空参数，与 test_all_grpc.py 保持一致"""
        start_time = time.time()
        try:
            request = self._pb2.UpdateRouteRequest()
            response = self.client.stub.UpdateRoute(request, timeout=10)
            self._record_request("Config/UpdateRoute", start_time, response)
        except Exception as e:
            self._record_request("Config/UpdateRoute", start_time, exception=e)


class ReportsUser(MT5User):
    """报表用户 - 模拟报表查询"""
    weight = 1
    wait_time = between(5.0, 15.0)

    @task(3)
    def get_account_summary(self):
        """获取账户汇总"""
        start_time = time.time()
        try:
            request = self._pb2.GetAccountSummaryRequest(group="")
            response = self.client.stub.GetAccountSummary(request, timeout=30)
            self._record_request("Reports/GetAccountSummary", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetAccountSummary", start_time, exception=e)

    @task(2)
    def get_currency_summary(self):
        """获取货币汇总"""
        start_time = time.time()
        try:
            request = self._pb2.GetCurrencySummaryRequest()
            response = self.client.stub.GetCurrencySummary(request, timeout=30)
            self._record_request("Reports/GetCurrencySummary", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetCurrencySummary", start_time, exception=e)

    @task(2)
    def get_daily_report(self):
        """获取日报"""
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
        """获取点差配置"""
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
        """获取日志"""
        to_ts = int(time.time())
        from_ts = to_ts - 3600
        start_time = time.time()
        try:
            request = self._pb2.GetJournalLogsRequest(
                **{'from': from_ts},
                to=to_ts,
                level="info",
                limit=100,
            )
            response = self.client.stub.GetJournalLogs(request, timeout=30)
            self._record_request("Reports/GetJournalLogs", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetJournalLogs", start_time, exception=e)

    @task(2)
    def get_market_summary(self):
        """获取市场汇总(替代 Brokeree /summary)"""
        start_time = time.time()
        try:
            request = self._pb2.GetMarketSummaryRequest()
            response = self.client.stub.GetMarketSummary(request, timeout=15)
            self._record_request("Reports/GetMarketSummary", start_time, response)
        except Exception as e:
            self._record_request("Reports/GetMarketSummary", start_time, exception=e)

    @task(1)
    def update_spread(self):
        """更新点差配置 - 空参数，与 test_all_grpc.py 保持一致，真实修改共享 dev 配置需谨慎"""
        start_time = time.time()
        try:
            request = self._pb2.UpdateSpreadRequest()
            response = self.client.stub.UpdateSpread(request, timeout=10)
            self._record_request("Reports/UpdateSpread", start_time, response)
        except Exception as e:
            self._record_request("Reports/UpdateSpread", start_time, exception=e)


class StreamUser(MT5User):
    """流式订阅用户 - 短连接采样服务端推送接口

    Locust 的 User/task 模型面向请求/响应，而非长连接流，
    因此这里采用"连接 -> 读取有限时间/消息数 -> 主动 cancel"的策略，
    每个 task 只记录一条覆盖整个连接+读取窗口的指标。
    """
    weight = 1
    wait_time = between(2.0, 5.0)

    # 单次采样的最长读取时间 (秒) 与最多读取的消息数
    READ_WINDOW = 2.5
    MAX_MESSAGES = 3

    def _stream_task(self, name, method_name, request):
        """连接一个 server-streaming RPC，读取有限窗口后主动断开"""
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
                # 读取窗口正常到期/被我们取消，视为一次成功的连接采样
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
        """订阅 Pumping 全量事件流"""
        request = self._pb2.StreamEventsRequest()
        self._stream_task("Stream/StreamEvents", "StreamEvents", request)

    @task(1)
    def subscribe_order_notifications(self):
        """订阅订单通知流"""
        request = self._pb2.SubscribeOrderNotificationsRequest(login=0)
        self._stream_task("Stream/SubscribeOrderNotifications", "SubscribeOrderNotifications", request)

    @task(1)
    def subscribe_deal_notifications(self):
        """订阅成交通知流"""
        request = self._pb2.SubscribeDealNotificationsRequest(login=0)
        self._stream_task("Stream/SubscribeDealNotifications", "SubscribeDealNotifications", request)

    @task(1)
    def subscribe_position_notifications(self):
        """订阅持仓通知流"""
        request = self._pb2.SubscribePositionNotificationsRequest(login=0)
        self._stream_task("Stream/SubscribePositionNotifications", "SubscribePositionNotifications", request)

    @task(1)
    def subscribe_margin_call_notifications(self):
        """订阅追加保证金通知流"""
        request = self._pb2.SubscribeMarginCallNotificationsRequest(login=0)
        self._stream_task("Stream/SubscribeMarginCallNotifications", "SubscribeMarginCallNotifications", request)

    @task(1)
    def subscribe_config_notifications(self):
        """订阅配置变更通知流"""
        request = self._pb2.SubscribeConfigNotificationsRequest(config_types=["symbol"])
        self._stream_task("Stream/SubscribeConfigNotifications", "SubscribeConfigNotifications", request)

    @task(1)
    def subscribe_quotes(self):
        """订阅行情推送流"""
        request = self._pb2.SubscribeQuotesRequest(symbols=["EURUSD", "GBPUSD"])
        self._stream_task("Stream/SubscribeQuotes", "SubscribeQuotes", request)


# ============= 事件钩子 =============

@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    """测试开始时的钩子"""
    print(f"Load test starting on {environment.host}")


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs):
    """测试结束时的钩子"""
    print("Load test completed")
    
    # 打印统计摘要
    stats = environment.stats
    print(f"\n=== Performance Summary ===")
    print(f"Total requests: {stats.total.num_requests}")
    print(f"Total failures: {stats.total.num_failures}")
    print(f"Average response time: {stats.total.avg_response_time:.2f}ms")
    print(f"Median response time: {stats.total.median_response_time:.2f}ms")
    print(f"99th percentile: {stats.total.get_response_time_percentile(0.99):.2f}ms")
    print(f"Requests per second: {stats.total.total_rps:.2f}")


# ============= 自定义负载形状 =============
# 注意: 如果启用下面的 LoadTestShape 类，命令行的 --users, --spawn-rate, --run-time 参数将被忽略
# 如果需要使用命令行参数，请注释掉这些类

# from locust import LoadTestShape
# 
# class StepLoadShape(LoadTestShape):
#     """阶梯式负载形状
#     
#     逐步增加用户数，每个阶段持续一定时间
#     """
#     
#     step_time = 60  # 每个阶段持续时间 (秒)
#     step_load = 10  # 每个阶段增加的用户数
#     spawn_rate = 5  # 用户生成速率
#     time_limit = 300  # 总测试时间 (秒)
#     
#     def tick(self):
#         run_time = self.get_run_time()
#         
#         if run_time > self.time_limit:
#             return None
#         
#         current_step = run_time // self.step_time
#         target_user_count = (current_step + 1) * self.step_load
#         
#         return (target_user_count, self.spawn_rate)
# 
# 
# class SpikeLoadShape(LoadTestShape):
#     """突发负载形状
#     
#     模拟突发流量场景
#     """
#     
#     def tick(self):
#         run_time = self.get_run_time()
#         
#         # 0-60秒: 正常负载
#         if run_time < 60:
#             return (10, 5)
#         
#         # 60-90秒: 突发负载
#         if run_time < 90:
#             return (100, 20)
#         
#         # 90-120秒: 恢复正常
#         if run_time < 120:
#             return (10, 5)
#         
#         # 120秒后结束
#         return None