"""Full-duplex streaming multi-connection MT5 dealer workers with zero head-of-line blocking."""

from concurrent.futures import Future, ThreadPoolExecutor
import heapq
import logging
import multiprocessing
import os
import queue
import threading
import time
from typing import Any, Callable, Dict, Optional

from mt5_constants import (
    MT_RET_ERROR,
    MT_RET_ERR_PARAMS,
    MT_RET_ERR_TIMEOUT,
    MT_RET_OK,
    TA_DEALER_ORD_PENDING,
    UNCERTAIN_TRADE_RETCODES,
)

try:
    from dealer import DealerAnswer as _DealerAnswer
except ImportError:
    _DealerAnswer = None

logger = logging.getLogger(__name__)

_RECONNECT_SENTINEL = object()


def _connect_shard(mt5, server_address: str, login: int, password: str, timeout_ms: int):
    api = mt5.ManagerAPI()
    if not api.Connect(server_address, login, password, 0, timeout_ms):
        raise ConnectionError(f"MT5 dealer shard connect failed: {mt5.LastError()}")
    return api


class _StreamingSink:
    """Single-request dealer sink that pushes its result back immediately on OnDealerAnswer."""

    __slots__ = ("seq", "login", "pending_order", "started", "deadline", "lookup_ms", "_callback", "_lock", "_done")

    def __init__(
        self,
        seq: int,
        login: int,
        pending_order: bool,
        started: float,
        deadline: float,
        lookup_ms: float,
        callback: Callable[[int, dict], None],
    ):
        self.seq = seq
        self.login = login
        self.pending_order = pending_order
        self.started = started
        self.deadline = deadline
        self.lookup_ms = lookup_ms
        self._callback = callback
        self._lock = threading.Lock()
        self._done = False

    def OnDealerResult(self, result):
        pass

    def OnDealerAnswer(self, request):
        answer_cls = _DealerAnswer
        if answer_cls is None:
            from dealer import DealerAnswer as answer_cls

        received = time.perf_counter()
        try:
            answer = answer_cls.from_request(request)
        except (AttributeError, TypeError, ValueError, OverflowError):
            logger.exception("Invalid streaming dealer response; execution status is unknown")
            self.finish(
                dict(code=MT_RET_ERR_TIMEOUT, message="Invalid dealer response, reconcile before retry", unknown=True)
            )
            return
        outcome = answer.outcome(pending=self.pending_order)
        ok = outcome["status"] == "ok"
        self.finish(
            dict(
                code=MT_RET_OK if ok else answer.retcode or MT_RET_ERROR,
                message=outcome.get("message", "OK"),
                unknown=not ok and answer.retcode in UNCERTAIN_TRADE_RETCODES,
                order_ticket=answer.order_ticket,
                deal_ticket=answer.deal_ticket,
                login=self.login,
                volume_ext=answer.volume_ext,
                price=answer.price,
                native_code=answer.retcode,
                dealer_ms=(received - self.started) * 1000,
                lookup_ms=self.lookup_ms,
            )
        )

    def finish(self, row: dict) -> bool:
        with self._lock:
            if self._done:
                return False
            self._done = True
        self._callback(self.seq, row)
        return True

    @property
    def done(self) -> bool:
        return self._done


def _resolve_dealer_request_fields(api, cmd: dict) -> dict:
    from dealer_batch import _index_by_ticket, build_dealer_request_fields

    op = cmd["op"]
    if op == "SendOrder":
        return cmd["fields"]
    orders = (
        _index_by_ticket(api, "OrderRequestByTickets", [cmd["order_ticket"]], "Order")
        if op in ("ModifyOrder", "CancelOrder")
        else {}
    )
    positions = (
        _index_by_ticket(api, "PositionRequestByTickets", [cmd["position_ticket"]], "Position")
        if op in ("ModifyPosition", "ClosePosition")
        else {}
    )
    return build_dealer_request_fields(cmd, positions, orders)


def _stream_worker_main(
    req_rx,
    resp_tx,
    host: str,
    port: int,
    login: int,
    password: str,
    connections: int,
    shard_stride: int,
    timeout_ms: int,
    wait_seconds: float,
) -> None:
    import MT5Manager as mt5
    from mt5_utils import get_mt5_error_code

    server_address = f"{host}:{port}"
    apis = [None] * connections
    try:
        def _init(idx: int):
            apis[idx] = _connect_shard(mt5, server_address, login, password, timeout_ms)

        with ThreadPoolExecutor(max_workers=min(connections, 32)) as ex:
            list(ex.map(_init, range(connections)))
    except Exception as exc:
        try:
            resp_tx.send(("__connect_error__", str(exc)))
        except Exception:
            pass
        for api in apis:
            if api is not None:
                try:
                    api.Disconnect()
                except Exception:
                    pass
        return

    resp_tx.send(("__connected__", connections))

    send_lock = threading.Lock()
    active_lock = threading.Lock()
    active_sinks: Dict[int, tuple] = {}
    stop_event = threading.Event()
    pending_action = TA_DEALER_ORD_PENDING

    def send_reply(seq: int, row: dict):
        with active_lock:
            active_sinks.pop(seq, None)
        try:
            with send_lock:
                resp_tx.send((seq, row))
        except (BrokenPipeError, OSError):
            stop_event.set()

    def watchdog():
        while not stop_event.wait(0.25):
            now = time.perf_counter()
            expired = []
            with active_lock:
                for seq, (api, sink) in list(active_sinks.items()):
                    if sink.done:
                        active_sinks.pop(seq, None)
                    elif now >= sink.deadline:
                        active_sinks.pop(seq, None)
                        expired.append((api, sink))
            for api, sink in expired:
                if sink.finish(dict(code=MT_RET_ERR_TIMEOUT, message="Confirmation outstanding", unknown=True)):
                    try:
                        api.DealerUnsubscribe(sink)
                    except Exception:
                        logger.warning("Streaming dealer unsubscribe failed")

    wd_thread = threading.Thread(target=watchdog, name="dealer-watchdog", daemon=True)
    wd_thread.start()

    shard_queues = [queue.Queue() for _ in range(connections)]

    def shard_loop(shard_idx: int):
        q = shard_queues[shard_idx]
        while True:
            item = q.get()
            if item is None:
                return
            seq, cmd, pre_fields = item
            api = apis[shard_idx]
            lookup_ms = 0.0
            try:
                if pre_fields is not None:
                    fields = pre_fields
                else:
                    t_l0 = time.perf_counter()
                    fields = _resolve_dealer_request_fields(api, cmd)
                    lookup_ms = (time.perf_counter() - t_l0) * 1000
                request = mt5.MTRequest(api)
                for key, value in fields.items():
                    setattr(request, key, value)
            except (ValueError, TypeError, AttributeError, OverflowError) as exc:
                send_reply(seq, dict(code=MT_RET_ERR_PARAMS, message=str(exc)))
                continue
            except Exception as exc:
                send_reply(seq, dict(code=MT_RET_ERR_TIMEOUT, message=f"Lookup failed: {exc}", unknown=True))
                continue

            started = time.perf_counter()
            sink = _StreamingSink(
                seq=seq,
                login=cmd["login"],
                pending_order=int(fields["Action"]) == pending_action,
                started=started,
                deadline=started + wait_seconds,
                lookup_ms=lookup_ms,
                callback=send_reply,
            )
            with active_lock:
                active_sinks[seq] = (api, sink)
            try:
                sent = api.DealerSend(request, sink)
            except Exception:
                with active_lock:
                    active_sinks.pop(seq, None)
                send_reply(seq, dict(code=MT_RET_ERR_TIMEOUT, message="Dealer submission outcome unknown", unknown=True))
                continue
            if not sent:
                err = get_mt5_error_code(mt5.LastError()) or MT_RET_ERROR
                with active_lock:
                    active_sinks.pop(seq, None)
                send_reply(seq, dict(code=err, message="DealerSend failed", unknown=True))
                if hasattr(api, "IsConnected") and not api.IsConnected():
                    try:
                        api.Disconnect()
                        apis[shard_idx] = _connect_shard(mt5, server_address, login, password, timeout_ms)
                    except Exception:
                        logger.warning("Failed to reconnect streaming dealer shard %d", shard_idx)

    shard_threads = [
        threading.Thread(target=shard_loop, args=(i,), name=f"dealer-shard-{i}", daemon=True)
        for i in range(connections)
    ]
    for t in shard_threads:
        t.start()

    try:
        while not stop_event.is_set():
            try:
                msg = req_rx.recv()
            except (EOFError, OSError):
                break
            if msg is None:
                break
            if isinstance(msg, list):
                for seq, cmd, pre_fields in msg:
                    shard_queues[(cmd["login"] // shard_stride) % connections].put((seq, cmd, pre_fields))
            else:
                seq, cmd, pre_fields = msg
                shard_queues[(cmd["login"] // shard_stride) % connections].put((seq, cmd, pre_fields))
    finally:
        stop_event.set()
        for q in shard_queues:
            q.put(None)
        for t in shard_threads:
            t.join(timeout=3)
        wd_thread.join(timeout=2)
        for api in apis:
            if api is not None:
                try:
                    api.Disconnect()
                except Exception:
                    pass
        try:
            req_rx.close()
        except Exception:
            pass
        try:
            resp_tx.close()
        except Exception:
            pass


class StreamingDealerWorker:
    """Parent-side handle to one multi-connection streaming dealer subprocess."""

    def __init__(
        self,
        host: str,
        port: int,
        login: int,
        password: str,
        connections: int = 16,
        shard_stride: int = 1,
        timeout_ms: int = 120000,
        wait_seconds: float = 12.0,
        connect_timeout: float = 45.0,
    ):
        self.host = host
        self.port = port
        self.login = login
        self.password = password
        self.connections = connections
        self.shard_stride = max(1, shard_stride)
        self.timeout_ms = timeout_ms
        self.wait_seconds = wait_seconds
        self.connect_timeout = connect_timeout

        self._write_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._seq = 0
        self._inflight: Dict[int, Future] = {}
        self._closing = False
        self._req_tx: Any = None
        self._resp_rx: Any = None
        self._proc: Optional[multiprocessing.Process] = None
        self._reader: Optional[threading.Thread] = None
        self._spawn()

    def _spawn(self) -> None:
        req_rx, req_tx = multiprocessing.Pipe(duplex=False)
        resp_rx, resp_tx = multiprocessing.Pipe(duplex=False)
        proc = multiprocessing.Process(
            target=_stream_worker_main,
            args=(
                req_rx,
                resp_tx,
                self.host,
                self.port,
                self.login,
                self.password,
                self.connections,
                self.shard_stride,
                self.timeout_ms,
                self.wait_seconds,
            ),
            daemon=True,
        )
        proc.start()
        req_rx.close()
        resp_tx.close()

        try:
            if not resp_rx.poll(timeout=self.connect_timeout):
                raise TimeoutError(f"Streaming dealer worker did not connect within {self.connect_timeout}s")
            tag, payload = resp_rx.recv()
            if tag != "__connected__":
                raise ConnectionError(f"Streaming dealer worker failed to connect: {payload}")
        except Exception:
            self._terminate(proc, req_tx, resp_rx)
            raise

        self._req_tx = req_tx
        self._resp_rx = resp_rx
        self._proc = proc
        self._reader = threading.Thread(
            target=self._read_loop, args=(proc, resp_rx), name=f"dealer-rx-{proc.pid}", daemon=True
        )
        self._reader.start()
        logger.info("StreamingDealerWorker ready: pid=%s connections=%d", proc.pid, self.connections)

    def _read_loop(self, proc, resp_rx) -> None:
        while True:
            try:
                seq, row = resp_rx.recv()
            except (EOFError, OSError):
                break
            with self._state_lock:
                fut = self._inflight.pop(seq, None)
            if fut is not None and not fut.done():
                fut.set_result(row)
        self._fail_inflight("Streaming dealer worker exited, reconcile before retry")
        if not self._closing:
            threading.Thread(target=self._respawn_bg, name="dealer-respawn", daemon=True).start()

    def _fail_inflight(self, message: str) -> None:
        with self._state_lock:
            pending = list(self._inflight.values())
            self._inflight.clear()
        for fut in pending:
            if not fut.done():
                fut.set_result(dict(code=MT_RET_ERR_TIMEOUT, message=message, unknown=True))

    def _respawn_bg(self) -> None:
        with self._write_lock:
            if self._closing or (self._proc is not None and self._proc.is_alive()):
                return
            self._terminate(self._proc, self._req_tx, self._resp_rx)
            self._proc = None
            self._req_tx = None
            self._resp_rx = None
            try:
                self._spawn()
            except Exception:
                logger.exception("Failed to respawn StreamingDealerWorker")

    @staticmethod
    def _terminate(proc, req_tx, resp_rx) -> None:
        if proc is not None and proc.is_alive():
            try:
                proc.terminate()
                proc.join(timeout=3)
                if proc.is_alive():
                    proc.kill()
                    proc.join(timeout=2)
            except Exception:
                pass
        for conn in (req_tx, resp_rx):
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def submit(self, cmd: dict, pre_fields: Optional[dict] = None) -> Future:
        fut: Future = Future()
        with self._write_lock:
            if self._closing or self._req_tx is None or self._proc is None or not self._proc.is_alive():
                fut.set_result(dict(code=MT_RET_ERR_TIMEOUT, message="Dealer worker unavailable", unknown=True))
                return fut
            with self._state_lock:
                self._seq += 1
                seq = self._seq
                self._inflight[seq] = fut
            try:
                self._req_tx.send((seq, cmd, pre_fields))
            except (BrokenPipeError, OSError):
                with self._state_lock:
                    self._inflight.pop(seq, None)
                fut.set_result(
                    dict(code=MT_RET_ERR_TIMEOUT, message="Dealer worker pipe broken, reconcile before retry", unknown=True)
                )
        return fut

    def submit_many(self, items: list[tuple[dict, Optional[dict]]]) -> list[Future]:
        futs: list[Future] = [Future() for _ in items]
        if not items:
            return futs
        with self._write_lock:
            if self._closing or self._req_tx is None or self._proc is None or not self._proc.is_alive():
                for fut in futs:
                    fut.set_result(dict(code=MT_RET_ERR_TIMEOUT, message="Dealer worker unavailable", unknown=True))
                return futs
            payload = []
            seqs = []
            with self._state_lock:
                for (cmd, pre_fields), fut in zip(items, futs):
                    self._seq += 1
                    seq = self._seq
                    self._inflight[seq] = fut
                    seqs.append(seq)
                    payload.append((seq, cmd, pre_fields))
            try:
                self._req_tx.send(payload)
            except (BrokenPipeError, OSError):
                with self._state_lock:
                    for seq in seqs:
                        self._inflight.pop(seq, None)
                for fut in futs:
                    fut.set_result(
                        dict(
                            code=MT_RET_ERR_TIMEOUT,
                            message="Dealer worker pipe broken, reconcile before retry",
                            unknown=True,
                        )
                    )
        return futs

    def shutdown(self) -> None:
        with self._write_lock:
            if self._closing:
                return
            self._closing = True
            req_tx = self._req_tx
            resp_rx = self._resp_rx
            proc = self._proc
        if req_tx is not None:
            try:
                req_tx.send(None)
            except Exception:
                pass
        if proc is not None:
            proc.join(timeout=5)
        self._terminate(proc, req_tx, resp_rx)
        self._fail_inflight("Dealer worker shut down")


class StreamingDealerPool:
    """Routes trade commands across N multi-connection streaming workers."""

    def __init__(
        self,
        host: str,
        port: int,
        login: int,
        password: str,
        workers: int = 2,
        connections_per_worker: int = 24,
        timeout_ms: int = 120000,
        wait_seconds: float = 12.0,
    ):
        if workers < 1 or connections_per_worker < 1:
            raise ValueError("Streaming dealer workers and connections_per_worker must be >= 1")
        self.workers: list[StreamingDealerWorker] = []
        created: list[Optional[StreamingDealerWorker]] = [None] * workers

        def _make(i: int):
            created[i] = StreamingDealerWorker(
                host=host,
                port=port,
                login=login,
                password=password,
                connections=connections_per_worker,
                shard_stride=workers,
                timeout_ms=timeout_ms,
                wait_seconds=wait_seconds,
            )

        try:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                list(ex.map(_make, range(workers)))
        except Exception:
            for w in created:
                if w is not None:
                    w.shutdown()
            raise
        self.workers = [w for w in created if w is not None]
        self.total_connections = workers * connections_per_worker
        logger.info(
            "StreamingDealerPool ready: workers=%d connections_per_worker=%d total_connections=%d",
            workers,
            connections_per_worker,
            self.total_connections,
        )

    def submit(self, cmd: dict, pre_fields: Optional[dict] = None) -> Future:
        worker = self.workers[cmd["login"] % len(self.workers)]
        return worker.submit(cmd, pre_fields)

    def submit_many(self, items: list[tuple[dict, Optional[dict]]]) -> list[Future]:
        if len(self.workers) == 1:
            return self.workers[0].submit_many(items)
        buckets: list[list[tuple[int, dict, Optional[dict]]]] = [[] for _ in self.workers]
        for idx, (cmd, pre_fields) in enumerate(items):
            buckets[cmd["login"] % len(self.workers)].append((idx, cmd, pre_fields))
        out: list[Optional[Future]] = [None] * len(items)
        for worker, bucket in zip(self.workers, buckets):
            if not bucket:
                continue
            futs = worker.submit_many([(cmd, pf) for _, cmd, pf in bucket])
            for (idx, _, _), fut in zip(bucket, futs):
                out[idx] = fut
        return [f for f in out if f is not None]

    def shutdown(self) -> None:
        for worker in self.workers:
            worker.shutdown()


class InProcessDealerPool:
    """Zero-IPC in-process non-blocking async MT5 dealer pool (DealerSend only, no blocking queries)."""

    def __init__(
        self,
        host: str,
        port: int,
        login: int,
        password: str,
        connections: int = 64,
        timeout_ms: int = 120000,
        wait_seconds: float = 12.0,
    ):
        import MT5Manager as mt5
        from mt5_utils import get_mt5_error_code

        if connections < 1:
            raise ValueError("InProcessDealerPool connections must be >= 1")
        self._mt5 = mt5
        self._get_mt5_error_code = get_mt5_error_code
        self.server_address = f"{host}:{port}"
        self.login = login
        self.password = password
        self.connections = connections
        self.timeout_ms = timeout_ms
        self.wait_seconds = wait_seconds
        self._pending_action = TA_DEALER_ORD_PENDING

        self._apis: list[Any] = [None] * connections

        def _init(idx: int):
            self._apis[idx] = _connect_shard(mt5, self.server_address, login, password, timeout_ms)

        try:
            with ThreadPoolExecutor(max_workers=min(connections, 64)) as ex:
                list(ex.map(_init, range(connections)))
        except Exception:
            for api in self._apis:
                if api is not None:
                    try:
                        api.Disconnect()
                    except Exception:
                        pass
            raise

        self._seq_lock = threading.Lock()
        self._seq = 0
        self._active_lock = threading.Lock()
        self._active: Dict[int, tuple] = {}
        self._closing = False
        self._stop_event = threading.Event()
        self._sched_lock = threading.Lock()
        self._inflight = [0] * connections
        self._ewma_ms = [200.0] * connections
        self._shard_samples = [0] * connections
        self._draining = [False] * connections
        self._last_recycle = [0.0] * connections
        self._rr = 0
        self._login_shard: Dict[int, tuple[int, int]] = {}
        self._ewma_alpha = min(0.9, max(0.05, float(os.getenv("MT5_DEALER_EWMA_ALPHA", "0.3"))))
        self._recycle_ratio = max(0.0, float(os.getenv("MT5_DEALER_RECYCLE_RATIO", "2.5")))
        self._recycle_min_ms = max(200.0, float(os.getenv("MT5_DEALER_RECYCLE_MIN_MS", "2500.0")))
        self._recycle_cooldown_s = max(5.0, float(os.getenv("MT5_DEALER_RECYCLE_COOLDOWN_S", "30.0")))
        self._queues = [queue.Queue() for _ in range(connections)]
        self._shards = [
            threading.Thread(target=self._shard_loop, args=(i,), name=f"inproc-dealer-{i}", daemon=True)
            for i in range(connections)
        ]
        for t in self._shards:
            t.start()
        self._watchdog = threading.Thread(target=self._watchdog_loop, name="inproc-dealer-wd", daemon=True)
        self._watchdog.start()
        self.total_connections = connections
        logger.info("InProcessDealerPool ready: connections=%d server=%s", connections, self.server_address)

    def _assign_shards(self, logins: list[int]) -> list[tuple[int, int]]:
        """Assign each login to the shard minimizing expected completion time (inflight + 1) * eff_ewma."""
        n = self.connections
        assigned: list[tuple[int, int]] = []
        with self._sched_lock:
            rr = self._rr
            inflight = self._inflight
            ewma = self._ewma_ms
            draining = self._draining
            login_shard = self._login_shard

            active_ewmas = [ewma[i] for i in range(n) if not draining[i]]
            if not active_ewmas:
                active_ewmas = list(ewma)
            active_ewmas.sort()
            med = active_ewmas[len(active_ewmas) // 2]
            # Clamp effective scheduling cost around median to prevent fast-shard IW10 overload/oscillation
            # while still steering traffic away from 2-4x degraded sockets.
            min_eff = med * 0.65
            max_eff = med * 4.0

            if len(logins) == 1:
                login = logins[0]
                pinned = login_shard.get(login)
                if pinned is not None:
                    sh, cnt = pinned
                    login_shard[login] = (sh, cnt + 1)
                    inflight[sh] += 1
                    assigned.append((sh, inflight[sh]))
                else:
                    best_sh = -1
                    best_key = None
                    for i in range(n):
                        if draining[i]:
                            continue
                        eff = min(max(ewma[i], min_eff), max_eff)
                        key = ((inflight[i] + 1) * eff, (i - rr) % n)
                        if best_key is None or key < best_key:
                            best_key = key
                            best_sh = i
                    if best_sh < 0:
                        best_sh = min(
                            range(n),
                            key=lambda i: ((inflight[i] + 1) * min(max(ewma[i], min_eff), max_eff), (i - rr) % n),
                        )
                    inflight[best_sh] += 1
                    login_shard[login] = (best_sh, 1)
                    self._rr = (rr + 1) % n
                    assigned.append((best_sh, inflight[best_sh]))
                return assigned

            eff_costs = [min(max(ewma[i], min_eff), max_eff) for i in range(n)]
            heap: list[tuple[float, int, int, int]] = []
            for i in range(n):
                if not draining[i]:
                    load = inflight[i]
                    heap.append(((load + 1) * eff_costs[i], (i - rr) % n, i, load))
            if not heap:
                for i in range(n):
                    load = inflight[i]
                    heap.append(((load + 1) * eff_costs[i], (i - rr) % n, i, load))
            heapq.heapify(heap)

            for login in logins:
                pinned = login_shard.get(login)
                if pinned is not None:
                    sh, cnt = pinned
                    login_shard[login] = (sh, cnt + 1)
                    inflight[sh] += 1
                    assigned.append((sh, inflight[sh]))
                    continue
                while True:
                    _, tie, sh, load = heap[0]
                    cur = inflight[sh]
                    if load < cur:
                        heapq.heapreplace(heap, ((cur + 1) * eff_costs[sh], tie, sh, cur))
                        continue
                    new_load = cur + 1
                    heapq.heapreplace(heap, ((new_load + 1) * eff_costs[sh], tie, sh, new_load))
                    inflight[sh] = new_load
                    login_shard[login] = (sh, 1)
                    assigned.append((sh, new_load))
                    break
            self._rr = (rr + len(logins)) % n
        return assigned

    def _release_shard(
        self,
        shard_idx: int,
        login: int,
        dealer_ms: Optional[float] = None,
        *,
        depth: int = 1,
        penalized: bool = False,
    ) -> None:
        with self._sched_lock:
            if self._inflight[shard_idx] > 0:
                self._inflight[shard_idx] -= 1
            pinned = self._login_shard.get(login)
            if pinned is not None:
                sh, cnt = pinned
                if cnt <= 1:
                    self._login_shard.pop(login, None)
                else:
                    self._login_shard[login] = (sh, cnt - 1)
            if penalized:
                self._ewma_ms[shard_idx] = min(15000.0, max(self._ewma_ms[shard_idx] * 1.5, 4000.0))
                self._shard_samples[shard_idx] += 1
            elif dealer_ms is not None:
                raw_ms = min(15000.0, max(5.0, float(dealer_ms)))
                # Normalize by concurrent burst depth so high-load healthy shards don't look slower than lightly-loaded slow shards.
                sample = raw_ms / (1.0 + 0.08 * max(0, depth - 1))
                if self._shard_samples[shard_idx] == 0:
                    self._ewma_ms[shard_idx] = sample
                else:
                    alpha = self._ewma_alpha
                    self._ewma_ms[shard_idx] = (1.0 - alpha) * self._ewma_ms[shard_idx] + alpha * sample
                self._shard_samples[shard_idx] += 1

    def shard_stats(self) -> list[dict]:
        with self._sched_lock:
            return [
                {
                    "shard": i,
                    "inflight": self._inflight[i],
                    "ewma_ms": round(self._ewma_ms[i], 1),
                    "samples": self._shard_samples[i],
                    "draining": self._draining[i],
                }
                for i in range(self.connections)
            ]

    def _maybe_schedule_recycle(self, now: float) -> None:
        if self._recycle_ratio <= 0 or self.connections < 4:
            return
        to_recycle: list[int] = []
        with self._sched_lock:
            if self._closing:
                return
            draining_count = sum(1 for d in self._draining if d)
            if draining_count >= 2:
                return
            measured = [
                self._ewma_ms[i]
                for i in range(self.connections)
                if self._shard_samples[i] >= 3 and not self._draining[i]
            ]
            if len(measured) < max(4, self.connections // 4):
                return
            measured.sort()
            median_ms = measured[len(measured) // 2]
            threshold = max(self._recycle_min_ms, median_ms * self._recycle_ratio)
            slow = [
                (self._ewma_ms[i], i)
                for i in range(self.connections)
                if not self._draining[i] and self._shard_samples[i] >= 4 and self._ewma_ms[i] >= threshold
            ]
            # If >25% of shards are simultaneously slow, it is global link congestion rather than sticky bad sockets.
            if not slow or len(slow) > max(2, self.connections // 4):
                return
            slow.sort(reverse=True)
            budget = 2 - draining_count
            for _, sh in slow:
                if budget <= 0:
                    break
                if self._inflight[sh] == 0 and (now - self._last_recycle[sh]) >= self._recycle_cooldown_s:
                    self._draining[sh] = True
                    self._last_recycle[sh] = now
                    to_recycle.append(sh)
                    budget -= 1
        for sh in to_recycle:
            self._queues[sh].put(_RECONNECT_SENTINEL)

    def _recycle_shard(self, shard_idx: int) -> None:
        deadline = time.perf_counter() + 2.0
        while time.perf_counter() < deadline:
            with self._sched_lock:
                if self._closing:
                    self._draining[shard_idx] = False
                    return
                if self._inflight[shard_idx] == 0:
                    break
            time.sleep(0.05)

        with self._sched_lock:
            if self._closing or self._inflight[shard_idx] != 0:
                self._draining[shard_idx] = False
                return
            old_ewma = self._ewma_ms[shard_idx]
            healthy = [
                self._ewma_ms[i]
                for i in range(self.connections)
                if i != shard_idx and self._shard_samples[i] >= 3 and not self._draining[i]
            ]
            baseline = sorted(healthy)[len(healthy) // 2] if healthy else 200.0

        old_api = self._apis[shard_idx]
        try:
            new_api = _connect_shard(self._mt5, self.server_address, self.login, self.password, self.timeout_ms)
            self._apis[shard_idx] = new_api
            try:
                if old_api is not None:
                    old_api.Disconnect()
            except Exception:
                pass
            with self._sched_lock:
                self._ewma_ms[shard_idx] = baseline
                self._shard_samples[shard_idx] = 0
                self._draining[shard_idx] = False
            logger.info(
                "Recycled degraded in-process dealer shard %d (ewma=%.1fms -> baseline=%.1fms)",
                shard_idx,
                old_ewma,
                baseline,
            )
        except Exception:
            logger.warning("Failed to recycle degraded in-process dealer shard %d", shard_idx, exc_info=True)
            with self._sched_lock:
                self._draining[shard_idx] = False

    def _complete(self, seq: int, row: dict) -> None:
        with self._active_lock:
            entry = self._active.pop(seq, None)
        if entry is not None:
            fut, cb, shard_idx, login, depth = entry[2], entry[3], entry[4], entry[5], entry[6]
            penalized = bool(row.pop("_penalized", False))
            self._release_shard(shard_idx, login, dealer_ms=row.get("dealer_ms"), depth=depth, penalized=penalized)
            if cb is not None:
                try:
                    cb(row)
                except Exception:
                    logger.exception("In-process dealer callback failed for seq=%s", seq)
            elif fut is not None and not fut.done():
                fut.set_result(row)

    def _watchdog_loop(self) -> None:
        while not self._stop_event.wait(0.25):
            now = time.perf_counter()
            expired = []
            with self._active_lock:
                for seq, (api, sink, _fut, _cb, _shard_idx, _login, _depth) in list(self._active.items()):
                    if not sink.done and now >= sink.deadline:
                        expired.append((api, sink))
            for api, sink in expired:
                timeout_row = dict(
                    code=MT_RET_ERR_TIMEOUT,
                    message="Confirmation outstanding",
                    unknown=True,
                    _penalized=True,
                )
                if sink.finish(timeout_row):
                    try:
                        api.DealerUnsubscribe(sink)
                    except Exception:
                        logger.warning("In-process dealer unsubscribe failed")
            self._maybe_schedule_recycle(now)

    def _deliver_shard_error(self, fut, cb, row: dict) -> None:
        if cb is not None:
            try:
                cb(row)
            except Exception:
                logger.exception("In-process dealer error callback failed")
        elif fut is not None and not fut.done():
            fut.set_result(row)

    def _shard_loop(self, shard_idx: int) -> None:
        q = self._queues[shard_idx]
        mt5 = self._mt5
        while True:
            first = q.get()
            if first is None:
                return
            reconnect = False
            batch: list = []
            if first is _RECONNECT_SENTINEL:
                reconnect = True
            elif isinstance(first, list):
                batch.extend(first)
            else:
                batch.append(first)
            stopping = False
            while len(batch) < 64:
                try:
                    nxt = q.get_nowait()
                except queue.Empty:
                    break
                if nxt is None:
                    stopping = True
                    break
                if nxt is _RECONNECT_SENTINEL:
                    reconnect = True
                    continue
                if isinstance(nxt, list):
                    batch.extend(nxt)
                else:
                    batch.append(nxt)

            api = self._apis[shard_idx]
            for seq, cmd, pre_fields, fut, cb, depth in batch:
                login = cmd["login"]
                lookup_ms = 0.0
                try:
                    if pre_fields is not None:
                        fields = pre_fields
                    else:
                        t_l0 = time.perf_counter()
                        fields = _resolve_dealer_request_fields(api, cmd)
                        lookup_ms = (time.perf_counter() - t_l0) * 1000
                    request = mt5.MTRequest(api)
                    for key, value in fields.items():
                        setattr(request, key, value)
                except (ValueError, TypeError, AttributeError, OverflowError) as exc:
                    self._release_shard(shard_idx, login)
                    self._deliver_shard_error(fut, cb, dict(code=MT_RET_ERR_PARAMS, message=str(exc)))
                    continue
                except Exception as exc:
                    self._release_shard(shard_idx, login, penalized=True)
                    self._deliver_shard_error(
                        fut, cb, dict(code=MT_RET_ERR_TIMEOUT, message=f"Lookup failed: {exc}", unknown=True)
                    )
                    continue

                started = time.perf_counter()
                sink = _StreamingSink(
                    seq=seq,
                    login=login,
                    pending_order=int(fields["Action"]) == self._pending_action,
                    started=started,
                    deadline=started + self.wait_seconds,
                    lookup_ms=lookup_ms,
                    callback=self._complete,
                )
                with self._active_lock:
                    self._active[seq] = (api, sink, fut, cb, shard_idx, login, depth)
                try:
                    sent = api.DealerSend(request, sink)
                except Exception:
                    with self._active_lock:
                        popped = self._active.pop(seq, None)
                    if popped is not None:
                        self._release_shard(shard_idx, login, penalized=True)
                        self._deliver_shard_error(
                            fut,
                            cb,
                            dict(code=MT_RET_ERR_TIMEOUT, message="Dealer submission outcome unknown", unknown=True),
                        )
                    continue
                if not sent:
                    err = self._get_mt5_error_code(mt5.LastError()) or MT_RET_ERROR
                    with self._active_lock:
                        popped = self._active.pop(seq, None)
                    if popped is not None:
                        self._release_shard(shard_idx, login, penalized=True)
                        self._deliver_shard_error(fut, cb, dict(code=err, message="DealerSend failed", unknown=True))
                    if hasattr(api, "IsConnected") and not api.IsConnected():
                        try:
                            api.Disconnect()
                            self._apis[shard_idx] = _connect_shard(
                                mt5, self.server_address, self.login, self.password, self.timeout_ms
                            )
                            api = self._apis[shard_idx]
                        except Exception:
                            logger.warning("Failed to reconnect in-process dealer shard %d", shard_idx)
            if stopping:
                return
            if reconnect:
                self._recycle_shard(shard_idx)

    def submit(self, cmd: dict, pre_fields: Optional[dict] = None) -> Future:
        fut: Future = Future()
        with self._seq_lock:
            if self._closing:
                fut.set_result(dict(code=MT_RET_ERR_TIMEOUT, message="Dealer pool shut down", unknown=True))
                return fut
            self._seq += 1
            seq = self._seq
        sh, depth = self._assign_shards([cmd["login"]])[0]
        self._queues[sh].put((seq, cmd, pre_fields, fut, None, depth))
        return fut

    def submit_many(self, items: list[tuple[dict, Optional[dict]]]) -> list[Future]:
        futs: list[Future] = [Future() for _ in items]
        if not items:
            return futs
        with self._seq_lock:
            if self._closing:
                for fut in futs:
                    fut.set_result(dict(code=MT_RET_ERR_TIMEOUT, message="Dealer pool shut down", unknown=True))
                return futs
            base = self._seq
            self._seq += len(items)
        assigned = self._assign_shards([cmd["login"] for cmd, _ in items])
        buckets: dict[int, list] = {}
        for idx, ((cmd, pre_fields), fut, (sh, depth)) in enumerate(zip(items, futs, assigned), start=1):
            buckets.setdefault(sh, []).append((base + idx, cmd, pre_fields, fut, None, depth))
        queues = self._queues
        for sh, chunk in buckets.items():
            queues[sh].put(chunk)
        return futs

    def submit_many_cb(self, items: list[tuple[dict, Optional[dict], Callable[[dict], None]]]) -> None:
        """Zero-Future batched submission delivering each result directly to its callback."""
        if not items:
            return
        with self._seq_lock:
            if self._closing:
                closed_row = dict(code=MT_RET_ERR_TIMEOUT, message="Dealer pool shut down", unknown=True)
                for _, _, cb in items:
                    cb(closed_row)
                return
            base = self._seq
            self._seq += len(items)
        assigned = self._assign_shards([cmd["login"] for cmd, _, _ in items])
        buckets: dict[int, list] = {}
        for idx, ((cmd, pre_fields, cb), (sh, depth)) in enumerate(zip(items, assigned), start=1):
            buckets.setdefault(sh, []).append((base + idx, cmd, pre_fields, None, cb, depth))
        queues = self._queues
        for sh, chunk in buckets.items():
            queues[sh].put(chunk)

    def shutdown(self) -> None:
        with self._seq_lock:
            if self._closing:
                return
            self._closing = True
        with self._sched_lock:
            pass
        self._stop_event.set()
        for q in self._queues:
            q.put(None)
        for t in self._shards:
            t.join(timeout=3)
        self._watchdog.join(timeout=2)
        with self._active_lock:
            pending = list(self._active.values())
            self._active.clear()
        closed_row = dict(code=MT_RET_ERR_TIMEOUT, message="Dealer pool shut down", unknown=True)
        for _, _, fut, cb, shard_idx, login, _depth in pending:
            self._release_shard(shard_idx, login)
            self._deliver_shard_error(fut, cb, closed_row)
        for api in self._apis:
            if api is not None:
                try:
                    api.Disconnect()
                except Exception:
                    pass
