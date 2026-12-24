import csv
import io
import json
import logging
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from connection_pool import MT5ConnectionPool
from mt5_constants import (
    DEAL_ACTION_BALANCE,
    DEAL_ACTION_BUY,
    DEAL_ACTION_SELL,
    MT5_VOLUME_EXT_SCALE,
    MT5_VOLUME_SCALE,
    MT_RET_ERR_NOTFOUND,
    POSITION_ACTION_BUY,
)
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from mt5_utils import (
    SUCCESS,
    ERROR_GENERIC,
    ERROR_INVALID_PARAM,
    get_current_timestamp,
    get_mt5_error_code,
    get_mt5_tz,
    mt5_error,
)

logger = logging.getLogger(__name__)

REPORT_CACHE_TTL = float(os.environ.get("MT5_REPORT_CACHE_TTL", "60"))

ACCOUNT_BATCH_SIZE = 500

MAX_DEAL_QUERY_RANGE = int(os.environ.get("MT5_MAX_DEAL_RANGE_DAYS", "92")) * 86400


class ReportsService(BaseService, rpc.MT5ManagerServicer):
    
    METHODS = [
        "GetAccountSummary",
        "GetCurrencySummary",
        "GetDailyReport",
        "GenerateReport",
        "GetJournalLogs",
        "GetMarketSummary",
    ]

    def __init__(self, pool: MT5ConnectionPool, pumping_manager=None):
        super().__init__(pool)
        self._pumping = pumping_manager
        self._report_cache = {}
        self._report_cache_lock = threading.Lock()

    def _cached_report(self, key: str, compute):
        now = time.time()
        with self._report_cache_lock:
            hit = self._report_cache.get(key)
            if hit and now < hit[0]:
                return hit[1]

        resp = compute()
        if getattr(resp, 'ret_code', ERROR_GENERIC) == SUCCESS:
            with self._report_cache_lock:
                self._report_cache[key] = (time.time() + REPORT_CACHE_TTL, resp)
        return resp

    def _fetch_users(self, conn, group_mask: str = "*"):
        if conn.api.has_real_method('UserRequestByGroup'):
            users = mt5_call_with_timeout(
                lambda: conn.api.UserRequestByGroup(group_mask or "*"),
                timeout=30,
                operation="UserRequestByGroup"
            )
            return list(users) if users else []

        logger.warning("UserRequestByGroup not available, falling back to UserTotal/UserNext scan")
        users = []
        total = mt5_call_with_timeout(
            lambda: conn.api.UserTotal(),
            timeout=10,
            operation="UserTotal"
        )
        for i in range(total):
            try:
                user = mt5_call_with_timeout(
                    lambda idx=i: conn.api.UserNext(idx),
                    timeout=10,
                    operation="UserNext"
                )
            except MT5TimeoutError:
                raise
            except Exception:
                continue
            if user:
                users.append(user)
        return users

    def _fetch_accounts(self, conn, logins, group=None):
        accounts = []
        if group and conn.api.has_real_method('UserAccountRequestArray'):
            batch = mt5_call_with_timeout(
                lambda: conn.api.UserAccountRequestArray(group, 0),
                timeout=30,
                operation="UserAccountRequestArray",
            )
            if isinstance(batch, (list, tuple)) and batch:
                return list(batch)

        if conn.api.has_real_method('UserAccountRequestByLogins'):
            for i in range(0, len(logins), ACCOUNT_BATCH_SIZE):
                chunk = list(logins[i:i + ACCOUNT_BATCH_SIZE])
                batch = mt5_call_with_timeout(
                    lambda c=chunk: conn.api.UserAccountRequestByLogins(c),
                    timeout=30,
                    operation="UserAccountRequestByLogins"
                )
                if isinstance(batch, (list, tuple)) and batch:
                    accounts.extend(batch)
            if accounts:
                return accounts

        if conn.api.has_real_method('UserAccountGetByLogins'):
            for i in range(0, len(logins), ACCOUNT_BATCH_SIZE):
                chunk = list(logins[i:i + ACCOUNT_BATCH_SIZE])
                batch = mt5_call_with_timeout(
                    lambda c=chunk: conn.api.UserAccountGetByLogins(c),
                    timeout=30,
                    operation="UserAccountGetByLogins"
                )
                if isinstance(batch, (list, tuple)) and batch:
                    accounts.extend(batch)
            return accounts

        logger.warning("Batch account APIs not available, falling back to per-login UserAccountRequest/Get")
        method_name = "UserAccountRequest" if conn.api.has_real_method("UserAccountRequest") else "UserAccountGet"
        for login in logins:
            try:
                account = mt5_call_with_timeout(
                    lambda number=login: getattr(conn.api, method_name)(number),
                    timeout=10,
                    operation=method_name
                )
                if account:
                    accounts.append(account)
            except MT5TimeoutError:
                raise
            except Exception:
                continue
        return accounts

    def GetAccountSummary(self, request, context):
        return self._cached_report(
            f"account_summary:{request.group or '*'}",
            lambda: self._get_account_summary_impl(request)
        )

    @staticmethod
    def _rows(api, method, *args):
        data = mt5_call_with_timeout(lambda: getattr(api, method)(*args), timeout=30, operation=method)
        if isinstance(data, (list, tuple)):
            return data
        if (data is None or data is False) and get_mt5_error_code(mt5_error()) == MT_RET_ERR_NOTFOUND:
            return []
        raise RuntimeError(f"{method} did not return a collection")

    def _get_account_summary_impl(self, request):
        from mt5_worker import RemoteAPI

        group = request.group or "*"
        try:
            accounts = None
            positions = None
            pumping = getattr(self, "_pumping", None)
            if (
                pumping is not None
                and callable(getattr(type(pumping), "get_accounts_by_group", None))
                and callable(getattr(type(pumping), "get_positions_by_group", None))
            ):
                p_acc = pumping.get_accounts_by_group(group)
                p_pos = pumping.get_positions_by_group(group)
                if isinstance(p_acc, (list, tuple)) and isinstance(p_pos, (list, tuple)):
                    accounts, positions = p_acc, p_pos

            if accounts is not None and positions is not None:
                totals = pb.GetAccountSummaryResponse.Result(
                    total_accounts=len(accounts),
                    active_positions=len(positions),
                    total_balance=math.fsum(a.Balance for a in accounts),
                    total_equity=math.fsum(a.Equity for a in accounts),
                    total_profit=math.fsum(a.Profit for a in accounts),
                    total_margin=math.fsum(a.Margin for a in accounts),
                    total_margin_free=math.fsum(a.MarginFree for a in accounts),
                )
            else:
                with self._pool.get_connection() as conn:
                    if isinstance(conn.api, RemoteAPI) and conn.api.has_real_method("account_summary_stats"):
                        st = mt5_call_with_timeout(
                            lambda: conn.api.account_summary_stats(group),
                            timeout=30,
                            operation="account_summary_stats",
                        )
                        totals = pb.GetAccountSummaryResponse.Result(
                            total_accounts=int(st.total_accounts),
                            active_positions=int(st.active_positions),
                            total_balance=float(st.total_balance),
                            total_equity=float(st.total_equity),
                            total_profit=float(st.total_profit),
                            total_margin=float(st.total_margin),
                            total_margin_free=float(st.total_margin_free),
                        )
                    else:
                        accounts = self._rows(conn.api, "UserAccountRequestArray", group, 0)
                        positions = self._rows(conn.api, "PositionRequestByGroup", group)
                        totals = pb.GetAccountSummaryResponse.Result(
                            total_accounts=len(accounts),
                            active_positions=len(positions),
                            total_balance=math.fsum(a.Balance for a in accounts),
                            total_equity=math.fsum(a.Equity for a in accounts),
                            total_profit=math.fsum(a.Profit for a in accounts),
                            total_margin=math.fsum(a.Margin for a in accounts),
                            total_margin_free=math.fsum(a.MarginFree for a in accounts),
                        )
            return pb.GetAccountSummaryResponse(
                ret_code=SUCCESS,
                ret_msg="OK",
                time_now=get_current_timestamp(),
                result=totals,
            )
        except Exception as e:
            return pb.GetAccountSummaryResponse(
                ret_code=ERROR_GENERIC,
                time_now=get_current_timestamp(),
                ret_msg=f"Get account summary failed: {e}",
            )

    def GetCurrencySummary(self, request, context):
        group = request.group or "*"
        return self._cached_report(
            f"currency_summary:{group}",
            lambda: self._get_currency_summary_impl(request)
        )

    def _get_currency_summary_impl(self, request):
        from mt5_worker import RemoteAPI

        group = request.group or "*"
        try:
            logger.info("Getting currency summary (group=%s)", group)
            pumping = getattr(self, "_pumping", None)
            pumped_users = None
            pumped_accounts = None
            if (
                pumping is not None
                and callable(getattr(type(pumping), "get_users_by_group", None))
                and callable(getattr(type(pumping), "get_accounts_by_group", None))
            ):
                pu = pumping.get_users_by_group(group)
                pa = pumping.get_accounts_by_group(group)
                if isinstance(pu, (list, tuple)) and isinstance(pa, (list, tuple)):
                    pumped_users, pumped_accounts = pu, pa

            if pumped_users is not None and pumped_accounts is not None:
                balance_by_login = {
                    int(getattr(a, "Login", 0)): float(getattr(a, "Balance", 0.0))
                    for a in pumped_accounts
                    if getattr(a, "Login", 0)
                }
                currency_stats = {}
                for user in pumped_users:
                    login = int(getattr(user, "Login", 0))
                    if not login:
                        continue
                    currency = self._extract_currency_from_group(str(getattr(user, "Group", "")))
                    entry = currency_stats.get(currency)
                    if entry is None:
                        currency_stats[currency] = [balance_by_login.get(login, 0.0), 1]
                    else:
                        entry[0] += balance_by_login.get(login, 0.0)
                        entry[1] += 1
                stats_list = [
                    pb.GetCurrencySummaryResponse.CurrencyStats(
                        currency=c, total_balance=v[0], account_count=v[1]
                    )
                    for c, v in currency_stats.items()
                ]
                return pb.GetCurrencySummaryResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"Currency summary retrieved ({len(stats_list)} currencies)",
                    time_now=get_current_timestamp(),
                    result=pb.GetCurrencySummaryResponse.Result(stats=stats_list),
                )

            with self._pool.get_connection() as conn:
                if isinstance(conn.api, RemoteAPI) and conn.api.has_real_method("currency_summary_stats"):
                    rows = mt5_call_with_timeout(
                        lambda: conn.api.currency_summary_stats(group),
                        timeout=30,
                        operation="currency_summary_stats",
                    )
                    stats_list = [
                        pb.GetCurrencySummaryResponse.CurrencyStats(
                            currency=str(c), total_balance=float(bal), account_count=int(cnt)
                        )
                        for c, bal, cnt in (rows or ())
                    ]
                    return pb.GetCurrencySummaryResponse(
                        ret_code=SUCCESS,
                        ret_msg=f"Currency summary retrieved ({len(stats_list)} currencies)",
                        time_now=get_current_timestamp(),
                        result=pb.GetCurrencySummaryResponse.Result(stats=stats_list),
                    )

                currency_stats = {}

                users = self._fetch_users(conn, group)
                group_by_login = {}
                for user in users:
                    login = getattr(user, 'Login', 0)
                    if login:
                        group_by_login[login] = str(getattr(user, 'Group', ''))

                balance_by_login = {}
                for account in self._fetch_accounts(conn, list(group_by_login.keys()), group=group):
                    login = getattr(account, 'Login', 0)
                    if login:
                        balance_by_login[login] = float(getattr(account, 'Balance', 0.0))

                for login, user_group in group_by_login.items():
                    currency = self._extract_currency_from_group(user_group)

                    if currency not in currency_stats:
                        currency_stats[currency] = {
                            'balance': 0.0,
                            'count': 0,
                        }

                    currency_stats[currency]['balance'] += balance_by_login.get(login, 0.0)
                    currency_stats[currency]['count'] += 1

                stats_list = []
                for currency, stats in currency_stats.items():
                    stats_list.append(pb.GetCurrencySummaryResponse.CurrencyStats(
                        currency=currency,
                        total_balance=stats['balance'],
                        account_count=stats['count'],
                    ))

                logger.info("Currency summary: %d currencies, %d total accounts",
                           len(stats_list), sum(s['count'] for s in currency_stats.values()))

                return pb.GetCurrencySummaryResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"Currency summary retrieved ({len(stats_list)} currencies)",
                    time_now=get_current_timestamp(),
                    result=pb.GetCurrencySummaryResponse.Result(stats=stats_list)
                )

        except Exception as e:
            logger.error("Get currency summary failed: %s", e, exc_info=True)
            return pb.GetCurrencySummaryResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Get currency summary failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
    
    def _extract_currency_from_group(self, group: str) -> str:
        if not group:
            return "USD"
        
        currencies = ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "CAD", "NZD", "HKD", "SGD", "CNY"]
        
        group_upper = group.upper()
        
        for curr in currencies:
            if curr in group_upper:
                return curr
        
        return "USD"
    
    @staticmethod
    def _server_now():
        # MT5 的历史查询以服务器墙上时间编码秒数，不能按 Wine 主机的本地时区截日。
        return int(datetime.now(get_mt5_tz()).replace(tzinfo=timezone.utc).timestamp())

    @staticmethod
    def _lots(deal):
        return (
            deal.VolumeExt / float(MT5_VOLUME_EXT_SCALE)
            if getattr(deal, "VolumeExt", 0)
            else deal.Volume / float(MT5_VOLUME_SCALE)
        )

    def GetDailyReport(self, request, context):
        try:
            value = request.date or self._server_now()
            if isinstance(value, str):
                value = int(datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
            day = int(value) // 86400 * 86400
            if day <= 0:
                raise ValueError("Invalid date")
            group = request.group or "*"
            return self._cached_report(f"daily:{group}:{day}", lambda: self._daily(group, day))
        except ValueError as e:
            return pb.GetDailyReportResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"Get daily report failed: {e}",
                time_now=get_current_timestamp(),
            )
        except Exception as e:
            return pb.GetDailyReportResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Get daily report failed: {e}",
                time_now=get_current_timestamp(),
            )

    def _daily(self, group, day):
        from mt5_worker import RemoteAPI

        end = day + 86399
        pumping = getattr(self, "_pumping", None)
        pumped_new_accounts = None
        if pumping is not None and callable(getattr(type(pumping), "get_users_by_group", None)):
            p_users = pumping.get_users_by_group(group)
            if isinstance(p_users, (list, tuple)):
                pumped_new_accounts = sum(day <= int(getattr(u, "Registration", 0)) <= end for u in p_users)

        max_conns = getattr(self._pool, "max_connections", 1)
        if not isinstance(max_conns, int):
            max_conns = 1

        # Probe whether the pool uses RemoteAPI workers with split daily ops
        with self._pool.get_connection() as conn:
            is_remote = isinstance(conn.api, RemoteAPI)
            has_split = is_remote and conn.api.has_real_method("daily_deals_stats") and conn.api.has_real_method("daily_orders_count")
            if not is_remote:
                deals = self._rows(conn.api, "DealRequestByGroup", group, day, end)
                orders = self._rows(conn.api, "HistoryRequestByGroup", group, day, end)
                if pumped_new_accounts is not None:
                    new_accounts = pumped_new_accounts
                else:
                    users = self._rows(conn.api, "UserRequestByGroup", group)
                    new_accounts = sum(day <= u.Registration <= end for u in users)
                trades = [d for d in deals if d.Action in (DEAL_ACTION_BUY, DEAL_ACTION_SELL)]
                cash = [d.Profit for d in deals if d.Action == DEAL_ACTION_BALANCE]
                result = pb.GetDailyReportResponse.Result(
                    date=day,
                    total_orders=len(orders),
                    total_deals=len(deals),
                    total_profit=math.fsum(d.Profit for d in trades),
                    total_deposit=math.fsum(v for v in cash if v > 0),
                    total_withdrawal=math.fsum(-v for v in cash if v < 0),
                    new_accounts=new_accounts,
                    total_volume_lots=math.fsum(self._lots(d) for d in trades),
                )
                return pb.GetDailyReportResponse(
                    ret_code=SUCCESS,
                    ret_msg="OK",
                    time_now=get_current_timestamp(),
                    result=result,
                )
            if not has_split or max_conns < 2:
                stats = mt5_call_with_timeout(
                    lambda: conn.api.daily_report_stats(group, day, end),
                    timeout=60,
                    operation="daily_report_stats",
                )
                result = pb.GetDailyReportResponse.Result(
                    date=day,
                    total_orders=int(stats.total_orders),
                    total_deals=int(stats.total_deals),
                    total_profit=float(stats.total_profit),
                    total_deposit=float(stats.total_deposit),
                    total_withdrawal=float(stats.total_withdrawal),
                    new_accounts=int(stats.new_accounts),
                    total_volume_lots=float(stats.total_volume_lots),
                )
                return pb.GetDailyReportResponse(
                    ret_code=SUCCESS,
                    ret_msg="OK",
                    time_now=get_current_timestamp(),
                    result=result,
                )

        # Run deals, orders, and (if needed) users in parallel across separate subprocess workers
        # without slicing a single history RPC into many streams (avoids VPN/server lock contention).
        def _run_op(op_name, *args):
            with self._pool.get_connection() as c:
                return mt5_call_with_timeout(
                    lambda: getattr(c.api, op_name)(*args),
                    timeout=60,
                    operation=op_name,
                )

        worker_count = 2 if pumped_new_accounts is not None else 3
        with ThreadPoolExecutor(max_workers=worker_count) as ex:
            deal_fut = ex.submit(_run_op, "daily_deals_stats", group, day, end)
            order_fut = ex.submit(_run_op, "daily_orders_count", group, day, end)
            user_fut = None if pumped_new_accounts is not None else ex.submit(_run_op, "daily_users_count", group, day, end)
            deal_stats = deal_fut.result()
            total_orders = int(order_fut.result())
            new_accounts = pumped_new_accounts if user_fut is None else int(user_fut.result())

        result = pb.GetDailyReportResponse.Result(
            date=day,
            total_orders=total_orders,
            total_deals=int(deal_stats.total_deals),
            total_profit=float(deal_stats.total_profit),
            total_deposit=float(deal_stats.total_deposit),
            total_withdrawal=float(deal_stats.total_withdrawal),
            new_accounts=new_accounts,
            total_volume_lots=float(deal_stats.total_volume_lots),
        )
        return pb.GetDailyReportResponse(
            ret_code=SUCCESS,
            ret_msg="OK",
            time_now=get_current_timestamp(),
            result=result,
        )

    def GenerateReport(self, request, context):
        from mt5_worker import RemoteAPI

        try:
            end = request.to_time or self._server_now()
            start = request.from_time or end - 86400
            fmt = (request.format or "json").lower()
            if start <= 0 or start >= end or end - start > MAX_DEAL_QUERY_RANGE:
                raise ValueError("Invalid report range")
            if request.report_type not in ("profit_loss", "trading_volume") or fmt not in ("json", "csv"):
                raise ValueError("Unsupported report type or format")
            group = request.group or "*"
            login = getattr(request, "login", 0)

            use_worker_op = False
            with self._pool.get_connection() as conn:
                if isinstance(conn.api, RemoteAPI) and conn.api.has_real_method("generate_report_stats"):
                    use_worker_op = True
                    st = mt5_call_with_timeout(
                        lambda: conn.api.generate_report_stats(request.report_type, group, start, end, login),
                        timeout=60,
                        operation="generate_report_stats",
                    )
                else:
                    deals = self._rows(conn.api, "DealRequestByGroup", group, start, end)

            if use_worker_op:
                row = dict(
                    report_type=request.report_type,
                    total_deals=int(st.total_deals),
                )
                if request.report_type == "profit_loss":
                    row.update(
                        total_profit=float(st.total_profit),
                        total_commission=float(st.total_commission),
                    )
                else:
                    row.update(total_volume_lots=float(st.total_volume_lots))
            else:
                trades = [
                    d for d in deals
                    if d.Action in (DEAL_ACTION_BUY, DEAL_ACTION_SELL) and (not login or d.Login == login)
                ]
                row = dict(report_type=request.report_type, total_deals=len(trades))
                if request.report_type == "profit_loss":
                    row.update(
                        total_profit=math.fsum(d.Profit for d in trades),
                        total_commission=math.fsum(d.Commission for d in trades),
                    )
                else:
                    row.update(total_volume_lots=math.fsum(self._lots(d) for d in trades))
            if fmt == "csv":
                buf = io.StringIO()
                writer = csv.DictWriter(buf, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
                data = buf.getvalue()
            else:
                data = json.dumps([row], allow_nan=False)
            return pb.GenerateReportResponse(
                ret_code=SUCCESS,
                ret_msg="OK",
                time_now=get_current_timestamp(),
                result=pb.GenerateReportResponse.Result(data=data),
            )
        except ValueError as e:
            return pb.GenerateReportResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"Generate report failed: {e}",
                time_now=get_current_timestamp(),
            )
        except Exception as e:
            return pb.GenerateReportResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Generate report failed: {e}",
                time_now=get_current_timestamp(),
            )

    def GetJournalLogs(self, request, context):
        try:
            end = request.to_time or self._server_now()
            start = request.from_time or end - 60
            if not 0 <= end - start <= 86400 or start <= 0:
                raise ValueError("Invalid journal range")
            limit = min(1000, max(1, request.limit or 100))
            level = str(request.level or "").lower()
            codes = {"error": "2", "warning": "1", "warn": "1", "info": "0", "all": ""}
            level = codes.get(level, level)
            if level and not level.isdigit():
                raise ValueError("Invalid journal level")
            with self._pool.get_connection() as conn:
                logs = self._rows(
                    conn.api,
                    "LoggerServerRequest",
                    int(mt5manager.EnMTLogRequestMode.MTLogModeStd),
                    int(mt5manager.EnMTLogType.MTLogTypeAll),
                    start,
                    end,
                    "",
                )
            entries = []
            for row in reversed(logs):
                if level and str(row.code) != level:
                    continue
                entries.append(pb.GetJournalLogsResponse.JournalEntry(
                    time=int(row.datetime_msc or row.datetime * 1000),
                    level=str(row.code),
                    source=row.source or "",
                    message=row.message or "",
                ))
                if len(entries) >= limit:
                    break
            return pb.GetJournalLogsResponse(
                ret_code=SUCCESS,
                ret_msg="OK",
                time_now=get_current_timestamp(),
                result=pb.GetJournalLogsResponse.Result(entries=entries),
            )
        except ValueError as e:
            return pb.GetJournalLogsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"Journal query failed: {e}",
                time_now=get_current_timestamp(),
            )
        except Exception as e:
            return pb.GetJournalLogsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Journal query failed: {e}",
                time_now=get_current_timestamp(),
            )

    def GetMarketSummary(self, request, context):
        from mt5_worker import RemoteAPI

        try:
            symbol_filter = request.symbol if request.symbol else None
            group = getattr(request, "group", "") or "*"
            logger.info("GetMarketSummary request (symbol=%s)", symbol_filter or "all")

            positions = None
            pumping = getattr(self, "_pumping", None)
            if pumping is not None and callable(getattr(type(pumping), "get_positions_by_group", None)):
                p_pos = pumping.get_positions_by_group(group)
                if isinstance(p_pos, (list, tuple)):
                    positions = p_pos

            if positions is None:
                with self._pool.get_connection() as conn:
                    api = conn.api
                    if isinstance(api, RemoteAPI) and api.has_real_method("market_summary_stats"):
                        rows = mt5_call_with_timeout(
                            lambda: api.market_summary_stats(group, symbol_filter or ""),
                            timeout=30,
                            operation="market_summary_stats",
                        )
                        summaries = [
                            pb.SymbolSummary(
                                symbol=str(sym),
                                digits=int(digits),
                                position_clients=int(clients),
                                volume_buy_clients=float(buy_vol),
                                volume_sell_clients=float(sell_vol),
                                volume_net=float(buy_vol) - float(sell_vol),
                                price_buy_clients=float(buy_avg),
                                price_sell_clients=float(sell_avg),
                                profit_clients=float(profit),
                                profit_full_clients=float(profit),
                                profit_uncovered=0,
                                profit_uncovered_full=0,
                            )
                            for sym, digits, clients, buy_vol, sell_vol, buy_avg, sell_avg, profit in (rows or ())
                        ]
                        return pb.GetMarketSummaryResponse(
                            ret_code=SUCCESS,
                            ret_msg="success",
                            time_now=get_current_timestamp(),
                            result=pb.GetMarketSummaryResponse.Result(data=summaries),
                        )
                    positions = self._rows(api, "PositionRequestByGroup", group)

            symbol_stats = {}
            for pos in positions:
                symbol = getattr(pos, 'Symbol', '')
                if not symbol:
                    continue
                if symbol_filter and symbol != symbol_filter:
                    continue

                if symbol not in symbol_stats:
                    symbol_stats[symbol] = {
                        'clients': set(),
                        'buy_volume': 0.0,
                        'sell_volume': 0.0,
                        'buy_value': 0.0,
                        'sell_value': 0.0,
                        'profit': 0.0,
                        'digits': getattr(pos, 'Digits', 5),
                    }

                stats = symbol_stats[symbol]
                login = getattr(pos, 'Login', 0)
                if login:
                    stats['clients'].add(login)

                vol_ext = int(getattr(pos, 'VolumeExt', 0) or 0)
                volume = (
                    vol_ext / float(MT5_VOLUME_EXT_SCALE)
                    if vol_ext > 0
                    else float(getattr(pos, 'Volume', 0)) / float(MT5_VOLUME_SCALE)
                )
                price = float(getattr(pos, 'PriceOpen', 0))
                action = getattr(pos, 'Action', POSITION_ACTION_BUY)

                if action == POSITION_ACTION_BUY or str(action) == 'POSITION_BUY':
                    stats['buy_volume'] += volume
                    stats['buy_value'] += price * volume
                else:
                    stats['sell_volume'] += volume
                    stats['sell_value'] += price * volume

                stats['profit'] += float(getattr(pos, 'Profit', 0))

            summaries = []
            for symbol, stats in symbol_stats.items():
                buy_avg = stats['buy_value'] / stats['buy_volume'] if stats['buy_volume'] > 0 else 0
                sell_avg = stats['sell_value'] / stats['sell_volume'] if stats['sell_volume'] > 0 else 0

                summaries.append(pb.SymbolSummary(
                    symbol=symbol,
                    digits=int(stats['digits']),
                    position_clients=len(stats['clients']),
                    volume_buy_clients=stats['buy_volume'],
                    volume_sell_clients=stats['sell_volume'],
                    volume_net=stats['buy_volume'] - stats['sell_volume'],
                    price_buy_clients=buy_avg,
                    price_sell_clients=sell_avg,
                    profit_clients=stats['profit'],
                    profit_full_clients=stats['profit'],
                    profit_uncovered=0,
                    profit_uncovered_full=0,
                ))

            logger.info("GetMarketSummary success: %d symbols, %d total positions", len(summaries), len(positions))
            return pb.GetMarketSummaryResponse(
                ret_code=SUCCESS,
                ret_msg="success",
                time_now=get_current_timestamp(),
                result=pb.GetMarketSummaryResponse.Result(data=summaries)
            )

        except Exception as e:
            logger.error("GetMarketSummary failed: %s", e, exc_info=True)
            return pb.GetMarketSummaryResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"GetMarketSummary failed: {str(e)}",
                time_now=get_current_timestamp(),
                result=pb.GetMarketSummaryResponse.Result(data=[])
            )
