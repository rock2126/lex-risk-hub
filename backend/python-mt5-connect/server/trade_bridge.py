"""Loopback length-prefixed JSON binary bridge for high-throughput native HTTP edge -> Wine MT5."""

import hmac
import json
import logging
import os
import queue
import socket
import struct
import threading
from typing import Optional

logger = logging.getLogger(__name__)

_HEADER = struct.Struct("!I")
_MAX_FRAME = 16 * 1024 * 1024


def _recv_exact(sock: socket.socket, n: int) -> Optional[bytes]:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _recv_frame(sock: socket.socket):
    hdr = _recv_exact(sock, 4)
    if hdr is None:
        return None
    (size,) = _HEADER.unpack(hdr)
    if size <= 0 or size > _MAX_FRAME:
        raise ValueError(f"Invalid bridge frame size: {size}")
    raw = _recv_exact(sock, size)
    if raw is None:
        return None
    return json.loads(raw)


def _send_frame(sock: socket.socket, obj) -> None:
    data = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    sock.sendall(_HEADER.pack(len(data)) + data)


class TradeBridgeServer:
    """Accepts authenticated loopback bridge connections and feeds claimed batches to TradeDispatcher."""

    def __init__(self, host: str, port: int, dispatcher, *, auth_enabled: bool = True, auth_token: str = ""):
        self.host = host
        self.port = port
        self.dispatcher = dispatcher
        self.auth_enabled = auth_enabled
        self.auth_token = auth_token
        self._stop = threading.Event()
        self._srv: Optional[socket.socket] = None
        self._clients_lock = threading.Lock()
        self._clients: set[socket.socket] = set()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(16)
        srv.settimeout(0.5)
        self._srv = srv
        self._thread = threading.Thread(target=self._accept_loop, name="trade-bridge-accept", daemon=True)
        self._thread.start()
        logger.info("TradeBridgeServer listening on %s:%d", self.host, self.port)

    def _accept_loop(self) -> None:
        assert self._srv is not None
        while not self._stop.is_set():
            try:
                conn, addr = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self._clients_lock:
                self._clients.add(conn)
            threading.Thread(
                target=self._handle_client,
                args=(conn, addr),
                name=f"trade-bridge-{addr[1]}",
                daemon=True,
            ).start()

    def _handle_client(self, conn: socket.socket, addr) -> None:
        out_q: queue.Queue = queue.Queue()
        closed = threading.Event()

        def _writer():
            while not closed.is_set():
                item = out_q.get()
                if item is None:
                    return
                batch = [item]
                while len(batch) < 512:
                    try:
                        nxt = out_q.get_nowait()
                    except queue.Empty:
                        break
                    if nxt is None:
                        try:
                            _send_frame(conn, batch)
                        except OSError:
                            pass
                        return
                    batch.append(nxt)
                try:
                    _send_frame(conn, batch)
                except OSError:
                    closed.set()
                    return

        writer_t = None
        try:
            conn.settimeout(5.0)
            hello = _recv_frame(conn)
            if not isinstance(hello, dict):
                return
            if self.auth_enabled:
                tok = str(hello.get("token") or "")
                if not self.auth_token or not hmac.compare_digest(tok.encode(), self.auth_token.encode()):
                    logger.warning("TradeBridgeServer rejected unauthorized peer %s", addr)
                    return
            _send_frame(conn, {"ok": True})
            conn.settimeout(None)

            writer_t = threading.Thread(target=_writer, name=f"trade-bridge-tx-{addr[1]}", daemon=True)
            writer_t.start()

            def _on_done(seq: int, row: dict) -> None:
                if not closed.is_set():
                    out_q.put((seq, row))

            while not self._stop.is_set() and not closed.is_set():
                frame = _recv_frame(conn)
                if frame is None:
                    break
                if isinstance(frame, list) and frame:
                    items = [(int(seq), cmd) for seq, cmd in frame]
                    self.dispatcher.submit_claimed_batch(items, _on_done)
        except (OSError, ValueError) as exc:
            if not self._stop.is_set():
                logger.info("TradeBridgeServer client %s disconnected: %s", addr, exc)
        finally:
            closed.set()
            out_q.put(None)
            with self._clients_lock:
                self._clients.discard(conn)
            try:
                conn.close()
            except OSError:
                pass
            if writer_t is not None:
                writer_t.join(timeout=2)

    def shutdown(self) -> None:
        self._stop.set()
        if self._srv is not None:
            try:
                self._srv.close()
            except OSError:
                pass
        with self._clients_lock:
            clients = list(self._clients)
            self._clients.clear()
        for c in clients:
            try:
                c.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                c.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=3)


def start_trade_bridge(dispatcher) -> Optional[TradeBridgeServer]:
    port = int(os.environ.get("MT5_TRADE_BRIDGE_PORT", "0") or "0")
    if port <= 0 or dispatcher is None:
        return None
    auth_enabled = os.environ.get("AUTH_ENABLED", "false").lower() in ("true", "1", "yes")
    auth_token = os.environ.get("AUTH_INTERNAL_TOKEN", "")
    bridge = TradeBridgeServer(
        host="127.0.0.1",
        port=port,
        dispatcher=dispatcher,
        auth_enabled=auth_enabled,
        auth_token=auth_token,
    )
    bridge.start()
    return bridge
