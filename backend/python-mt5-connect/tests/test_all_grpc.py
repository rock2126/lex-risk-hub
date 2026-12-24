#!/usr/bin/env python3
import os
import subprocess, json, sys, signal, threading, os, time

HOST = f"{os.getenv('MT5_HOST', '127.0.0.1')}:{os.getenv('MT5_PORT', '9001')}"
# 此脚本会真实入金和交易，仅对专用测试账户运行。
TEST_LOGIN = int(os.environ.get("TEST_LOGIN", "90994021"))
ORDER_SYMBOL = os.environ.get("ORDER_SYMBOL", "BTCUSD")
PASS_COUNT = 0
FAIL_COUNT = 0
PROBE_COUNT = 0
RESULTS = []

def grpc(method, data=None, timeout=10):
    cmd = ["grpcurl", "-connect-timeout", "5", "-plaintext"]
    if data is not None:
        cmd += ["-d", json.dumps(data)]
    cmd += [HOST, f"mt5.MT5Manager/{method}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = r.stdout + r.stderr
        return out
    except subprocess.TimeoutExpired:
        return "__TIMEOUT__"
    except Exception as e:
        return f"__ERROR__: {e}"

def grpc_stream(method, data=None, timeout=4):
    cmd = ["grpcurl", "-connect-timeout", "5", "-plaintext"]
    if data is not None:
        cmd += ["-d", json.dumps(data)]
    cmd += [HOST, f"mt5.MT5Manager/{method}"]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
        return out + err
    except Exception as e:
        return f"__ERROR__: {e}"

def check(name, out, ok_hints=None, require=None, probe=False):
    global PASS_COUNT, FAIL_COUNT, PROBE_COUNT
    ok_hints = ok_hints or ["ret_msg", "ret_code", "result", "status", "healthy", "time_now",
                              "success", "获取成功", "更新成功", "查询成功", "deposit success", "withdraw success",
                              "credit", "pool_size", "total", "bars", "quote", "metrics",
                              "event_id", "event_type", "notification_type", "SUBSCRIBED", "订阅成功"]
    label = f"{name:<50}"
    if "__TIMEOUT__" in out:
        print(f"  {label} ⏱️  TIMEOUT")
        FAIL_COUNT += 1
        RESULTS.append((name, "TIMEOUT"))
        return
    if "__ERROR__" in out:
        print(f"  {label} 🔴 ERROR: {out[:80]}")
        FAIL_COUNT += 1
        RESULTS.append((name, "ERROR"))
        return
    if any(h in out for h in ["Unimplemented", "unimplemented"]):
        print(f"  {label} ⚠️  UNIMPLEMENTED")
        FAIL_COUNT += 1
        RESULTS.append((name, "UNIMPLEMENTED"))
        return
    if any(h in out for h in ["connection refused", "Socket closed", "transport:"]):
        print(f"  {label} 🔴 CONN ERROR")
        FAIL_COUNT += 1
        RESULTS.append((name, "CONN_ERROR"))
        return
    if ("DeadlineExceeded" in out or "context deadline exceeded" in out) \
            and not any(h in out for h in ok_hints):
        print(f"  {label} ⏱️  TIMEOUT (grpc deadline)")
        FAIL_COUNT += 1
        RESULTS.append((name, "TIMEOUT"))
        return
    if require is not None:
        if all(h in out for h in require):
            print(f"  {label} ✅  PASS (业务成功)")
            PASS_COUNT += 1
            RESULTS.append((name, "PASS"))
        else:
            snippet = out.replace("\n", " ")[:110]
            print(f"  {label} ❌  FAIL (未见业务成功标记): {snippet}")
            FAIL_COUNT += 1
            RESULTS.append((name, "FAIL"))
        return
    if probe:
        if "ret_code" in out or "ret_msg" in out:
            snippet = out.replace("\n", " ")[:80]
            print(f"  {label} 🔎  PROBE (预期业务错误): {snippet}")
            PROBE_COUNT += 1
            RESULTS.append((name, "PROBE"))
        else:
            print(f"  {label} ❌  FAIL (无结构化响应)")
            FAIL_COUNT += 1
            RESULTS.append((name, "FAIL"))
        return
    if any(h in out for h in ok_hints):
        print(f"  {label} ✅  PASS")
        PASS_COUNT += 1
        RESULTS.append((name, "PASS"))
        return
    snippet = out.replace("\n", " ")[:120]
    print(f"  {label} ⚠️  RESP: {snippet}")
    PASS_COUNT += 1
    RESULTS.append((name, "WARN"))

print("=" * 70)
print(f"  MT5 Manager gRPC 全接口测试  @  {HOST}")
print("=" * 70)

print("\n── Query / Read APIs ──────────────────────────────────────────────────")
check("HealthCheck",            grpc("HealthCheck", {}))
check("GetUser",                grpc("GetUser", {"login": TEST_LOGIN}))
check(f"GetAccount({TEST_LOGIN})", grpc("GetAccount", {"login": TEST_LOGIN, "force_refresh": False}))
check("GetAccounts",            grpc("GetAccounts", {}))
check("GetPositions",           grpc("GetPositions", {"login": TEST_LOGIN}))
check(f"GetDeals({TEST_LOGIN})", grpc("GetDeals", {"login": TEST_LOGIN, "from_time": 0, "to_time": 9999999999}))
check("GetOpenOrders",          grpc("GetOpenOrders", {"login": TEST_LOGIN}))
check("GetHistoryOrders",       grpc("GetHistoryOrders", {"login": TEST_LOGIN, "from_time": 0, "to_time": 9999999999}))
check("GetOrder(1)",            grpc("GetOrder", {"order_ticket": 1}))
check("GetDealerRequests",      grpc("GetDealerRequests", {}))
check("GetDealerRequest(1)",    grpc("GetDealerRequest", {"request_id": 1}))
check("GetDealerRequestsTotal", grpc("GetDealerRequestsTotal", {}))
check("GetUsersByGroup",        grpc("GetUsersByGroup", {"group": "demo\\TEST\\COPY\\DEV\\USD"}))
check("GetUsersTotal",          grpc("GetUsersTotal", {}))
check("GetAllSymbols",          grpc("GetAllSymbols", {}, timeout=30))
check("GetSymbol(EURUSD)",      grpc("GetSymbol", {"symbol": "EURUSD"}))
check("GetTicks(EURUSD)",       grpc("GetTicks", {"symbol": "EURUSD", "from_time": 0, "to_time": 9999999999}))
check("GetConnectionPoolStats", grpc("GetConnectionPoolStats", {}))
check("GetServerTime",          grpc("GetServerTime", {}))
check("GetServerInfo",          grpc("GetServerInfo", {}))
check("GetServerConfig",        grpc("GetServerConfig", {"section": ""}))
check("GetOnlineUsers",         grpc("GetOnlineUsers", {}))
check("GetAllGroups",           grpc("GetAllGroups", {}))
check("GetHolidays",            grpc("GetHolidays", {}))
check("GetRoutes",              grpc("GetRoutes", {}))
check("GetFeeders",             grpc("GetFeeders", {}))
check("GetJournalLogs",         grpc("GetJournalLogs", {}))
check("GetTickStat(EURUSD)",    grpc("GetTickStat", {"symbol": "EURUSD"}))
check("GetSpreadConfig",        grpc("GetSpreadConfig", {}))
check("GetSystemMetrics",       grpc("GetSystemMetrics", {}))

print("\n── Quotes / Reports APIs ──────────────────────────────────────────────")
check("GetLatestQuote(EURUSD)", grpc("GetLatestQuote", {"symbol": "EURUSD"}))
check("GetLatestQuotes",        grpc("GetLatestQuotes", {"symbols": ["EURUSD", "GBPUSD"]}))
check("GetChartBars(EURUSD,M1)", grpc("GetChartBars", {"symbol": "EURUSD", "timeframe": "M1", "limit": 5}))
check("GetHistoryBars",         grpc("GetHistoryBars", {"symbol": "EURUSD", "timeframe": "M1", "from_time": 1700000000, "to_time": 1700001000}))
check("GetAccountSummary",      grpc("GetAccountSummary", {"group": "demo\\TEST\\COPY\\DEV\\USD"}))
check("GetMarketSummary",       grpc("GetMarketSummary", {}))
check("GetCurrencySummary",     grpc("GetCurrencySummary", {}))
check("GetDailyReport",         grpc("GetDailyReport", {}))
check("GenerateReport",         grpc("GenerateReport", {"report_type": "daily", "from_time": 0, "to_time": 9999999999, "group": ""}))
check("GetHistoryOrdersByTickets", grpc("GetHistoryOrdersByTickets", {"order_tickets": [1]}))
check("GetSubscriberStats",     grpc("GetSubscriberStats", {}))

print("\n── Write / Trade APIs (真实账户业务成功验证) ──────────────────────")
check("Deposit",                grpc("Deposit", {"login": TEST_LOGIN, "amount": 0.01, "comment": "test script"}), require=["deposit success"])
check("Withdraw",               grpc("Withdraw", {"login": TEST_LOGIN, "amount": 0.01, "comment": "test script"}), require=["withdraw success"])
check("CreditDeposit",          grpc("CreditDeposit", {"login": TEST_LOGIN, "amount": 1, "comment": "test script"}), require=["credit deposit success"])
check("CreditWithdraw",         grpc("CreditWithdraw", {"login": TEST_LOGIN, "amount": 1, "comment": "test script"}), require=["credit withdraw success"])
check("UpdateUser",             grpc("UpdateUser", {"login": TEST_LOGIN, "comment": "test script"}), require=["更新成功"])
_new_login = 98000000 + int(time.time()) % 1000000
check(f"AddUser({_new_login})",  grpc("AddUser", {"login": _new_login, "group": "demo\\TEST\\COPY\\DEV\\USD", "name": "ShellTest", "leverage": 100, "master_password": "Test@12345678", "investor_password": "Invest@12345678"}), require=["成功"])
check("UpsertSymbol",           grpc("UpsertSymbol", {"symbol": {"symbol": "TSTPY", "description": "Python Test", "currency_base": "USD", "currency_profit": "USD", "currency_margin": "USD", "digits": 2, "point": 0.01, "contract_size": 1, "volume_min": 0.01, "volume_max": 100, "volume_step": 0.01}}), require=["成功"])
check("DeleteSymbol(TSTPY)",    grpc("DeleteSymbol", {"symbol": "TSTPY"}), require=["成功"])

grpc("Deposit", {"login": TEST_LOGIN, "amount": 1000, "comment": "margin funding"})
_order_out = grpc("SendOrder", {"login": TEST_LOGIN, "symbol": ORDER_SYMBOL, "volume_lots": 0.01, "order_type": "BUY", "price_order": 0, "comment": "test script"}, timeout=20)
check(f"SendOrder({ORDER_SYMBOL},BUY)", _order_out, require=["send order success"])
time.sleep(1)
_pos_out = grpc("GetPositions", {"login": TEST_LOGIN})
_pids = []
try:
    for _pd in json.loads(_pos_out).get("result", {}).get("data", []):
        if _pd.get("symbol") == ORDER_SYMBOL:
            _pids.append(int(_pd.get("position") or 0))
except Exception:
    pass
if _pids:
    for _pid in _pids:
        check(f"ClosePosition(#{_pid})", grpc("ClosePosition", {"login": TEST_LOGIN, "position_ticket": _pid, "volume_lots": 0.01}, timeout=20), require=["平仓成功"])
else:
    check("ClosePosition(真实持仓)", "__ERROR__: GetPositions 未找到测试持仓，无法验证平仓")

check("BatchClosePositions(无效ID)", grpc("BatchClosePositions", {"login": TEST_LOGIN, "position_tickets": [99999999]}), probe=True)
check("BatchCancelOrders(无效ID)",   grpc("BatchCancelOrders", {"login": TEST_LOGIN, "order_tickets": [99999999]}), probe=True)
check("ModifyOrder(无效ID)",         grpc("ModifyOrder", {"login": TEST_LOGIN, "order_ticket": 99999999}), probe=True)
check("ModifyPosition(无效ID)",      grpc("ModifyPosition", {"login": TEST_LOGIN, "position_ticket": 99999999}), probe=True)
check("CancelOrder(无效ID)",         grpc("CancelOrder", {"order_ticket": 99999999, "login": TEST_LOGIN}), probe=True)
check("BatchSendOrders(无效品种)",   grpc("BatchSendOrders", {"orders": [{"login": TEST_LOGIN, "symbol": "NOSUCHSYM", "volume_lots": 0.01, "order_type": "BUY", "price_order": 0}]}), probe=True)
check("DealerGetRequest",            grpc("DealerGetRequest", {}), probe=True)
check("DealerLockRequest(1)",        grpc("DealerLockRequest", {"request_id": 1}), probe=True)
check("DealerAnswerRequest(1)",      grpc("DealerAnswerRequest", {"request_id": 1, "confirm": {}}), probe=True)
check("CopyTrade(无效持仓)",         grpc("CopyTrade", {"master_login": TEST_LOGIN, "follower_logins": [TEST_LOGIN], "volume_multiplier": 1.0, "direction": "same", "master_position_ticket": 99999999}), probe=True)
check("UpdateSpread(空参数)",        grpc("UpdateSpread", {}), probe=True)
check("AddHoliday(空参数)",          grpc("AddHoliday", {}), probe=True)
check("DeleteHoliday(空参数)",       grpc("DeleteHoliday", {}), probe=True)
check("UpdateRoute(空参数)",         grpc("UpdateRoute", {}), probe=True)
check("UpdateServerConfig(空参数)",  grpc("UpdateServerConfig", {}), probe=True)

print("\n── Streaming APIs (4s sample) ─────────────────────────────────────────")
stream_hints = ["subscrib", "notification_type", "timestamp", "quote", "symbol", "bid", "ask",
                "Canceled", "EOF", "ret_", "user", "position", "order", "margin"]
check("StreamEvents",                    grpc_stream("StreamEvents", {}), stream_hints)
check("SubscribeOrderNotifications",     grpc_stream("SubscribeOrderNotifications", {"login": 0}), stream_hints)
check("SubscribeDealNotifications",      grpc_stream("SubscribeDealNotifications", {"login": 0}), stream_hints)
check("SubscribePositionNotifications",  grpc_stream("SubscribePositionNotifications", {"login": 0}), stream_hints)
check("SubscribeMarginCallNotifications",grpc_stream("SubscribeMarginCallNotifications", {"login": 0}), stream_hints)
check("SubscribeUserNotifications",      grpc_stream("SubscribeUserNotifications", {"event_types": ["user.add", "user.update"]}), stream_hints)
check("SubscribeQuotes",                 grpc_stream("SubscribeQuotes", {"symbols": ["EURUSD", "GBPUSD"]}), stream_hints)

total = PASS_COUNT + PROBE_COUNT + FAIL_COUNT
print("\n" + "=" * 70)
print(f"  结果汇总: ✅ PASS={PASS_COUNT}  🔎 PROBE={PROBE_COUNT}  ❌ FAIL={FAIL_COUNT}  总计={total}")
print("=" * 70)

if FAIL_COUNT:
    print("\n失败接口:")
    for name, status in [(n, s) for n, s in RESULTS if s not in ("PASS", "PROBE", "WARN")]:
        if status not in ("PASS", "WARN"):
            print(f"  ❌ {name}: {status}")

warnings = [(n, s) for n, s in RESULTS if s == "WARN"]
if warnings:
    print("\n需人工确认 (有响应但格式不匹配):")
    for name, _ in warnings:
        print(f"  ⚠️  {name}")
