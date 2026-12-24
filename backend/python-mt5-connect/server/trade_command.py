"""Pure-Python trade HTTP payload parsing, validation, and command encoding (no MT5Manager import)."""

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json
import math
import re
import time
from typing import Any, Optional

from mt5_constants import (
    MARKET_ORDER_TYPES,
    MT5_VOLUME_SCALE,
    ORDER_FILL_FOK,
    ORDER_FILL_RETURN,
    ORDER_TIME_DAY,
    ORDER_TIME_GTC,
    ORDER_TIME_SPECIFIED,
    ORDER_TIME_SPECIFIED_DAY,
    ORDER_TYPE_BUY,
    ORDER_TYPE_BUY_LIMIT,
    ORDER_TYPE_BUY_STOP,
    ORDER_TYPE_BUY_STOP_LIMIT,
    ORDER_TYPE_SELL,
    ORDER_TYPE_SELL_LIMIT,
    ORDER_TYPE_SELL_STOP,
    ORDER_TYPE_SELL_STOP_LIMIT,
    TA_DEALER_ORD_PENDING,
    TA_DEALER_POS_EXECUTE,
)

_REF_RE = re.compile(r"[A-Za-z0-9_.:-]{1,31}")

_ORDER_TYPES = {
    "buy": ORDER_TYPE_BUY,
    "sell": ORDER_TYPE_SELL,
    "buylimit": ORDER_TYPE_BUY_LIMIT,
    "selllimit": ORDER_TYPE_SELL_LIMIT,
    "buystop": ORDER_TYPE_BUY_STOP,
    "sellstop": ORDER_TYPE_SELL_STOP,
    "buystoplimit": ORDER_TYPE_BUY_STOP_LIMIT,
    "sellstoplimit": ORDER_TYPE_SELL_STOP_LIMIT,
    "op_buy": ORDER_TYPE_BUY,
    "op_sell": ORDER_TYPE_SELL,
    "op_buy_limit": ORDER_TYPE_BUY_LIMIT,
    "op_sell_limit": ORDER_TYPE_SELL_LIMIT,
    "op_buy_stop": ORDER_TYPE_BUY_STOP,
    "op_sell_stop": ORDER_TYPE_SELL_STOP,
    "op_buy_stop_limit": ORDER_TYPE_BUY_STOP_LIMIT,
    "op_sell_stop_limit": ORDER_TYPE_SELL_STOP_LIMIT,
    "0": ORDER_TYPE_BUY,
    "1": ORDER_TYPE_SELL,
    "2": ORDER_TYPE_BUY_LIMIT,
    "3": ORDER_TYPE_SELL_LIMIT,
    "4": ORDER_TYPE_BUY_STOP,
    "5": ORDER_TYPE_SELL_STOP,
    "6": ORDER_TYPE_BUY_STOP_LIMIT,
    "7": ORDER_TYPE_SELL_STOP_LIMIT,
}

_ORDER_TIME_TYPES = {
    "gtc": ORDER_TIME_GTC,
    "order_time_gtc": ORDER_TIME_GTC,
    "day": ORDER_TIME_DAY,
    "order_time_day": ORDER_TIME_DAY,
    "specified": ORDER_TIME_SPECIFIED,
    "order_time_specified": ORDER_TIME_SPECIFIED,
    "specified_day": ORDER_TIME_SPECIFIED_DAY,
    "order_time_specified_day": ORDER_TIME_SPECIFIED_DAY,
}


def _lots_to_volume(lots: float, scale: int = MT5_VOLUME_SCALE) -> int:
    value = Decimal(str(lots))
    if not value.is_finite() or value < 0:
        raise ValueError("Volume must be finite and non-negative")
    return int((value * scale).to_integral_value(rounding=ROUND_HALF_UP))


def resolve_order_type_int(type_str: str) -> int:
    key = (type_str or "").strip().lower()
    if key in _ORDER_TYPES:
        return _ORDER_TYPES[key]
    compact = key.replace("_", "")
    val = _ORDER_TYPES.get(compact)
    if val is None:
        raise ValueError(f"Unsupported order type: {type_str}")
    return val


def resolve_order_time_int(type_time_str: str) -> int:
    key = (type_time_str or "").strip().lower()
    val = _ORDER_TIME_TYPES.get(key)
    if val is None:
        raise ValueError(f"Unsupported order time policy: {type_time_str}")
    return val


def _parse_iso_seconds(dt_str: str) -> int:
    if not dt_str:
        return 0
    return int(datetime.fromisoformat(dt_str.replace("Z", "+00:00")).timestamp())


def _to_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or val is None:
        raise ValueError(f"Invalid {name}")
    if isinstance(val, int):
        return val
    return int(val)


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    if isinstance(val, bool):
        raise ValueError("Invalid numeric field")
    return float(val)


def build_command_from_http(method: str, body: dict, reference: str, *, ticket: int = 0) -> dict:
    """Build exact TradeDispatcher command dict directly from parsed HTTP JSON body."""
    if not _REF_RE.fullmatch(reference):
        raise ValueError("Invalid trade reference")
    cmd: dict[str, Any] = dict(kind="trade", op=method, reference=reference)

    if method == "SendOrder":
        login = _to_int(body.get("login"), "login")
        symbol = body.get("symbol")
        if not isinstance(symbol, str) or login <= 0 or not symbol.strip():
            raise ValueError("Login/Symbol 参数无效")
        volume_lots = _to_float(body.get("volume_lots"), -1.0)
        price_order = _to_float(body.get("price_order"), 0.0)
        price_trigger = _to_float(body.get("price_trigger"), 0.0)
        price_sl = _to_float(body.get("price_sl"), 0.0)
        price_tp = _to_float(body.get("price_tp"), 0.0)
        if not all(math.isfinite(x) and x >= 0 for x in (volume_lots, price_order, price_trigger, price_sl, price_tp)):
            raise ValueError("手数及价格必须是非负有限数")
        volume = _lots_to_volume(volume_lots)
        if volume <= 0:
            raise ValueError("交易量低于请求精度")
        raw_type = body.get("order_type")
        if not isinstance(raw_type, str):
            raise ValueError("Unsupported order type")
        order_type = resolve_order_type_int(raw_type)
        market = order_type in MARKET_ORDER_TYPES
        if not market and price_order <= 0:
            raise ValueError("挂单必须提供委托价")
        exp_str = body.get("expiration") or ""
        if not isinstance(exp_str, str):
            raise ValueError("无效的订单到期时间")
        expiry = _parse_iso_seconds(exp_str) if exp_str else 0
        if expiry < 0 or (market and expiry):
            raise ValueError("无效的订单到期时间")
        raw_type_time = body.get("type_time") or ""
        if raw_type_time:
            type_time = resolve_order_time_int(raw_type_time)
            if type_time in (ORDER_TIME_SPECIFIED, ORDER_TIME_SPECIFIED_DAY) and expiry <= 0:
                raise ValueError("type_time=SPECIFIED 时必须提供有效的 expiration")
            if type_time == ORDER_TIME_GTC:
                expiry = 0
        else:
            type_time = ORDER_TIME_SPECIFIED if expiry else ORDER_TIME_GTC
        fields: dict[str, Any] = dict(
            Login=login,
            Symbol=symbol,
            Volume=volume,
            Type=order_type,
            Action=TA_DEALER_POS_EXECUTE if market else TA_DEALER_ORD_PENDING,
            TypeFill=ORDER_FILL_FOK if market else ORDER_FILL_RETURN,
            TypeTime=type_time,
            PriceOrder=price_order,
            PriceSL=price_sl,
            PriceTP=price_tp,
        )
        if price_trigger > 0:
            fields["PriceTrigger"] = price_trigger
        if expiry:
            fields["TimeExpiration"] = expiry
        comment = body.get("comment") or ""
        if comment:
            if not isinstance(comment, str):
                raise ValueError("Invalid comment")
            fields["Comment"] = comment
        else:
            fields["Comment"] = reference
        cmd["login"] = login
        cmd["fields"] = fields
        return cmd

    if method == "ClosePosition":
        login = _to_int(body.get("login"), "login")
        vol_lots = _to_float(body.get("volume_lots"), 0.0)
        if not math.isfinite(vol_lots) or vol_lots < 0:
            raise ValueError("Invalid close volume")
        if login <= 0 or ticket <= 0:
            raise ValueError("ClosePosition requires login and position_ticket")
        cmd.update(login=login, position_ticket=ticket, volume_lots=vol_lots)
        return cmd

    if method == "CancelOrder":
        login = _to_int(body.get("login"), "login")
        if login <= 0 or ticket <= 0:
            raise ValueError("CancelOrder requires login and order_ticket")
        cmd.update(login=login, order_ticket=ticket)
        return cmd

    if method == "ModifyPosition":
        login = _to_int(body.get("login"), "login")
        if login <= 0 or ticket <= 0:
            raise ValueError("ModifyPosition requires login and position_ticket")
        cmd.update(login=login, position_ticket=ticket)
        if "price_sl" in body and body["price_sl"] is not None:
            val = _to_float(body["price_sl"])
            if not math.isfinite(val) or val < 0:
                raise ValueError("Invalid price_sl")
            cmd["price_sl"] = val
        if "price_tp" in body and body["price_tp"] is not None:
            val = _to_float(body["price_tp"])
            if not math.isfinite(val) or val < 0:
                raise ValueError("Invalid price_tp")
            cmd["price_tp"] = val
        return cmd

    if method == "ModifyOrder":
        login = _to_int(body.get("login"), "login")
        if login <= 0 or ticket <= 0:
            raise ValueError("ModifyOrder requires login and order_ticket")
        cmd.update(login=login, order_ticket=ticket)
        for field in ("price_order", "price_trigger", "price_sl", "price_tp"):
            if field in body and body[field] is not None:
                val = _to_float(body[field])
                if not math.isfinite(val) or val < 0:
                    raise ValueError(f"Invalid {field}")
                if field == "price_order" and val <= 0:
                    raise ValueError("Pending order price_order must be > 0")
                cmd[field] = val
        exp_val = body.get("time_expiration")
        exp_str = body.get("expiration") or ""
        if exp_val is not None and exp_val != 0:
            expiration = _to_int(exp_val, "time_expiration")
        elif exp_str:
            if not isinstance(exp_str, str):
                raise ValueError("Invalid expiration")
            expiration = _parse_iso_seconds(exp_str)
        else:
            expiration = 0
        if expiration < 0:
            raise ValueError("Invalid expiration")
        raw_type_time = body.get("type_time") or ""
        if raw_type_time:
            type_time = resolve_order_time_int(raw_type_time)
            if type_time == ORDER_TIME_GTC:
                cmd["type_time"] = ORDER_TIME_GTC
                cmd["time_expiration"] = 0
            elif type_time in (ORDER_TIME_SPECIFIED, ORDER_TIME_SPECIFIED_DAY):
                if expiration <= 0:
                    raise ValueError("type_time=SPECIFIED requires a valid expiration")
                cmd["type_time"] = type_time
                cmd["time_expiration"] = expiration
            else:
                cmd["type_time"] = type_time
                cmd["time_expiration"] = expiration
        elif expiration > 0:
            cmd["type_time"] = ORDER_TIME_SPECIFIED
            cmd["time_expiration"] = expiration
        comment = body.get("comment")
        if comment:
            if not isinstance(comment, str):
                raise ValueError("Invalid comment")
            cmd["comment"] = comment
        return cmd

    raise ValueError(f"Unknown trade operation: {method}")


def encode_trade_response(method: str, row: dict, now_sec: Optional[int] = None) -> bytes:
    """Serialize trade response row directly to compact JSON bytes."""
    ts = int(time.time()) if now_sec is None else now_sec
    if method == "SendOrder":
        payload = {
            "ret_code": row["code"],
            "ret_msg": row["message"],
            "time_now": ts,
            "order_ticket": row.get("order_ticket", 0) or 0,
            "deal_ticket": row.get("deal_ticket", 0) or 0,
        }
    elif method == "ClosePosition":
        payload = {
            "ret_code": row["code"],
            "ret_msg": row["message"],
            "time_now": ts,
            "order_ticket": row.get("order_ticket", 0) or 0,
            "deal_ticket": row.get("deal_ticket", 0) or 0,
            "close_price": row.get("price", 0.0) or 0.0,
            "close_time": row.get("close_time", 0) or 0,
            "profit": row.get("profit", 0.0) or 0.0,
            "profit_confirmed": bool(row.get("profit_confirmed", False)),
        }
    else:
        payload = {
            "ret_code": row["code"],
            "ret_msg": row["message"],
            "time_now": ts,
        }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def match_trade_route(http_method: str, path: str) -> Optional[tuple[str, int]]:
    """Fast route matcher for the 5 hot trade endpoints. Returns (op, ticket) or None."""
    if not path.startswith("/api/v1/trade/"):
        return None
    tail = path[14:]
    if http_method == "POST":
        if tail == "orders":
            return ("SendOrder", 0)
        if tail.startswith("positions/") and tail.endswith("/close"):
            seg = tail[10:-6]
            if seg.isdigit():
                return ("ClosePosition", int(seg))
        return None
    if http_method == "PATCH":
        if tail.startswith("orders/"):
            seg = tail[7:]
            if seg.isdigit():
                return ("ModifyOrder", int(seg))
        if tail.startswith("positions/"):
            seg = tail[10:]
            if seg.isdigit():
                return ("ModifyPosition", int(seg))
        return None
    if http_method == "DELETE":
        if tail.startswith("orders/"):
            seg = tail[7:]
            if seg.isdigit():
                return ("CancelOrder", int(seg))
        return None
    return None
