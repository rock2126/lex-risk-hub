#!/usr/bin/env python3

import json
import sys
import time
import threading
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from typing import Optional

try:
    import websocket as _ws_lib
    _WS_OK = True
except ImportError:
    _WS_OK = False

import os
BASE = f"http://{os.getenv('MT5_HOST', '127.0.0.1')}:{os.getenv('MT5_PORT', '9001')}"
WS_BASE = f"ws://{os.getenv('MT5_HOST', '127.0.0.1')}:{os.getenv('MT5_PORT', '9001')}"
# 此脚本会真实入金和交易，仅对专用测试账户运行。
TEST_LOGIN = int(os.environ.get("TEST_LOGIN", "90994021"))
LOGIN = int(os.environ.get("LOGIN", str(TEST_LOGIN)))
ORDER_SYMBOL = os.environ.get("ORDER_SYMBOL", "BTCUSD")


@dataclass
class Result:
    name: str
    method: str
    path: str
    status: int = 0
    ok: bool = False
    note: str = ""

results: list[Result] = []
PASS = "\033[32mPASS\033[0m"
FAIL = "\033[31mFAIL\033[0m"
SKIP = "\033[33mSKIP\033[0m"


def req(method: str, path: str, body=None, timeout=10) -> tuple[int, dict]:
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception as e:
        return 0, {"error": str(e)}


def check_ws(name: str, path: str, expect_type: str = "welcome", timeout: float = 5.0):
    if not _WS_OK:
        r = Result(name, "WS", path, note="SKIP: websocket-client not installed")
        results.append(r)
        print(f"  {SKIP} {name:55s}  websocket-client not installed")
        return r

    url = WS_BASE + path
    received: list[dict] = []
    error_msg: list[str] = []

    def on_message(ws, msg):
        try:
            received.append(json.loads(msg))
        except Exception:
            pass
        ws.close()

    def on_error(ws, err):
        error_msg.append(str(err))

    ws_app = _ws_lib.WebSocketApp(url, on_message=on_message, on_error=on_error)
    t = threading.Thread(target=lambda: ws_app.run_forever(), daemon=True)
    t.start()
    t.join(timeout=timeout)
    ws_app.close()

    if error_msg:
        note = f"WS ERROR  {error_msg[0][:80]}"
        r = Result(name, "WS", path, note=note)
        results.append(r)
        print(f"  {FAIL} {name:55s}  {note}")
        return r

    if received:
        got_type = received[0].get("type", "")
        ok = got_type == expect_type
        note = f"WS 200  type={got_type}" if ok else f"WS FAIL  type={got_type}"
        r = Result(name, "WS", path, status=200, ok=ok, note=note)
        results.append(r)
        print(f"  {PASS if ok else FAIL} {name:55s}  {note}")
        return r

    note = "WS timeout (no message received)"
    r = Result(name, "WS", path, note=note)
    results.append(r)
    print(f"  {FAIL} {name:55s}  {note}")
    return r


def check(name: str, method: str, path: str, body=None,
          expect_status: int = 200, expect_keys: list[str] = None,
          skip_reason: str = "", expect_ret0: bool = False, probe: bool = False):
    if skip_reason:
        r = Result(name, method, path, note=f"SKIP: {skip_reason}")
        results.append(r)
        print(f"  {SKIP} {name:55s}  {skip_reason}")
        return r

    status, data = req(method, path, body)
    ok = (status == expect_status)
    if ok and expect_keys:
        for k in expect_keys:
            if k not in data:
                ok = False
                break
    ret_code = data.get("ret_code") if isinstance(data, dict) else None
    if ok and expect_ret0 and str(ret_code) not in ("0", "None"):
        ok = False
    if ok and probe and not (isinstance(data, dict) and ("ret_code" in data or "ret_msg" in data)):
        ok = False

    note = f"HTTP {status}"
    if ok and expect_ret0:
        note += "  ret_code=0 业务成功"
    elif ok and probe:
        note += f"  PROBE ret_code={ret_code}"
    if not ok:
        note += f"  {str(data)[:120]}"

    r = Result(name, method, path, status=status, ok=ok, note=note)
    results.append(r)
    tag = PASS if ok else FAIL
    print(f"  {tag} {name:55s}  {note}")
    return r


def test_monitoring():
    print("\n── Monitoring ──────────────────────────────────────────")
    check("HealthCheck",           "GET", "/api/v1/monitoring/health",                expect_keys=["healthy"])
    check("GetServerTime",         "GET", "/api/v1/monitoring/server-time",           expect_keys=["time_now"])
    check("GetServerInfo",         "GET", "/api/v1/monitoring/server-info",           expect_keys=["result"])
    check("GetConnectionPoolStats","GET", "/api/v1/monitoring/connection-pool-stats", expect_keys=["ret_code"])
    check("GetSystemMetrics",      "GET", "/api/v1/monitoring/system-metrics",        expect_keys=["ret_code"])
    check("GetOnlineUsers",        "GET", "/api/v1/monitoring/online-users",          expect_keys=["ret_code"])
    check("GetSubscriberStats",    "GET", "/api/v1/monitoring/subscriber-stats",      expect_keys=["ret_code"])


def test_query():
    print("\n── Query ────────────────────────────────────────────────")
    check("GetUser",               "GET", f"/api/v1/query/users/{LOGIN}",             expect_keys=["ret_code"])
    check("GetUsersTotal",         "GET", "/api/v1/query/users/total",                expect_keys=["ret_code"])
    check("GetUsersByGroup",       "GET", "/api/v1/query/users?group=managers%5Cadministrators&limit=5", expect_keys=["ret_code"])
    check("GetAccount",            "GET", f"/api/v1/query/accounts/{LOGIN}",          expect_keys=["ret_code"])
    check("GetAccounts",           "GET", "/api/v1/query/accounts?limit=5",           expect_keys=["ret_code"])
    check("GetPositions",          "GET", f"/api/v1/query/positions/{LOGIN}",         expect_keys=["ret_code"])
    check("GetDeals",              "GET", f"/api/v1/query/deals/{LOGIN}?from_time=0&to_time=9999999999", expect_keys=["ret_code"])
    check("GetOpenOrders",         "GET", f"/api/v1/query/open-orders/{LOGIN}",       expect_keys=["ret_code"])
    check("GetHistoryOrders",      "GET", f"/api/v1/query/history-orders/{LOGIN}?from_time=0&to_time=9999999999", expect_keys=["ret_code"])
    check("GetAllSymbols",         "GET", "/api/v1/query/symbols",                    expect_keys=["ret_code"])
    check("GetSymbol",             "GET", "/api/v1/query/symbols/EURUSD",             expect_keys=["ret_code"])
    check("GetAllGroups",          "GET", "/api/v1/query/groups",                     expect_keys=["ret_code"])
    check("GetDealerRequests",     "GET", "/api/v1/query/dealer-requests",            expect_keys=["ret_code"])
    check("GetDealerRequestsTotal","GET", "/api/v1/query/dealer-requests/total",      expect_keys=["ret_code"])
    check("GetOrder",              "GET", "/api/v1/query/orders/0",                   expect_keys=["ret_code"])
    check("GetHistoryOrdersByTickets", "GET", "/api/v1/query/history-orders?order_tickets=99999999", expect_keys=["ret_code"])
    check("GetDealerRequest",      "GET", "/api/v1/query/dealer-requests/0",          expect_keys=["ret_code"])


def test_quotes():
    print("\n── Quotes / Chart Bars ─────────────────────────────────")
    check("GetChartBars",          "GET", "/api/v1/quotes/bars?symbol=EURUSD&timeframe=M1&limit=5",    expect_keys=["ret_code"])
    check("GetHistoryBars",        "GET", "/api/v1/quotes/bars/history?symbol=EURUSD&timeframe=1m&from_time=1700000000&to_time=1700003600", expect_keys=["ret_code"])
    check("GetLatestQuote",        "GET", "/api/v1/quotes/latest?symbol=EURUSD",      expect_keys=["ret_code"])
    check("GetLatestQuotes(batch)","GET", "/api/v1/quotes/latest/batch?symbols=EURUSD,GBPUSD", expect_keys=["ret_code"])
    check("GetTicks",              "GET", "/api/v1/quotes/ticks?symbol=EURUSD&limit=5", expect_keys=["ret_code"])
    check("GetTickStat",           "GET", "/api/v1/quotes/tick-stat?symbol=EURUSD",   expect_keys=["ret_code"])


def test_config():
    print("\n── Config ───────────────────────────────────────────────")
    check("GetServerConfig",       "GET", "/api/v1/config/server-config",             expect_keys=["ret_code"])
    check("GetHolidays",           "GET", "/api/v1/config/holidays",                  expect_keys=["ret_code"])
    check("GetRoutes",             "GET", "/api/v1/config/routes",                    expect_keys=["ret_code"])
    check("GetFeeders",            "GET", "/api/v1/config/feeders",                   expect_keys=["ret_code"])
    check("UpdateServerConfig",    "PUT", "/api/v1/config/server-config",
          body={"config_json": "{}"},
          expect_keys=["ret_code"])
    check("AddHoliday(SDK不支持,预期业务错误)", "POST", "/api/v1/config/holidays",
          body={"name": "__test_holiday__", "start_date": "1999-01-01", "end_date": "1999-01-01"},
          expect_keys=["ret_code"], probe=True)
    check("DeleteHoliday",         "DELETE","/api/v1/config/holidays/0",              expect_keys=["ret_code"])
    check("UpdateRoute",           "PUT",  "/api/v1/config/routes",
          body={"route_name": "", "enabled": True},
          expect_keys=["ret_code"])


def test_reports():
    print("\n── Reports ──────────────────────────────────────────────")
    check("GetAccountSummary",     "GET", "/api/v1/reports/account-summary",          expect_keys=["ret_code"])
    check("GetMarketSummary",      "GET", "/api/v1/reports/market-summary",           expect_keys=["ret_code"])
    check("GetCurrencySummary",    "GET", "/api/v1/reports/currency-summary",         expect_keys=["ret_code"])
    check("GetDailyReport",        "GET", "/api/v1/reports/daily-report",             expect_keys=["ret_code"])
    check("GetJournalLogs",        "GET", "/api/v1/reports/journal-logs?limit=5",     expect_keys=["ret_code"])
    check("GenerateReport",        "POST", "/api/v1/reports/generate",
          body={"report_type": "profit_loss", "login": LOGIN, "from_time": 1700000000, "to_time": 1700003600},
          expect_keys=["ret_code"])


def test_admin():
    print("\n── Admin ────────────────────────────────────────────────")
    check("GetSpreadConfig",       "GET", "/api/v1/admin/spreads?symbol=EURUSD",      expect_keys=["ret_code"])
    _new_login = 97000000 + int(time.time()) % 1000000
    check(f"AddUser({_new_login})", "POST",   "/api/v1/admin/users",
          body={"login": _new_login, "group": "demo\\TEST\\COPY\\DEV\\USD", "leverage": 100,
                "name": "HttpTest", "master_password": "Test@12345678", "investor_password": "Invest@12345678"},
          expect_keys=["ret_code"], expect_ret0=True)
    check("UpdateUser",            "PUT",    f"/api/v1/admin/users/{TEST_LOGIN}",
          body={"comment": "http_api_test"},
          expect_keys=["ret_code"], expect_ret0=True)
    check("UpsertSymbol(TSTHT)",   "POST",   "/api/v1/admin/symbols",
          body={"symbol": "TSTHT", "description": "HTTP Test", "currency_base": "USD",
                "currency_profit": "USD", "currency_margin": "USD", "digits": 2, "point": 0.01,
                "contract_size": 1.0, "volume_min": 0.01, "volume_max": 100.0, "volume_step": 0.01},
          expect_keys=["ret_code"], expect_ret0=True)
    check("DeleteSymbol(TSTHT)",   "DELETE", "/api/v1/admin/symbols/TSTHT",
          expect_keys=["ret_code"], expect_ret0=True)
    check("UpdateSpread(无效品种)", "PUT",    "/api/v1/admin/spreads",
          body={"symbol": "__NONEXISTENT_SYMBOL__", "spread": 100},
          expect_keys=["ret_code"], probe=True)


def test_trade_readonly():
    print("\n── Trade (safe amounts) ────────────────────────────────")
    check("Deposit",               "POST", "/api/v1/balance/deposit",
          body={"login": TEST_LOGIN, "amount": 0.01, "comment": "http_api_test"},
          expect_keys=["ret_code"], expect_ret0=True)
    check("Withdraw",              "POST", "/api/v1/balance/withdraw",
          body={"login": TEST_LOGIN, "amount": 0.01, "comment": "http_api_test"},
          expect_keys=["ret_code"], expect_ret0=True)
    check("CreditDeposit",         "POST", "/api/v1/balance/credit-deposit",
          body={"login": TEST_LOGIN, "amount": 0.01, "comment": "http_api_test"},
          expect_keys=["ret_code"], expect_ret0=True)
    check("CreditWithdraw",        "POST", "/api/v1/balance/credit-withdraw",
          body={"login": TEST_LOGIN, "amount": 0.01, "comment": "http_api_test"},
          expect_keys=["ret_code"], expect_ret0=True)


def test_trade_skip_destructive():
    print("\n── Trade (真实下单生命周期 + 探活) ──────────────────────")
    req("POST", "/api/v1/balance/deposit", {"login": TEST_LOGIN, "amount": 1000, "comment": "margin funding"})
    check("SendOrder",           "POST",   "/api/v1/trade/orders",
          body={"login": TEST_LOGIN, "symbol": ORDER_SYMBOL, "volume_lots": 0.01,
                "order_type": "buy", "comment": "http_api_test"},
          expect_keys=["ret_code"], expect_ret0=True)
    time.sleep(1)
    _st, _pos = req("GET", f"/api/v1/query/positions/{TEST_LOGIN}")
    _plist = _pos.get("data") or (_pos.get("result", {}) or {}).get("data") or []
    _pids = [int(p.get("position") or 0)
             for p in _plist if p.get("symbol") == ORDER_SYMBOL]
    if _pids:
        for _pid in _pids:
            check(f"ClosePosition(#{_pid})", "POST", f"/api/v1/trade/positions/{_pid}/close",
                  body={"login": TEST_LOGIN, "volume_lots": 0.01},
                  expect_keys=["ret_code"], expect_ret0=True)
    else:
        check("ClosePosition(真实持仓)", "GET", f"/api/v1/query/positions/{TEST_LOGIN}",
              expect_status=599)

    check("ModifyOrder(无效ID)",   "PATCH",  "/api/v1/trade/orders/0",
          body={"login": TEST_LOGIN, "price_sl": 0.0, "price_tp": 0.0},
          expect_keys=["ret_code"], probe=True)
    check("ModifyPosition(无效ID)","PATCH",  "/api/v1/trade/positions/0",
          body={"login": TEST_LOGIN, "price_sl": 0.0, "price_tp": 0.0},
          expect_keys=["ret_code"], probe=True)
    check("CancelOrder(无效ID)",   "DELETE", "/api/v1/trade/orders/0",
          expect_keys=["ret_code"], probe=True)
    check("BatchClosePositions(空列表)", "POST", "/api/v1/batch-trade/positions/close",
          body={"login": TEST_LOGIN, "position_tickets": []},
          expect_keys=["ret_code"], probe=True)
    check("CopyTrade(无效持仓)",   "POST",   "/api/v1/batch-trade/copy-trade",
          body={"master_login": TEST_LOGIN, "follower_logins": [TEST_LOGIN],
                "volume_multiplier": 1.0, "direction": "same", "master_position_ticket": 99999999},
          expect_keys=["ret_code"], probe=True)
    check("BatchSendOrders(空列表)", "POST", "/api/v1/batch-trade/orders",
          body={"orders": []},
          expect_keys=["ret_code"], probe=True)
    check("DealerGetRequest",      "GET",    "/api/v1/trade/dealer/requests/first", expect_keys=["ret_code"], probe=True)
    check("DealerLockRequest(无效ID)", "POST", "/api/v1/trade/dealer/requests/1/lock", expect_keys=["ret_code"], probe=True)
    check("DealerAnswerRequest(无效ID)", "POST", "/api/v1/trade/dealer/requests/1/answer",
          body={}, expect_keys=["ret_code"], probe=True)


def test_streaming_skip():
    print("\n── Streaming / WebSocket ────────────────────────────────")
    check_ws("StreamEvents",                    "/api/v1/ws/events")
    check_ws("SubscribeQuotes",                 "/api/v1/ws/quotes?symbols=EURUSD")
    check_ws("SubscribeOrderNotifications",     f"/api/v1/ws/orders?login={LOGIN}")
    check_ws("SubscribePositionNotifications",  f"/api/v1/ws/positions?login={LOGIN}")
    check_ws("SubscribeDealNotifications",      f"/api/v1/ws/deals?login={LOGIN}")
    check_ws("SubscribeMarginCallNotifications",f"/api/v1/ws/margin-calls?login={LOGIN}")
    check_ws("SubscribeUserNotifications",      "/api/v1/ws/users")


def main():
    print(f"HTTP API Test  BASE={BASE}")
    print("=" * 65)

    test_monitoring()
    test_query()
    test_quotes()
    test_config()
    test_reports()
    test_admin()
    test_trade_readonly()
    test_trade_skip_destructive()
    test_streaming_skip()

    passed = sum(1 for r in results if r.ok)
    failed = sum(1 for r in results if not r.ok and not r.note.startswith("SKIP"))
    skipped = sum(1 for r in results if r.note.startswith("SKIP"))
    total = len(results)

    print("\n" + "=" * 65)
    print(f"Total: {total}  PASS: {passed}  FAIL: {failed}  SKIP: {skipped}")

    if failed:
        print("\nFailed:")
        for r in results:
            if not r.ok and not r.note.startswith("SKIP"):
                print(f"  {r.method:6s} {r.path:50s}  {r.note}")
        sys.exit(1)


if __name__ == "__main__":
    main()
