"""Bounded coalescing across individual client RPCs. One request owns one completion."""

from concurrent.futures import Future
from dataclasses import dataclass
import logging
import math
import os
import queue
import re
import threading
import time
import uuid
from datetime import datetime

import pb2 as pb
from dealer_batch import MAX_BATCH
from execution_journal import configured_journal
from mt5_utils import get_current_timestamp

logger = logging.getLogger(__name__)


@dataclass
class Work:
    key: str
    command: dict
    future: Future
    created: float


def command_for(method, request, reference):
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,31}", reference):
        raise ValueError("Invalid trade reference")
    cmd = dict(kind="trade", op=method, reference=reference)
    if method == "SendOrder":
        from services.trade_service import _order_fields

        expiry = (
            int(datetime.fromisoformat(request.expiration.replace("Z", "+00:00")).timestamp())
            if request.expiration
            else 0
        )
        fields = _order_fields(request, expiry)
        fields.setdefault("Comment", reference)
        return dict(cmd, login=request.login, fields=fields)
    if method == "ClosePosition":
        if not math.isfinite(request.volume) or request.volume < 0:
            raise ValueError("Invalid close volume")
        cmd.update(login=request.login, ticket=request.position, volume=request.volume)
    elif method == "DeleteOrder":
        cmd.update(login=request.login, ticket=request.order_id)
    elif method == "UpdateOrder":
        order = request.order
        cmd.update(
            login=order.login, ticket=request.order_id, price=order.price_order, expiration=order.time_expiration
        )
        if order.type_time or order.comment:
            raise ValueError("Explicit time policy or comment requires the classic update path")
        for key in ("sl", "tp"):
            if order.HasField("price_" + key):
                cmd[key] = getattr(order, "price_" + key)
        for key in ("price", "sl", "tp", "expiration"):
            if not math.isfinite(cmd.get(key, 0)) or cmd.get(key, 0) < 0:
                raise ValueError("Invalid price or expiry")
    else:
        raise ValueError("Unknown operation")
    if cmd["login"] <= 0 or cmd["ticket"] <= 0:
        raise ValueError("Trade requires account and ticket")
    return cmd


def to_proto(method, row):
    fields = dict(ret_code=row["code"], ret_msg=row["message"], time_now=get_current_timestamp())
    if method == "SendOrder":
        return pb.SendOrderResponse(
            **fields, result=pb.SendOrderResponse.Result(order_id=row.get("order_id", 0), deal_id=row.get("deal_id", 0))
        )
    if method == "ClosePosition":
        return pb.ClosePositionResponse(
            **fields,
            result=pb.ClosePositionResponse.Result(
                order_id=row.get("order_id", 0),
                deal_id=row.get("deal_id", 0),
                close_price=row.get("price", 0),
                profit=row.get("profit", 0),
                profit_confirmed=row.get("profit_confirmed", False),
                close_time=row.get("close_time", 0),
            ),
        )
    return (pb.DeleteOrderResponse if method == "DeleteOrder" else pb.UpdateOrderResponse)(**fields)


class TradeDispatcher:
    def __init__(self, pool, lanes, invalidate):
        if not 1 <= lanes <= pool.max_connections:
            raise ValueError("Trade lanes must fit the connection pool")
        self.pool = pool
        self.journal = configured_journal()
        if not self.journal:
            raise ValueError("MT5_TRADE_LANES requires a shared execution journal")
        self.journal.client.ping()
        self.invalidate = invalidate
        self.delay = float(os.getenv("MT5_COALESCE_MS", "8")) / 1000
        if not 0 <= self.delay <= 0.1:
            raise ValueError("MT5_COALESCE_MS must be in [0,100]")
        self.burst_idle = float(os.getenv("MT5_BURST_IDLE_MS","0")) / 1000
        if not 0 <= self.burst_idle <= 0.1:
            raise ValueError("MT5_BURST_IDLE_MS must be in [0,100]")
        self.window = int(os.getenv("MT5_DEALER_WINDOW", str(MAX_BATCH)))
        if not 1 <= self.window <= MAX_BATCH:
            raise ValueError(f"MT5_DEALER_WINDOW must be within 1..{MAX_BATCH}")
        self._lock = threading.Lock()
        self._stopping = False
        self._queues = [queue.Queue(maxsize=256) for _ in range(lanes)]
        self._threads = [
            threading.Thread(target=self._run, args=(q,), name=f"dealer-{i}", daemon=True)
            for i, q in enumerate(self._queues)
        ]
        for thread in self._threads:
            thread.start()

    def submit(self, method, request, reference=None):
        future = Future()
        try:
            ref = reference or uuid.uuid4().hex[:30]
            cmd = command_for(method, request, ref)
            key = self.journal.key("trade", cmd["login"], ref)
            with self._lock:
                if self._stopping:
                    raise queue.Full()
                self._queues[cmd["login"] % len(self._queues)].put_nowait(Work(key, cmd, future, time.monotonic()))
        except queue.Full:
            future.set_result(dict(code=10024, message="Trade queue full, not sent"))
        except (ValueError, OverflowError, TypeError) as exc:
            future.set_result(dict(code=3, message=str(exc)))
        return future

    def _run(self, q):
        carry = None
        while True:
            item = carry if carry is not None else q.get()
            carry = None
            if item is None:
                return
            batch = [item]
            logins = {item.command["login"]}
            end = item.created + self.delay
            stopping = False
            while len(batch) < self.window:
                try:
                    next_item = q.get(timeout=max(0, end - time.monotonic()))
                except queue.Empty:
                    break
                if next_item is None:
                    stopping = True
                    break
                login = next_item.command["login"]
                if login in logins:
                    carry = next_item
                    break
                logins.add(login)
                batch.append(next_item)
                if self.burst_idle:
                    end = min(item.created + 0.4, max(end, next_item.created + self.burst_idle))
            ready = []
            for job in batch:
                if not job.future.set_running_or_notify_cancel():
                    continue
                if time.monotonic() - job.created > 15:
                    job.future.set_result(dict(code=10024, message="Expired in queue, not sent"))
                else:
                    ready.append(job)
            try:
                if ready:
                    self._execute(ready)
            except Exception:
                logger.exception("Batch outcome uncertain, no writes will be replayed")
                for job in ready:
                    if not job.future.done():
                        job.future.set_result(dict(code=9, message="Outcome unknown, reconcile before retry"))
            if stopping:
                return

    def _execute(self, items):
        entered = time.monotonic()
        records = self.journal.reserve([(job.key, job.command) for job in items])
        batch = []
        for job, old in zip(items, records, strict=True):
            if old is None:
                batch.append(job)
            elif old["payload"] != job.command:
                job.future.set_result(dict(code=3, message="Reference already used with different payload"))
            elif old["state"] == "pending":
                job.future.set_result(dict(code=9, message="Reconciliation pending"))
            else:
                job.future.set_result(old["result"])
        if not batch:
            return
        reserved = time.monotonic()
        with self.pool.get_connection(timeout=5) as conn:
            acquired = time.monotonic()
            rows = conn.api.dealer_batch([job.command for job in batch], _timeout=30)
        returned = time.monotonic()
        done = []
        pairs = list(zip(batch, rows, strict=True))
        for job, response in pairs:
            row = vars(response)
            if not row.get("unknown") and not (
                job.command["op"] == "ClosePosition" and row["code"] == 0 and not row.get("profit_confirmed")
            ):
                done.append((job.key, job.command, row))
        try:
            if done:
                self.journal.resolve(done)
        except Exception:
            logger.exception("Journal completion deferred; preserve the actual dealer result")
        completed = time.monotonic()
        timing = vars(rows[0])
        logger.info(
            "TRADE_BATCH op=%s size=%s queue_ms=%.2f claim_ms=%.2f acquire_ms=%.2f sdk_ms=%.2f "
            "lookup_ms=%.2f submit_ms=%.2f callback_wait_ms=%.2f evidence_ms=%.2f receipt_ms=%.2f",
            batch[0].command["op"],
            len(batch),
            (entered - batch[0].created) * 1000,
            (reserved - entered) * 1000,
            (acquired - reserved) * 1000,
            (returned - acquired) * 1000,
            timing.get("lookup_ms", 0),
            timing.get("send_ms", 0),
            timing.get("wait_ms", 0),
            timing.get("settle_ms", 0),
            (completed - returned) * 1000,
        )
        for job, response in pairs:
            self.invalidate(job.command["login"])
            job.future.set_result(vars(response))

    def shutdown(self):
        with self._lock:
            if self._stopping:
                return
            self._stopping = True
        for q in self._queues:
            q.put(None)
        for thread in self._threads:
            thread.join(timeout=35)
