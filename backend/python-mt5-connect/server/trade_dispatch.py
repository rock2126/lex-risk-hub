"""Low-latency trade dispatcher with durable journal claims and streaming MT5 dealer execution."""

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
import logging
import math
import os
import queue
import re
import threading
import time
from typing import Callable, Optional
import uuid

import pb2 as pb
from dealer_batch import MAX_DEALER_BATCH, build_dealer_request_fields
from execution_journal import configured_journal
from mt5_constants import (
    CLOSING_DEAL_ENTRIES,
    MT5_VOLUME_EXT_RATIO,
    MT5_VOLUME_EXT_SCALE,
    MT_RET_ERR_PARAMS,
    MT_RET_ERR_TIMEOUT,
    MT_RET_OK,
    ORDER_TIME_GTC,
    ORDER_TIME_SPECIFIED,
    ORDER_TIME_SPECIFIED_DAY,
    TA_DEALER_ORD_PENDING,
    TA_DEALER_POS_EXECUTE,
    TRADE_RETCODE_TOO_MANY_REQUESTS,
)
from mt5_utils import get_current_timestamp, lots_to_volume
from trade_command import resolve_order_time_int

logger = logging.getLogger(__name__)


@dataclass
class TradeWorkItem:
    key: str
    command: dict
    future: Optional[Future]
    created: float
    pre_fields: dict | None = None
    skip_journal: bool = False
    bridge_cb: tuple[int, Callable[[int, dict], None]] | None = None


class _CloseSettlementSlot:
    """One-shot thread-safe racer between Pumping OnDealAdd push and DealRequestByTickets RPC."""

    __slots__ = ("job", "row", "deal_ticket", "_dispatcher", "_pumping", "_lock", "done")

    def __init__(self, job: TradeWorkItem, row: dict, deal_ticket: int, dispatcher: "TradeDispatcher"):
        self.job = job
        self.row = row
        self.deal_ticket = deal_ticket
        self._dispatcher = dispatcher
        self._pumping = dispatcher.pumping
        self._lock = threading.Lock()
        self.done = False

    def try_resolve(self, deal: dict | None) -> bool:
        if not deal:
            return False
        with self._lock:
            if self.done:
                return True
            if not apply_close_deal_settlement(self.row, deal):
                return False
            self.done = True
        self._unwatch()
        self._dispatcher._deliver_result(self.job, self.row)
        return True

    def on_push(self, deal: dict) -> None:
        self.try_resolve(deal)

    def finish_from_rpc(self, deal: dict | None) -> None:
        with self._lock:
            if self.done:
                return
            apply_close_deal_settlement(self.row, deal)
            self.done = True
        self._unwatch()
        self._dispatcher._deliver_result(self.job, self.row)

    def _unwatch(self) -> None:
        pumping = self._pumping
        if pumping is not None and hasattr(pumping, "unwatch_deal"):
            pumping.unwatch_deal(self.deal_ticket, self.on_push)


class _TradeRpcWorkerPool:
    """Dedicated lightweight pump_mode=0 subprocess workers isolated from snapshot/query traffic."""

    def __init__(self, host: str, port: int, login: int, password: str, size: int = 6, timeout_ms: int = 120000):
        from mt5_worker import WorkerConnection

        self._worker_cls = WorkerConnection
        self.host = host
        self.port = port
        self.login = login
        self.password = password
        self.size = max(1, size)
        self.timeout_ms = timeout_ms
        self._closing = False
        self._lock = threading.Lock()
        self._q: queue.LifoQueue = queue.LifoQueue()
        self._all: list = []

        created: list = [None] * self.size

        def _make(idx: int):
            created[idx] = WorkerConnection(
                host=host,
                port=port,
                login=login,
                password=password,
                pump_mode=0,
                timeout_ms=timeout_ms,
                api_type="manager",
                connect_timeout=25.0,
            )

        try:
            with ThreadPoolExecutor(max_workers=self.size) as ex:
                list(ex.map(_make, range(self.size)))
        except Exception:
            for w in created:
                if w is not None:
                    try:
                        w.close()
                    except Exception:
                        pass
            raise

        with self._lock:
            for w in created:
                if w is not None:
                    self._all.append(w)
                    self._q.put(w)
        logger.info("Trade _TradeRpcWorkerPool ready: workers=%d pump_mode=0", len(self._all))

    def _respawn_bg(self) -> None:
        if self._closing:
            return
        try:
            w = self._worker_cls(
                host=self.host,
                port=self.port,
                login=self.login,
                password=self.password,
                pump_mode=0,
                timeout_ms=self.timeout_ms,
                api_type="manager",
                connect_timeout=25.0,
            )
            with self._lock:
                if self._closing:
                    w.close()
                    return
                self._all.append(w)
                self._q.put(w)
        except Exception:
            logger.exception("Failed to respawn trade RPC worker")

    def call(self, method_name: str, args: tuple = (), *, timeout: float = 15.0):
        if self._closing:
            raise RuntimeError("Trade RPC worker pool shut down")
        worker = self._q.get(timeout=5.0)
        requeue = True
        try:
            if not worker.is_alive():
                requeue = False
                raise RuntimeError("Trade RPC worker is not alive")
            return worker.call(method_name, args, timeout=timeout)
        except Exception:
            if not worker.is_alive():
                requeue = False
            raise
        finally:
            if requeue and not self._closing and worker.is_alive():
                self._q.put(worker)
            else:
                with self._lock:
                    if worker in self._all:
                        self._all.remove(worker)
                try:
                    worker.close()
                except Exception:
                    pass
                if not self._closing:
                    threading.Thread(target=self._respawn_bg, name="trade-rpc-respawn", daemon=True).start()

    def shutdown(self) -> None:
        with self._lock:
            if self._closing:
                return
            self._closing = True
            workers = list(self._all)
            self._all.clear()
        for w in workers:
            try:
                w.close()
            except Exception:
                pass


def build_trade_command(method: str, request, reference: str) -> dict:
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
        if not math.isfinite(request.volume_lots) or request.volume_lots < 0:
            raise ValueError("Invalid close volume")
        if request.login <= 0 or request.position_ticket <= 0:
            raise ValueError("ClosePosition requires login and position_ticket")
        cmd.update(login=request.login, position_ticket=request.position_ticket, volume_lots=request.volume_lots)
        return cmd

    if method == "CancelOrder":
        if request.login <= 0 or request.order_ticket <= 0:
            raise ValueError("CancelOrder requires login and order_ticket")
        cmd.update(login=request.login, order_ticket=request.order_ticket)
        return cmd

    if method == "ModifyPosition":
        if request.login <= 0 or request.position_ticket <= 0:
            raise ValueError("ModifyPosition requires login and position_ticket")
        cmd.update(login=request.login, position_ticket=request.position_ticket)
        for field in ("price_sl", "price_tp"):
            if request.HasField(field):
                val = float(getattr(request, field))
                if not math.isfinite(val) or val < 0:
                    raise ValueError(f"Invalid {field}")
                cmd[field] = val
        return cmd

    if method == "ModifyOrder":
        if request.login <= 0 or request.order_ticket <= 0:
            raise ValueError("ModifyOrder requires login and order_ticket")
        cmd.update(login=request.login, order_ticket=request.order_ticket)
        for field in ("price_order", "price_trigger", "price_sl", "price_tp"):
            if request.HasField(field):
                val = float(getattr(request, field))
                if not math.isfinite(val) or val < 0:
                    raise ValueError(f"Invalid {field}")
                if field == "price_order" and val <= 0:
                    raise ValueError("Pending order price_order must be > 0")
                cmd[field] = val
        expiration = int(getattr(request, "time_expiration", 0) or 0)
        if expiration < 0:
            raise ValueError("Invalid time_expiration")
        raw_type_time = (getattr(request, "type_time", "") or "").strip()
        if raw_type_time:
            type_time = resolve_order_time_int(raw_type_time)
            if type_time == ORDER_TIME_GTC:
                cmd["type_time"] = ORDER_TIME_GTC
                cmd["time_expiration"] = 0
            elif type_time in (ORDER_TIME_SPECIFIED, ORDER_TIME_SPECIFIED_DAY):
                if expiration <= 0:
                    raise ValueError("type_time=SPECIFIED requires a valid time_expiration")
                cmd["type_time"] = type_time
                cmd["time_expiration"] = expiration
            else:
                cmd["type_time"] = type_time
                cmd["time_expiration"] = expiration
        elif expiration > 0:
            cmd["type_time"] = ORDER_TIME_SPECIFIED
            cmd["time_expiration"] = expiration
        comment = getattr(request, "comment", "") or ""
        if comment:
            cmd["comment"] = comment
        return cmd

    raise ValueError(f"Unknown trade operation: {method}")


def trade_result_to_proto(method: str, row: dict):
    fields = dict(ret_code=row["code"], ret_msg=row["message"], time_now=get_current_timestamp())
    if method == "SendOrder":
        return pb.SendOrderResponse(
            **fields,
            result=pb.SendOrderResponse.Result(
                order_ticket=row.get("order_ticket", 0),
                deal_ticket=row.get("deal_ticket", 0),
            ),
        )
    if method == "ClosePosition":
        return pb.ClosePositionResponse(
            **fields,
            result=pb.ClosePositionResponse.Result(
                order_ticket=row.get("order_ticket", 0),
                deal_ticket=row.get("deal_ticket", 0),
                close_price=row.get("price", 0),
                profit=row.get("profit", 0),
                profit_confirmed=row.get("profit_confirmed", False),
                close_time=row.get("close_time", 0),
            ),
        )
    response_map = {
        "CancelOrder": pb.CancelOrderResponse,
        "ModifyOrder": pb.ModifyOrderResponse,
        "ModifyPosition": pb.ModifyPositionResponse,
    }
    return response_map[method](**fields)


def build_local_dealer_request(cmd: dict, pumping) -> dict | None:
    op = cmd["op"]
    if op == "SendOrder":
        return cmd["fields"]
    if pumping is None:
        return None
    if op == "ClosePosition":
        position_ticket = cmd["position_ticket"]
        pos = pumping.get_position_fields(position_ticket)
        if pos is None:
            return None
        if int(pos["Login"]) != cmd["login"]:
            raise ValueError("Position not found for this account")
        available_ext = int(pos.get("VolumeExt") or int(pos["Volume"]) * MT5_VOLUME_EXT_RATIO)
        if cmd["volume_lots"] > 0 and lots_to_volume(cmd["volume_lots"], MT5_VOLUME_EXT_SCALE) > available_ext:
            return None
        return build_dealer_request_fields(cmd, {position_ticket: pos}, {})
    if op == "CancelOrder":
        order_ticket = cmd["order_ticket"]
        order = pumping.get_order_fields(order_ticket)
        if order is None:
            return None
        if int(order["Login"]) != cmd["login"]:
            raise ValueError("Pending order not found for this account")
        return build_dealer_request_fields(cmd, {}, {order_ticket: order})
    if op == "ModifyOrder":
        order_ticket = cmd["order_ticket"]
        order = pumping.get_order_fields(order_ticket)
        if order is None:
            return None
        if int(order["Login"]) != cmd["login"]:
            raise ValueError("Pending order not found for this account")
        return build_dealer_request_fields(cmd, {}, {order_ticket: order})
    if op == "ModifyPosition":
        position_ticket = cmd["position_ticket"]
        pos = pumping.get_position_fields(position_ticket)
        if pos is None:
            return None
        if int(pos["Login"]) != cmd["login"]:
            raise ValueError("Position not found for this account")
        return build_dealer_request_fields(cmd, {position_ticket: pos}, {})
    return None


def apply_close_deal_settlement(row: dict, deal: dict | None) -> bool:
    if not deal:
        return False
    if int(deal.get("login", 0)) != int(row.get("login", 0)):
        return False
    if int(deal.get("order_ticket", 0)) != int(row.get("order_ticket", 0)):
        return False
    if int(deal.get("entry", -1)) not in CLOSING_DEAL_ENTRIES:
        return False
    if int(deal.get("volume_ext", 0)) != int(row.get("volume_ext", 0)):
        return False
    row.update(
        profit=float(deal["profit"]),
        profit_confirmed=True,
        close_time=int(deal["time"]),
    )
    return True


def _pool_has_credentials(pool) -> bool:
    return (
        isinstance(getattr(pool, "host", None), str)
        and bool(pool.host)
        and isinstance(getattr(pool, "port", None), int)
        and isinstance(getattr(pool, "login", None), int)
        and isinstance(getattr(pool, "password", None), str)
    )


class TradeDispatcher:
    def __init__(self, pool, lanes, invalidate, *, pumping=None, stream_pool=None):
        if not 1 <= lanes <= pool.max_connections:
            raise ValueError("Trade lanes must fit the connection pool")
        self.pool = pool
        self.pumping = pumping
        self.journal = configured_journal()
        if not self.journal:
            raise ValueError("MT5_TRADE_LANES requires a shared execution journal")
        self.journal.client.ping()
        self.invalidate = invalidate
        self._lock = threading.Lock()
        self._stopping = False

        streaming_env = os.getenv("MT5_DEALER_STREAMING", "1").lower() in ("1", "true", "yes")
        inprocess_env = os.getenv("MT5_DEALER_INPROCESS", "1").lower() in ("1", "true", "yes")
        self._stream_pool = stream_pool
        self._owns_stream_pool = False
        self._inprocess_dealer = False
        if self._stream_pool is None and streaming_env and _pool_has_credentials(pool):
            wait_seconds = float(os.getenv("MT5_DEALER_WAIT_SECONDS", "12"))
            if inprocess_env:
                from dealer_stream import InProcessDealerPool

                connections = int(os.getenv("MT5_DEALER_CONNECTIONS", "64"))
                self._stream_pool = InProcessDealerPool(
                    host=pool.host,
                    port=pool.port,
                    login=pool.login,
                    password=pool.password,
                    connections=connections,
                    timeout_ms=getattr(pool, "timeout_ms", 120000),
                    wait_seconds=wait_seconds,
                )
                self._inprocess_dealer = True
            else:
                from dealer_stream import StreamingDealerPool

                workers = int(os.getenv("MT5_DEALER_WORKERS", "1"))
                connections_per_worker = int(os.getenv("MT5_DEALER_CONNECTIONS_PER_WORKER", "16"))
                self._stream_pool = StreamingDealerPool(
                    host=pool.host,
                    port=pool.port,
                    login=pool.login,
                    password=pool.password,
                    workers=workers,
                    connections_per_worker=connections_per_worker,
                    timeout_ms=getattr(pool, "timeout_ms", 120000),
                    wait_seconds=wait_seconds,
                )
            self._owns_stream_pool = True

        self._streaming = self._stream_pool is not None
        self._rpc_worker_pool: Optional[_TradeRpcWorkerPool] = None
        self._cancel_exec: Optional[ThreadPoolExecutor] = None
        self._lookup_exec: Optional[ThreadPoolExecutor] = None
        if self._streaming:
            rpc_workers = int(os.getenv("MT5_TRADE_RPC_WORKERS", "8"))
            if rpc_workers > 0 and _pool_has_credentials(pool) and self._owns_stream_pool:
                self._rpc_worker_pool = _TradeRpcWorkerPool(
                    host=pool.host,
                    port=pool.port,
                    login=pool.login,
                    password=pool.password,
                    size=rpc_workers,
                    timeout_ms=getattr(pool, "timeout_ms", 120000),
                )
            self._close_deal_wait = float(os.getenv("MT5_CLOSE_DEAL_WAIT_MS", "10")) / 1000.0
            self._order_cancel_batch = os.getenv("MT5_ORDER_CANCEL_BATCH_ENABLED", "1").lower() in ("1", "true", "yes")
            self._cancel_coalesce = float(os.getenv("MT5_ORDER_CANCEL_COALESCE_MS", "4")) / 1000.0
            self._cancel_workers = max(1, int(os.getenv("MT5_ORDER_CANCEL_WORKERS", "4")))
            self._settlement_workers = max(1, int(os.getenv("MT5_CLOSE_DEAL_WORKERS", "6")))
            self._resolve_workers = max(1, int(os.getenv("MT5_JOURNAL_RESOLVE_WORKERS", "1")))
            self._claim_q: queue.Queue = queue.Queue(maxsize=4096)
            self._lookup_q: queue.Queue = queue.Queue(maxsize=4096)
            self._cancel_q: queue.Queue = queue.Queue(maxsize=4096)
            self._settlement_q: queue.Queue = queue.Queue(maxsize=4096)
            self._settlement_drain_lock = threading.Lock()
            self._resolve_q: queue.Queue = queue.Queue(maxsize=4096)
            self._login_lock = threading.Lock()
            self._login_queues: dict[int, deque[TradeWorkItem]] = {}
            self._queues = []
            self._cancel_exec = ThreadPoolExecutor(
                max_workers=max(self._cancel_workers + 2, rpc_workers if rpc_workers > 0 else self._cancel_workers),
                thread_name_prefix="cancel-chunk",
            )
            self._lookup_exec = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ticket-lookup")
            self._claim_thread = threading.Thread(target=self._claim_loop, name="dealer-claim", daemon=True)
            self._lookup_thread = threading.Thread(target=self._lookup_loop, name="dealer-lookup", daemon=True)
            self._cancel_thread = threading.Thread(target=self._cancel_loop, name="dealer-cancel", daemon=True)
            self._settlement_threads = [
                threading.Thread(target=self._settlement_loop, name=f"close-settlement-{i}", daemon=True)
                for i in range(self._settlement_workers)
            ]
            self._resolve_threads = [
                threading.Thread(target=self._resolve_loop, name=f"journal-resolve-{i}", daemon=True)
                for i in range(self._resolve_workers)
            ]
            self._threads = [
                self._claim_thread,
                self._lookup_thread,
                self._cancel_thread,
                *self._settlement_threads,
                *self._resolve_threads,
            ]
            for thread in self._threads:
                thread.start()
        else:
            self.delay = float(os.getenv("MT5_DEALER_COALESCE_MS", "8")) / 1000
            if not 0 <= self.delay <= 0.1:
                raise ValueError("MT5_DEALER_COALESCE_MS must be in [0,100]")
            self.burst_idle = float(os.getenv("MT5_DEALER_BURST_IDLE_MS", "0")) / 1000
            if not 0 <= self.burst_idle <= 0.1:
                raise ValueError("MT5_DEALER_BURST_IDLE_MS must be in [0,100]")
            self.window = int(os.getenv("MT5_DEALER_BATCH_SIZE", str(MAX_DEALER_BATCH)))
            if not 1 <= self.window <= MAX_DEALER_BATCH:
                raise ValueError(f"MT5_DEALER_BATCH_SIZE must be within 1..{MAX_DEALER_BATCH}")
            self._queues = [queue.Queue(maxsize=256) for _ in range(lanes)]
            self._threads = [
                threading.Thread(target=self._run, args=(q,), name=f"dealer-{i}", daemon=True)
                for i, q in enumerate(self._queues)
            ]
            for thread in self._threads:
                thread.start()

    def submit(self, method: str, request, reference: Optional[str] = None) -> Future:
        future = Future()
        try:
            ref = reference or uuid.uuid4().hex[:30]
            cmd = build_trade_command(method, request, ref)
            return self.submit_command(cmd, future=future)
        except (ValueError, OverflowError, TypeError) as exc:
            future.set_result(dict(code=MT_RET_ERR_PARAMS, message=str(exc)))
        return future

    def submit_command(self, cmd: dict, *, future: Optional[Future] = None) -> Future:
        fut = future if future is not None else Future()
        try:
            key = self.journal.key("trade", cmd["login"], cmd["reference"])
            work = TradeWorkItem(key, cmd, fut, time.monotonic())
            with self._lock:
                if self._stopping:
                    raise queue.Full()
                if self._streaming:
                    self._claim_q.put_nowait(work)
                else:
                    self._queues[cmd["login"] % len(self._queues)].put_nowait(work)
        except queue.Full:
            fut.set_result(dict(code=TRADE_RETCODE_TOO_MANY_REQUESTS, message="Trade queue full, not sent"))
        except (ValueError, OverflowError, TypeError) as exc:
            fut.set_result(dict(code=MT_RET_ERR_PARAMS, message=str(exc)))
        return fut

    def submit_claimed_batch(
        self,
        items: list[tuple[int, dict]],
        callback: Callable[[int, dict], None],
    ) -> None:
        """Execute already-journal-claimed commands (used by native macOS HTTP edge bridge)."""
        if not items:
            return
        with self._lock:
            if self._stopping or not self._streaming:
                for seq, _ in items:
                    callback(seq, dict(code=MT_RET_ERR_TIMEOUT, message="Trade dispatcher unavailable", unknown=True))
                return
        now = time.monotonic()
        jobs = [
            TradeWorkItem(
                key="",
                command=cmd,
                future=None,
                created=now,
                skip_journal=True,
                bridge_cb=(seq, callback),
            )
            for seq, cmd in items
        ]
        self._dispatch_batch(jobs)

    @staticmethod
    def _drain(q: queue.Queue, limit: int = 128):
        first = q.get()
        if first is None:
            return None, True
        items = [first]
        stopping = False
        while len(items) < limit:
            try:
                nxt = q.get_nowait()
            except queue.Empty:
                break
            if nxt is None:
                stopping = True
                break
            items.append(nxt)
        return items, stopping

    def _claim_loop(self):
        while True:
            items, stopping = self._drain(self._claim_q, 512)
            if items is None:
                return
            ready = []
            now = time.monotonic()
            for job in items:
                if not job.future.set_running_or_notify_cancel():
                    continue
                if now - job.created > 15:
                    job.future.set_result(
                        dict(code=TRADE_RETCODE_TOO_MANY_REQUESTS, message="Expired in queue, not sent")
                    )
                else:
                    ready.append(job)
            if ready:
                try:
                    t_c0 = time.monotonic()
                    records = self.journal.reserve([(job.key, job.command) for job in ready])
                    claim_ms = (time.monotonic() - t_c0) * 1000
                except Exception:
                    logger.exception("Journal claim failed; trade not sent")
                    for job in ready:
                        if not job.future.done():
                            job.future.set_result(
                                dict(code=MT_RET_ERR_TIMEOUT, message="Journal unavailable, trade not sent")
                            )
                    records = []
                to_send = []
                for job, old in zip(ready, records):
                    if old is None:
                        to_send.append(job)
                    elif old["payload"] != job.command:
                        job.future.set_result(
                            dict(code=MT_RET_ERR_PARAMS, message="Reference already used with different payload")
                        )
                    elif old["state"] == "pending":
                        job.future.set_result(dict(code=MT_RET_ERR_TIMEOUT, message="Reconciliation pending"))
                    else:
                        job.future.set_result(old["result"])
                if to_send:
                    logger.debug("TRADE_CLAIM size=%d claim_ms=%.2f", len(to_send), claim_ms)
                    self._dispatch_batch(to_send)
            if stopping:
                return

    def _dispatch_batch(self, jobs: list[TradeWorkItem]):
        ready_jobs = []
        with self._login_lock:
            for job in jobs:
                login = job.command["login"]
                q = self._login_queues.get(login)
                if q is not None:
                    q.append(job)
                else:
                    self._login_queues[login] = deque()
                    ready_jobs.append(job)
        if not ready_jobs:
            return
        self._send_streaming_many(ready_jobs)

    def _release_login(self, login: int):
        nxt = None
        with self._login_lock:
            q = self._login_queues.get(login)
            if q:
                nxt = q.popleft()
            else:
                self._login_queues.pop(login, None)
        if nxt is not None:
            self._send_streaming_many([nxt])

    def _rpc_resolve_trade_requests_batch(self, cmds: list[dict]):
        if self._rpc_worker_pool is not None:
            return self._rpc_worker_pool.call("build_dealer_requests_batch", (cmds,), timeout=20.0)
        with self.pool.get_connection(timeout=5) as conn:
            return conn.api.build_dealer_requests_batch(cmds, _timeout=20)

    def _resolve_lookup_chunk(self, chunk: list[TradeWorkItem]) -> None:
        t0 = time.perf_counter()
        try:
            resolved = self._rpc_resolve_trade_requests_batch([job.command for job in chunk])
            if not isinstance(resolved, (list, tuple)) or len(resolved) != len(chunk):
                raise RuntimeError("Unexpected build_dealer_requests_batch result length")
        except Exception as exc:
            for job in chunk:
                self._resolve_q.put((job, dict(code=MT_RET_ERR_TIMEOUT, message=f"Lookup failed: {exc}", unknown=True)))
            return
        lookup_ms = (time.perf_counter() - t0) * 1000
        to_dealer: list[TradeWorkItem] = []
        for job, item in zip(chunk, resolved):
            status, payload = item[0], item[1]
            if status != "ok":
                self._deliver_result(job, dict(code=MT_RET_ERR_PARAMS, message=str(payload)))
                continue
            job.pre_fields = dict(payload)
            if self._order_cancel_batch and job.command["op"] == "CancelOrder":
                self._cancel_q.put(job)
                continue
            to_dealer.append(job)
        if not to_dealer:
            return
        submit_many_cb = getattr(self._stream_pool, "submit_many_cb", None)
        if submit_many_cb is not None:
            try:
                submit_many_cb(
                    [
                        (j.command, j.pre_fields, lambda row, job=j, lms=lookup_ms: self._on_dealer_row(job, row, lookup_ms=lms))
                        for j in to_dealer
                    ]
                )
            except Exception:
                logger.exception("Streaming dealer direct batch submit after lookup failed; outcomes uncertain")
                for job in to_dealer:
                    self._deliver_result(
                        job, dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry", unknown=True)
                    )
            return
        submit_many = getattr(self._stream_pool, "submit_many", None)
        if submit_many is not None and len(to_dealer) > 1:
            try:
                futs = submit_many([(j.command, j.pre_fields) for j in to_dealer])
            except Exception:
                logger.exception("Streaming dealer batch submit after lookup failed; outcomes uncertain")
                for job in to_dealer:
                    self._deliver_result(
                        job, dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry", unknown=True)
                    )
                return
            for job, fut in zip(to_dealer, futs):
                fut.add_done_callback(lambda f, j=job, lms=lookup_ms: self._on_dealer_done(j, f, lookup_ms=lms))
        else:
            for job in to_dealer:
                try:
                    dealer_future = self._stream_pool.submit(job.command, job.pre_fields)
                except Exception:
                    logger.exception("Streaming dealer submit after lookup failed; outcome uncertain")
                    self._deliver_result(
                        job, dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry", unknown=True)
                    )
                    continue
                dealer_future.add_done_callback(
                    lambda fut, j=job, lms=lookup_ms: self._on_dealer_done(j, fut, lookup_ms=lms)
                )

    def _lookup_loop(self):
        while True:
            items, stopping = self._drain(self._lookup_q, 250)
            if items is None:
                return
            if len(items) < 250 and not stopping:
                deadline = time.monotonic() + 0.003
                while len(items) < 250:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    try:
                        extra = self._lookup_q.get(timeout=rem)
                    except queue.Empty:
                        break
                    if extra is None:
                        stopping = True
                        break
                    items.append(extra)
            self._lookup_exec.submit(self._resolve_lookup_chunk, items)
            if stopping:
                return

    def _send_streaming_many(self, jobs: list[TradeWorkItem]):
        to_dealer: list[TradeWorkItem] = []
        for job in jobs:
            try:
                job.pre_fields = build_local_dealer_request(job.command, self.pumping)
            except (ValueError, TypeError, OverflowError) as exc:
                self._deliver_result(job, dict(code=MT_RET_ERR_PARAMS, message=str(exc)))
                continue
            if self._order_cancel_batch and job.command["op"] == "CancelOrder" and job.pre_fields is not None:
                self._cancel_q.put(job)
                continue
            if job.pre_fields is None and self._inprocess_dealer and self._rpc_worker_pool is not None:
                self._lookup_q.put(job)
                continue
            to_dealer.append(job)
        if not to_dealer:
            return
        submit_many_cb = getattr(self._stream_pool, "submit_many_cb", None)
        if submit_many_cb is not None:
            try:
                submit_many_cb([(j.command, j.pre_fields, lambda row, job=j: self._on_dealer_row(job, row)) for j in to_dealer])
            except Exception:
                logger.exception("Streaming dealer direct batch submit failed; outcomes uncertain")
                for job in to_dealer:
                    self._deliver_result(
                        job, dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry", unknown=True)
                    )
            return
        submit_many = getattr(self._stream_pool, "submit_many", None)
        if submit_many is not None and len(to_dealer) > 1:
            try:
                futs = submit_many([(j.command, j.pre_fields) for j in to_dealer])
            except Exception:
                logger.exception("Streaming dealer batch submit failed; outcomes uncertain")
                for job in to_dealer:
                    self._deliver_result(
                        job, dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry", unknown=True)
                    )
                return
            for job, fut in zip(to_dealer, futs):
                fut.add_done_callback(lambda f, j=job: self._on_dealer_done(j, f))
        else:
            for job in to_dealer:
                try:
                    dealer_future = self._stream_pool.submit(job.command, job.pre_fields)
                except Exception:
                    logger.exception("Streaming dealer submit failed; outcome uncertain")
                    self._deliver_result(
                        job, dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry", unknown=True)
                    )
                    continue
                dealer_future.add_done_callback(lambda fut, j=job: self._on_dealer_done(j, fut))

    def _rpc_cancel_orders_batch(self, order_tickets: list[int]):
        if self._rpc_worker_pool is not None:
            return self._rpc_worker_pool.call("order_cancel_batch", (order_tickets,), timeout=15.0)
        with self.pool.get_connection(timeout=5) as conn:
            return conn.api.order_cancel_batch(order_tickets, _timeout=15)

    def _run_cancel_chunk(self, chunk: list[TradeWorkItem]) -> None:
        order_tickets = [int(job.command["order_ticket"]) for job in chunk]
        t0 = time.perf_counter()
        try:
            codes = self._rpc_cancel_orders_batch(order_tickets)
            dealer_ms = (time.perf_counter() - t0) * 1000
            if not isinstance(codes, (list, tuple)) or len(codes) != len(chunk):
                raise RuntimeError("Unexpected OrderCancelBatch result length")
            for job, ret in zip(chunk, codes):
                rc = int(ret)
                if rc == MT_RET_OK:
                    row = dict(code=MT_RET_OK, message="OK", order_ticket=job.command["order_ticket"], dealer_ms=dealer_ms)
                else:
                    row = dict(
                        code=rc,
                        message=f"OrderCancelBatch failed: {rc}",
                        order_ticket=job.command["order_ticket"],
                        unknown=False,
                        dealer_ms=dealer_ms,
                    )
                self._deliver_result(job, row)
        except Exception:
            logger.exception("OrderCancelBatch failed; outcomes uncertain")
            for job in chunk:
                self._deliver_result(
                    job, dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry", unknown=True)
                )

    def _cancel_loop(self):
        while True:
            items, stopping = self._drain(self._cancel_q, 512)
            if items is None:
                return
            if self._cancel_coalesce > 0 and len(items) < 500 and not stopping:
                deadline = time.monotonic() + self._cancel_coalesce
                while len(items) < 500:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    try:
                        extra = self._cancel_q.get(timeout=rem)
                    except queue.Empty:
                        break
                    if extra is None:
                        stopping = True
                        break
                    items.append(extra)
            n = len(items)
            if n <= 32 or self._cancel_workers == 1:
                self._cancel_exec.submit(self._run_cancel_chunk, items)
            else:
                chunks_count = min(self._cancel_workers, max(1, math.ceil(n / 64)))
                chunk_size = min(125, math.ceil(n / chunks_count))
                for i in range(0, n, chunk_size):
                    self._cancel_exec.submit(self._run_cancel_chunk, items[i : i + chunk_size])
            if stopping:
                return

    def _seed_local_state(self, job: TradeWorkItem, row: dict) -> None:
        pumping = self.pumping
        if pumping is None or row.get("code") != MT_RET_OK:
            return
        cmd = job.command
        op = cmd["op"]
        if op == "SendOrder":
            order_ticket = int(row.get("order_ticket") or 0)
            if order_ticket <= 0:
                return
            fields = cmd.get("fields") or {}
            action = int(fields.get("Action") or 0)
            if action == TA_DEALER_ORD_PENDING and hasattr(pumping, "seed_order_fields"):
                pumping.seed_order_fields(
                    order_ticket,
                    {
                        "Login": int(cmd["login"]),
                        "Symbol": str(fields.get("Symbol", "")),
                        "Order": order_ticket,
                        "Type": int(fields.get("Type", 0)),
                        "PriceOrder": float(fields.get("PriceOrder", 0.0)),
                        "PriceTrigger": float(fields.get("PriceTrigger", 0.0)),
                        "PriceSL": float(fields.get("PriceSL", 0.0)),
                        "PriceTP": float(fields.get("PriceTP", 0.0)),
                        "TypeTime": int(fields.get("TypeTime", 0)),
                        "TimeExpiration": int(fields.get("TimeExpiration", 0)),
                        "VolumeCurrent": int(fields.get("Volume", 0)),
                        "Comment": str(fields.get("Comment", "")),
                    },
                )
            elif action == TA_DEALER_POS_EXECUTE and hasattr(pumping, "seed_position_fields"):
                vol_ext = int(row.get("volume_ext") or 0)
                price_open = float(row.get("price") or 0.0)
                if vol_ext > 0 and price_open > 0:
                    pumping.seed_position_fields(
                        order_ticket,
                        {
                            "Login": int(cmd["login"]),
                            "Symbol": str(fields.get("Symbol", "")),
                            "Position": order_ticket,
                            "Action": int(fields.get("Type", 0)),
                            "Volume": vol_ext // MT5_VOLUME_EXT_RATIO,
                            "VolumeExt": vol_ext,
                            "PriceOpen": price_open,
                            "PriceSL": float(fields.get("PriceSL", 0.0)),
                            "PriceTP": float(fields.get("PriceTP", 0.0)),
                        },
                    )
        elif op in ("ModifyOrder", "ModifyPosition", "CancelOrder") and hasattr(pumping, "update_cached_trade_fields"):
            pumping.update_cached_trade_fields(cmd)

    def _deliver_result(self, job: TradeWorkItem, row: dict) -> None:
        if job.skip_journal:
            login = job.command["login"]
            self.invalidate(login)
            if job.bridge_cb is not None:
                seq, cb = job.bridge_cb
                try:
                    cb(seq, row)
                except Exception:
                    logger.exception("Bridge callback failed for seq=%s", seq)
            elif job.future is not None and not job.future.done():
                job.future.set_result(row)
            self._release_login(login)
            return
        self._resolve_q.put((job, row))

    def _on_dealer_row(self, job: TradeWorkItem, row: dict, *, lookup_ms: float = 0.0) -> None:
        if lookup_ms and isinstance(row, dict) and not row.get("lookup_ms"):
            row["lookup_ms"] = lookup_ms

        self._seed_local_state(job, row)

        if job.command["op"] == "ClosePosition" and row.get("code") == MT_RET_OK and row.get("deal_ticket"):
            deal_ticket = int(row["deal_ticket"])
            slot = _CloseSettlementSlot(job, row, deal_ticket, self)
            if self.pumping is not None:
                has_watch = callable(getattr(type(self.pumping), "watch_deal", None))
                if has_watch:
                    found = self.pumping.watch_deal(deal_ticket, slot.on_push)
                    if isinstance(found, dict) and slot.try_resolve(found):
                        return
                else:
                    deal = self.pumping.wait_deal(deal_ticket, timeout=0.0)
                    if slot.try_resolve(deal):
                        return
            self._settlement_q.put(slot)
            return
        self._deliver_result(job, row)

    def _on_dealer_done(self, job: TradeWorkItem, fut: Future, *, lookup_ms: float = 0.0):
        try:
            row = fut.result()
        except Exception:
            logger.exception("Streaming dealer outcome uncertain")
            row = dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry", unknown=True)
        self._on_dealer_row(job, row, lookup_ms=lookup_ms)

    def _rpc_fetch_close_deals(self, deal_tickets: list[int]) -> dict[int, dict]:
        if self._rpc_worker_pool is not None:
            fetched = self._rpc_worker_pool.call("request_close_deals", (deal_tickets,), timeout=15.0)
            if isinstance(fetched, (list, tuple)):
                return {
                    int(t[0]): {
                        "deal_ticket": int(t[0]),
                        "login": int(t[1]),
                        "order_ticket": int(t[2]),
                        "entry": int(t[3]),
                        "volume_ext": int(t[4]),
                        "profit": float(t[5]),
                        "time": int(t[6]),
                    }
                    for t in fetched
                }
            return {}
        with self.pool.get_connection(timeout=5) as conn:
            if hasattr(conn.api, "has_real_method") and conn.api.has_real_method("request_close_deals"):
                fetched = conn.api.request_close_deals(deal_tickets, _timeout=15)
                if isinstance(fetched, (list, tuple)):
                    return {
                        int(t[0]): {
                            "deal_ticket": int(t[0]),
                            "login": int(t[1]),
                            "order_ticket": int(t[2]),
                            "entry": int(t[3]),
                            "volume_ext": int(t[4]),
                            "profit": float(t[5]),
                            "time": int(t[6]),
                        }
                        for t in fetched
                    }
            else:
                fetched = conn.api.DealRequestByTickets(deal_tickets, _timeout=15)
                if isinstance(fetched, (list, tuple)):
                    return {
                        int(d.Deal): {
                            "deal_ticket": int(d.Deal),
                            "login": int(d.Login),
                            "order_ticket": int(d.Order),
                            "entry": int(d.Entry),
                            "volume_ext": int(d.VolumeExt),
                            "profit": float(d.Profit),
                            "time": int(d.Time),
                        }
                        for d in fetched
                    }
        return {}

    def _run_settlement_chunk(self, pending: list[_CloseSettlementSlot]) -> None:
        unresolved = [slot for slot in pending if not slot.done]
        if not unresolved:
            return
        fast_fetch = getattr(self._stream_pool, "fetch_deals", None)
        deal_tickets = [slot.deal_ticket for slot in unresolved]
        deals_by_ticket = {}
        try:
            if fast_fetch is not None:
                deals_by_ticket = fast_fetch(deal_tickets)
            else:
                deals_by_ticket = self._rpc_fetch_close_deals(deal_tickets)
        except Exception:
            logger.exception("Close deal settlement fallback lookup failed; realized profit needs reconciliation")
        for slot in unresolved:
            slot.finish_from_rpc(deals_by_ticket.get(slot.deal_ticket))

    def _settlement_loop(self):
        max_batch = max(1, int(os.getenv("MT5_CLOSE_DEAL_BATCH_SIZE", "64")))
        while True:
            pending: list[_CloseSettlementSlot] = []
            stopping = False
            with self._settlement_drain_lock:
                items, stopping = self._drain(self._settlement_q, max_batch)
                if items is None:
                    return
                for slot in items:
                    if slot.done:
                        continue
                    if self.pumping is not None and not callable(getattr(type(self.pumping), "watch_deal", None)):
                        if slot.try_resolve(self.pumping.wait_deal(slot.deal_ticket, timeout=0.0)):
                            continue
                    pending.append(slot)

                if pending and len(pending) < max_batch and self._close_deal_wait > 0 and not stopping:
                    deadline = time.monotonic() + self._close_deal_wait
                    if len(pending) == 1 and self._settlement_q.empty() and self.pumping is not None:
                        slot0 = pending[0]
                        if not slot0.done:
                            deal0 = self.pumping.wait_deal(
                                slot0.deal_ticket,
                                timeout=min(self._close_deal_wait, 0.003),
                            )
                            if slot0.try_resolve(deal0) or slot0.done:
                                pending.clear()

                    while pending and len(pending) < max_batch and not stopping:
                        rem = deadline - time.monotonic()
                        if rem <= 0:
                            break
                        try:
                            extra = self._settlement_q.get(timeout=rem)
                        except queue.Empty:
                            break
                        if extra is None:
                            stopping = True
                            break
                        batch_extra = [extra]
                        while len(pending) + len(batch_extra) < max_batch:
                            try:
                                nxt = self._settlement_q.get_nowait()
                            except queue.Empty:
                                break
                            if nxt is None:
                                stopping = True
                                break
                            batch_extra.append(nxt)
                        for slot in batch_extra:
                            if slot.done:
                                continue
                            if self.pumping is not None and not callable(getattr(type(self.pumping), "watch_deal", None)):
                                if slot.try_resolve(self.pumping.wait_deal(slot.deal_ticket, timeout=0.0)):
                                    continue
                            pending.append(slot)

                    if pending:
                        pending = [slot for slot in pending if not slot.done]

            if pending:
                self._run_settlement_chunk(pending)
            if stopping:
                return

    def _resolve_loop(self):
        while True:
            items, stopping = self._drain(self._resolve_q, 512)
            if items is None:
                return
            done = []
            for job, row in items:
                if job.skip_journal:
                    continue
                if not row.get("unknown") and not (
                    job.command["op"] == "ClosePosition" and row["code"] == MT_RET_OK and not row.get("profit_confirmed")
                ):
                    done.append((job.key, job.command, row))
            try:
                if done:
                    self.journal.resolve(done)
            except Exception:
                logger.exception("Journal completion deferred; preserve the actual dealer result")
            for job, row in items:
                login = job.command["login"]
                self.invalidate(login)
                if job.bridge_cb is not None:
                    seq, cb = job.bridge_cb
                    try:
                        cb(seq, row)
                    except Exception:
                        logger.exception("Bridge callback failed for seq=%s", seq)
                elif job.future is not None and not job.future.done():
                    job.future.set_result(row)
                self._release_login(login)
            if stopping:
                return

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
                    job.future.set_result(
                        dict(code=TRADE_RETCODE_TOO_MANY_REQUESTS, message="Expired in queue, not sent")
                    )
                else:
                    ready.append(job)
            try:
                if ready:
                    self._execute(ready)
            except Exception:
                logger.exception("Batch outcome uncertain, no writes will be replayed")
                for job in ready:
                    if not job.future.done():
                        job.future.set_result(
                            dict(code=MT_RET_ERR_TIMEOUT, message="Outcome unknown, reconcile before retry")
                        )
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
                job.future.set_result(
                    dict(code=MT_RET_ERR_PARAMS, message="Reference already used with different payload")
                )
            elif old["state"] == "pending":
                job.future.set_result(dict(code=MT_RET_ERR_TIMEOUT, message="Reconciliation pending"))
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
                job.command["op"] == "ClosePosition" and row["code"] == MT_RET_OK and not row.get("profit_confirmed")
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
            "lookup_ms=%.2f submit_ms=%.2f callback_wait_ms=%.2f settle_ms=%.2f receipt_ms=%.2f",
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
        if self._streaming:
            self._claim_q.put(None)
            self._claim_thread.join(timeout=10)
            self._lookup_q.put(None)
            self._lookup_thread.join(timeout=10)
            self._cancel_q.put(None)
            self._cancel_thread.join(timeout=10)
            if self._cancel_exec is not None:
                self._cancel_exec.shutdown(wait=True)
            if self._lookup_exec is not None:
                self._lookup_exec.shutdown(wait=True)
            if self._owns_stream_pool and self._stream_pool is not None:
                self._stream_pool.shutdown()
            for _ in self._settlement_threads:
                self._settlement_q.put(None)
            for thread in self._settlement_threads:
                thread.join(timeout=10)
            for _ in self._resolve_threads:
                self._resolve_q.put(None)
            for thread in self._resolve_threads:
                thread.join(timeout=10)
            if self._rpc_worker_pool is not None:
                self._rpc_worker_pool.shutdown()
        else:
            for q in self._queues:
                q.put(None)
            for thread in self._threads:
                thread.join(timeout=35)
