# -*- coding: utf-8 -*-
import pytest
import time
import threading
import statistics
import grpc
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import List, Dict, Any, Callable

pytestmark = [pytest.mark.stress]

TEST_HOST = os.environ.get('MT5_HOST', '127.0.0.1')
TEST_PORT = os.environ.get('MT5_PORT', '9001')
TEST_LOGINS = [9527]
TEST_SYMBOLS = ['EURUSD', 'GBPUSD', 'USDJPY', 'XAUUSD']
DEFAULT_TIMEOUT = 30
DEFAULT_REQUESTS = 200
DEFAULT_WORKERS = 50


@dataclass
class RequestResult:
    success: bool
    response_time_ms: float
    error: str = None
    api_name: str = ""


class LoadTestMetrics:
    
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
    metrics = LoadTestMetrics()
    
    def make_request(idx):
        start = time.time()
        try:
            response = api_func(idx)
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
    channel = grpc.insecure_channel(f"{TEST_HOST}:{TEST_PORT}")
    try:
        grpc.channel_ready_future(channel).result(timeout=10)
    except grpc.FutureTimeoutError:
        pytest.skip(f"Cannot connect to gRPC server at {TEST_HOST}:{TEST_PORT}")
    yield channel
    channel.close()


@pytest.fixture(scope="module")
def stub(grpc_channel):
    from pb2 import mt5_service_pb2_grpc
    return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)


class TestQueryAPIs:
    
    def test_get_account(self, stub):
        import pb2
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetAccount(pb2.GetAccountRequest(login=login), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAccount")
    
    def test_get_accounts(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetAccounts(pb2.GetAccountsRequest(group="demo\\*"), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAccounts", num_requests=30, num_workers=5)
    
    def test_get_open_orders(self, stub):
        import pb2
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetOpenOrders(pb2.GetOpenOrdersRequest(login=login), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetOpenOrders")
    
    def test_get_order(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetOrder(pb2.GetOrderRequest(order_ticket=1000000 + idx), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetOrder", success_threshold=0)
    
    def test_get_positions(self, stub):
        import pb2
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetPositions(pb2.GetPositionsRequest(login=login), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetPositions")
    
    def test_get_deals(self, stub):
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        yesterday = now - 86400
        
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            req = pb2.GetDealsRequest(login=login, from_time=yesterday, to_time=now)
            return stub.GetDeals(req, timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetDeals")
    
    def test_get_all_symbols(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetAllSymbols(pb2.GetAllSymbolsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAllSymbols", num_requests=30)
    
    def test_get_symbol(self, stub):
        import pb2
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetSymbol(pb2.GetSymbolRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetSymbol")
    
    def test_get_dealer_requests(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetDealerRequests(pb2.GetDealerRequestsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetDealerRequests", num_requests=30)
    
    def test_get_dealer_request(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetDealerRequest(pb2.GetDealerRequestRequest(request_id=idx), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetDealerRequest", success_threshold=0)
    
    def test_get_dealer_requests_total(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetDealerRequestsTotal(pb2.GetDealerRequestsTotalRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetDealerRequestsTotal")


class TestAdminAPIs:
    
    def test_get_user(self, stub):
        import pb2
        def api_func(idx):
            login = TEST_LOGINS[idx % len(TEST_LOGINS)]
            return stub.GetUser(pb2.GetUserRequest(login=login), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetUser")
    
    def test_get_users_by_group(self, stub):
        import pb2
        groups = ["real\\*", "demo\\*", "*"]
        def api_func(idx):
            group = groups[idx % len(groups)]
            return stub.GetUsersByGroup(pb2.GetUsersByGroupRequest(group=group), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetUsersByGroup", num_requests=30)
    
    def test_get_users_total(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetUsersTotal(pb2.GetUsersTotalRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetUsersTotal")
    
    def test_get_all_groups(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetAllGroups(pb2.GetAllGroupsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAllGroups")
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_add_user(self, stub):
        pass
    
    def test_update_user(self, stub):
        import pb2
        login = TEST_LOGINS[0]
        
        def api_func(idx):
            return stub.UpdateUser(pb2.UpdateUserRequest(
                login=login,
                comment=f"stress_test_{idx}"
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "UpdateUser", num_requests=20, num_workers=5)
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_upsert_symbol(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_delete_symbol(self, stub):
        pass


class TestQuotesAPIs:
    
    def test_get_latest_quote(self, stub):
        import pb2
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetLatestQuote(pb2.GetLatestQuoteRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetLatestQuote")
    
    def test_get_latest_quotes(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetLatestQuotes(pb2.GetLatestQuotesRequest(symbols=TEST_SYMBOLS), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetLatestQuotes")
    
    def test_get_ticks(self, stub):
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        one_hour_ago = now - 3600
        
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetTicks(pb2.GetTicksRequest(
                symbol=symbol,
                from_time=one_hour_ago,
                to_time=now
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetTicks", num_requests=30)
    
    def test_get_chart_bars(self, stub):
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        one_day_ago = now - 86400
        
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetChartBars(pb2.GetChartBarsRequest(
                symbol=symbol,
                timeframe="1m",
                from_time=one_day_ago,
                to_time=now
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetChartBars", num_requests=30)
    
    def test_get_history_bars(self, stub):
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        one_hour_ago = now - 3600
        
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetHistoryBars(pb2.GetHistoryBarsRequest(
                symbol=symbol,
                timeframe="1m",
                from_time=one_hour_ago,
                to_time=now
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetHistoryBars", num_requests=30)
    
    def test_get_tick_stat(self, stub):
        import pb2
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetTickStat(pb2.GetTickStatRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetTickStat")


class TestMonitoringAPIs:
    
    def test_health_check(self, stub):
        import pb2
        def api_func(idx):
            return stub.HealthCheck(pb2.HealthCheckRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "HealthCheck", num_requests=100)
    
    def test_get_server_time(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetServerTime(pb2.GetServerTimeRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetServerTime", num_requests=100)
    
    def test_get_online_users(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetOnlineUsers(pb2.GetOnlineUsersRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetOnlineUsers")
    
    def test_get_system_metrics(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetSystemMetrics(pb2.GetSystemMetricsRequest(), timeout=60)
        run_stress_test(api_func, "GetSystemMetrics", num_requests=10, num_workers=2)
    
    def test_get_connection_pool_stats(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetConnectionPoolStats(pb2.GetConnectionPoolStatsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetConnectionPoolStats")
    
    def test_get_subscriber_stats(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetSubscriberStats(pb2.GetSubscriberStatsRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetSubscriberStats")


class TestConfigAPIs:
    
    def test_get_server_config(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetServerConfig(pb2.GetServerConfigRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetServerConfig")
    
    def test_get_holidays(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetHolidays(pb2.GetHolidaysRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetHolidays")
    
    def test_get_routes(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetRoutes(pb2.GetRoutesRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetRoutes")
    
    def test_get_feeders(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetFeeders(pb2.GetFeedersRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetFeeders")
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_update_server_config(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_add_holiday(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_delete_holiday(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_update_route(self, stub):
        pass


class TestReportsAPIs:
    
    def test_get_account_summary(self, stub):
        import pb2
        groups = ["real\\*", "demo\\*", "*"]
        def api_func(idx):
            group = groups[idx % len(groups)]
            return stub.GetAccountSummary(pb2.GetAccountSummaryRequest(group=group), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetAccountSummary")
    
    def test_get_currency_summary(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetCurrencySummary(pb2.GetCurrencySummaryRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetCurrencySummary")
    
    def test_get_daily_report(self, stub):
        import pb2
        import datetime
        today_ts = int(datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        
        def api_func(idx):
            return stub.GetDailyReport(pb2.GetDailyReportRequest(
                date=today_ts
            ), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetDailyReport", num_requests=30)
    
    def test_get_spread_config(self, stub):
        import pb2
        def api_func(idx):
            symbol = TEST_SYMBOLS[idx % len(TEST_SYMBOLS)]
            return stub.GetSpreadConfig(pb2.GetSpreadConfigRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetSpreadConfig")
    
    def test_get_journal_logs(self, stub):
        import pb2
        import datetime
        now = int(datetime.datetime.now().timestamp())
        one_hour_ago = now - 3600
        
        def api_func(idx):
            req = pb2.GetJournalLogsRequest(from_time=one_hour_ago, to_time=now, limit=100)
            return stub.GetJournalLogs(req, timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetJournalLogs", num_requests=30)
    
    def test_get_market_summary(self, stub):
        import pb2
        def api_func(idx):
            return stub.GetMarketSummary(pb2.GetMarketSummaryRequest(), timeout=DEFAULT_TIMEOUT)
        run_stress_test(api_func, "GetMarketSummary")
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_generate_report(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 需要特殊测试环境")
    def test_update_spread(self, stub):
        pass


class TestTradeAPIs:
    
    @pytest.mark.skip(reason="写操作 - 会产生真实订单")
    def test_send_order(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会修改真实挂单")
    def test_modify_order(self, stub):
        pass

    @pytest.mark.skip(reason="写操作 - 会修改真实持仓")
    def test_modify_position(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会撤销真实挂单")
    def test_cancel_order(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会平仓真实持仓")
    def test_close_position(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会产生真实入金")
    def test_deposit(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会产生真实出金")
    def test_withdraw(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会产生信用入金")
    def test_credit_deposit(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会产生信用出金")
    def test_credit_withdraw(self, stub):
        pass
    
    @pytest.mark.skip(reason="需要真实交易请求")
    def test_dealer_get_request(self, stub):
        pass
    
    @pytest.mark.skip(reason="需要真实交易请求")
    def test_dealer_lock_request(self, stub):
        pass
    
    @pytest.mark.skip(reason="需要真实交易请求")
    def test_dealer_answer_request(self, stub):
        pass


class TestBatchTradeAPIs:
    
    @pytest.mark.skip(reason="写操作 - 会批量平仓")
    def test_batch_close_positions(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会批量下单")
    def test_batch_send_orders(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会批量撤单")
    def test_batch_cancel_orders(self, stub):
        pass
    
    @pytest.mark.skip(reason="写操作 - 会执行跟单")
    def test_copy_trade(self, stub):
        pass


class TestNotificationAPIs:
    
    def test_stream_events_short(self, stub):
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
        pass
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_deal_notifications(self, stub):
        pass
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_position_notifications(self, stub):
        pass
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_margin_call_notifications(self, stub):
        pass
    
    @pytest.mark.skip(reason="流式接口 - 需要长时间运行")
    def test_subscribe_user_notifications(self, stub):
        pass


class TestMixedAPIs:
    
    def test_mixed_query_apis(self, stub):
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
