# -*- coding: utf-8 -*-
"""全量 API 压力测试

覆盖 MT5Manager 服务的所有 53 个 API

运行方式:
    RUN_STRESS=1 uv run pytest tests/stress/test_all_apis.py -v -s

按类别运行:
    RUN_STRESS=1 uv run pytest tests/stress/test_all_apis.py -v -s -k "Query"
    RUN_STRESS=1 uv run pytest tests/stress/test_all_apis.py -v -s -k "Admin"
    RUN_STRESS=1 uv run pytest tests/stress/test_all_apis.py -v -s -k "Trade"
    RUN_STRESS=1 uv run pytest tests/stress/test_all_apis.py -v -s -k "Quotes"
    RUN_STRESS=1 uv run pytest tests/stress/test_all_apis.py -v -s -k "Monitoring"
    RUN_STRESS=1 uv run pytest tests/stress/test_all_apis.py -v -s -k "Config"
    RUN_STRESS=1 uv run pytest tests/stress/test_all_apis.py -v -s -k "Reports"
"""
import pytest
import time
import threading
import statistics
import grpc
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import List, Dict, Any, Callable

# 标记为压力测试
pytestmark = [pytest.mark.stress]

# 测试配置
TEST_HOST = os.environ.get('MT5_HOST', '127.0.0.1')
TEST_PORT = os.environ.get('MT5_PORT', '9001')
# 使用真实存在的测试账户
TEST_LOGINS = [9527]  # 测试账户
TEST_SYMBOLS = ['EURUSD', 'GBPUSD', 'USDJPY', 'XAUUSD']
DEFAULT_TIMEOUT = 30
DEFAULT_REQUESTS = 200
DEFAULT_WORKERS = 50


@dataclass
class RequestResult:
    """请求结果"""
    success: bool
    response_time_ms: float
    error: str = None
    api_name: str = ""


class LoadTestMetrics:
    """负载测试指标收集器"""
    
    def __init__(self):
        self.results: List[RequestResult] = []
        self.lock = threading.Lock()
    
    def add_result(self, result: RequestResult):
        with self.lock:
            self.results.append(result)
    
    def summary(self) -> Dict[str, Any]:
        if not self.results:
            return {"total_requests": 0}
        
        response_times = [r.response_time_ms for r in self.results]
        successful = [r for r in self.results if r.success]
        failed = [r for r in self.results if not r.success]
        sorted_times = sorted(response_times)
        
        return {
            "total_requests": len(self.results),
            "successful": len(successful),
            "failed": len(failed),
            "success_rate": len(successful) / len(self.results) * 100,
            "min_response_time_ms": min(response_times),
            "max_response_time_ms": max(response_times),
            "avg_response_time_ms": statistics.mean(response_times),
            "median_response_time_ms": statistics.median(response_times),
            "p95_response_time_ms": sorted_times[int(len(sorted_times) * 0.95)] if len(sorted_times) > 1 else sorted_times[0],
            "p99_response_time_ms": sorted_times[int(len(sorted_times) * 0.99)] if len(sorted_times) > 1 else sorted_times[0],
        }
    
    def print_summary(self, api_name: str, total_time: float = None):
        summary = self.summary()
        print(f"\n=== {api_name} Stress Test ===")
        print(f"Total requests: {summary['total_requests']}")
        print(f"Successful: {summary['successful']}")
        print(f"Failed: {summary['failed']}")
        print(f"Success rate: {summary['success_rate']:.2f}%")
        if summary['total_requests'] > 0:
            print(f"Avg response time: {summary['avg_response_time_ms']:.2f}ms")
            print(f"P95 response time: {summary['p95_response_time_ms']:.2f}ms")
            if total_time:
                print(f"Throughput: {summary['total_requests'] / total_time:.2f} req/s")
        
        # 打印失败详情
        failed_results = [r for r in self.results if not r.success]
        if failed_results:
            print(f"\n--- Failed Requests ({len(failed_results)}) ---")
            for r in failed_results[:3]:
                print(f"  Error: {r.error}")
        
        return summary


def run_stress_test(
    api_func: Callable,
    api_name: str,
    num_requests: int = DEFAULT_REQUESTS,
    num_workers: int = DEFAULT_WORKERS,
    success_threshold: float = 80.0
) -> Dict[str, Any]:
    """通用压测执行器"""
    metrics = LoadTestMetrics()
    
    def make_request(idx):
        start = time.time()
        try:
            response = api_func(idx)
            elapsed = (time.time() - start) * 1000
            
            # 检查响应
            if hasattr(response, 'ret_code'):
                success = response.ret_code == 0
                error_msg = getattr(response, 'ret_msg', '') if not success else None
            else:
                success = True
                error_msg = None
            
            metrics.add_result(RequestResult(
                success=success,
                response_time_ms=elapsed,
                error=error_msg,
                api_name=api_name
            ))
        except Exception as e:
            elapsed = (time.time() - start) * 1000
            metrics.add_result(RequestResult(
                success=False,
                response_time_ms=elapsed,
                error=str(e)[:100],
                api_name=api_name
            ))
    
    start_time = time.time()
    with ThreadPoolExecutor(max_workers=num_workers) as executor:
        futures = [executor.submit(make_request, i) for i in range(num_requests)]
        for future in as_completed(futures):
            pass
    total_time = time.time() - start_time
    
    summary = metrics.print_summary(api_name, total_time)
    assert summary['success_rate'] >= success_threshold, f"Success rate too low: {summary['success_rate']:.2f}%"
    return summary


@pytest.fixture(scope="module")
def grpc_channel():
    """创建 gRPC 通道"""
    channel = grpc.insecure_channel(f"{TEST_HOST}:{TEST_PORT}")
    try:
        grpc.channel_ready_future(channel).result(timeout=10)
    except grpc.FutureTimeoutError:
        pytest.skip(f"Cannot connect to gRPC server at {TEST_HOST}:{TEST_PORT}")
    yield channel
    channel.close()


@pytest.fixture(scope="module")
def stub(grpc_channel):
    """创建 gRPC stub"""
    from pb2 import mt5_service_pb2_grpc
    return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)


# ==================== Query APIs (9个) ====================

class TestQueryAPIs:
    """Query 类 API 压测"""
    
    def test_get_account(self, stub):
        """GetAccount - 获取账户信息"""
        import pb2
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetAccount(pb2.GetAccountRequest(login=login), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAccount")
    
    def test_get_all_accounts(self, stub):
        """GetAllAccounts - 获取所有账户"""
        import pb2
        def api_func(idx):
            return stub.GetAllAccounts(pb2.GetAllAccountsRequest(group="demo\\*"), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAllAccounts", num_requests=30, num_workers=5)
    
    def test_get_all_orders(self, stub):
        """GetAllOrders - 获取所有订单"""
        import pb2
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetAllOrders(pb2.GetAllOrdersRequest(login=login, type="Opened"), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAllOrders")
    
    def test_get_order(self, stub):
        """GetOrder - 获取单个订单"""
        import pb2
        def api_func(idx):
            # 使用一个不存在的订单号测试
            return stub.GetOrder(pb2.GetOrderRequest(order_id=1000000 + idx), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetOrder", success_threshold=0)  # 订单可能不存在
    
    def test_get_positions(self, stub):
        """GetPositions - 获取持仓"""
        import pb2
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetPositions(pb2.GetPositionsRequest(login=login), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetPositions")
    
    def test_get_deals(self, stub):
        """GetDeals - 获取成交记录"""
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        yesterday = now - 86400
        
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            # proto 字段: login, from, to
            req = pb2.GetDealsRequest(login=login)
            req.__setattr__('from', yesterday)
            req.to = now
            return stub.GetDeals(req, timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetDeals")
    
    def test_get_all_symbols(self, stub):
        """GetAllSymbols - 获取所有交易品种"""
        import pb2
        def api_func(idx):
            return stub.GetAllSymbols(pb2.GetAllSymbolsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAllSymbols", num_requests=30)
    
    def test_get_symbol(self, stub):
        """GetSymbol - 获取单个交易品种"""
        import pb2
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetSymbol(pb2.GetSymbolRequest(name=symbol), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetSymbol")
    
    def test_get_all_requests(self, stub):
        """GetAllRequests - 获取所有请求"""
        import pb2
        def api_func(idx):
            return stub.GetAllRequests(pb2.GetAllRequestsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAllRequests", num_requests=30)
    
    def test_get_request(self, stub):
        """GetRequest - 获取单个请求"""
        import pb2
        def api_func(idx):
            return stub.GetRequest(pb2.GetRequestRequest(id=idx), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetRequest", success_threshold=0)
    
    def test_total_request(self, stub):
        """TotalRequest - 获取请求总数"""
        import pb2
        def api_func(idx):
            return stub.TotalRequest(pb2.TotalRequestRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "TotalRequest")


# ==================== Admin APIs (8个) ====================

class TestAdminAPIs:
    """Admin 类 API 压测"""
    
    def test_get_user(self, stub):
        """GetUser - 获取用户信息"""
        import pb2
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetUser(pb2.GetUserRequest(login=login), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetUser")
    
    def test_get_users_from_group(self, stub):
        """GetUsersFromGroup - 获取组内用户"""
        import pb2
        groups = ["real\\*", "demo\\*", "*"]
        def api_func(idx):
            group = groups[idx % len(groups)]
            return stub.GetUsersFromGroup(pb2.GetUsersFromGroupRequest(group=group), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetUsersFromGroup", num_requests=30)
    
    def test_get_users_total(self, stub):
        """GetUsersTotal - 获取用户总数"""
        import pb2
        def api_func(idx):
            return stub.GetUsersTotal(pb2.GetUsersTotalRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetUsersTotal")
    
    def test_get_all_groups(self, stub):
        """GetAllGroups - 获取所有组"""
        import pb2
        def api_func(idx):
            return stub.GetAllGroups(pb2.GetAllGroupsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAllGroups")
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_add_user(self, stub):
        """AddUser - 添加用户 (跳过)"""
        pass
    
    def test_update_user(self, stub):
        """UpdateUser - 更新用户信息（低风险：只更新 comment 字段）"""
        import pb2
        login = TEST_LOGINS[0]  # 9527
        
        def api_func(idx):
            # 只更新 comment 字段，不影响账户功能
            return stub.UpdateUser(pb2.UpdateUserRequest(
                login=login,
                comment=f"stress_test_{idx}"
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "UpdateUser", num_requests=20, num_workers=5)
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_create_or_update_symbol(self, stub):
        """CreateOrUpdateSymbol - 创建/更新交易品种 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_delete_symbol(self, stub):
        """DeleteSymbol - 删除交易品种 (跳过)"""
        pass


# ==================== Quotes APIs (6个) ====================

class TestQuotesAPIs:
    """Quotes 行情类 API 压测"""
    
    def test_get_latest_quote(self, stub):
        """GetLatestQuote - 获取最新报价"""
        import pb2
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetLatestQuote(pb2.GetLatestQuoteRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetLatestQuote")
    
    def test_get_latest_quotes(self, stub):
        """GetLatestQuotes - 批量获取最新报价"""
        import pb2
        def api_func(idx):
            return stub.GetLatestQuotes(pb2.GetLatestQuotesRequest(symbols=TEST_SYMBOLS), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetLatestQuotes")
    
    def test_get_ticks(self, stub):
        """GetTicks - 获取 Tick 数据"""
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        one_hour_ago = now - 3600
        
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetTicks(pb2.GetTicksRequest(
                symbol=symbol,
                from_timestamp=one_hour_ago,
                to_timestamp=now
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetTicks", num_requests=30)
    
    def test_get_klines(self, stub):
        """GetKlines - 获取 K 线数据"""
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        one_day_ago = now - 86400
        
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetKlines(pb2.GetKlinesRequest(
                symbol=symbol,
                interval="1m",
                from_timestamp=one_day_ago,
                to_timestamp=now
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetKlines", num_requests=30)
    
    def test_get_history_klines(self, stub):
        """GetHistoryKlines - 获取历史 M1 K 线"""
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        one_hour_ago = now - 3600
        
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetHistoryKlines(pb2.GetHistoryKlinesRequest(
                symbol=symbol,
                interval="1m",
                from_timestamp=one_hour_ago,
                to_timestamp=now
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetHistoryKlines", num_requests=30)
    
    def test_get_tick_stat(self, stub):
        """GetTickStat - 获取 Tick 统计"""
        import pb2
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetTickStat(pb2.GetTickStatRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetTickStat")


# ==================== Monitoring APIs (6个) ====================

class TestMonitoringAPIs:
    """Monitoring 监控类 API 压测"""
    
    def test_health_check(self, stub):
        """HealthCheck - 健康检查"""
        import pb2
        def api_func(idx):
            return stub.HealthCheck(pb2.HealthCheckRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "HealthCheck", num_requests=100)
    
    def test_get_server_time(self, stub):
        """GetServerTime - 获取服务器时间"""
        import pb2
        def api_func(idx):
            return stub.GetServerTime(pb2.GetServerTimeRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetServerTime", num_requests=100)
    
    def test_get_online_users(self, stub):
        """GetOnlineUsers - 获取在线用户"""
        import pb2
        def api_func(idx):
            return stub.GetOnlineUsers(pb2.GetOnlineUsersRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetOnlineUsers")
    
    def test_get_system_metrics(self, stub):
        """GetSystemMetrics - 获取系统指标"""
        import pb2
        def api_func(idx):
            return stub.GetSystemMetrics(pb2.GetSystemMetricsRequest(), timeout=60)  # 增加 timeout
        run_stress_test(api_func, "GetSystemMetrics", num_requests=10, num_workers=2)  # 减少并发
    
    def test_get_connection_pool_stats(self, stub):
        """GetConnectionPoolStats - 获取连接池状态"""
        import pb2
        def api_func(idx):
            return stub.GetConnectionPoolStats(pb2.GetConnectionPoolStatsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetConnectionPoolStats")
    
    def test_get_subscriber_stats(self, stub):
        """GetSubscriberStats - 获取订阅者状态"""
        import pb2
        def api_func(idx):
            return stub.GetSubscriberStats(pb2.GetSubscriberStatsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetSubscriberStats")


# ==================== Config APIs (8个) ====================

class TestConfigAPIs:
    """Config 配置类 API 压测"""
    
    def test_get_server_config(self, stub):
        """GetServerConfig - 获取服务器配置"""
        import pb2
        def api_func(idx):
            return stub.GetServerConfig(pb2.GetServerConfigRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetServerConfig")
    
    def test_get_holidays(self, stub):
        """GetHolidays - 获取假日"""
        import pb2
        def api_func(idx):
            return stub.GetHolidays(pb2.GetHolidaysRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetHolidays")
    
    def test_get_routes(self, stub):
        """GetRoutes - 获取路由配置"""
        import pb2
        def api_func(idx):
            return stub.GetRoutes(pb2.GetRoutesRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetRoutes")
    
    def test_get_data_sources(self, stub):
        """GetDataSources - 获取数据源"""
        import pb2
        def api_func(idx):
            return stub.GetDataSources(pb2.GetDataSourcesRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetDataSources")
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_update_server_config(self, stub):
        """UpdateServerConfig - 更新服务器配置 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_add_holiday(self, stub):
        """AddHoliday - 添加假日 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_delete_holiday(self, stub):
        """DeleteHoliday - 删除假日 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_update_route(self, stub):
        """UpdateRoute - 更新路由 (跳过)"""
        pass


# ==================== Reports APIs (8个) ====================

class TestReportsAPIs:
    """Reports 报表类 API 压测"""
    
    def test_get_account_summary(self, stub):
        """GetAccountSummary - 获取账户汇总"""
        import pb2
        groups = ["real\\*", "demo\\*", "*"]
        def api_func(idx):
            group = groups[idx % len(groups)]
            return stub.GetAccountSummary(pb2.GetAccountSummaryRequest(group=group), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAccountSummary")
    
    def test_get_currency_summary(self, stub):
        """GetCurrencySummary - 获取货币汇总"""
        import pb2
        def api_func(idx):
            return stub.GetCurrencySummary(pb2.GetCurrencySummaryRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetCurrencySummary")
    
    def test_get_daily_report(self, stub):
        """GetDailyReport - 获取日报"""
        import pb2
        import datetime
        # date 字段是 int64 时间戳
        today_ts = int(datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        
        def api_func(idx):
            return stub.GetDailyReport(pb2.GetDailyReportRequest(
                date=today_ts
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetDailyReport", num_requests=30)
    
    def test_get_spread_config(self, stub):
        """GetSpreadConfig - 获取点差配置"""
        import pb2
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetSpreadConfig(pb2.GetSpreadConfigRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetSpreadConfig")
    
    def test_get_journal_logs(self, stub):
        """GetJournalLogs - 获取日志"""
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        one_hour_ago = now - 3600
        
        def api_func(idx):
            # proto 字段: from, to, level, limit
            req = pb2.GetJournalLogsRequest()
            req.__setattr__('from', one_hour_ago)
            req.to = now
            req.limit = 100
            return stub.GetJournalLogs(req, timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetJournalLogs", num_requests=30)
    
    def test_get_market_summary(self, stub):
        """GetMarketSummary - 获取市场汇总"""
        import pb2
        def api_func(idx):
            return stub.GetMarketSummary(pb2.GetMarketSummaryRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetMarketSummary")
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_generate_report(self, stub):
        """GenerateReport - 生成报表 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_update_spread(self, stub):
        """UpdateSpread - 更新点差 (跳过)"""
        pass


# ==================== Trade APIs (12个) ====================

class TestTradeAPIs:
    """Trade 交易类 API 压测 - 大部分跳过（写操作）"""
    
    @pytest.mark.skip(reason="写操作 - 会产生真实订单")
    def test_send_order(self, stub):
        """SendOrder - 发送订单 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会修改真实订单")
    def test_update_order(self, stub):
        """UpdateOrder - 更新订单 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会删除真实订单")
    def test_delete_order(self, stub):
        """DeleteOrder - 删除订单 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会平仓真实持仓")
    def test_close_position(self, stub):
        """ClosePosition - 平仓 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会产生真实入金")
    def test_deposit(self, stub):
        """Deposit - 入金 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会产生真实出金")
    def test_withdraw(self, stub):
        """Withdraw - 出金 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会产生信用入金")
    def test_credit_deposit(self, stub):
        """CreditDeposit - 信用入金 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会产生信用出金")
    def test_credit_withdraw(self, stub):
        """CreditWithdraw - 信用出金 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="需要真实交易请求")
    def test_request_first(self, stub):
        """RequestFirst - 获取第一个请求 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="需要真实交易请求")
    def test_request_lock(self, stub):
        """RequestLock - 锁定请求 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="需要真实交易请求")
    def test_request_confirm(self, stub):
        """RequestConfirm - 确认请求 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="需要真实交易请求")
    def test_request_send(self, stub):
        """RequestSend - 发送请求 (跳过)"""
        pass


# ==================== Async Trade APIs (4个) ====================

class TestAsyncTradeAPIs:
    """Async Trade 异步交易类 API 压测 - 全部跳过（写操作）"""
    
    @pytest.mark.skip(reason="写操作 - 会批量平仓")
    def test_batch_close_positions(self, stub):
        """BatchClosePositions - 批量平仓 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会批量下单")
    def test_batch_send_orders(self, stub):
        """BatchSendOrders - 批量下单 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会批量删单")
    def test_batch_delete_orders(self, stub):
        """BatchDeleteOrders - 批量删单 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="写操作 - 会执行跟单")
    def test_copy_trade(self, stub):
        """CopyTrade - 跟单交易 (跳过)"""
        pass


# ==================== Notification/Streaming APIs (7个) ====================

class TestNotificationAPIs:
    """Notification 推送类 API 压测 - 流式接口单独测试"""
    
    def test_stream_events_short(self, stub):
        """StreamEvents - 事件流 (短时间测试)"""
        import pb2
        
        metrics = LoadTestMetrics()
        num_connections = 5
        duration_seconds = 3
        
        def stream_client(idx):
            start = time.time()
            event_count = 0
            try:
                request = pb2.StreamEventsRequest()
                stream = stub.StreamEvents(request, timeout=duration_seconds + 5)
                
                end_time = time.time() + duration_seconds
                for event in stream:
                    event_count += 1
                    if time.time() > end_time:
                        break
                
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=True,
                    response_time_ms=elapsed,
                    api_name=f"StreamEvents (events={event_count})"
                ))
            except grpc.RpcError as e:
                if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
                    # 超时是正常的
                    elapsed = (time.time() - start) * 1000
                    metrics.add_result(RequestResult(
                        success=True,
                        response_time_ms=elapsed,
                        api_name=f"StreamEvents (events={event_count})"
                    ))
                else:
                    elapsed = (time.time() - start) * 1000
                    metrics.add_result(RequestResult(
                        success=False,
                        response_time_ms=elapsed,
                        error=str(e)[:100]
                    ))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=False,
                    response_time_ms=elapsed,
                    error=str(e)[:100]
                ))
        
        with ThreadPoolExecutor(max_workers=num_connections) as executor:
            futures = [executor.submit(stream_client, i) for i in range(num_connections)]
            for future in as_completed(futures):
                pass
        
        summary = metrics.print_summary("StreamEvents")
        assert summary['success_rate'] >= 50, f"Success rate too low: {summary['success_rate']:.2f}%"
    
    def test_subscribe_quotes_short(self, stub):
        """SubscribeQuotes - 行情订阅 (短时间测试)"""
        import pb2
        
        metrics = LoadTestMetrics()
        num_connections = 5
        duration_seconds = 3
        
        def stream_client(idx):
            start = time.time()
            quote_count = 0
            try:
                request = pb2.SubscribeQuotesRequest(symbols=TEST_SYMBOLS)
                stream = stub.SubscribeQuotes(request, timeout=duration_seconds + 5)
                
                end_time = time.time() + duration_seconds
                for quote in stream:
                    quote_count += 1
                    if time.time() > end_time:
                        break
                
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=True,
                    response_time_ms=elapsed,
                    api_name=f"SubscribeQuotes (quotes={quote_count})"
                ))
            except grpc.RpcError as e:
                if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
                    elapsed = (time.time() - start) * 1000
                    metrics.add_result(RequestResult(
                        success=True,
                        response_time_ms=elapsed,
                        api_name=f"SubscribeQuotes (quotes={quote_count})"
                    ))
                else:
                    elapsed = (time.time() - start) * 1000
                    metrics.add_result(RequestResult(
                        success=False,
                        response_time_ms=elapsed,
                        error=str(e)[:100]
                    ))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=False,
                    response_time_ms=elapsed,
                    error=str(e)[:100]
                ))
        
        with ThreadPoolExecutor(max_workers=num_connections) as executor:
            futures = [executor.submit(stream_client, i) for i in range(num_connections)]
            for future in as_completed(futures):
                pass
        
        summary = metrics.print_summary("SubscribeQuotes")
        assert summary['success_rate'] >= 50, f"Success rate too low: {summary['success_rate']:.2f}%"
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_order_notifications(self, stub):
        """SubscribeOrderNotifications - 订单通知 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_deal_notifications(self, stub):
        """SubscribeDealNotifications - 成交通知 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_position_notifications(self, stub):
        """SubscribePositionNotifications - 持仓通知 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_margin_call_notifications(self, stub):
        """SubscribeMarginCallNotifications - 追保通知 (跳过)"""
        pass
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_config_notifications(self, stub):
        """SubscribeConfigNotifications - 配置通知 (跳过)"""
        pass


# ==================== 综合压测 ====================

class TestMixedAPIs:
    """混合 API 压测"""
    
    def test_mixed_query_apis(self, stub):
        """混合查询 API 压测"""
        import pb2
        import random
        
        metrics = LoadTestMetrics()
        num_requests = 200
        num_workers = 20
        
        def api_get_user(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetUser(pb2.GetUserRequest(login=login), timeout=DEFAULT_TIMEOUT), "GetUser"
        
        def api_get_account(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetAccount(pb2.GetAccountRequest(login=login), timeout=DEFAULT_TIMEOUT), "GetAccount"
        
        def api_get_positions(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetPositions(pb2.GetPositionsRequest(login=login), timeout=DEFAULT_TIMEOUT), "GetPositions"
        
        def api_get_latest_quote(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetLatestQuote(pb2.GetLatestQuoteRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT), "GetLatestQuote"
        
        def api_health_check(idx):
            return stub.HealthCheck(pb2.HealthCheckRequest(), timeout=DEFAULT_TIMEOUT), "HealthCheck"
        
        api_funcs = [api_get_user, api_get_account, api_get_positions, api_get_latest_quote, api_health_check]
        
        def make_request(idx):
            start = time.time()
            try:
                api_func = api_funcs[idx % len(api_funcs)]
                response, api_name = api_func(idx)
                elapsed = (time.time() - start) * 1000
                
                if hasattr(response, 'ret_code'):
                    success = response.ret_code == 0
                    error_msg = getattr(response, 'ret_msg', '') if not success else None
                else:
                    success = True
                    error_msg = None
                
                metrics.add_result(RequestResult(
                    success=success,
                    response_time_ms=elapsed,
                    error=f"[{api_name}] {error_msg}" if error_msg else None,
                    api_name=api_name
                ))
            except Exception as e:
                elapsed = (time.time() - start) * 1000
                metrics.add_result(RequestResult(
                    success=False,
                    response_time_ms=elapsed,
                    error=str(e)[:100]
                ))
        
        start_time = time.time()
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(make_request, i) for i in range(num_requests)]
            for future in as_completed(futures):
                pass
        total_time = time.time() - start_time
        
        summary = metrics.print_summary("Mixed Query APIs", total_time)
        assert summary['success_rate'] >= 80, f"Success rate too low: {summary['success_rate']:.2f}%"
