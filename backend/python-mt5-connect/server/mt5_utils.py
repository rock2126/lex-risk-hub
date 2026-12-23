import calendar
import logging
import re
import threading
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Tuple

import MT5Manager as mt5manager
import pb2 as pb

logger = logging.getLogger(__name__)

SUCCESS = 0
ERROR_NONE = 1
ERROR_GENERIC = 2
ERROR_INVALID_PARAM = 3
ERROR_INVALID_DATA = 4
ERROR_NETWORK = 7
ERROR_PERMISSIONS = 8
ERROR_TIMEOUT = 9
ERROR_NOT_FOUND = 13

ERROR_ACCOUNT_INVALID = 1001
ERROR_ACCOUNT_DISABLED = 1002

ERROR_USER_LOGIN_EXHAUSTED = 3002
ERROR_USER_LOGIN_PROHIBITED = 3003
ERROR_USER_EXISTS = 3004
ERROR_USER_NOT_FOUND = 13
ERROR_INSUFFICIENT_BALANCE = 10019

GOOD_RET_CODES = [
    10008,
    10009,
]

MT5_TRADE_RETCODES = {
    0: "Success",
    1: "Success, no data",
    2: "Generic error",
    3: "Invalid parameter",
    4: "Invalid data",
    5: "Disk error",
    6: "Memory error",
    7: "Network error",
    8: "Permission denied",
    9: "Timeout",
    10: "No connection",
    11: "Not found",
    12: "Partial",
    13: "Not found",
    14: "Canceled",
    15: "Not supported",
    10004: "Requote",
    10006: "Request rejected",
    10007: "Request canceled by trader",
    10008: "Order placed",
    10009: "Request completed",
    10010: "Only part of the request was completed",
    10011: "Request processing error",
    10012: "Request canceled by timeout",
    10013: "Invalid request",
    10014: "Invalid volume",
    10015: "Invalid price",
    10016: "Invalid stops",
    10017: "Trade is disabled",
    10018: "Market is closed",
    10019: "Not enough money",
    10020: "Prices changed",
    10021: "No quotes to process the request",
    10022: "Invalid order expiration date",
    10023: "Order state changed",
    10024: "Too frequent requests",
    10025: "No changes in request",
    10026: "Autotrading disabled by server",
    10027: "Autotrading disabled by client",
    10028: "Request locked for processing",
    10029: "Order or position frozen",
    10030: "Invalid order filling type",
    10031: "No connection with the trade server",
    10032: "Operation is allowed only for live accounts",
    10033: "Pending orders limit reached",
    10034: "Volume limit for symbol reached",
    10035: "Incorrect or prohibited order type",
    10036: "Position already closed",
    10038: "Close volume exceeds position volume",
    10039: "Close order already exists for position",
    10040: "Open positions limit reached",
    10041: "Pending order activation rejected",
    10042: "Only long positions allowed",
    10043: "Only short positions allowed",
    10044: "Only position closing allowed",
    10045: "Position closing only by FIFO rule",
    10046: "Opposite positions disabled",
}

MT5_TRADE_RETCODES_ZH = {
    0: "成功",
    1: "成功，无数据",
    2: "系统内部错误",
    3: "参数无效",
    4: "数据格式错误",
    5: "磁盘错误",
    6: "内存错误",
    7: "网络错误",
    8: "权限不足",
    9: "超时",
    10: "无连接",
    11: "未找到",
    12: "部分完成",
    13: "未找到",
    14: "已取消",
    15: "不支持",
    10004: "重新报价",
    10006: "请求被拒绝",
    10007: "请求被用户取消",
    10008: "挂单已提交",
    10009: "请求已完成",
    10010: "部分成交",
    10011: "请求处理错误",
    10012: "请求因超时被取消",
    10013: "无效请求",
    10014: "交易量无效",
    10015: "价格无效",
    10016: "止损/止盈无效",
    10017: "交易已禁用",
    10018: "市场已关闭",
    10019: "余额不足",
    10020: "价格已变动",
    10021: "无报价",
    10022: "到期时间无效",
    10023: "订单状态已变更",
    10024: "请求过于频繁",
    10025: "请求无任何变更",
    10026: "服务器禁止自动交易",
    10027: "客户端禁止自动交易",
    10028: "请求正在处理中",
    10029: "订单/头寸已被冻结",
    10030: "成交类型无效",
    10031: "交易服务器连接断开",
    10032: "仅限真实账户",
    10033: "挂单数量已达上限",
    10034: "品种交易量已达上限",
    10035: "订单类型错误或被禁止",
    10036: "头寸已平仓",
    10038: "平仓量超过持仓量",
    10039: "该头寸已存在平仓订单",
    10040: "持仓数量已达上限",
    10041: "挂单激活被拒绝",
    10042: "仅允许做多",
    10043: "仅允许做空",
    10044: "仅允许平仓",
    10045: "须按FIFO规则平仓",
    10046: "禁止持有反向头寸",
}


def get_mt5_retcode_desc(code: int) -> str:
    en = MT5_TRADE_RETCODES.get(code)
    if en is None:
        return f"Unknown code {code}"
    zh = MT5_TRADE_RETCODES_ZH.get(code)
    return f"{en} ({zh})" if zh else en


MT5_TRADE_RETCODE_HINTS = {
    10006: "请求被拒绝: 检查账户交易权限与品种报价是否正常",
    10013: "常见原因: 账户不存在于本 MT5 服务器、品种名错误、"
           "账户组无该品种交易权限，或请求字段不合法",
    10014: "手数不合法: 检查 volume 是否符合品种的 volume_min/step/max",
    10015: "价格不合法: 市价单 price 应传 0，挂单需给出合理触发价",
    10016: "止损/止盈参数错误: 检查 SL/TP 与当前价的距离限制",
    10017: "交易被禁用: 账户禁止交易位，或组的 Symbols 交易权限是 Default，"
           "需在 MT5 Administrator 改为 Full access",
    10018: "品种休市: 周末外汇休市，可改用 BTCUSD 等 7×24 加密品种",
    10019: "资金不足: 先入金再下单",
    10021: "无报价: 行情源未提供该品种报价，检查品种名与行情源状态",
}


def get_mt5_retcode_hint(code) -> str:
    try:
        return MT5_TRADE_RETCODE_HINTS.get(int(code), "")
    except (TypeError, ValueError):
        return ""


def get_current_timestamp():
    import time
    return int(time.time())


def lots_to_volume(lots: float, scale: int = 10000) -> int:
    value = Decimal(str(lots))
    if not value.is_finite() or value < 0:
        raise ValueError("Volume must be finite and non-negative")
    return int((value * scale).to_integral_value(rounding=ROUND_HALF_UP))


def validate_password(password):
    if not password:
        return False, "密码不能为空"

    if len(password) < 8:
        return False, "密码长度至少8位"
    if len(password) > 16:
        return False, "密码长度不能超过16位"

    if not re.search(r"[a-z]", password):
        return False, "密码必须包含小写字母"

    if not re.search(r"[A-Z]", password):
        return False, "密码必须包含大写字母"

    if not re.search(r"[0-9]", password):
        return False, "密码必须包含数字"

    if not re.search(r"[!@#$%^&*()\-_=+\[\]{}|;:'\",.<>/?]", password):
        return False, "密码必须包含特殊字符"
    return True, ""

def get_mt5_error_code(mt5_error):
    if not mt5_error or len(mt5_error) < 2:
        return ERROR_GENERIC

    error_code = mt5_error[1]
    
    if hasattr(error_code, 'value'):
        return error_code.value
    
    return int(error_code) if error_code else ERROR_GENERIC


def get_mt5_error_message(mt5_error):
    if not mt5_error:
        return "MT5 API错误"
    
    if len(mt5_error) >= 3 and mt5_error[2]:
        return str(mt5_error[2])
    
    if len(mt5_error) < 2:
        return "MT5 API错误"

    error_code = mt5_error[1]
    
    code_value = error_code.value if hasattr(error_code, 'value') else int(error_code)

    error_messages = {
        0: "成功",
        1: "成功，无数据",
        2: "通用错误",
        3: "无效参数",
        4: "无效数据",
        7: "网络错误",
        8: "权限不足",
        9: "超时",
        10: "无连接",
        13: "未找到",
        1001: "账户无效",
        1002: "账户已禁用",
        1020: "未知账户",
        3002: "服务器无可用登录账号",
        3003: "登录号在另一台服务器上被保留",
        3004: "该登录账号已存在",
        3008: "账户有未平仓头寸",
        10019: "账户余额不足",
        10017: "交易已禁用",
        10018: "市场已关闭",
    }
    return error_messages.get(code_value, f"MT5错误码: {code_value}")


def build_user_detail(user):
    account = None
    if hasattr(user, "Account"):
        account = build_mt_account(user.Account)
    return pb.UserDetail(
        login=int(getattr(user, "Login", 0)),
        group=str(getattr(user, "Group", "")),
        balance=float(getattr(user, "Balance", 0.0)),
        name=f"{getattr(user, 'FirstName', '')} {getattr(user, 'LastName', '')}".strip(),
        email=str(getattr(user, "Email", "")),
        first_name=str(getattr(user, 'FirstName', '')),
        last_name=str(getattr(user, 'LastName', '')),
        middle_name=str(getattr(user, 'MiddleName', '')),
        phone=str(getattr(user, 'Phone', '')),
        company=str(getattr(user, 'Company', '')),
        city=str(getattr(user, 'City', '')),
        leverage=int(getattr(user, 'Leverage', 0)),
        agent=int(getattr(user, 'Agent', 0)),
        rights=str(getattr(user, 'Rights', '')),
        comment=str(getattr(user, 'Comment', '')),
        registration=int(getattr(user, 'Registration', 0)),
        credit=float(getattr(user, 'Credit', 0.0)),
        status=str(getattr(user, 'Status', '')),
        account=account,
    )


def build_account_detail(user) -> pb.AccountDetail:
    return pb.AccountDetail(
        login=int(getattr(user, "Login", 0)),
        balance=float(getattr(user, "Balance", 0.0)),
        equity=float(getattr(user, "Equity", getattr(user, "Balance", 0.0))),
        margin=float(getattr(user, "Margin", 0.0)),
        free_margin=float(getattr(user, "MarginFree", 0.0)),
        profit=float(getattr(user, "Profit", 0.0)),
    )


def build_mt_account(account) -> pb.MTAccount:
    return pb.MTAccount(
        login=int(getattr(account, "Login", 0)),
        currency_digits=int(getattr(account, "CurrencyDigits", 2)),
        balance=float(getattr(account, "Balance", 0.0)),
        credit=float(getattr(account, "Credit", 0.0)),
        margin=float(getattr(account, "Margin", 0.0)),
        margin_free=float(getattr(account, "MarginFree", 0.0)),
        margin_level=float(getattr(account, "MarginLevel", 0.0)),
        margin_leverage=int(getattr(account, "MarginLeverage", 0)),
        profit=float(getattr(account, "Profit", 0.0)),
        storage=float(getattr(account, "Storage", 0.0)),
        floating=float(getattr(account, "Floating", 0.0)),
        equity=float(getattr(account, "Equity", 0.0)),
        so_activation=int(getattr(account, "SOActivation", 0)),
        so_time=int(getattr(account, "SOTime", 0)),
        so_level=float(getattr(account, "SOLevel", 0.0)),
        so_equity=float(getattr(account, "SOEquity", 0.0)),
        so_margin=float(getattr(account, "SOMargin", 0.0)),
        blocked_commission=float(getattr(account, "BlockedCommission", 0.0)),
        blocked_profit=float(getattr(account, "BlockedProfit", 0.0)),
        margin_initial=float(getattr(account, "MarginInitial", 0.0)),
        margin_maintenance=float(getattr(account, "MarginMaintenance", 0.0)),
        assets=float(getattr(account, "Assets", 0.0)),
        liabilities=float(getattr(account, "Liabilities", 0.0)),
    )


def build_mt_user(user) -> pb.MTUser:
    account = None
    if hasattr(user, "Account"):
        account = build_mt_account(user.Account)
    return pb.MTUser(
        login=int(getattr(user, "Login", 0)),
        group=str(getattr(user, "Group", "")),
        name=f"{getattr(user, 'FirstName', '')} {getattr(user, 'LastName', '')}".strip(),
        email=str(getattr(user, "Email", "")),
        first_name=str(getattr(user, 'FirstName', '')),
        last_name=str(getattr(user, 'LastName', '')),
        middle_name=str(getattr(user, 'MiddleName', '')),
        phone=str(getattr(user, 'Phone', '')),
        company=str(getattr(user, 'Company', '')),
        city=str(getattr(user, 'City', '')),
        leverage=int(getattr(user, 'Leverage', 0)),
        agent=int(getattr(user, 'Agent', 0)),
        rights=str(getattr(user, 'Rights', '')),
        comment=str(getattr(user, 'Comment', '')),
        registration=int(getattr(user, 'Registration', 0)),
        credit=float(getattr(user, 'Credit', 0.0)),
        status=str(getattr(user, 'Status', '')),
        account=account,
    )


def build_mt_order(order) -> pb.MTOrder:
    return pb.MTOrder(
        order=int(getattr(order, "Order", 0)),
        login=int(getattr(order, "Login", 0)),
        symbol=str(getattr(order, "Symbol", "")),
        type=str(getattr(order, "Type", "")),
        volume_initial_lots=int(getattr(order, "VolumeInitial", 0)) / 10000.0,
        volume_current_lots=int(getattr(order, "VolumeCurrent", 0)) / 10000.0,
        price_order=float(getattr(order, "PriceOrder", 0.0)),
        price_trigger=float(getattr(order, "PriceTrigger", 0.0)),
        price_current=float(getattr(order, "PriceCurrent", 0.0)),
        price_sl=float(getattr(order, "PriceSL", 0.0)),
        price_tp=float(getattr(order, "PriceTP", 0.0)),
        time_setup=int(getattr(order, "TimeSetup", 0)),
        time_expiration=int(getattr(order, "TimeExpiration", 0)),
        time_done=int(getattr(order, "TimeDone", 0)),
        state=str(getattr(order, "State", "")),
        comment=str(getattr(order, "Comment", "")),
        external_id=str(getattr(order, "ExternalID", "")),
        print=order.Print() if hasattr(order, "Print") and callable(getattr(order, "Print")) else "",
        dealer=int(getattr(order, "Dealer", 0)),
        digits=int(getattr(order, "Digits", 0)),
        digits_currency=int(getattr(order, "DigitsCurrency", 0)),
        contract_size=float(getattr(order, "ContractSize", 0.0)),
        reason=str(getattr(order, "Reason", "")),
        type_fill=str(getattr(order, "TypeFill", "")),
        type_time=str(getattr(order, "TypeTime", "")),
        volume_initial=float(getattr(order, "VolumeInitial", 0)),
        volume_current=float(getattr(order, "VolumeCurrent", 0)),
        expert_id=int(getattr(order, "ExpertID", 0)),
        position_id=int(getattr(order, "PositionID", 0)),
        activation_mode=str(getattr(order, "ActivationMode", "")),
        activation_time=int(getattr(order, "ActivationTime", 0)),
        activation_price=float(getattr(order, "ActivationPrice", 0.0)),
        activation_flags=str(getattr(order, "ActivationFlags", "")),
        time_setup_msc=int(getattr(order, "TimeSetupMsc", 0)),
        time_done_msc=int(getattr(order, "TimeDoneMsc", 0)),
        rate_margin=float(getattr(order, "RateMargin", 0.0)),
        position_by_id=int(getattr(order, "PositionByID", 0)),
        modification_flags=str(getattr(order, "ModificationFlags", "")),
        volume_initial_ext=float(getattr(order, "VolumeInitialExt", 0)),
        volume_current_ext=float(getattr(order, "VolumeCurrentExt", 0)),
    )


def build_mt_request(request) -> pb.MTRequest:
    return pb.MTRequest(
        id=int(getattr(request, "ID", 0)),
        login=int(getattr(request, "Login", 0)),
        symbol=str(getattr(request, "Symbol", "")),
        type=str(getattr(request, "Type", "")),
        volume=float(getattr(request, "Volume", 0.0)),
        price=float(getattr(request, "PriceOrder", 0.0)),
        sl=float(getattr(request, "SL", 0.0)),
        tp=float(getattr(request, "TP", 0.0)),
        comment=str(getattr(request, "Comment", "")),
        time_expiration=int(getattr(request, "TimeExpiration", 0)),
    )


def build_session(session) -> pb.MTConSymbolSession:
    open_val = int(getattr(session, "Open", 0))
    close_val = int(getattr(session, "Close", 0))
    return pb.MTConSymbolSession(
        open=open_val,
        open_hours=open_val // 60,
        open_minutes=open_val % 60,
        close=close_val,
        close_hours=close_val // 60,
        close_minutes=close_val % 60,
    )


def build_sessions(symbol, method_name: str) -> pb.MTConSymbolSessions:
    result = pb.MTConSymbolSessions()
    
    if not hasattr(symbol, method_name):
        return result
    
    method = getattr(symbol, method_name)
    
    day_fields = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday']
    
    for day_idx, day_name in enumerate(day_fields):
        sessions = []
        idx = 0
        while True:
            try:
                session = method(day_idx, idx)
                if session is None or session is False:
                    break
                sessions.append(build_session(session))
                idx += 1
                if idx >= 10:
                    break
            except Exception:
                break
        
        if sessions:
            getattr(result, day_name).extend(sessions)
    
    return result


def build_sessions_from_extracted(week) -> pb.MTConSymbolSessions:
    result = pb.MTConSymbolSessions()
    day_fields = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday']
    for day_idx, day_name in enumerate(day_fields):
        day_list = week[day_idx] if week is not None and len(week) > day_idx else []
        sessions = []
        for s in (day_list or []):
            if isinstance(s, dict):
                open_val, close_val = int(s.get('open', 0)), int(s.get('close', 0))
            else:
                open_val, close_val = int(getattr(s, 'open', 0)), int(getattr(s, 'close', 0))
            sessions.append(pb.MTConSymbolSession(
                open=open_val,
                open_hours=open_val // 60,
                open_minutes=open_val % 60,
                close=close_val,
                close_hours=close_val // 60,
                close_minutes=close_val % 60,
            ))
        if sessions:
            getattr(result, day_name).extend(sessions)
    return result


def build_mt_con_symbol(symbol, sessions_trade=None, sessions_quote=None) -> pb.MTConSymbol:
    symbol_name = getattr(symbol, "Name", "") or getattr(symbol, "Symbol", "")
    
    volume_min_raw = getattr(symbol, "VolumeMin", 0)
    volume_max_raw = getattr(symbol, "VolumeMax", 0)
    volume_step_raw = getattr(symbol, "VolumeStep", 0)
    
    margin_rate_initial_buy = 0.0
    margin_rate_initial_sell = 0.0
    
    try:
        if hasattr(symbol, "MarginRateInitial"):
            rate_buy = symbol.MarginRateInitial(0)
            rate_sell = symbol.MarginRateInitial(1)
            if rate_buy is not False and rate_buy is not None:
                margin_rate_initial_buy = float(rate_buy)
            if rate_sell is not False and rate_sell is not None:
                margin_rate_initial_sell = float(rate_sell)
    except Exception as e:
        logger.warning("Failed to get margin rates for %s: %s", symbol_name, e)
    
    return pb.MTConSymbol(
        symbol=str(symbol_name),
        description=str(getattr(symbol, "Description", "")),
        currency_base=str(getattr(symbol, "CurrencyBase", "")),
        currency_profit=str(getattr(symbol, "CurrencyProfit", "")),
        currency_margin=str(getattr(symbol, "CurrencyMargin", "")),
        digits=int(getattr(symbol, "Digits", 2)),
        point=float(getattr(symbol, "Point", 0.0)),
        contract_size=float(getattr(symbol, "ContractSize", 0.0)),
        volume_min=float(volume_min_raw) / 10000.0 if volume_min_raw else 0.0,
        volume_max=float(volume_max_raw) / 10000.0 if volume_max_raw else 0.0,
        volume_step=float(volume_step_raw) / 10000.0 if volume_step_raw else 0.0,
        margin_initial=float(getattr(symbol, "MarginInitial", 0.0)),
        margin_maintenance=float(getattr(symbol, "MarginMaintenance", 0.0)),
        spread=int(getattr(symbol, "Spread", 0)),
        trade_mode=int(getattr(symbol, "TradeMode", 0)),
        stops_level=int(getattr(symbol, "StopsLevel", 0)),
        freeze_level=int(getattr(symbol, "FreezeLevel", 0)),
        
        multiply=float(getattr(symbol, "Multiply", 0.0)),
        tick_size=float(getattr(symbol, "TickSize", 0.0)),
        tick_value=float(getattr(symbol, "TickValue", 0.0)),
        tick_book_depth=int(getattr(symbol, "TickBookDepth", 0)),
        
        margin_rate_initial_buy=margin_rate_initial_buy,
        margin_rate_initial_sell=margin_rate_initial_sell,
        
        calc_mode=int(getattr(symbol, "CalcMode", 0)),
        gtc_mode=int(getattr(symbol, "GTCMode", 0)),
        
        price_limit_max=float(getattr(symbol, "PriceLimitMax", 0.0)),
        price_limit_min=float(getattr(symbol, "PriceLimitMin", 0.0)),
        price_settle=float(getattr(symbol, "PriceSettle", 0.0)),
        
        face_value=float(getattr(symbol, "FaceValue", 0.0)),
        accrued_interest=float(getattr(symbol, "AccruedInterest", 0.0)),
        
        time_start=int(getattr(symbol, "TimeStart", 0)),
        time_expiration=int(getattr(symbol, "TimeExpiration", 0)),
        
        swap_mode=int(getattr(symbol, "SwapMode", 0)),
        swap_long=float(getattr(symbol, "SwapLong", 0.0)),
        swap_short=float(getattr(symbol, "SwapShort", 0.0)),
        swap_3day=int(getattr(symbol, "Swap3Day", 0)),
        
        sessions_trade=build_sessions_from_extracted(sessions_trade) if sessions_trade is not None else build_sessions(symbol, "SessionTradeNext"),
        sessions_quote=build_sessions_from_extracted(sessions_quote) if sessions_quote is not None else build_sessions(symbol, "SessionQuoteNext"),
        
        path=str(getattr(symbol, "Path", "")),
        isin=str(getattr(symbol, "ISIN", "")),
        basis=str(getattr(symbol, "Basis", "")),
        page=str(getattr(symbol, "Page", "")),
        color_background=int(getattr(symbol, "ColorBackground", 0)) & 0xFFFFFF,
        currency_base_digits=int(getattr(symbol, "CurrencyBaseDigits", 0)),
    )


def build_mt_tick_short(tick) -> pb.MTTickShort:
    return pb.MTTickShort(
        time=int(getattr(tick, "datetime", 0)),
        bid=float(getattr(tick, "bid", 0.0)),
        ask=float(getattr(tick, "ask", 0.0)),
        volume=int(getattr(tick, "volume", 0)),
        flags=int(getattr(tick, "flags", 0)),
    )


def mt5_error() -> Optional[Tuple[int, int, str]]:
    error = mt5manager.LastError()
    if error and len(error) >= 2 and error[0] != 0:
        return error
    return None


def resolve_order_type(type_str: str):
    name_mapping = {
        "buy": mt5manager.MTOrder.EnOrderType.OP_BUY,
        "sell": mt5manager.MTOrder.EnOrderType.OP_SELL,
        "buylimit": mt5manager.MTOrder.EnOrderType.OP_BUY_LIMIT,
        "selllimit": mt5manager.MTOrder.EnOrderType.OP_SELL_LIMIT,
        "buystop": mt5manager.MTOrder.EnOrderType.OP_BUY_STOP,
        "sellstop": mt5manager.MTOrder.EnOrderType.OP_SELL_STOP,
        "buystoplimit": mt5manager.MTOrder.EnOrderType.OP_BUY_STOP_LIMIT,
        "sellstoplimit": mt5manager.MTOrder.EnOrderType.OP_SELL_STOP_LIMIT,
    }
    
    number_mapping = {
        "0": mt5manager.MTOrder.EnOrderType.OP_BUY,
        "1": mt5manager.MTOrder.EnOrderType.OP_SELL,
        "2": mt5manager.MTOrder.EnOrderType.OP_BUY_LIMIT,
        "3": mt5manager.MTOrder.EnOrderType.OP_SELL_LIMIT,
        "4": mt5manager.MTOrder.EnOrderType.OP_BUY_STOP,
        "5": mt5manager.MTOrder.EnOrderType.OP_SELL_STOP,
        "6": mt5manager.MTOrder.EnOrderType.OP_BUY_STOP_LIMIT,
        "7": mt5manager.MTOrder.EnOrderType.OP_SELL_STOP_LIMIT,
    }
    
    key = (type_str or "").strip().lower()
    if key in {"buy_limit", "sell_limit", "buy_stop", "sell_stop", "buy_stop_limit", "sell_stop_limit"}:
        key = key.replace("_", "")
    
    if key in number_mapping:
        return number_mapping[key]
    
    if key in name_mapping:
        return name_mapping[key]
    
    raise ValueError(f"Unsupported order type: {type_str}")


def datetime_to_timestamp(dt_str: str) -> int:
    from datetime import datetime
    try:
        if dt_str:
            dt = datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
            return int(dt.timestamp() * 1000)
    except Exception as e:
        logger.warning("Failed to parse datetime: %s", e)
    return 0


def timestamp_to_datetime(ts: int) -> str:
    from datetime import datetime
    try:
        if ts > 0:
            dt = datetime.fromtimestamp(ts / 1000)
            return dt.isoformat()
    except Exception as e:
        logger.warning("Failed to convert timestamp: %s", e)
    return ""


def build_mt_deal(deal) -> pb.MTDeal:
    return pb.MTDeal(
        deal=int(getattr(deal, "Deal", 0)),
        order=int(getattr(deal, "Order", 0)),
        login=int(getattr(deal, "Login", 0)),
        symbol=str(getattr(deal, "Symbol", "")),
        time=int(getattr(deal, "Time", 0)),
        time_msc=int(getattr(deal, "TimeMsc", 0)),
        action=str(getattr(deal, "Action", "")),
        entry=str(getattr(deal, "Entry", "")),
        volume=float(getattr(deal, "Volume", 0)) / 10000.0,
        price=float(getattr(deal, "Price", 0.0)),
        profit=float(getattr(deal, "Profit", 0.0)),
        storage=float(getattr(deal, "Storage", 0.0)),
        commission=float(getattr(deal, "Commission", 0.0)),
        fee=float(getattr(deal, "Fee", 0.0)),
        digits=int(getattr(deal, "Digits", 0)),
        digits_currency=int(getattr(deal, "DigitsCurrency", 0)),
        contract_size=float(getattr(deal, "ContractSize", 0.0)),
        rate_profit=float(getattr(deal, "RateProfit", 0.0)),
        rate_margin=float(getattr(deal, "RateMargin", 0.0)),
        expert_id=int(getattr(deal, "ExpertID", 0)),
        position_id=int(getattr(deal, "PositionID", 0)),
        comment=str(getattr(deal, "Comment", "")),
        external_id=str(getattr(deal, "ExternalID", "")),
        price_position=float(getattr(deal, "PricePosition", 0.0)),
        volume_closed=float(getattr(deal, "VolumeClosed", 0)) / 10000.0,
        tick_value=float(getattr(deal, "TickValue", 0.0)),
        tick_size=float(getattr(deal, "TickSize", 0.0)),
        flags=int(getattr(deal, "Flags", 0)),
        reason=int(getattr(deal, "Reason", 0)),
        gateway=str(getattr(deal, "Gateway", "")),
        price_gateway=float(getattr(deal, "PriceGateway", 0.0)),
        dealer=int(getattr(deal, "Dealer", 0)),
        price_sl=float(getattr(deal, "PriceSL", 0.0)),
        price_tp=float(getattr(deal, "PriceTP", 0.0)),
        volume_ext=float(getattr(deal, "VolumeExt", 0)),
        volume_closed_ext=float(getattr(deal, "VolumeClosedExt", 0)),
        value=float(getattr(deal, "Value", 0.0)),
        market_bid=float(getattr(deal, "MarketBid", 0.0)),
        market_ask=float(getattr(deal, "MarketAsk", 0.0)),
        market_last=float(getattr(deal, "MarketLast", 0.0)),
        profit_raw=float(getattr(deal, "ProfitRaw", 0.0)),
        print=str(getattr(deal, "Print", "")),
        volume_lots=(int(getattr(deal, "VolumeExt", 0)) / 100000000.0
                     if getattr(deal, "VolumeExt", 0) else int(getattr(deal, "Volume", 0)) / 10000.0),
        volume_closed_lots=(int(getattr(deal, "VolumeClosedExt", 0)) / 100000000.0
                            if getattr(deal, "VolumeClosedExt", 0)
                            else int(getattr(deal, "VolumeClosed", 0)) / 10000.0),
    )


def build_mt_position(position) -> pb.MTPosition:
    action_mapping = {
        mt5manager.MTPosition.EnPositionAction.POSITION_BUY: "POSITION_BUY",
        mt5manager.MTPosition.EnPositionAction.POSITION_SELL: "POSITION_SELL",
    }
    action = action_mapping.get(getattr(position, "Action", 0), "UNKNOWN")

    activation_mapping = {
        mt5manager.MTPosition.EnActivation.ACTIVATION_NONE: "ACTIVATION_NONE",
        mt5manager.MTPosition.EnActivation.ACTIVATION_SL: "ACTIVATION_SL",
        mt5manager.MTPosition.EnActivation.ACTIVATION_TP: "ACTIVATION_TP",
        mt5manager.MTPosition.EnActivation.ACTIVATION_STOPOUT: "ACTIVATION_STOPOUT",
    }
    activation_mode = activation_mapping.get(getattr(position, "ActivationMode", 0), "UNKNOWN")

    return pb.MTPosition(
        print=str(getattr(position, "Print", lambda: "")() if callable(getattr(position, "Print", None)) else ""),
        login=int(getattr(position, "Login", 0)),
        symbol=str(getattr(position, "Symbol", "")),
        action=action,
        digits=int(getattr(position, "Digits", 0)),
        digits_currency=int(getattr(position, "DigitsCurrency", 0)),
        contract_size=float(getattr(position, "ContractSize", 0.0)),
        time_create=int(getattr(position, "TimeCreate", 0)),
        time_update=int(getattr(position, "TimeUpdate", 0)),
        price_open=float(getattr(position, "PriceOpen", 0.0)),
        price_current=float(getattr(position, "PriceCurrent", 0.0)),
        price_sl=float(getattr(position, "PriceSL", 0.0)),
        price_tp=float(getattr(position, "PriceTP", 0.0)),
        volume=int(getattr(position, "Volume", 0)),
        profit=float(getattr(position, "Profit", 0.0)),
        storage=float(getattr(position, "Storage", 0.0)),
        rate_profit=float(getattr(position, "RateProfit", 0.0)),
        rate_margin=float(getattr(position, "RateMargin", 0.0)),
        expert_id=int(getattr(position, "ExpertID", 0)),
        expert_position_id=int(getattr(position, "ExpertPositionID", 0)),
        comment=str(getattr(position, "Comment", "")),
        activation_mode=activation_mode,
        activation_time=int(getattr(position, "ActivationTime", 0)),
        activation_price=float(getattr(position, "ActivationPrice", 0.0)),
        activation_flags=str(getattr(position, "ActivationFlags", "")),
        time_create_msc=int(getattr(position, "TimeCreateMsc", 0)),
        time_update_msc=int(getattr(position, "TimeUpdateMsc", 0)),
        dealer=int(getattr(position, "Dealer", 0)),
        position=int(getattr(position, "Position", 0)),
        external_id=str(getattr(position, "ExternalID", "")),
        modification_flags=int(getattr(position, "ModificationFlags", 0)),
        reason=int(getattr(position, "Reason", 0)),
        volume_ext=int(getattr(position, "VolumeExt", 0)),
        volume_lots=(int(getattr(position, "VolumeExt", 0)) / 100000000.0
                     if getattr(position, "VolumeExt", 0) else int(getattr(position, "Volume", 0)) / 10000.0),
    )


# ChartRequest 返回服务器本地时间，先附加服务器时区再转换为 UTC。

_mt5_tz_lock = threading.Lock()
_mt5_tz_cache: Optional[timezone] = None

_logger_tz = logging.getLogger(__name__)


def _get_default_mt5_tz() -> timezone:
    now = datetime.now(tz=timezone.utc)
    year = now.year

    first_weekday, _ = calendar.monthrange(year, 3)
    days_to_first_sunday = (6 - first_weekday) % 7
    first_sunday_march = datetime(year, 3, 1 + days_to_first_sunday, 2, 0, 0, tzinfo=timezone.utc)
    dst_start = first_sunday_march + timedelta(weeks=1)

    _, last_day = calendar.monthrange(year, 10)
    oct_last = datetime(year, 10, last_day, 1, 0, 0, tzinfo=timezone.utc)
    while oct_last.weekday() != 6:
        oct_last -= timedelta(days=1)

    if dst_start <= now < oct_last:
        return timezone(timedelta(hours=3), name="MT5-DST")
    return timezone(timedelta(hours=2), name="MT5")


def get_mt5_tz() -> timezone:
    with _mt5_tz_lock:
        return _mt5_tz_cache if _mt5_tz_cache is not None else _get_default_mt5_tz()


def set_mt5_timezone(offset_hours: int) -> None:
    global _mt5_tz_cache
    with _mt5_tz_lock:
        _mt5_tz_cache = timezone(timedelta(hours=offset_hours))
    _logger_tz.info("MT5 timezone updated: UTC+%d", offset_hours)
