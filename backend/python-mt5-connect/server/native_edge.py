"""Native ARM64 macOS HTTP edge gateway in front of Wine python-mt5-connect.

Eliminates the ~267-350ms Wine/Rosetta socket & FastAPI overhead on 500-user bursts while
preserving identical auth, Redis ExecutionJournal durability/idempotency, per-login ordering,
crash safety (never auto-resends unresolved writes), and transparent reverse proxying for all
non-trade HTTP and WebSocket endpoints.
"""

import asyncio
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hmac
import json
import logging
import os
import resource
import signal
import socket
import struct
import sys
import time
from typing import Any, Optional
from urllib.parse import parse_qs
import uuid

import httpx
import uvicorn
import websockets

from execution_journal import configured_journal
from mt5_constants import (
    MT_RET_ERR_PARAMS,
    MT_RET_ERR_TIMEOUT,
    MT_RET_OK,
    TRADE_RETCODE_TOO_MANY_REQUESTS,
)
from trade_command import build_command_from_http, encode_trade_response, match_trade_route

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [native-edge pid=%(process)d] %(name)s: %(message)s",
    stream=sys.stdout,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("native_edge")

_HEADER = struct.Struct("!I")
_MAX_FRAME = 16 * 1024 * 1024
_HEALTH_OK = b'{"status":"ok","service":"python-mt5-connect"}'
_HEALTH_DOWN = b'{"status":"unavailable","service":"python-mt5-connect"}'
_HOP_BY_HOP = frozenset(
    {
        b"connection",
        b"keep-alive",
        b"proxy-authenticate",
        b"proxy-authorization",
        b"te",
        b"trailers",
        b"transfer-encoding",
        b"upgrade",
        b"host",
        b"content-length",
    }
)


@dataclass
class _EdgeWork:
    key: str
    cmd: dict
    future: asyncio.Future
    created: float


class _BridgeClient:
    """Persistent authenticated TCP_NODELAY framed client to Wine TradeBridgeServer."""

    def __init__(self, host: str, port: int, auth_token: str):
        self.host = host
        self.port = port
        self.auth_token = auth_token
        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._seq = 0
        self._inflight: dict[int, tuple[_EdgeWork, asyncio.Future]] = {}
        self._connected = False
        self._closing = False
        self._connect_lock = asyncio.Lock()
        self._reader_task: Optional[asyncio.Task] = None
        self._on_reply = None

    @property
    def connected(self) -> bool:
        return self._connected and self._writer is not None and not self._writer.is_closing()

    def set_reply_handler(self, handler) -> None:
        self._on_reply = handler

    async def ensure_connected(self) -> bool:
        if self.connected:
            return True
        async with self._connect_lock:
            if self.connected:
                return True
            if self._closing:
                return False
            try:
                reader, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), timeout=3.0)
                sock = writer.get_extra_info("socket")
                if sock is not None:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                hello = json.dumps({"token": self.auth_token}, separators=(",", ":")).encode("utf-8")
                writer.write(_HEADER.pack(len(hello)) + hello)
                await writer.drain()
                hdr = await asyncio.wait_for(reader.readexactly(4), timeout=3.0)
                (size,) = _HEADER.unpack(hdr)
                if size <= 0 or size > 4096:
                    raise ConnectionError("Invalid handshake frame")
                resp = json.loads(await asyncio.wait_for(reader.readexactly(size), timeout=3.0))
                if not isinstance(resp, dict) or not resp.get("ok"):
                    raise ConnectionError("Bridge handshake rejected")
                self._reader = reader
                self._writer = writer
                self._connected = True
                self._reader_task = asyncio.create_task(self._read_loop(reader, writer))
                logger.info("Connected to Wine trade bridge %s:%d", self.host, self.port)
                return True
            except Exception as exc:
                logger.warning("Failed to connect to Wine trade bridge %s:%d: %s", self.host, self.port, exc)
                self._connected = False
                return False

    async def _read_loop(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while not self._closing:
                hdr = await reader.readexactly(4)
                (size,) = _HEADER.unpack(hdr)
                if size <= 0 or size > _MAX_FRAME:
                    raise ValueError(f"Invalid reply frame size: {size}")
                raw = await reader.readexactly(size)
                items = json.loads(raw)
                if isinstance(items, list) and self._on_reply is not None:
                    resolved = []
                    for seq, row in items:
                        entry = self._inflight.pop(int(seq), None)
                        if entry is not None:
                            resolved.append((entry[0], row))
                    if resolved:
                        self._on_reply(resolved)
        except (asyncio.IncompleteReadError, ConnectionError, OSError, ValueError) as exc:
            if not self._closing:
                logger.warning("Wine trade bridge connection lost: %s", exc)
        finally:
            self._connected = False
            if self._writer is writer:
                self._writer = None
                self._reader = None
            try:
                writer.close()
            except Exception:
                pass
            self._fail_inflight("Backend bridge disconnected, reconcile before retry")

    def _fail_inflight(self, message: str) -> None:
        pending = list(self._inflight.values())
        self._inflight.clear()
        if pending and self._on_reply is not None:
            row = dict(code=MT_RET_ERR_TIMEOUT, message=message, unknown=True)
            self._on_reply([(work, row) for work, _ in pending])

    async def send_batch(self, works: list[_EdgeWork]) -> None:
        if not works:
            return
        if not self.connected and not await self.ensure_connected():
            row = dict(code=MT_RET_ERR_TIMEOUT, message="Backend bridge unavailable, reconcile before retry", unknown=True)
            if self._on_reply is not None:
                self._on_reply([(w, row) for w in works])
            return
        writer = self._writer
        assert writer is not None
        frame = []
        seqs = []
        for w in works:
            self._seq += 1
            seq = self._seq
            self._inflight[seq] = (w, w.future)
            seqs.append(seq)
            frame.append([seq, w.cmd])
        try:
            payload = json.dumps(frame, separators=(",", ":")).encode("utf-8")
            writer.write(_HEADER.pack(len(payload)) + payload)
            await writer.drain()
        except OSError:
            failed = []
            for seq in seqs:
                entry = self._inflight.pop(seq, None)
                if entry is not None:
                    failed.append(entry[0])
            self._connected = False
            if failed and self._on_reply is not None:
                row = dict(code=MT_RET_ERR_TIMEOUT, message="Backend bridge write failed, reconcile before retry", unknown=True)
                self._on_reply([(w, row) for w in failed])

    async def close(self) -> None:
        self._closing = True
        self._connected = False
        if self._writer is not None:
            try:
                self._writer.close()
            except Exception:
                pass
        if self._reader_task is not None:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except BaseException:
                pass
        self._fail_inflight("Native edge shutting down")


class NativeEdgeApp:
    """High-throughput native ASGI gateway for hot trades + transparent proxy for all other routes."""

    def __init__(
        self,
        wine_http_port: int,
        bridge_port: int,
        *,
        auth_enabled: bool,
        auth_mode: str,
        auth_token: str,
        coalesce_ms: float = 2.0,
    ):
        self.wine_http_port = wine_http_port
        self.wine_base_url = f"http://127.0.0.1:{wine_http_port}"
        self.auth_enabled = auth_enabled
        self.auth_mode = auth_mode
        self.auth_token_bytes = auth_token.encode("utf-8")
        self.coalesce_s = max(0.0, coalesce_ms / 1000.0)

        self.journal = configured_journal()
        if self.journal is not None:
            self.journal.client.ping()
        self.bridge = _BridgeClient("127.0.0.1", bridge_port, auth_token)
        self.bridge.set_reply_handler(self._enqueue_resolved)

        self._redis_exec = ThreadPoolExecutor(max_workers=2, thread_name_prefix="edge-redis")
        self._claim_q: asyncio.Queue[_EdgeWork] = asyncio.Queue(maxsize=4096)
        self._resolve_q: asyncio.Queue[list[tuple[_EdgeWork, dict]]] = asyncio.Queue(maxsize=4096)
        self._login_queues: dict[int, deque[_EdgeWork]] = {}
        self._backend_healthy = False
        self._health_failures = 0
        self._http_client: Optional[httpx.AsyncClient] = None
        self._tasks: list[asyncio.Task] = []
        self._stopping = False

    async def startup(self) -> None:
        self._http_client = httpx.AsyncClient(
            base_url=self.wine_base_url,
            timeout=httpx.Timeout(120.0, connect=5.0),
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=64),
            follow_redirects=False,
        )
        await self._check_backend_once()
        await self.bridge.ensure_connected()
        self._tasks = [
            asyncio.create_task(self._health_loop(), name="edge-health"),
            asyncio.create_task(self._claim_loop(), name="edge-claim"),
            asyncio.create_task(self._resolve_loop(), name="edge-resolve"),
        ]
        logger.info(
            "NativeEdgeApp started: wine_http=%d bridge=%d journal=%s coalesce_ms=%.1f",
            self.wine_http_port,
            self.bridge.port,
            self.journal is not None,
            self.coalesce_s * 1000,
        )

    async def shutdown(self) -> None:
        self._stopping = True
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except BaseException:
                pass
        await self.bridge.close()
        if self._http_client is not None:
            await self._http_client.aclose()
        self._redis_exec.shutdown(wait=True)

    async def _check_backend_once(self) -> None:
        assert self._http_client is not None
        try:
            r = await self._http_client.get("/health", timeout=4.0)
            if r.status_code == 200:
                self._backend_healthy = True
                self._health_failures = 0
                return
        except Exception:
            pass
        self._health_failures += 1
        threshold = 5 if self.bridge.connected else 3
        if not self._backend_healthy or self._health_failures >= threshold:
            self._backend_healthy = False

    async def _health_loop(self) -> None:
        while not self._stopping:
            await self._check_backend_once()
            if self._backend_healthy and not self.bridge.connected:
                await self.bridge.ensure_connected()
            await asyncio.sleep(0.25 if not self._backend_healthy else 1.0)

    def _enqueue_resolved(self, pairs: list[tuple[_EdgeWork, dict]]) -> None:
        self._resolve_q.put_nowait(pairs)

    async def _claim_loop(self) -> None:
        loop = asyncio.get_running_loop()
        while not self._stopping:
            first = await self._claim_q.get()
            items = [first]
            while len(items) < 500:
                try:
                    items.append(self._claim_q.get_nowait())
                except asyncio.QueueEmpty:
                    break
            if self.coalesce_s > 0 and len(items) < 500:
                deadline = time.monotonic() + self.coalesce_s
                while len(items) < 500:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    try:
                        nxt = await asyncio.wait_for(self._claim_q.get(), timeout=rem)
                        items.append(nxt)
                    except asyncio.TimeoutError:
                        break
                    while len(items) < 500:
                        try:
                            items.append(self._claim_q.get_nowait())
                        except asyncio.QueueEmpty:
                            break

            now = time.monotonic()
            ready: list[_EdgeWork] = []
            for w in items:
                if w.future.done():
                    continue
                if now - w.created > 15.0:
                    w.future.set_result(dict(code=TRADE_RETCODE_TOO_MANY_REQUESTS, message="Expired in queue, not sent"))
                else:
                    ready.append(w)
            if not ready:
                continue

            try:
                records = await loop.run_in_executor(
                    self._redis_exec,
                    self.journal.reserve,
                    [(w.key, w.cmd) for w in ready],
                )
            except Exception:
                logger.exception("Edge journal reserve failed; trade not sent")
                for w in ready:
                    if not w.future.done():
                        w.future.set_result(dict(code=MT_RET_ERR_TIMEOUT, message="Journal unavailable, trade not sent"))
                continue

            to_send: list[_EdgeWork] = []
            for w, old in zip(ready, records):
                if old is None:
                    to_send.append(w)
                elif old["payload"] != w.cmd:
                    w.future.set_result(
                        dict(code=MT_RET_ERR_PARAMS, message="Reference already used with different payload")
                    )
                elif old["state"] == "pending":
                    w.future.set_result(dict(code=MT_RET_ERR_TIMEOUT, message="Reconciliation pending"))
                else:
                    w.future.set_result(old["result"])

            if not to_send:
                continue

            dispatch_now: list[_EdgeWork] = []
            for w in to_send:
                login = w.cmd["login"]
                q = self._login_queues.get(login)
                if q is not None:
                    q.append(w)
                else:
                    self._login_queues[login] = deque()
                    dispatch_now.append(w)
            if dispatch_now:
                await self.bridge.send_batch(dispatch_now)

    async def _resolve_loop(self) -> None:
        loop = asyncio.get_running_loop()
        while not self._stopping:
            first_batch = await self._resolve_q.get()
            pairs = list(first_batch)
            while len(pairs) < 512:
                try:
                    pairs.extend(self._resolve_q.get_nowait())
                except asyncio.QueueEmpty:
                    break

            done = []
            for w, row in pairs:
                if not row.get("unknown") and not (
                    w.cmd["op"] == "ClosePosition" and row["code"] == MT_RET_OK and not row.get("profit_confirmed")
                ):
                    done.append((w.key, w.cmd, row))
            if done:
                try:
                    await loop.run_in_executor(self._redis_exec, self.journal.resolve, done)
                except Exception:
                    logger.exception("Edge journal resolve deferred; preserve actual dealer result")

            next_to_send: list[_EdgeWork] = []
            for w, row in pairs:
                if not w.future.done():
                    w.future.set_result(row)
                login = w.cmd["login"]
                q = self._login_queues.get(login)
                if q:
                    next_to_send.append(q.popleft())
                else:
                    self._login_queues.pop(login, None)
            if next_to_send:
                await self.bridge.send_batch(next_to_send)

    async def _send_json_bytes(self, send, status: int, body: bytes, extra_headers: Optional[list] = None) -> None:
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ]
        if extra_headers:
            headers.extend(extra_headers)
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": headers,
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def _proxy_http(self, scope, receive, send, buffered_body: Optional[bytes] = None) -> None:
        assert self._http_client is not None
        if buffered_body is None:
            chunks = []
            while True:
                msg = await receive()
                part = msg.get("body")
                if part:
                    chunks.append(part)
                if not msg.get("more_body", False):
                    break
            raw_body = b"".join(chunks) if len(chunks) != 1 else chunks[0]
        else:
            raw_body = buffered_body

        path = scope["path"]
        qs = scope.get("query_string") or b""
        url = f"{path}?{qs.decode('latin-1')}" if qs else path
        req_headers = [(k.decode("latin-1"), v.decode("latin-1")) for k, v in (scope.get("headers") or ()) if k.lower() not in _HOP_BY_HOP]
        try:
            async with self._http_client.stream(scope["method"], url, headers=req_headers, content=raw_body) as resp:
                resp_headers = [
                    (k.lower(), v)
                    for k, v in resp.headers.raw
                    if k.lower() not in _HOP_BY_HOP
                ]
                content = await resp.aread()
                resp_headers.append((b"content-length", str(len(content)).encode()))
                await send({"type": "http.response.start", "status": resp.status_code, "headers": resp_headers})
                await send({"type": "http.response.body", "body": content})
        except Exception as exc:
            err = json.dumps({"detail": f"Upstream unavailable: {type(exc).__name__}"}).encode("utf-8")
            await self._send_json_bytes(send, 502, err)

    async def _proxy_ws(self, scope, receive, send) -> None:
        path = scope["path"]
        qs = scope.get("query_string") or b""
        ws_url = f"ws://127.0.0.1:{self.wine_http_port}{path}" + (f"?{qs.decode('latin-1')}" if qs else "")
        extra_headers = [
            (k.decode("latin-1"), v.decode("latin-1"))
            for k, v in (scope.get("headers") or ())
            if k.lower() in (b"authorization", b"x-internal-token", b"x-api-key", b"origin")
        ]
        try:
            async with websockets.connect(ws_url, additional_headers=extra_headers) as upstream:
                await send({"type": "websocket.accept"})
                close_code = 1000
                close_reason = ""

                async def client_to_up():
                    try:
                        while True:
                            msg = await receive()
                            if msg["type"] == "websocket.disconnect":
                                await upstream.close()
                                return
                            if msg.get("text") is not None:
                                await upstream.send(msg["text"])
                            elif msg.get("bytes") is not None:
                                await upstream.send(msg["bytes"])
                    except websockets.exceptions.ConnectionClosed:
                        return

                async def up_to_client():
                    nonlocal close_code, close_reason
                    try:
                        async for data in upstream:
                            if isinstance(data, str):
                                await send({"type": "websocket.send", "text": data})
                            else:
                                await send({"type": "websocket.send", "bytes": data})
                    except websockets.exceptions.ConnectionClosed as exc:
                        if exc.rcvd is not None:
                            close_code = exc.rcvd.code
                            close_reason = exc.rcvd.reason or ""
                    finally:
                        if close_code == 1000 and upstream.close_code is not None:
                            close_code = upstream.close_code
                            close_reason = upstream.close_reason or ""

                done, pending = await asyncio.wait(
                    [asyncio.create_task(client_to_up()), asyncio.create_task(up_to_client())],
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for t in pending:
                    t.cancel()
                await asyncio.gather(*done, *pending, return_exceptions=True)
                if close_code in (1005, 1006, 1015) or not (1000 <= close_code <= 4999):
                    close_code = 1000
                await send({"type": "websocket.close", "code": close_code, "reason": close_reason})
        except Exception:
            try:
                await send({"type": "websocket.close", "code": 1011})
            except Exception:
                pass

    async def __call__(self, scope, receive, send):
        stype = scope["type"]
        if stype == "lifespan":
            while True:
                msg = await receive()
                if msg["type"] == "lifespan.startup":
                    await self.startup()
                    await send({"type": "lifespan.startup.complete"})
                elif msg["type"] == "lifespan.shutdown":
                    await self.shutdown()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
            return

        if stype == "websocket":
            await self._proxy_ws(scope, receive, send)
            return

        if stype != "http":
            return

        path = scope["path"]
        method = scope["method"]

        if method == "GET" and path == "/health":
            ready = self._backend_healthy and (self.journal is None or self.bridge.connected)
            if ready:
                await self._send_json_bytes(send, 200, _HEALTH_OK)
            else:
                await self._send_json_bytes(send, 503, _HEALTH_DOWN)
            return

        matched = match_trade_route(method, path) if (self.journal is not None and self.bridge.connected) else None
        if matched is None:
            await self._proxy_http(scope, receive, send)
            return

        op, ticket = matched
        headers = {}
        for k, v in scope.get("headers") or ():
            lk = k.lower()
            if lk == b"origin":
                await self._proxy_http(scope, receive, send)
                return
            if lk in (b"x-internal-token", b"idempotency-key"):
                headers[lk] = v

        if self.auth_enabled:
            tok = headers.get(b"x-internal-token")
            if (
                self.auth_mode not in ("internal", "all")
                or not tok
                or not self.auth_token_bytes
                or not hmac.compare_digest(tok, self.auth_token_bytes)
            ):
                await self._proxy_http(scope, receive, send)
                return

        if op == "CancelOrder":
            qs = parse_qs((scope.get("query_string") or b"").decode("latin-1"))
            login_vals = qs.get("login")
            try:
                login = int(login_vals[0]) if login_vals else 0
            except (ValueError, TypeError):
                await self._proxy_http(scope, receive, send)
                return
            if login <= 0:
                await self._proxy_http(scope, receive, send)
                return
            data: dict[str, Any] = {"login": login}
        else:
            chunks = []
            while True:
                msg = await receive()
                part = msg.get("body")
                if part:
                    chunks.append(part)
                if not msg.get("more_body", False):
                    break
            raw_body = b"".join(chunks) if len(chunks) != 1 else chunks[0]
            try:
                data = json.loads(raw_body) if raw_body else {}
            except Exception:
                await self._proxy_http(scope, receive, send, buffered_body=raw_body)
                return
            if not isinstance(data, dict):
                await self._proxy_http(scope, receive, send, buffered_body=raw_body)
                return
            if op == "SendOrder" and not {"login", "symbol", "volume_lots", "order_type"}.issubset(data.keys()):
                await self._proxy_http(scope, receive, send, buffered_body=raw_body)
                return
            if op in ("ClosePosition", "ModifyOrder", "ModifyPosition") and "login" not in data:
                await self._proxy_http(scope, receive, send, buffered_body=raw_body)
                return

        idem_raw = headers.get(b"idempotency-key")
        ref = idem_raw.decode("utf-8", "strict") if idem_raw else uuid.uuid4().hex[:30]
        try:
            cmd = build_command_from_http(op, data, ref, ticket=ticket)
        except (ValueError, TypeError, OverflowError) as exc:
            await self._send_json_bytes(
                send, 200, encode_trade_response(op, {"code": MT_RET_ERR_PARAMS, "message": str(exc)})
            )
            return

        key = self.journal.key("trade", cmd["login"], cmd["reference"])
        fut = asyncio.get_running_loop().create_future()
        work = _EdgeWork(key=key, cmd=cmd, future=fut, created=time.monotonic())
        try:
            self._claim_q.put_nowait(work)
        except asyncio.QueueFull:
            await self._send_json_bytes(
                send,
                200,
                encode_trade_response(
                    op, {"code": TRADE_RETCODE_TOO_MANY_REQUESTS, "message": "Trade queue full, not sent"}
                ),
            )
            return

        row = await fut
        extra = []
        if row.get("dealer_ms") is not None:
            extra.append((b"x-mt5-dealer-ms", f"{row['dealer_ms']:.3f}".encode()))
        await self._send_json_bytes(send, 200, encode_trade_response(op, row), extra_headers=extra)


def main() -> None:
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        target = 16384 if hard == resource.RLIM_INFINITY else min(hard, 16384)
        if soft < target:
            resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
            logger.info("Raised RLIMIT_NOFILE: %d -> %d", soft, target)
    except Exception as exc:
        logger.warning("Could not raise RLIMIT_NOFILE: %s", exc)

    host = os.environ.get("EDGE_HOST", os.environ.get("HTTP_HOST", "127.0.0.1"))
    port = int(os.environ.get("EDGE_PORT", os.environ.get("HTTP_PORT", "18183")))
    wine_http_port = int(os.environ.get("MT5_WINE_HTTP_PORT", str(port + 1)))
    bridge_port = int(os.environ.get("MT5_TRADE_BRIDGE_PORT", str(port + 2)))
    auth_enabled = os.environ.get("AUTH_ENABLED", "false").lower() in ("true", "1", "yes")
    auth_mode = os.environ.get("AUTH_MODE", "all")
    auth_token = os.environ.get("AUTH_INTERNAL_TOKEN", "")
    coalesce_ms = float(os.environ.get("MT5_EDGE_COALESCE_MS", "2.0"))

    app = NativeEdgeApp(
        wine_http_port=wine_http_port,
        bridge_port=bridge_port,
        auth_enabled=auth_enabled,
        auth_mode=auth_mode,
        auth_token=auth_token,
        coalesce_ms=coalesce_ms,
    )
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
        http="httptools",
        loop="uvloop",
        backlog=2048,
        timeout_keep_alive=120,
        timeout_graceful_shutdown=8,
    )
    server = uvicorn.Server(config)
    signal.signal(signal.SIGTERM, lambda *_: setattr(server, "should_exit", True))
    signal.signal(signal.SIGINT, lambda *_: setattr(server, "should_exit", True))
    server.run()


if __name__ == "__main__":
    main()
