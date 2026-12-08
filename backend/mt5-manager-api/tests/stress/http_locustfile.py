# -*- coding: utf-8 -*-
"""Locust 压力测试配置 - HTTP REST API

对 MT5 Manager HTTP REST API (server/http_routers/*.py) 进行压力测试:
- 覆盖 admin / monitoring / config / quotes / trade / reports / query 全部 54 个 HTTP 端点
- 与 tests/stress/locustfile.py (gRPC) 在同一 Locust 进程内并行运行

运行方式:
    uv run locust -f tests/stress/locustfile.py,tests/stress/http_locustfile.py \
           --users 50 --spawn-rate 10 --run-time 3m --headless

注意:
    本文件使用 Locust 原生 HttpUser，每个 User 类显式设置 host="http://127.0.0.1:9001"，
    不依赖全局 --host（该参数在联合运行时会被设为 gRPC 目标，无 scheme）。
    gevent.monkey.patch_all() 已由同进程加载的 locustfile.py 在导入时执行，此处不重复调用。
"""
import os
import random
import time

from locust import HttpUser, task, between

import pytest
pytestmark = [pytest.mark.stress]

# 必须是 dev MT5 上真实存在的账户 (demo\TEST\COPY\DEV\USD 组)
TEST_LOGIN = int(os.environ.get("TEST_LOGIN", "90994021"))
# 压测专用账户 (comment "stress_test_19")
STRESS_LOGIN = int(os.environ.get("STRESS_LOGIN", "9527"))

ORDER_SYMBOL = os.environ.get("ORDER_SYMBOL", "BTCUSD")  # 7x24 交易，周末也能开平仓
SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD", "ETHUSD"]

HOST = os.environ.get("STRESS_HTTP_HOST", "http://127.0.0.1:9001")

# AddUser 新账户 login 段：与 gRPC locustfile.py (99600000-99699999) 不重叠
NEW_USER_LOGIN_START = 99700000
NEW_USER_LOGIN_END = 99799999


def _random_symbol():
    return random.choice(SYMBOLS)


class QueryHttpUser(HttpUser):
    """查询用户 - 纯只读 GET 请求，高频"""

    host = HOST
    wait_time = between(0.1, 0.5)
    weight = 8

    @task(10)
    def get_user(self):
        self.client.get(f"/api/v1/query/users/{TEST_LOGIN}", name="/query/users/[login]")

    @task(3)
    def get_users_total(self):
        self.client.get("/api/v1/query/users/total")

    @task(2)
    def get_users_from_group(self):
        self.client.get(
            "/api/v1/query/users?group=managers%5Cadministrators&limit=5",
            name="/query/users?group=...",
        )

    @task(10)
    def get_account(self):
        self.client.get(f"/api/v1/query/accounts/{TEST_LOGIN}", name="/query/accounts/[login]")

    @task(3)
    def get_all_accounts(self):
        self.client.get("/api/v1/query/accounts?limit=5", name="/query/accounts?limit=5")

    @task(6)
    def get_positions(self):
        self.client.get(f"/api/v1/query/positions/{TEST_LOGIN}", name="/query/positions/[login]")

    @task(3)
    def get_deals(self):
        self.client.get(
            f"/api/v1/query/deals/{TEST_LOGIN}?from=0&to=9999999999",
            name="/query/deals/[login]?from&to",
        )

    @task(4)
    def get_all_orders(self):
        self.client.get(f"/api/v1/query/orders/{TEST_LOGIN}", name="/query/orders/[login]")

    @task(1)
    def get_order_single(self):
        self.client.get("/api/v1/query/orders/single/0", name="/query/orders/single/[id]")

    @task(1)
    def get_history_orders(self):
        self.client.get(
            f"/api/v1/query/orders/history?login={TEST_LOGIN}&tickets=99999999",
            name="/query/orders/history?...",
        )

    @task(1)
    def get_all_symbols(self):
        """真实调用频率远低于 GetUser/GetAccount，压测权重相应调低"""
        self.client.get("/api/v1/query/symbols")

    @task(1)
    def get_symbol(self):
        """真实调用频率远低于 GetUser/GetAccount，压测权重相应调低"""
        symbol = _random_symbol()
        self.client.get(f"/api/v1/query/symbols/{symbol}", name="/query/symbols/[symbol]")

    @task(1)
    def get_all_groups(self):
        self.client.get("/api/v1/query/groups")

    @task(1)
    def get_all_requests(self):
        self.client.get("/api/v1/query/requests")

    @task(1)
    def total_request(self):
        self.client.get("/api/v1/query/requests/total")

    @task(1)
    def get_request(self):
        self.client.get("/api/v1/query/requests/0", name="/query/requests/[id]")


class QuotesHttpUser(HttpUser):
    """行情用户 - K 线 / Tick / 最新报价查询"""

    host = HOST
    wait_time = between(0.05, 0.2)
    weight = 5

    @task(3)
    def get_klines(self):
        """真实调用频率远低于 latest 类接口，压测权重相应调低"""
        symbol = _random_symbol()
        self.client.get(
            f"/api/v1/quotes/klines?symbol={symbol}&interval=M1&limit=5",
            name="/quotes/klines",
        )

    @task(1)
    def get_history_klines(self):
        """低频操作，压测权重相应调低"""
        self.client.get(
            "/api/v1/quotes/klines/history?symbol=EURUSD&interval=1m"
            "&from_timestamp=1700000000&to_timestamp=1700003600",
            name="/quotes/klines/history",
        )

    @task(5)
    def get_ticks(self):
        symbol = _random_symbol()
        self.client.get(f"/api/v1/quotes/ticks?symbol={symbol}&limit=5", name="/quotes/ticks")

    @task(10)
    def get_latest(self):
        symbol = _random_symbol()
        self.client.get(f"/api/v1/quotes/latest?symbol={symbol}", name="/quotes/latest")

    @task(4)
    def get_latest_batch(self):
        self.client.get(
            "/api/v1/quotes/latest-batch?symbols=EURUSD,GBPUSD",
            name="/quotes/latest-batch",
        )

    @task(3)
    def get_tick_stat(self):
        symbol = _random_symbol()
        self.client.get(f"/api/v1/quotes/tick-stat?symbol={symbol}", name="/quotes/tick-stat")


class MonitoringHttpUser(HttpUser):
    """监控用户 - 系统健康 / 指标查询"""

    host = HOST
    wait_time = between(2.0, 5.0)
    weight = 1

    @task(5)
    def health(self):
        self.client.get("/api/v1/monitoring/health")

    @task(3)
    def server_time(self):
        self.client.get("/api/v1/monitoring/server-time")

    @task(2)
    def pool_stats(self):
        self.client.get("/api/v1/monitoring/pool-stats")

    @task(2)
    def system_metrics(self):
        self.client.get("/api/v1/monitoring/system-metrics")

    @task(2)
    def online_users(self):
        self.client.get("/api/v1/monitoring/online-users")

    @task(2)
    def subscriber_stats(self):
        self.client.get("/api/v1/monitoring/subscriber-stats")


class ConfigHttpUser(HttpUser):
    """配置用户 - 读多写少，写操作作用于共享 dev 配置，低频"""

    host = HOST
    wait_time = between(3.0, 10.0)
    weight = 1

    @task(3)
    def get_server_config(self):
        self.client.get("/api/v1/config/server-config")

    @task(2)
    def get_holidays(self):
        self.client.get("/api/v1/config/holidays")

    @task(2)
    def get_routes(self):
        self.client.get("/api/v1/config/routes")

    @task(2)
    def get_data_sources(self):
        self.client.get("/api/v1/config/data-sources")

    @task(1)
    def update_server_config(self):
        # 与 test_all_http.py 完全一致的请求体（已验证对 dev 共享配置安全）
        self.client.put(
            "/api/v1/config/server-config",
            json={"config_json": "{}"},
        )

    @task(1)
    def add_then_delete_holiday(self):
        # SDK 目前不支持真正创建假期，预期返回结构化业务错误（PROBE），非 HTTP 层失败
        name = f"__stress_holiday_{random.randint(0, 999999)}__"
        with self.client.post(
            "/api/v1/config/holidays",
            json={"name": name, "start_date": "1999-01-01", "end_date": "1999-01-01"},
            name="/config/holidays [create]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

        with self.client.delete(
            "/api/v1/config/holidays/0",
            name="/config/holidays/[id] [delete]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def update_route(self):
        self.client.put(
            "/api/v1/config/routes",
            json={"route_id": "", "enabled": True},
        )


class ReportsHttpUser(HttpUser):
    """报表用户 - 聚合类只读查询，低频"""

    host = HOST
    wait_time = between(5.0, 15.0)
    weight = 1

    @task(3)
    def account_summary(self):
        self.client.get("/api/v1/reports/account-summary")

    @task(2)
    def market_summary(self):
        self.client.get("/api/v1/reports/market-summary")

    @task(2)
    def currency_summary(self):
        self.client.get("/api/v1/reports/currency-summary")

    @task(2)
    def daily_report(self):
        self.client.get("/api/v1/reports/daily-report")

    @task(1)
    def journal_logs(self):
        self.client.get("/api/v1/reports/journal-logs?limit=5")

    @task(1)
    def generate_report(self):
        self.client.post(
            "/api/v1/reports/generate",
            json={
                "report_type": "profit_loss",
                "login": TEST_LOGIN,
                "from": 1700000000,
                "to": 1700003600,
            },
        )


class TradeHttpUser(HttpUser):
    """交易用户 - 真实下单/平仓 + 交易队列探活，低频高风险操作"""

    host = HOST
    wait_time = between(1.0, 3.0)
    weight = 2

    @task(3)
    def deposit(self):
        self.client.post(
            "/api/v1/balance/deposit",
            json={"login": TEST_LOGIN, "amount": 0.01, "comment": "http_stress_test"},
        )

    @task(2)
    def withdraw(self):
        self.client.post(
            "/api/v1/balance/withdraw",
            json={"login": TEST_LOGIN, "amount": 0.01, "comment": "http_stress_test"},
        )

    @task(1)
    def credit_deposit(self):
        self.client.post(
            "/api/v1/balance/credit-deposit",
            json={"login": TEST_LOGIN, "amount": 0.01, "comment": "http_stress_test"},
        )

    @task(1)
    def credit_withdraw(self):
        self.client.post(
            "/api/v1/balance/credit-withdraw",
            json={"login": TEST_LOGIN, "amount": 0.01, "comment": "http_stress_test"},
        )

    @task(2)
    def open_then_close_position(self):
        """市价开仓 -> 查询持仓 -> 平仓，与 test_all_http.py 的真实下单生命周期一致"""
        # 保证金充值，确保有足够余量开仓
        self.client.post(
            "/api/v1/balance/deposit",
            json={"login": TEST_LOGIN, "amount": 1000, "comment": "margin funding"},
            name="/balance/deposit [margin funding]",
        )

        self.client.post(
            "/api/v1/trade/orders",
            json={
                "login": TEST_LOGIN,
                "symbol": ORDER_SYMBOL,
                "volume": 0.01,
                "type": "buy",
                "comment": "http_stress_test",
            },
            name="/trade/orders [open]",
        )

        time.sleep(1)

        resp = self.client.get(
            f"/api/v1/query/positions/{TEST_LOGIN}",
            name="/query/positions/[login] [pre-close lookup]",
        )
        try:
            data = resp.json()
        except Exception:
            data = {}
        plist = data.get("data") or (data.get("result") or {}).get("data") or []
        pids = [
            int(p.get("expert_position_id") or p.get("position") or 0)
            for p in plist
            if p.get("symbol") == ORDER_SYMBOL
        ]
        for pid in pids:
            self.client.post(
                f"/api/v1/trade/positions/{pid}/close",
                json={"login": TEST_LOGIN, "volume": 0.01},
                name="/trade/positions/[position]/close",
            )

    @task(1)
    def update_order_probe(self):
        # 无效订单 ID，预期结构化业务错误
        with self.client.put(
            "/api/v1/trade/orders/0",
            json={"login": TEST_LOGIN, "sl": 0.0, "tp": 0.0},
            name="/trade/orders/[id] [update probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def delete_order_probe(self):
        with self.client.delete(
            "/api/v1/trade/orders/0",
            name="/trade/orders/[id] [delete probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def batch_close_positions_probe(self):
        with self.client.post(
            "/api/v1/trade-async/positions/batch-close",
            json={"positions": []},
            name="/trade-async/positions/batch-close [empty probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def copy_trade_probe(self):
        with self.client.post(
            "/api/v1/trade-async/copy-trade",
            json={
                "master_login": TEST_LOGIN,
                "follower_logins": [TEST_LOGIN],
                "volume_multiplier": 1.0,
                "direction": "same",
                "master_position": 99999999,
            },
            name="/trade-async/copy-trade [invalid probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def batch_send_orders_probe(self):
        with self.client.post(
            "/api/v1/trade-async/orders/batch",
            json={"orders": []},
            name="/trade-async/orders/batch [empty probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def requests_first_probe(self):
        with self.client.get(
            "/api/v1/trade/requests/first",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def request_lock_probe(self):
        with self.client.post(
            "/api/v1/trade/requests/1/lock",
            name="/trade/requests/[id]/lock [invalid probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def request_confirm_probe(self):
        with self.client.post(
            "/api/v1/trade/requests/1/confirm",
            json={},
            name="/trade/requests/[id]/confirm [invalid probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def request_send_probe(self):
        with self.client.post(
            "/api/v1/trade/requests/send",
            json={
                "login": TEST_LOGIN,
                "symbol": "NOSUCHSYM",
                "type": "buy",
                "volume": 0.01,
            },
            name="/trade/requests/send [invalid symbol probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()


class AdminHttpUser(HttpUser):
    """管理员用户 - 账户/品种/点差管理，最低频、最高风险"""

    host = HOST
    wait_time = between(5.0, 15.0)
    weight = 1

    @task(3)
    def get_spread_config(self):
        symbol = _random_symbol()
        self.client.get(f"/api/v1/admin/spread-config?symbol={symbol}", name="/admin/spread-config")

    @task(1)
    def add_user(self):
        """AddUser 会创建一个真实永久账户，无删除接口，故权重最低、间隔最长"""
        new_login = random.randint(NEW_USER_LOGIN_START, NEW_USER_LOGIN_END)
        self.client.post(
            "/api/v1/admin/users",
            json={
                "login": new_login,
                "group": "demo\\TEST\\COPY\\DEV\\USD",
                "leverage": 100,
                "name": "HttpStressTest",
                "master_password": "Test@12345678",
                "investor_password": "Invest@12345678",
            },
            name="/admin/users [create]",
        )

    @task(2)
    def update_user(self):
        self.client.put(
            f"/api/v1/admin/users/{TEST_LOGIN}",
            json={"comment": "http_stress_test"},
            name="/admin/users/[login] [update]",
        )

    @task(1)
    def add_then_delete_symbol(self):
        symbol = f"HSTRESS{random.randint(0, 999999)}"
        self.client.post(
            "/api/v1/admin/symbols",
            json={
                "symbol": symbol,
                "description": "HTTP Stress Test",
                "currency_base": "USD",
                "currency_profit": "USD",
                "currency_margin": "USD",
                "digits": 2,
                "point": 0.01,
                "contract_size": 1.0,
                "volume_min": 0.01,
                "volume_max": 100.0,
                "volume_step": 0.01,
            },
            name="/admin/symbols [create]",
        )
        self.client.delete(
            f"/api/v1/admin/symbols/{symbol}",
            name="/admin/symbols/[symbol] [delete]",
        )

    @task(1)
    def update_spread_probe(self):
        # 无效品种，预期结构化业务错误
        with self.client.put(
            "/api/v1/admin/spread",
            json={"symbol": "__NONEXISTENT_SYMBOL__", "spread": 100},
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()
