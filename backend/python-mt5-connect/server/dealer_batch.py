"""DealerSend micro-batches. All SDK objects stay inside their owning worker."""

import logging
import time

import MT5Manager as mt5
from dealer import DealerSink, PLACED
from mt5_utils import get_mt5_error_code, lots_to_volume

log = logging.getLogger(__name__)
MAX_BATCH = 96


def _index(api, method, ids, key):
    if not ids:
        return {}
    rows = getattr(api, method)(list(ids))
    if not isinstance(rows, (list, tuple)):
        if get_mt5_error_code(mt5.LastError()) == 13:
            return {}
        raise RuntimeError(f"{method} failed")
    return {int(getattr(row, key)): row for row in rows}


def _fields(cmd, positions, orders):
    op = cmd["op"]
    if op == "SendOrder":
        return cmd["fields"]
    ticket = cmd["ticket"]
    target = positions.get(ticket) if op == "ClosePosition" else orders.get(ticket)
    if target is None and op == "UpdateOrder":
        target = positions.get(ticket)
    if target is None or int(target.Login) != cmd["login"]:
        raise ValueError("Target not found for this account")
    actions = mt5.MTRequest.EnTradeActions
    fields = dict(Login=cmd["login"], Symbol=target.Symbol)
    if op == "DeleteOrder":
        return dict(fields, Action=int(actions.TA_DEALER_ORD_REMOVE), Order=ticket, Type=int(target.Type))
    if op == "ClosePosition":
        available = target.VolumeExt or target.Volume * 10000
        volume = lots_to_volume(cmd["volume"], 100000000) if cmd["volume"] else available
        if not 0 < volume <= available or int(target.Action) not in (0, 1):
            raise ValueError("Invalid close volume or side")
        return dict(
            fields,
            Action=int(actions.TA_DEALER_POS_EXECUTE),
            Position=ticket,
            Type=1 - int(target.Action),
            TypeFill=int(mt5.MTOrder.EnOrderFilling.ORDER_FILL_FOK),
            TypeTime=int(mt5.MTOrder.EnOrderTime.ORDER_TIME_GTC),
            Volume=volume // 10000,
            VolumeExt=volume,
            PriceOrder=0.0,
            Comment=cmd["reference"],
        )
    if op != "UpdateOrder":
        raise ValueError("Unsupported trade action")
    fields.update(PriceSL=cmd.get("sl", target.PriceSL), PriceTP=cmd.get("tp", target.PriceTP))
    if target is positions.get(ticket):
        if cmd.get("price") or cmd.get("expiration"):
            raise ValueError("Cannot edit position price or expiration")
        return dict(
            fields,
            Action=int(actions.TA_DEALER_POS_MODIFY),
            Position=ticket,
            Type=int(target.Action),
            Volume=target.Volume,
            PriceOrder=target.PriceOpen,
        )
    return dict(
        fields,
        Action=int(actions.TA_DEALER_ORD_MODIFY),
        Order=ticket,
        Type=int(target.Type),
        PriceOrder=cmd.get("price") or target.PriceOrder,
        PriceTrigger=target.PriceTrigger,
        TypeTime=int(mt5.MTOrder.EnOrderTime.ORDER_TIME_SPECIFIED) if cmd.get("expiration") else int(target.TypeTime),
        TimeExpiration=cmd.get("expiration") or target.TimeExpiration,
        Volume=target.VolumeCurrent,
        Comment=target.Comment,
    )


def close_evidence(api, answers):
    ids = [row["deal_id"] for row in answers if row.get("deal_id")]
    if not ids:
        return
    try:
        deals = _index(api, "DealRequestByTickets", ids, "Deal")
        for result in answers:
            deal = deals.get(result.get("deal_id"))
            if deal is None or int(deal.Login) != result["login"] or int(deal.Order) != result["order_id"]:
                continue
            if int(deal.Entry) not in (1, 3) or int(deal.VolumeExt) != result["volume_ext"]:
                continue
            result.update(profit=float(deal.Profit), profit_confirmed=True, close_time=int(deal.Time))
    except Exception:
        log.exception("Trade completed; realized profit needs reconciliation")


def execute_batch(api, commands, wait_seconds=12):
    if not 0 < len(commands) <= MAX_BATCH:
        raise ValueError("Dealer batch outside permitted window")
    reading = time.perf_counter()
    modifying = {c["ticket"] for c in commands if c["op"] == "UpdateOrder"}
    removing = {c["ticket"] for c in commands if c["op"] == "DeleteOrder"}
    closing = {c["ticket"] for c in commands if c["op"] == "ClosePosition"}
    orders = _index(api, "OrderRequestByTickets", modifying | removing, "Order")
    positions = _index(api, "PositionRequestByTickets", closing | (modifying - orders.keys()), "Position")
    dispatching = time.perf_counter()
    results = [None] * len(commands)
    pending = []
    for i, cmd in enumerate(commands):
        try:
            fields = _fields(cmd, positions, orders)
            request = mt5.MTRequest(api)
            for key, value in fields.items():
                setattr(request, key, value)
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            results[i] = dict(code=3, message=str(exc))
            continue
        sink = DealerSink()
        started = time.perf_counter()
        try:
            sent = api.DealerSend(request, sink)
        except Exception:
            results[i] = dict(code=9, message="Dealer submission outcome unknown", unknown=True)
            continue
        if sent:
            pending.append((i, sink, request, started))
        else:
            results[i] = dict(code=get_mt5_error_code(mt5.LastError()) or 2, message="DealerSend failed", unknown=True)

    sent_at = time.perf_counter()
    for i, sink, request, start in pending:
        answer = sink.wait(max(0.0, start + wait_seconds - time.perf_counter()))
        if answer is None:
            try:
                api.DealerUnsubscribe(sink)
            except Exception:
                log.warning("Dealer unsubscribe failed")
            results[i] = dict(code=9, message="Confirmation outstanding", unknown=True)
            continue
        pending_order = int(request.Action) == int(mt5.MTRequest.EnTradeActions.TA_DEALER_ORD_PENDING)
        outcome = answer.outcome(pending=pending_order)
        ok = outcome["status"] == "ok"
        results[i] = dict(
            code=0 if ok else answer.retcode or 2,
            message=outcome.get("message", "OK"),
            unknown=not ok and answer.retcode in (0, PLACED, 10010, 10012, 10039),
            order_id=answer.order_id,
            deal_id=answer.deal_id,
            login=commands[i]["login"],
            volume_ext=answer.volume_ext,
            price=answer.price,
            native_code=answer.retcode,
            dealer_ms=(sink.received_at - start) * 1000,
        )
    confirmed = time.perf_counter()
    close_evidence(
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
