import logging
import multiprocessing
import os
import sys
import threading
import time
from multiprocessing.connection import Connection
from types import SimpleNamespace
from typing import Any, Callable, Dict, Optional

import MT5Manager as mt5manager

logger = logging.getLogger(__name__)

try:
    from metrics import observe_worker_call as _observe_worker_call
    from metrics import observe_worker_kill as _observe_worker_kill
except Exception:

    def _observe_worker_call(method, status, duration):
        pass

    def _observe_worker_kill():
        pass


DEFAULT_TIMEOUT = float(os.getenv("MT5_API_CALL_TIMEOUT", "10"))

# SDK 对象绑定连接，读改写必须在同一个 worker 内完成。
_COMPOUND_OPS: Dict[str, Callable] = {}


def register_compound_op(name: str):
    def _decorator(fn: Callable) -> Callable:
        _COMPOUND_OPS[name] = fn
        return fn

    return _decorator


@register_compound_op("dealer_batch")
def _dealer_batch(api, commands):
    from dealer_batch import execute_dealer_batch
    return execute_dealer_batch(api, commands)


@register_compound_op("request_close_deals")
def _request_close_deals(api, deal_tickets):
    if not deal_tickets:
        return []
    rows = api.DealRequestByTickets(list(deal_tickets))
    if not isinstance(rows, (list, tuple)):
        from mt5_constants import MT_RET_ERR_NOTFOUND
        from mt5_utils import get_mt5_error_code

        if get_mt5_error_code(mt5manager.LastError()) == MT_RET_ERR_NOTFOUND:
            return []
        raise RuntimeError(f"DealRequestByTickets failed: {mt5manager.LastError()}")
    return [
        (
            int(d.Deal),
            int(d.Login),
            int(d.Order),
            int(d.Entry),
            int(d.VolumeExt),
            float(d.Profit),
            int(d.Time),
        )
        for d in rows
    ]


@register_compound_op("order_cancel_batch")
def _order_cancel_batch(api, order_tickets):
    if not order_tickets:
        return []
    res = api.OrderCancelBatch(list(order_tickets))
    if not isinstance(res, (list, tuple)):
        raise RuntimeError(f"OrderCancelBatch failed: {mt5manager.LastError()}")
    return [int(code) for code in res]


@register_compound_op("build_dealer_request")
def _build_dealer_request(api, cmd):
    from dealer_stream import _resolve_dealer_request_fields

    try:
        fields = _resolve_dealer_request_fields(api, cmd)
        return list(fields.items())
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return [("__invalid__", str(exc))]


@register_compound_op("build_dealer_requests_batch")
def _build_dealer_requests_batch(api, cmds):
    from dealer_batch import _index_by_ticket, build_dealer_request_fields

    if not cmds:
        return []
    order_tickets = {
        c["order_ticket"]
        for c in cmds
        if c["op"] in ("ModifyOrder", "CancelOrder")
    }
    position_tickets = {
        c["position_ticket"]
        for c in cmds
        if c["op"] in ("ModifyPosition", "ClosePosition")
    }

    orders = _index_by_ticket(api, "OrderRequestByTickets", order_tickets, "Order")
    positions = _index_by_ticket(api, "PositionRequestByTickets", position_tickets, "Position")

    out = []
    for cmd in cmds:
        try:
            fields = build_dealer_request_fields(cmd, positions, orders)
            out.append(("ok", list(fields.items())))
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            out.append(("invalid", str(exc)))
    return out


@register_compound_op("dealer_send")
def _op_dealer_send(api, fields: dict, wait_timeout: float = 20.0):
    from dealer import send_dealer_request

    return send_dealer_request(api, fields, wait_timeout)


@register_compound_op("dealer_answer")
def _op_dealer_answer(api, fields: dict):
    confirm = mt5manager.MTConfirm(api)
    for k, v in fields.items():
        setattr(confirm, k, v)
    return bool(api.DealerAnswer(confirm))


@register_compound_op("user_add")
def _op_user_add(api, fields: dict, master_password: str, investor_password: str):
    user = mt5manager.MTUser(api)
    for k, v in fields.items():
        setattr(user, k, v)
    ok = api.UserAdd(user, master_password, investor_password)
    if ok is False:
        return {"ok": False}
    return {"ok": True, "assigned_login": user.Login}


@register_compound_op("enable_trading")
def _enable_trading(api, login):
    user = api.UserRequest(login)
    if not user:
        return False
    rights = mt5manager.MTUser.EnUsersRights
    user.Rights = (int(user.Rights) | int(rights.USER_RIGHT_ENABLED)) & ~int(rights.USER_RIGHT_TRADE_DISABLED)
    return bool(api.UserUpdate(user))


@register_compound_op("user_update")
def _op_user_update(api, login: int, changes: dict):
    user = api.UserRequest(login)
    if not user:
        return None
    for k, v in changes.items():
        setattr(user, k, v)
    ok = api.UserUpdate(user)
    if not ok:
        return {"ok": False}
    return {"ok": True, "user": user}


@register_compound_op("group_request_array")
def _op_group_request_array(api, pattern: str):
    groups = api.GroupRequestArray(pattern)
    if not isinstance(groups, (list, tuple)):
        return groups

    result = []
    for group in groups:
        raw_symbols = None
        try:
            raw_symbols = getattr(group, "Symbols", None)
            if callable(raw_symbols):
                raw_symbols = raw_symbols()
        except Exception:
            raw_symbols = None
        if raw_symbols is None:
            try:
                raw_symbols = getattr(group, "symbols", None)
            except Exception:
                raw_symbols = None
        if raw_symbols is None and hasattr(group, "SymbolTotal") and hasattr(group, "SymbolNext"):
            try:
                total = group.SymbolTotal()
                raw_symbols = [group.SymbolNext(i) for i in range(total)] if total else []
            except Exception:
                raw_symbols = None
        if raw_symbols is None and hasattr(group, "SymbolGet"):
            try:
                raw_symbols = group.SymbolGet()
                if not isinstance(raw_symbols, (list, tuple)):
                    raw_symbols = None
            except Exception:
                raw_symbols = None

        projected_symbols = [
            {
                "Path": str(getattr(sym, "Path", None) or getattr(sym, "path", None) or ""),
                "SpreadDiff": int(
                    getattr(sym, "SpreadDiff", None)
                    or getattr(sym, "spreadDiff", None)
                    or getattr(sym, "spread_diff", None)
                    or 0
                ),
                "SpreadDiffBalance": int(
                    getattr(sym, "SpreadDiffBalance", None)
                    or getattr(sym, "spreadDiffBalance", None)
                    or getattr(sym, "spread_diff_balance", None)
                    or 0
                ),
            }
            for sym in (raw_symbols or [])
        ]
        projected_group = {
            "Group": str(getattr(group, "Group", "") or ""),
            "Currency": str(getattr(group, "Currency", "USD") or "USD"),
            "Company": str(getattr(group, "Company", "") or ""),
            "MarginCall": int(getattr(group, "MarginCall", 0) or 0),
            "MarginStopOut": int(getattr(group, "MarginStopOut", 0) or 0),
            "MarginMode": int(getattr(group, "MarginMode", 0) or 0),
            "TradeFlags": int(getattr(group, "TradeFlags", 0) or 0),
            "CurrencyDigits": int(getattr(group, "CurrencyDigits", 0) or 0),
        }
        result.append({"group": projected_group, "symbols": projected_symbols})
    return result


def _extract_sessions(symbol, method_name: str):
    week = []
    method = getattr(symbol, method_name, None)
    for day in range(7):
        sessions = []
        if callable(method):
            for idx in range(10):
                try:
                    s = method(day, idx)
                except Exception as e:
                    logger.warning("_extract_sessions %s day=%d idx=%d failed: %s", method_name, day, idx, e)
                    break
                if s is None or s is False:
                    break
                try:
                    open_attr = getattr(s, "Open", 0)
                    close_attr = getattr(s, "Close", 0)
                    open_v = open_attr() if callable(open_attr) else open_attr
                    close_v = close_attr() if callable(close_attr) else close_attr
                    sessions.append({"open": int(open_v or 0), "close": int(close_v or 0)})
                except Exception as e:
                    logger.warning("_extract_sessions %s day=%d idx=%d read failed: %s", method_name, day, idx, e)
                    break
        week.append(sessions)
    return week


@register_compound_op("symbol_request_full")
def _op_symbol_request_full(api, name: str):
    symbol = api.SymbolRequest(name)
    if not symbol:
        return symbol
    return {
        "symbol": symbol,
        "sessions_trade": _extract_sessions(symbol, "SessionTradeNext"),
        "sessions_quote": _extract_sessions(symbol, "SessionQuoteNext"),
    }


_SNAPSHOT_COLUMNS = {
    "UserRequestByGroup": ("Login", "Group", "Name", "Country", "Leverage"),
    "GroupRequestArray": ("Group", "Currency"),
    "SymbolRequestArray": ("Symbol", "Path", "Point", "Digits", "ContractSize", "CurrencyBase", "CurrencyProfit"),
    "UserAccountRequestArray": (
        "Login", "CurrencyDigits", "Balance", "Credit", "Margin", "MarginFree",
        "MarginLevel", "MarginLeverage", "Profit", "Storage", "Floating", "Equity",
        "SOActivation", "SOTime", "SOLevel", "SOEquity", "SOMargin",
        "BlockedCommission", "BlockedProfit", "MarginInitial", "MarginMaintenance",
        "Assets", "Liabilities",
    ),
    "PositionRequestByGroup": (
        "Login", "Symbol", "Action", "Digits", "DigitsCurrency", "ContractSize",
        "TimeCreate", "TimeUpdate", "PriceOpen", "PriceCurrent", "PriceSL", "PriceTP",
        "Volume", "Profit", "Storage", "RateProfit", "RateMargin",
        "ExpertID", "ExpertPositionID", "Comment", "ActivationMode", "ActivationTime",
        "ActivationPrice", "ActivationFlags", "TimeCreateMsc", "TimeUpdateMsc",
        "Dealer", "Position", "ExternalID", "ModificationFlags", "Reason", "VolumeExt",
    ),
    "OrderRequestByGroup": (
        "Order", "Login", "Symbol", "Type", "VolumeInitial", "VolumeCurrent",
        "VolumeInitialExt", "VolumeCurrentExt", "PriceOrder", "PriceTrigger",
        "PriceCurrent", "PriceSL", "PriceTP", "TimeSetup", "TimeExpiration",
        "TimeDone", "State", "Comment", "ExternalID", "Dealer", "Digits",
        "DigitsCurrency", "ContractSize", "Reason", "TypeFill", "TypeTime",
        "ExpertID", "PositionID", "ActivationMode", "ActivationTime",
        "ActivationPrice", "ActivationFlags", "TimeSetupMsc", "TimeDoneMsc",
        "RateMargin", "PositionByID", "ModificationFlags",
    ),
    "DealRequestByGroup": (
        "Deal", "Order", "Login", "Symbol", "Time", "TimeMsc", "Action", "Entry",
        "Volume", "Price", "Profit", "Storage", "Commission", "Fee", "Digits",
        "DigitsCurrency", "ContractSize", "RateProfit", "RateMargin", "ExpertID",
        "PositionID", "Comment", "ExternalID", "PricePosition", "VolumeClosed",
        "TickValue", "TickSize", "Flags", "Reason", "Gateway", "PriceGateway",
        "Dealer", "PriceSL", "PriceTP", "VolumeExt", "VolumeClosedExt", "Value",
        "MarketBid", "MarketAsk", "MarketLast", "ProfitRaw",
    ),
}

_STRING_SNAPSHOT_FIELDS = frozenset({
    "Country", "Group", "Name", "Currency", "Symbol", "Path", "CurrencyBase",
    "CurrencyProfit", "Comment", "ExternalID", "Gateway",
})


@register_compound_op("snapshot_rows")
def _snapshot_rows(api, operation, *args):
    if operation == "SymbolGetArray":
        fields = _SNAPSHOT_COLUMNS["SymbolRequestArray"]
        rows = api.SymbolGetArray()
        if not rows:
            rows = api.SymbolRequestArray("*", "")
    else:
        fields = _SNAPSHOT_COLUMNS[operation]
        rows = getattr(api, operation)(*args)
    if not isinstance(rows, (tuple, list)):
        return rows
    if len(rows) > 20000:
        raise ValueError(f"{operation} returned an oversized collection")
    if operation in ("UserRequestByGroup", "GroupRequestArray", "SymbolRequestArray", "SymbolGetArray"):
        return [
            {name: getattr(row, name, "") if name == "Country" else getattr(row, name) for name in fields}
            for row in rows
        ]
    return [
        {name: getattr(row, name, "" if name in _STRING_SNAPSHOT_FIELDS else 0) for name in fields}
        for row in rows
    ]


@register_compound_op("tick_history_rows")
def _op_tick_history_rows(api, symbol: str, query_from: int, query_to: int, limit: int = 0):
    from datetime import datetime, timezone
    from mt5_constants import MT_RET_ERR_NOTFOUND
    from mt5_utils import get_mt5_error_code

    raw_ticks = api.TickHistoryRequest(symbol, query_from, query_to)
    if not isinstance(raw_ticks, (list, tuple)):
        if get_mt5_error_code(mt5manager.LastError()) == MT_RET_ERR_NOTFOUND:
            return []
        raise RuntimeError(f"TickHistoryRequest returned no collection: {mt5manager.LastError()}")
    if limit > 0 and len(raw_ticks) > limit:
        raw_ticks = raw_ticks[-limit:]
    rows = []
    for tick in raw_ticks:
        stamp = tick.datetime
        if isinstance(stamp, datetime):
            stamp = (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).timestamp()
        rows.append((
            int(stamp),
            float(tick.bid),
            float(tick.ask),
            int(getattr(tick, "volume", 0)),
            int(getattr(tick, "flags", 0)),
        ))
    return rows


@register_compound_op("users_by_group_rows")
def _op_users_by_group_rows(api, group: str):
    users = api.UserRequestByGroup(group or "*")
    if not isinstance(users, (list, tuple)):
        return []
    return [
        {
            "Login": int(getattr(u, "Login", 0)),
            "Group": str(getattr(u, "Group", "")),
            "Balance": float(getattr(u, "Balance", 0.0)),
            "FirstName": str(getattr(u, "FirstName", "")),
            "LastName": str(getattr(u, "LastName", "")),
            "MiddleName": str(getattr(u, "MiddleName", "")),
            "Email": str(getattr(u, "Email", getattr(u, "EMail", ""))),
            "Phone": str(getattr(u, "Phone", "")),
            "Company": str(getattr(u, "Company", "")),
            "City": str(getattr(u, "City", "")),
            "Leverage": int(getattr(u, "Leverage", 0)),
            "Agent": int(getattr(u, "Agent", 0)),
            "Rights": str(getattr(u, "Rights", "")),
            "Comment": str(getattr(u, "Comment", "")),
            "Registration": int(getattr(u, "Registration", 0)),
            "Credit": float(getattr(u, "Credit", 0.0)),
            "Status": str(getattr(u, "Status", "")),
        }
        for u in users
    ]


@register_compound_op("accounts_by_group_rows")
def _op_accounts_by_group_rows(api, group: str, filter_type: int = 0):
    accounts = api.UserAccountRequestArray(group or "", filter_type)
    if not isinstance(accounts, (list, tuple)):
        return []
    fields = _SNAPSHOT_COLUMNS["UserAccountRequestArray"]
    return [{name: getattr(acc, name, 0) for name in fields} for acc in accounts]


@register_compound_op("symbols_all_rows")
def _op_symbols_all_rows(api):
    raw_symbols = api.SymbolRequestArray("*", "")
    if not isinstance(raw_symbols, (list, tuple)) or not raw_symbols:
        if hasattr(api, "SymbolGetArray"):
            raw_symbols = api.SymbolGetArray()
    if not isinstance(raw_symbols, (list, tuple)):
        return []
    out = []
    for sym in raw_symbols:
        buy_rate = 0.0
        sell_rate = 0.0
        try:
            mri = getattr(sym, "MarginRateInitial", None)
            if callable(mri):
                rb = mri(0)
                rs = mri(1)
                if rb is not False and rb is not None:
                    buy_rate = float(rb)
                if rs is not False and rs is not None:
                    sell_rate = float(rs)
        except Exception:
            pass
        out.append({
            "Symbol": str(getattr(sym, "Name", "") or getattr(sym, "Symbol", "")),
            "Description": str(getattr(sym, "Description", "")),
            "CurrencyBase": str(getattr(sym, "CurrencyBase", "")),
            "CurrencyProfit": str(getattr(sym, "CurrencyProfit", "")),
            "CurrencyMargin": str(getattr(sym, "CurrencyMargin", "")),
            "Digits": int(getattr(sym, "Digits", 2)),
            "Point": float(getattr(sym, "Point", 0.0)),
            "ContractSize": float(getattr(sym, "ContractSize", 0.0)),
            "VolumeMin": int(getattr(sym, "VolumeMin", 0)),
            "VolumeMax": int(getattr(sym, "VolumeMax", 0)),
            "VolumeStep": int(getattr(sym, "VolumeStep", 0)),
            "MarginInitial": float(getattr(sym, "MarginInitial", 0.0)),
            "MarginMaintenance": float(getattr(sym, "MarginMaintenance", 0.0)),
            "Spread": int(getattr(sym, "Spread", 0)),
            "TradeMode": int(getattr(sym, "TradeMode", 0)),
            "StopsLevel": int(getattr(sym, "StopsLevel", 0)),
            "FreezeLevel": int(getattr(sym, "FreezeLevel", 0)),
            "Multiply": float(getattr(sym, "Multiply", 0.0)),
            "TickSize": float(getattr(sym, "TickSize", 0.0)),
            "TickValue": float(getattr(sym, "TickValue", 0.0)),
            "TickBookDepth": int(getattr(sym, "TickBookDepth", 0)),
            "MarginRateInitialBuy": buy_rate,
            "MarginRateInitialSell": sell_rate,
            "CalcMode": int(getattr(sym, "CalcMode", 0)),
            "GTCMode": int(getattr(sym, "GTCMode", 0)),
            "PriceLimitMax": float(getattr(sym, "PriceLimitMax", 0.0)),
            "PriceLimitMin": float(getattr(sym, "PriceLimitMin", 0.0)),
            "PriceSettle": float(getattr(sym, "PriceSettle", 0.0)),
            "FaceValue": float(getattr(sym, "FaceValue", 0.0)),
            "AccruedInterest": float(getattr(sym, "AccruedInterest", 0.0)),
            "TimeStart": int(getattr(sym, "TimeStart", 0)),
            "TimeExpiration": int(getattr(sym, "TimeExpiration", 0)),
            "SwapMode": int(getattr(sym, "SwapMode", 0)),
            "SwapLong": float(getattr(sym, "SwapLong", 0.0)),
            "SwapShort": float(getattr(sym, "SwapShort", 0.0)),
            "Swap3Day": int(getattr(sym, "Swap3Day", 0)),
            "Path": str(getattr(sym, "Path", "")),
            "ISIN": str(getattr(sym, "ISIN", "")),
            "Basis": str(getattr(sym, "Basis", "")),
            "Page": str(getattr(sym, "Page", "")),
            "ColorBackground": int(getattr(sym, "ColorBackground", 0)) & 0xFFFFFF,
            "CurrencyBaseDigits": int(getattr(sym, "CurrencyBaseDigits", 0)),
        })
    return out


def _worker_rows(api, method_name: str, *args):
    from mt5_utils import MT_RET_ERR_NOTFOUND, get_mt5_error_code

    data = getattr(api, method_name)(*args)
    if isinstance(data, (list, tuple)):
        return data
    if (data is None or data is False) and get_mt5_error_code(mt5manager.LastError()) == MT_RET_ERR_NOTFOUND:
        return []
    raise RuntimeError(f"{method_name} did not return a collection")


@register_compound_op("account_summary_stats")
def _op_account_summary_stats(api, group: str):
    import math

    accounts = _worker_rows(api, "UserAccountRequestArray", group or "*", 0)
    positions = _worker_rows(api, "PositionRequestByGroup", group or "*")
    return {
        "total_accounts": len(accounts),
        "active_positions": len(positions),
        "total_balance": math.fsum(float(a.Balance) for a in accounts),
        "total_equity": math.fsum(float(a.Equity) for a in accounts),
        "total_profit": math.fsum(float(a.Profit) for a in accounts),
        "total_margin": math.fsum(float(a.Margin) for a in accounts),
        "total_margin_free": math.fsum(float(a.MarginFree) for a in accounts),
    }


@register_compound_op("currency_summary_stats")
def _op_currency_summary_stats(api, group: str):
    currencies = ("USD", "EUR", "GBP", "JPY", "CHF", "AUD", "CAD", "NZD", "HKD", "SGD", "CNY")

    def _ccy(grp: str) -> str:
        if not grp:
            return "USD"
        up = grp.upper()
        for c in currencies:
            if c in up:
                return c
        return "USD"

    grp = group or "*"
    users = _worker_rows(api, "UserRequestByGroup", grp)
    accounts = _worker_rows(api, "UserAccountRequestArray", grp, 0)
    bal_by_login = {int(a.Login): float(a.Balance) for a in accounts if getattr(a, "Login", 0)}
    stats: Dict[str, list] = {}
    for u in users:
        login = int(getattr(u, "Login", 0))
        if not login:
            continue
        c = _ccy(str(getattr(u, "Group", "")))
        entry = stats.get(c)
        if entry is None:
            stats[c] = [bal_by_login.get(login, 0.0), 1]
        else:
            entry[0] += bal_by_login.get(login, 0.0)
            entry[1] += 1
    return [(c, float(v[0]), int(v[1])) for c, v in stats.items()]


@register_compound_op("market_summary_stats")
def _op_market_summary_stats(api, group: str, symbol_filter: str = ""):
    from mt5_constants import MT5_VOLUME_EXT_SCALE, MT5_VOLUME_SCALE, POSITION_ACTION_BUY

    positions = _worker_rows(api, "PositionRequestByGroup", group or "*")
    sym_stats: Dict[str, dict] = {}
    for pos in positions:
        sym = str(getattr(pos, "Symbol", ""))
        if not sym or (symbol_filter and sym != symbol_filter):
            continue
        st = sym_stats.get(sym)
        if st is None:
            st = {
                "clients": set(),
                "buy_vol": 0.0,
                "sell_vol": 0.0,
                "buy_val": 0.0,
                "sell_val": 0.0,
                "profit": 0.0,
                "digits": int(getattr(pos, "Digits", 5)),
            }
            sym_stats[sym] = st
        login = int(getattr(pos, "Login", 0))
        if login:
            st["clients"].add(login)
        vol_ext = int(getattr(pos, "VolumeExt", 0) or 0)
        vol = vol_ext / float(MT5_VOLUME_EXT_SCALE) if vol_ext > 0 else float(getattr(pos, "Volume", 0)) / float(MT5_VOLUME_SCALE)
        price = float(getattr(pos, "PriceOpen", 0.0))
        action = getattr(pos, "Action", POSITION_ACTION_BUY)
        if action == POSITION_ACTION_BUY or str(action) == "POSITION_BUY":
            st["buy_vol"] += vol
            st["buy_val"] += price * vol
        else:
            st["sell_vol"] += vol
            st["sell_val"] += price * vol
        st["profit"] += float(getattr(pos, "Profit", 0.0))

    return [
        (
            sym,
            st["digits"],
            len(st["clients"]),
            st["buy_vol"],
            st["sell_vol"],
            st["buy_val"] / st["buy_vol"] if st["buy_vol"] > 0 else 0.0,
            st["sell_val"] / st["sell_vol"] if st["sell_vol"] > 0 else 0.0,
            st["profit"],
        )
        for sym, st in sym_stats.items()
    ]


@register_compound_op("generate_report_stats")
def _op_generate_report_stats(api, report_type: str, group: str, start: int, end: int, login: int = 0):
    import math
    from mt5_constants import DEAL_ACTION_BUY, DEAL_ACTION_SELL, MT5_VOLUME_EXT_SCALE, MT5_VOLUME_SCALE

    deals = _worker_rows(api, "DealRequestByGroup", group or "*", start, end)
    count = 0
    profits = []
    commissions = []
    volumes = []
    for d in deals:
        if d.Action not in (DEAL_ACTION_BUY, DEAL_ACTION_SELL):
            continue
        if login and int(d.Login) != login:
            continue
        count += 1
        if report_type == "profit_loss":
            profits.append(float(d.Profit))
            commissions.append(float(d.Commission))
        else:
            vol_ext = getattr(d, "VolumeExt", 0)
            volumes.append(
                vol_ext / float(MT5_VOLUME_EXT_SCALE) if vol_ext else d.Volume / float(MT5_VOLUME_SCALE)
            )
    if report_type == "profit_loss":
        return {
            "total_deals": count,
            "total_profit": math.fsum(profits),
            "total_commission": math.fsum(commissions),
        }
    return {
        "total_deals": count,
        "total_volume_lots": math.fsum(volumes),
    }


@register_compound_op("daily_deals_stats")
def _op_daily_deals_stats(api, group: str, start: int, end: int):
    import math
    from mt5_constants import (
        DEAL_ACTION_BALANCE,
        DEAL_ACTION_BUY,
        DEAL_ACTION_SELL,
        MT5_VOLUME_EXT_SCALE,
        MT5_VOLUME_SCALE,
    )

    deals = _worker_rows(api, "DealRequestByGroup", group or "*", start, end)
    profits = []
    deposits = []
    withdrawals = []
    volumes = []
    for d in deals:
        action = d.Action
        if action in (DEAL_ACTION_BUY, DEAL_ACTION_SELL):
            profits.append(float(d.Profit))
            vol_ext = getattr(d, "VolumeExt", 0)
            volumes.append(
                vol_ext / float(MT5_VOLUME_EXT_SCALE) if vol_ext else d.Volume / float(MT5_VOLUME_SCALE)
            )
        elif action == DEAL_ACTION_BALANCE:
            v = float(d.Profit)
            if v > 0:
                deposits.append(v)
            elif v < 0:
                withdrawals.append(-v)
    return {
        "total_deals": len(deals),
        "total_profit": math.fsum(profits),
        "total_deposit": math.fsum(deposits),
        "total_withdrawal": math.fsum(withdrawals),
        "total_volume_lots": math.fsum(volumes),
    }


@register_compound_op("daily_orders_count")
def _op_daily_orders_count(api, group: str, start: int, end: int):
    return len(_worker_rows(api, "HistoryRequestByGroup", group or "*", start, end))


@register_compound_op("daily_users_count")
def _op_daily_users_count(api, group: str, day: int, end: int):
    users = _worker_rows(api, "UserRequestByGroup", group or "*")
    return sum(day <= int(u.Registration) <= end for u in users)


@register_compound_op("users_total")
def _op_users_total(api):
    entries = api.UserLogins("*") if hasattr(api, "UserLogins") else None
    if not entries and hasattr(api, "UserRequestByGroup"):
        entries = api.UserRequestByGroup("*")
    return len(entries) if isinstance(entries, (list, tuple)) else 0


@register_compound_op("online_users_rows")
def _op_online_users_rows(api):
    rows = api.OnlineGetArray() if hasattr(api, "OnlineGetArray") else None
    if not rows:
        return []
    return [
        {
            "Login": int(getattr(u, "Login", 0)),
            "Group": str(getattr(u, "Group", "")),
            "Address": str(getattr(u, "Address", "")),
            "Time": int(getattr(u, "Time", 0)),
        }
        for u in rows
    ]


@register_compound_op("daily_report_stats")
def _op_daily_report_stats(api, group: str, day: int, end: int):
    import math
    from mt5_constants import (
        DEAL_ACTION_BALANCE,
        DEAL_ACTION_BUY,
        DEAL_ACTION_SELL,
        MT5_VOLUME_EXT_SCALE,
        MT5_VOLUME_SCALE,
    )
    from mt5_utils import MT_RET_ERR_NOTFOUND, get_mt5_error_code

    def _rows(method_name, *args):
        data = getattr(api, method_name)(*args)
        if isinstance(data, (list, tuple)):
            return data
        if (data is None or data is False) and get_mt5_error_code(mt5manager.LastError()) == MT_RET_ERR_NOTFOUND:
            return []
        raise RuntimeError(f"{method_name} did not return a collection")

    deals = _rows("DealRequestByGroup", group, day, end)
    orders = _rows("HistoryRequestByGroup", group, day, end)
    users = _rows("UserRequestByGroup", group)
    profits = []
    deposits = []
    withdrawals = []
    volumes = []
    for d in deals:
        action = d.Action
        if action in (DEAL_ACTION_BUY, DEAL_ACTION_SELL):
            profits.append(float(d.Profit))
            vol_ext = getattr(d, "VolumeExt", 0)
            volumes.append(
                vol_ext / float(MT5_VOLUME_EXT_SCALE) if vol_ext else d.Volume / float(MT5_VOLUME_SCALE)
            )
        elif action == DEAL_ACTION_BALANCE:
            v = float(d.Profit)
            if v > 0:
                deposits.append(v)
            elif v < 0:
                withdrawals.append(-v)
    return {
        "total_orders": len(orders),
        "total_deals": len(deals),
        "total_profit": math.fsum(profits),
        "total_deposit": math.fsum(deposits),
        "total_withdrawal": math.fsum(withdrawals),
        "new_accounts": sum(day <= u.Registration <= end for u in users),
        "total_volume_lots": math.fsum(volumes),
    }


def _serialize_result(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str, bytes)):
        return value
    if type(value).__name__ == "MTLogRecordPy":
        return SimpleNamespace(
            code=int(value.code),
            datetime=int(value.datetime),
            datetime_msc=int(value.datetime_msc),
            source=value.source,
            message=value.message,
        )
    if isinstance(value, (list, tuple)):
        if not value:
            return []
        if all(type(v) in (bool, int, float, str, bytes) for v in value):
            return list(value)
        if all(
            type(v) is tuple and all(type(x) in (bool, int, float, str, bytes) for x in v)
            for v in value
        ):
            return list(value)
        return [_serialize_result(v) for v in value]
    if isinstance(value, dict):
        return SimpleNamespace(**{k: _serialize_result(v) for k, v in value.items()})

    result: Dict[str, Any] = {}
    for name in dir(value):
        if name.startswith("_"):
            continue
        try:
            attr = getattr(value, name)
        except Exception:
            continue
        if callable(attr):
            continue
        try:
            result[name] = _serialize_result(attr)
        except Exception as e:
            logger.warning("Failed to serialize attribute %s: %s", name, e)
    return SimpleNamespace(**result)


def _worker_main(
    conn: Connection,
    host: str,
    port: int,
    login: int,
    password: str,
    pump_mode: int,
    timeout_ms: int,
    api_type: str,
) -> None:
    server_address = f"{host}:{port}"
    try:
        if api_type == "admin":
            api = mt5manager.AdminAPI()
            ok = api.Connect(server_address, login, password, pump_mode, timeout_ms)
        else:
            api = mt5manager.ManagerAPI()
            ok = api.Connect(server_address, login, password, pump_mode, timeout_ms)
    except Exception as e:
        conn.send(("__connect_error__", str(e)))
        return
    if not ok:
        conn.send(("__connect_error__", str(mt5manager.LastError())))
        return

    try:
        available_methods = [name for name in dir(api) if not name.startswith("_")]
        conn.send(("__connected__", available_methods))
        _serve_calls(api, conn)
    finally:
        try:
            api.Disconnect()
        finally:
            conn.close()


def _serve_calls(api, conn):
    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            break

        if msg is None:
            break

        req_id, method_name, args, kwargs = msg

        if method_name == "__simulate_hang__":
            while True:
                pass

        try:
            if method_name in _COMPOUND_OPS:
                result = _COMPOUND_OPS[method_name](api, *args, **kwargs)
            else:
                method = getattr(api, method_name)
                result = method(*args, **kwargs)
            # LastError 属于执行调用的进程，随结果一起回传。
            last_error = mt5manager.LastError()
            conn.send((req_id, "ok", _serialize_result(result), _serialize_result(last_error)))
        except Exception as e:
            conn.send((req_id, "error", str(e), _serialize_result(mt5manager.LastError())))


class WorkerConnection:
    def __init__(
        self,
        host: str,
        port: int,
        login: int,
        password: str,
        pump_mode: int = 0,
        timeout_ms: int = 120000,
        api_type: str = "manager",
        connect_timeout: float = 20.0,
    ):
        self.host = host
        self.port = port
        self.login = login
        self.password = password
        self.pump_mode = pump_mode
        self.timeout_ms = timeout_ms
        self.api_type = api_type
        self._req_counter = 0
        self._call_lock = threading.Lock()
        self._parent_conn: Optional[Connection] = None
        self._process: Optional[multiprocessing.Process] = None
        self.last_error: Any = None
        self.available_methods: frozenset = frozenset()
        self._spawn(max(60.0, connect_timeout) if pump_mode & 0x200 else connect_timeout)

    def _spawn(self, connect_timeout: float) -> None:
        parent_conn, child_conn = multiprocessing.Pipe(duplex=True)
        proc = multiprocessing.Process(
            target=_worker_main,
            args=(
                child_conn,
                self.host,
                self.port,
                self.login,
                self.password,
                self.pump_mode,
                self.timeout_ms,
                self.api_type,
            ),
            daemon=True,
        )
        proc.start()
        child_conn.close()

        self._parent_conn = parent_conn
        self._process = proc
        try:
            if not parent_conn.poll(timeout=connect_timeout):
                raise TimeoutError(f"Worker did not connect within {connect_timeout}s")
            tag, payload = parent_conn.recv()
            if tag != "__connected__":
                raise ConnectionError(f"Worker failed to connect to MT5: {payload}")
        except Exception:
            self._kill()
            raise
        self.available_methods = frozenset(payload or ())
        logger.info(
            "Worker process spawned: pid=%s api_type=%s start_method=%s",
            proc.pid,
            self.api_type,
            multiprocessing.get_start_method(),
        )

    def call(
        self, method_name: str, args: tuple = (), kwargs: Optional[dict] = None, timeout: float = DEFAULT_TIMEOUT
    ) -> Any:
        _start = time.monotonic()
        try:
            if not self._call_lock.acquire(blocking=False):
                raise RuntimeError("A worker cannot serve concurrent SDK calls")
            try:
                self.last_error = None
                result = self._call_inner(method_name, args, kwargs, timeout)
            finally:
                self._call_lock.release()
            _observe_worker_call(method_name, "ok", time.monotonic() - _start)
            return result
        except TimeoutError:
            _observe_worker_call(method_name, "timeout", time.monotonic() - _start)
            raise
        except RuntimeError as e:
            status = "broken" if "pipe broken" in str(e) or "not alive" in str(e) else "error"
            _observe_worker_call(method_name, status, time.monotonic() - _start)
            raise

    def _call_inner(self, method_name: str, args: tuple, kwargs: Optional[dict], timeout: float) -> Any:
        if self._process is None or not self._process.is_alive():
            raise RuntimeError("Worker process is not alive")
        kwargs = kwargs or {}
        self._req_counter += 1
        req_id = self._req_counter
        try:
            self._parent_conn.send((req_id, method_name, args, kwargs))
        except (BrokenPipeError, OSError) as e:
            self._kill()
            raise RuntimeError(f"Worker pipe broken while sending '{method_name}': {e}")

        if not self._parent_conn.poll(timeout=timeout):
            self._kill()
            raise TimeoutError(f"Worker call '{method_name}' timed out after {timeout}s (worker killed)")

        try:
            _resp_id, status, payload, last_error = self._parent_conn.recv()
        except (EOFError, OSError) as e:
            self._kill()
            raise RuntimeError(f"Worker pipe broken while receiving '{method_name}' response: {e}")

        if _resp_id != req_id or status not in ("ok", "error"):
            self._kill()
            raise RuntimeError(f"Unexpected worker reply for {method_name} (request {req_id})")
        self.last_error = last_error
        if status == "error":
            raise RuntimeError(f"Worker call '{method_name}' failed: {payload}")
        return payload

    def _kill(self) -> None:
        if self._process is None:
            return
        _observe_worker_kill()
        logger.warning("Killing hung/broken worker pid=%s", self._process.pid)
        try:
            self._process.terminate()
            self._process.join(timeout=3)
            if self._process.is_alive():
                logger.warning("Worker pid=%s ignored SIGTERM, sending SIGKILL", self._process.pid)
                self._process.kill()
                self._process.join(timeout=3)
        except Exception as e:
            logger.warning("Error killing worker: %s", e)
        self._process = None
        self._parent_conn.close()
        self._parent_conn = None

    def is_alive(self) -> bool:
        return self._process is not None and self._process.is_alive()

    def close(self) -> None:
        if self._process is None:
            return
        try:
            self._parent_conn.send(None)
            self._process.join(timeout=3)
        except Exception:
            pass
        if self._process is not None and self._process.is_alive():
            self._kill()
        else:
            self._process = None
            self._parent_conn.close()
            self._parent_conn = None


_current_worker_conn = threading.local()


def set_current_worker_conn(worker_conn: Optional["WorkerConnection"]) -> None:
    _current_worker_conn.conn = worker_conn


def clear_current_worker_conn() -> None:
    _current_worker_conn.conn = None


_last_error_shim_installed = False


def install_last_error_shim() -> None:
    global _last_error_shim_installed
    if _last_error_shim_installed:
        return
    import MT5Manager as mt5manager

    _real_last_error = mt5manager.LastError

    def _shimmed_last_error():
        conn = getattr(_current_worker_conn, "conn", None)
        if conn is not None:
            return conn.last_error
        return _real_last_error()

    mt5manager.LastError = _shimmed_last_error
    _last_error_shim_installed = True
    logger.info("Installed mt5manager.LastError() shim for subprocess-isolated connections")


class RemoteAPI:
    def __init__(self, worker_conn: WorkerConnection, default_timeout: float = DEFAULT_TIMEOUT):
        self._worker_conn = worker_conn
        self._default_timeout = default_timeout

    def snapshot_call(self, operation, args, timeout):
        if (
            operation == "SymbolRequestArray"
            and args == ("*", "")
            and self._worker_conn.pump_mode & 0x200
            and self.has_real_method("SymbolGetArray")
        ):
            return self._worker_conn.call("snapshot_rows", ("SymbolGetArray",), timeout=timeout)
        if operation in _SNAPSHOT_COLUMNS:
            return self._worker_conn.call("snapshot_rows", (operation, *args), timeout=timeout)
        return self._worker_conn.call(operation, args, timeout=timeout)

    def __getattr__(self, method_name: str):
        def _call(*args, **kwargs):
            explicit_timeout = kwargs.pop("_timeout", None)
            if explicit_timeout is not None:
                timeout = explicit_timeout
            else:
                ambient_timeout = getattr(_current_worker_conn, "timeout", None)
                timeout = ambient_timeout if ambient_timeout is not None else self._default_timeout
            return self._worker_conn.call(method_name, args, kwargs, timeout=timeout)

        return _call

    def has_real_method(self, method_name: str) -> bool:
        return method_name in _COMPOUND_OPS or method_name in self._worker_conn.available_methods


def run_spike_selftest() -> dict:
    report: dict = {
        "start_method": multiprocessing.get_start_method(),
        "platform": sys.platform,
    }

    host = os.environ.get("MT5_ACCESS_SERVER", "localhost")
    port = int(os.environ.get("MT5_PORT", 443))
    login = int(os.environ.get("MANAGER_LOGIN") or 0)
    password = os.environ.get("MANAGER_PASSWORD", "")

    t0 = time.time()
    try:
        worker = WorkerConnection(host, port, login, password)
    except Exception as e:
        report["connect_ok"] = False
        report["connect_error"] = str(e)
        return report
    report["connect_ok"] = True
    report["connect_elapsed_s"] = round(time.time() - t0, 3)

    try:
        t1 = time.time()
        total = worker.call("UserTotal", timeout=10)
        report["user_total_ok"] = True
        report["user_total_value"] = total
        report["user_total_elapsed_s"] = round(time.time() - t1, 3)
    except Exception as e:
        report["user_total_ok"] = False
        report["user_total_error"] = str(e)

    try:
        t2 = time.time()
        try:
            worker.call("__simulate_hang__", timeout=5)
            report["hang_timeout_triggered"] = False
        except TimeoutError:
            elapsed = time.time() - t2
            report["hang_timeout_triggered"] = True
            report["hang_timeout_elapsed_s"] = round(elapsed, 3)
            report["hang_timeout_bounded"] = elapsed < 8.0
        report["worker_killed"] = not worker.is_alive()
    except Exception as e:
        report["hang_test_error"] = str(e)

    try:
        t3 = time.time()
        worker2 = WorkerConnection(host, port, login, password)
        total2 = worker2.call("UserTotal", timeout=10)
        report["respawn_ok"] = True
        report["respawn_user_total_value"] = total2
        report["respawn_elapsed_s"] = round(time.time() - t3, 3)

        proxy_api = RemoteAPI(worker2)
        try:
            user_dict = proxy_api.UserGet(login)
            report["remote_api_proxy_ok"] = True
            report["remote_api_proxy_result_type"] = type(user_dict).__name__
        except Exception as e:
            report["remote_api_proxy_ok"] = False
            report["remote_api_proxy_error"] = str(e)

        worker2.close()
    except Exception as e:
        report["respawn_ok"] = False
        report["respawn_error"] = str(e)

    return report
