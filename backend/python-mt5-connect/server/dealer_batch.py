"""DealerSend micro-batches. All SDK objects stay inside their owning worker."""

import logging
import time

import MT5Manager as mt5
from dealer import DealerSink
from mt5_constants import (
    CLOSING_DEAL_ENTRIES,
    MT5_VOLUME_EXT_RATIO,
    MT5_VOLUME_EXT_SCALE,
    MT_RET_ERROR,
    MT_RET_ERR_NOTFOUND,
    MT_RET_ERR_PARAMS,
    MT_RET_ERR_TIMEOUT,
    MT_RET_OK,
    ORDER_FILL_FOK,
    ORDER_TIME_GTC,
    ORDER_TIME_SPECIFIED,
    POSITION_ACTION_BUY,
    POSITION_ACTION_SELL,
    TA_DEALER_ORD_MODIFY,
    TA_DEALER_ORD_PENDING,
    TA_DEALER_ORD_REMOVE,
    TA_DEALER_POS_EXECUTE,
    TA_DEALER_POS_MODIFY,
    UNCERTAIN_TRADE_RETCODES,
)
from mt5_utils import get_mt5_error_code, lots_to_volume

log = logging.getLogger(__name__)
MAX_DEALER_BATCH = 96


def _index_by_ticket(api, method: str, tickets, ticket_attr: str) -> dict:
    if not tickets:
        return {}
    rows = getattr(api, method)(list(tickets))
    if not isinstance(rows, (list, tuple)):
        if get_mt5_error_code(mt5.LastError()) == MT_RET_ERR_NOTFOUND:
            return {}
        raise RuntimeError(f"{method} failed")
    return {int(getattr(row, ticket_attr)): row for row in rows}


def _get(obj, name: str, default=0):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def build_dealer_request_fields(cmd: dict, positions: dict, orders: dict, actions=None, filling=None, tif=None) -> dict:
    op = cmd["op"]
    if op == "SendOrder":
        return cmd["fields"]

    if op == "CancelOrder":
        order_ticket = cmd["order_ticket"]
        target = orders.get(order_ticket)
        if target is None or int(_get(target, "Login")) != cmd["login"]:
            raise ValueError("Pending order not found for this account")
        action = int(actions.TA_DEALER_ORD_REMOVE) if actions is not None else TA_DEALER_ORD_REMOVE
        return dict(
            Login=cmd["login"],
            Symbol=str(_get(target, "Symbol")),
            Action=action,
            Order=order_ticket,
            Type=int(_get(target, "Type")),
        )

    if op == "ClosePosition":
        position_ticket = cmd["position_ticket"]
        target = positions.get(position_ticket)
        if target is None or int(_get(target, "Login")) != cmd["login"]:
            raise ValueError("Position not found for this account")
        available_ext = int(_get(target, "VolumeExt")) or int(_get(target, "Volume")) * MT5_VOLUME_EXT_RATIO
        volume_ext = (
            lots_to_volume(cmd["volume_lots"], MT5_VOLUME_EXT_SCALE) if cmd.get("volume_lots") else available_ext
        )
        pos_action = int(_get(target, "Action"))
        if not 0 < volume_ext <= available_ext or pos_action not in (POSITION_ACTION_BUY, POSITION_ACTION_SELL):
            raise ValueError("Invalid close volume or side")
        return dict(
            Login=cmd["login"],
            Symbol=str(_get(target, "Symbol")),
            Action=int(actions.TA_DEALER_POS_EXECUTE) if actions is not None else TA_DEALER_POS_EXECUTE,
            Position=position_ticket,
            Type=1 - pos_action,
            TypeFill=int(filling.ORDER_FILL_FOK) if filling is not None else ORDER_FILL_FOK,
            TypeTime=int(tif.ORDER_TIME_GTC) if tif is not None else ORDER_TIME_GTC,
            Volume=volume_ext // MT5_VOLUME_EXT_RATIO,
            VolumeExt=volume_ext,
            PriceOrder=0.0,
            Comment=cmd["reference"],
        )

    if op == "ModifyPosition":
        position_ticket = cmd["position_ticket"]
        target = positions.get(position_ticket)
        if target is None or int(_get(target, "Login")) != cmd["login"]:
            raise ValueError("Position not found for this account")
        vol_ext = int(_get(target, "VolumeExt"))
        vol_std = int(_get(target, "Volume")) or (vol_ext // MT5_VOLUME_EXT_RATIO)
        return dict(
            Login=cmd["login"],
            Symbol=str(_get(target, "Symbol")),
            Action=int(actions.TA_DEALER_POS_MODIFY) if actions is not None else TA_DEALER_POS_MODIFY,
            Position=position_ticket,
            Type=int(_get(target, "Action")),
            Volume=vol_std,
            PriceOrder=float(_get(target, "PriceOpen")),
            PriceSL=cmd["price_sl"] if "price_sl" in cmd else float(_get(target, "PriceSL")),
            PriceTP=cmd["price_tp"] if "price_tp" in cmd else float(_get(target, "PriceTP")),
        )

    if op == "ModifyOrder":
        order_ticket = cmd["order_ticket"]
        target = orders.get(order_ticket)
        if target is None or int(_get(target, "Login")) != cmd["login"]:
            raise ValueError("Pending order not found for this account")
        if "type_time" in cmd:
            type_time = int(cmd["type_time"])
            time_expiration = int(cmd.get("time_expiration", 0))
        elif cmd.get("time_expiration"):
            type_time = int(tif.ORDER_TIME_SPECIFIED) if tif is not None else ORDER_TIME_SPECIFIED
            time_expiration = int(cmd["time_expiration"])
        else:
            type_time = int(_get(target, "TypeTime"))
            time_expiration = int(_get(target, "TimeExpiration"))
        return dict(
            Login=cmd["login"],
            Symbol=str(_get(target, "Symbol")),
            Action=int(actions.TA_DEALER_ORD_MODIFY) if actions is not None else TA_DEALER_ORD_MODIFY,
            Order=order_ticket,
            Type=int(_get(target, "Type")),
            PriceOrder=cmd["price_order"] if "price_order" in cmd else float(_get(target, "PriceOrder")),
            PriceTrigger=cmd["price_trigger"] if "price_trigger" in cmd else float(_get(target, "PriceTrigger")),
            PriceSL=cmd["price_sl"] if "price_sl" in cmd else float(_get(target, "PriceSL")),
            PriceTP=cmd["price_tp"] if "price_tp" in cmd else float(_get(target, "PriceTP")),
            TypeTime=type_time,
            TimeExpiration=time_expiration,
            Volume=int(_get(target, "VolumeCurrent")),
            Comment=cmd["comment"] if "comment" in cmd else str(_get(target, "Comment", "")),
        )

    raise ValueError(f"Unsupported trade operation: {op}")


def enrich_close_deal_settlements(api, settlements: list[dict]) -> None:
    deal_tickets = [row["deal_ticket"] for row in settlements if row.get("deal_ticket")]
    if not deal_tickets:
        return
    try:
        deals = _index_by_ticket(api, "DealRequestByTickets", deal_tickets, "Deal")
        for result in settlements:
            deal = deals.get(result.get("deal_ticket"))
            if deal is None or int(deal.Login) != result["login"] or int(deal.Order) != result["order_ticket"]:
                continue
            if int(deal.Entry) not in CLOSING_DEAL_ENTRIES or int(deal.VolumeExt) != result["volume_ext"]:
                continue
            result.update(profit=float(deal.Profit), profit_confirmed=True, close_time=int(deal.Time))
    except Exception:
        log.exception("Trade completed; realized profit needs reconciliation")


def execute_dealer_batch(api, commands: list[dict], wait_seconds: float = 12) -> list[dict]:
    if not 0 < len(commands) <= MAX_DEALER_BATCH:
        raise ValueError("Dealer batch outside permitted window")
    reading = time.perf_counter()
    order_tickets = {c["order_ticket"] for c in commands if c["op"] in ("ModifyOrder", "CancelOrder")}
    position_tickets = {c["position_ticket"] for c in commands if c["op"] in ("ModifyPosition", "ClosePosition")}
    orders = _index_by_ticket(api, "OrderRequestByTickets", order_tickets, "Order")
    positions = _index_by_ticket(api, "PositionRequestByTickets", position_tickets, "Position")
    dispatching = time.perf_counter()
    results: list[dict | None] = [None] * len(commands)
    pending = []
    for i, cmd in enumerate(commands):
        try:
            fields = build_dealer_request_fields(cmd, positions, orders)
            request = mt5.MTRequest(api)
            for key, value in fields.items():
                setattr(request, key, value)
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            results[i] = dict(code=MT_RET_ERR_PARAMS, message=str(exc))
            continue
        sink = DealerSink()
        started = time.perf_counter()
        try:
            sent = api.DealerSend(request, sink)
        except Exception:
            results[i] = dict(code=MT_RET_ERR_TIMEOUT, message="Dealer submission outcome unknown", unknown=True)
            continue
        if sent:
            pending.append((i, sink, request, started))
        else:
            results[i] = dict(
                code=get_mt5_error_code(mt5.LastError()) or MT_RET_ERROR,
                message="DealerSend failed",
                unknown=True,
            )

    sent_at = time.perf_counter()
    pending_action = TA_DEALER_ORD_PENDING
    for i, sink, request, start in pending:
        answer = sink.wait(max(0.0, start + wait_seconds - time.perf_counter()))
        if answer is None:
            try:
                api.DealerUnsubscribe(sink)
            except Exception:
                log.warning("Dealer unsubscribe failed")
            results[i] = dict(code=MT_RET_ERR_TIMEOUT, message="Confirmation outstanding", unknown=True)
            continue
        pending_order = int(request.Action) == pending_action
        outcome = answer.outcome(pending=pending_order)
        ok = outcome["status"] == "ok"
        results[i] = dict(
            code=MT_RET_OK if ok else answer.retcode or MT_RET_ERROR,
            message=outcome.get("message", "OK"),
            unknown=not ok and answer.retcode in UNCERTAIN_TRADE_RETCODES,
            order_ticket=answer.order_ticket,
            deal_ticket=answer.deal_ticket,
            login=commands[i]["login"],
            volume_ext=answer.volume_ext,
            price=answer.price,
            native_code=answer.retcode,
            dealer_ms=(sink.received_at - start) * 1000,
        )
    confirmed = time.perf_counter()
    enrich_close_deal_settlements(
        api, [row for cmd, row in zip(commands, results) if cmd["op"] == "ClosePosition" and not row["code"]]
    )
    finished = time.perf_counter()
    for row in results:
        row.update(
            lookup_ms=(dispatching - reading) * 1000,
            send_ms=(sent_at - dispatching) * 1000,
            wait_ms=(confirmed - sent_at) * 1000,
            settle_ms=(finished - confirmed) * 1000,
        )
    return results
