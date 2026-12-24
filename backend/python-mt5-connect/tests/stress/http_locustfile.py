# -*- coding: utf-8 -*-
import os
import random
import time

from locust import HttpUser, task, between

import pytest
pytestmark = [pytest.mark.stress]

TEST_LOGIN = int(os.environ.get("TEST_LOGIN", "90994021"))
STRESS_LOGIN = int(os.environ.get("STRESS_LOGIN", "9527"))

ORDER_SYMBOL = os.environ.get("ORDER_SYMBOL", "BTCUSD")
SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD", "ETHUSD"]

HOST = os.environ.get("STRESS_HTTP_HOST", "http://127.0.0.1:9001")

NEW_USER_LOGIN_START = 99700000
NEW_USER_LOGIN_END = 99799999


def _random_symbol():
    return random.choice(SYMBOLS)


class QueryHttpUser(HttpUser):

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
    def get_users_by_group(self):
        self.client.get(
            "/api/v1/query/users?group=managers%5Cadministrators&limit=5",
            name="/query/users?group=...",
        )

    @task(10)
    def get_account(self):
        self.client.get(f"/api/v1/query/accounts/{TEST_LOGIN}", name="/query/accounts/[login]")

    @task(3)
    def get_accounts(self):
        self.client.get("/api/v1/query/accounts?limit=5", name="/query/accounts?limit=5")

    @task(6)
    def get_positions(self):
        self.client.get(f"/api/v1/query/positions/{TEST_LOGIN}", name="/query/positions/[login]")

    @task(3)
    def get_deals(self):
        self.client.get(
            f"/api/v1/query/deals/{TEST_LOGIN}?from_time=0&to_time=9999999999",
            name="/query/deals/[login]?from_time&to_time",
        )

    @task(4)
    def get_open_orders(self):
        self.client.get(f"/api/v1/query/open-orders/{TEST_LOGIN}", name="/query/open-orders/[login]")

    @task(1)
    def get_order_single(self):
        self.client.get("/api/v1/query/orders/0", name="/query/orders/[order_ticket]")

    @task(1)
    def get_history_orders(self):
        self.client.get(
            f"/api/v1/query/history-orders?order_tickets=99999999",
            name="/query/history-orders?order_tickets=...",
        )

    @task(1)
    def get_all_symbols(self):
        self.client.get("/api/v1/query/symbols")

    @task(1)
    def get_symbol(self):
        symbol = _random_symbol()
        self.client.get(f"/api/v1/query/symbols/{symbol}", name="/query/symbols/[symbol]")

    @task(1)
    def get_all_groups(self):
        self.client.get("/api/v1/query/groups")

    @task(1)
    def get_dealer_requests(self):
        self.client.get("/api/v1/query/dealer-requests")

    @task(1)
    def get_dealer_requests_total(self):
        self.client.get("/api/v1/query/dealer-requests/total")

    @task(1)
    def get_dealer_request(self):
        self.client.get("/api/v1/query/dealer-requests/0", name="/query/dealer-requests/[request_id]")


class QuotesHttpUser(HttpUser):

    host = HOST
    wait_time = between(0.05, 0.2)
    weight = 5

    @task(3)
    def get_chart_bars(self):
        symbol = _random_symbol()
        self.client.get(
            f"/api/v1/quotes/bars?symbol={symbol}&timeframe=M1&limit=5",
            name="/quotes/bars",
        )

    @task(1)
    def get_history_bars(self):
        self.client.get(
            "/api/v1/quotes/bars/history?symbol=EURUSD&timeframe=1m"
            "&from_time=1700000000&to_time=1700003600",
            name="/quotes/bars/history",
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
            "/api/v1/quotes/latest/batch?symbols=EURUSD,GBPUSD",
            name="/quotes/latest/batch",
        )

    @task(3)
    def get_tick_stat(self):
        symbol = _random_symbol()
        self.client.get(f"/api/v1/quotes/tick-stat?symbol={symbol}", name="/quotes/tick-stat")


class MonitoringHttpUser(HttpUser):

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
    def connection_pool_stats(self):
        self.client.get("/api/v1/monitoring/connection-pool-stats")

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
    def get_feeders(self):
        self.client.get("/api/v1/config/feeders")

    @task(1)
    def update_server_config(self):
        self.client.put(
            "/api/v1/config/server-config",
            json={"config_json": "{}"},
        )

    @task(1)
    def add_then_delete_holiday(self):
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
            json={"route_name": "", "enabled": True},
        )


class ReportsHttpUser(HttpUser):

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
                "from_time": 1700000000,
                "to_time": 1700003600,
            },
        )


class TradeHttpUser(HttpUser):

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
                "volume_lots": 0.01,
                "order_type": "buy",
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
            int(p.get("position") or 0)
            for p in plist
            if p.get("symbol") == ORDER_SYMBOL
        ]
        for pid in pids:
            self.client.post(
                f"/api/v1/trade/positions/{pid}/close",
                json={"login": TEST_LOGIN, "volume_lots": 0.01},
                name="/trade/positions/[position_ticket]/close",
            )

    @task(1)
    def modify_order_probe(self):
        with self.client.patch(
            "/api/v1/trade/orders/0",
            json={"login": TEST_LOGIN, "price_sl": 0.0, "price_tp": 0.0},
            name="/trade/orders/[order_ticket] [modify probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def modify_position_probe(self):
        with self.client.patch(
            "/api/v1/trade/positions/0",
            json={"login": TEST_LOGIN, "price_sl": 0.0, "price_tp": 0.0},
            name="/trade/positions/[position_ticket] [modify probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def cancel_order_probe(self):
        with self.client.delete(
            "/api/v1/trade/orders/0",
            name="/trade/orders/[order_ticket] [cancel probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def batch_close_positions_probe(self):
        with self.client.post(
            "/api/v1/batch-trade/positions/close",
            json={"login": TEST_LOGIN, "position_tickets": []},
            name="/batch-trade/positions/close [empty probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def copy_trade_probe(self):
        with self.client.post(
            "/api/v1/batch-trade/copy-trade",
            json={
                "master_login": TEST_LOGIN,
                "follower_logins": [TEST_LOGIN],
                "volume_multiplier": 1.0,
                "direction": "same",
                "master_position_ticket": 99999999,
            },
            name="/batch-trade/copy-trade [invalid probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def batch_send_orders_probe(self):
        with self.client.post(
            "/api/v1/batch-trade/orders",
            json={"orders": []},
            name="/batch-trade/orders [empty probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def dealer_get_request_probe(self):
        with self.client.get(
            "/api/v1/trade/dealer/requests/first",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def dealer_lock_request_probe(self):
        with self.client.post(
            "/api/v1/trade/dealer/requests/1/lock",
            name="/trade/dealer/requests/[request_id]/lock [invalid probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()

    @task(1)
    def dealer_answer_request_probe(self):
        with self.client.post(
            "/api/v1/trade/dealer/requests/1/answer",
            json={},
            name="/trade/dealer/requests/[request_id]/answer [invalid probe]",
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()


class AdminHttpUser(HttpUser):

    host = HOST
    wait_time = between(5.0, 15.0)
    weight = 1

    @task(3)
    def get_spread_config(self):
        symbol = _random_symbol()
        self.client.get(f"/api/v1/admin/spreads?symbol={symbol}", name="/admin/spreads")

    @task(1)
    def add_user(self):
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
        with self.client.put(
            "/api/v1/admin/spreads",
            json={"symbol": "__NONEXISTENT_SYMBOL__", "spread": 100},
            catch_response=True,
        ) as resp:
            if resp.status_code < 500:
                resp.success()
