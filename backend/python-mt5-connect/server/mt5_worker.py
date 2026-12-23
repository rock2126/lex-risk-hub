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


class _WorkerDealerSink:
    INTERNAL_TIMEOUT = 60

    def __init__(self):
        self.order_id = 0
        self.deal_id = 0
        self.retcode = 0
        self.price = 0.0
        self.event = threading.Event()
        self._internal = threading.Event()
        self.exception_str = None

    def OnDealerResult(self, result):
        from mt5_utils import GOOD_RET_CODES, get_mt5_retcode_desc
        self.retcode = result.Retcode
        self.price = getattr(result, "Price", 0.0)
        self.deal_id = getattr(result, "DealID", 0)
        if result.Retcode in GOOD_RET_CODES:
            self._internal.set()
            return
        desc = get_mt5_retcode_desc(result.Retcode)
        self.exception_str = f"MT5 Error {result.Retcode}: {desc}"
        self._internal.set()

    def OnDealerAnswer(self, request):
        self.order_id = request.Order
        if not self._internal.wait(timeout=self.INTERNAL_TIMEOUT):
            self.exception_str = "Internal timeout waiting for dealer result"
        self.event.set()

    def wait(self, timeout):
        return self.event.wait(timeout=timeout)


@register_compound_op("dealer_send")
def _op_dealer_send(api, fields: dict, wait_timeout: float = 20.0):
    order = mt5manager.MTRequest(api)
    for k, v in fields.items():
        setattr(order, k, v)

    sink = _WorkerDealerSink()
    if not api.DealerSend(order, sink):
        return {"status": "send_failed"}

    if not sink.wait(timeout=wait_timeout):
        return {"status": "wait_timeout"}

    if sink.exception_str:
        return {
            "status": "sink_exception",
            "retcode": sink.retcode,
            "message": sink.exception_str,
        }

    return {
        "status": "ok",
        "order_id": sink.order_id,
        "deal_id": sink.deal_id,
        "retcode": sink.retcode,
        "price": sink.price,
    }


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


@register_compound_op("order_update")
def _op_order_update(api, order_id: int, changes: dict):
    order = api.OrderRequest(order_id)
    if not order:
        return None
    for k, v in changes.items():
        setattr(order, k, v)
    ok = api.OrderUpdate(order)
    return {"ok": bool(ok)}


@register_compound_op("group_request_array")
def _op_group_request_array(api, pattern: str):
    groups = api.GroupRequestArray(pattern)
    if not isinstance(groups, (list, tuple)):
        return groups

    result = []
    for group in groups:
        raw_symbols = None
        try:
            raw_symbols = getattr(group, 'Symbols', None)
            if callable(raw_symbols):
                raw_symbols = raw_symbols()
        except Exception:
            raw_symbols = None
        if raw_symbols is None:
            try:
                raw_symbols = getattr(group, 'symbols', None)
            except Exception:
                raw_symbols = None
        if raw_symbols is None and hasattr(group, 'SymbolTotal') and hasattr(group, 'SymbolNext'):
            try:
                total = group.SymbolTotal()
                raw_symbols = [group.SymbolNext(i) for i in range(total)] if total else []
            except Exception:
                raw_symbols = None
        if raw_symbols is None and hasattr(group, 'SymbolGet'):
            try:
                raw_symbols = group.SymbolGet()
                if not isinstance(raw_symbols, (list, tuple)):
                    raw_symbols = None
            except Exception:
                raw_symbols = None

        result.append({"group": group, "symbols": list(raw_symbols or [])})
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
}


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
    return [{name: getattr(row, name, "") if name == "Country" else getattr(row, name) for name in fields}
            for row in rows]


def _serialize_result(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str, bytes)):
        return value
    if type(value).__name__ == "MTLogRecordPy":
        return SimpleNamespace(code=int(value.code), datetime=int(value.datetime),
                               datetime_msc=int(value.datetime_msc), source=value.source, message=value.message)
    if isinstance(value, (list, tuple)):
        return [_serialize_result(v) for v in value]
    if isinstance(value, dict):
        return SimpleNamespace(**{k: _serialize_result(v) for k, v in value.items()})

    result: Dict[str, Any] = {}
    for name in dir(value):
        if name.startswith('_'):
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
            ok = api.Connect(server_address, login, password, timeout_ms)
        else:
            api = mt5manager.ManagerAPI()
            ok = api.Connect(server_address, login, password, pump_mode, timeout_ms)
    except Exception as e:
        conn.send(("__connect_error__", str(e)))
        return
    if not ok:
        conn.send(("__connect_error__", str(mt5manager.LastError())))
        return

    available_methods = [name for name in dir(api) if not name.startswith('_')]
    conn.send(("__connected__", available_methods))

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
            conn.send((req_id, "ok", _serialize_result(result), _serialize_result(mt5manager.LastError())))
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
        self._parent_conn: Optional[Connection] = None
        self._process: Optional[multiprocessing.Process] = None
        self.last_error: Any = None
        self.available_methods: frozenset = frozenset()
        self._spawn(max(60.0, connect_timeout) if pump_mode & 0x200 else connect_timeout)

    def _spawn(self, connect_timeout: float) -> None:
        parent_conn, child_conn = multiprocessing.Pipe(duplex=True)
        proc = multiprocessing.Process(
            target=_worker_main,
            args=(child_conn, self.host, self.port, self.login, self.password,
                  self.pump_mode, self.timeout_ms, self.api_type),
            daemon=True,
        )
        proc.start()
        child_conn.close()

        if not parent_conn.poll(timeout=connect_timeout):
            proc.terminate()
            proc.join(timeout=5)
            raise TimeoutError(f"Worker did not respond within {connect_timeout}s during connect")

        tag, payload = parent_conn.recv()
        if tag == "__connect_error__":
            proc.terminate()
            proc.join(timeout=5)
            raise ConnectionError(f"Worker failed to connect to MT5: {payload}")

        self._parent_conn = parent_conn
        self._process = proc
        self.available_methods = frozenset(payload or ())
        logger.info(
            "Worker process spawned: pid=%s api_type=%s start_method=%s",
            proc.pid, self.api_type, multiprocessing.get_start_method(),
        )

    def call(self, method_name: str, args: tuple = (), kwargs: Optional[dict] = None,
              timeout: float = DEFAULT_TIMEOUT) -> Any:
        _start = time.monotonic()
        try:
            result = self._call_inner(method_name, args, kwargs, timeout)
            _observe_worker_call(method_name, "ok", time.monotonic() - _start)
            return result
        except TimeoutError:
            _observe_worker_call(method_name, "timeout", time.monotonic() - _start)
            raise
        except RuntimeError as e:
            status = "broken" if "pipe broken" in str(e) or "not alive" in str(e) else "error"
            _observe_worker_call(method_name, status, time.monotonic() - _start)
            raise

    def _call_inner(self, method_name: str, args: tuple, kwargs: Optional[dict],
                    timeout: float) -> Any:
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
        conn = getattr(_current_worker_conn, 'conn', None)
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
        if (operation == "SymbolRequestArray" and args == ("*", "")
                and self._worker_conn.pump_mode & 0x200 and self.has_real_method("SymbolGetArray")):
            return self._worker_conn.call("snapshot_rows", ("SymbolGetArray",), timeout=timeout)
        if operation in _SNAPSHOT_COLUMNS:
            return self._worker_conn.call("snapshot_rows", (operation, *args), timeout=timeout)
        return self._worker_conn.call(operation, args, timeout=timeout)

    def __getattr__(self, method_name: str):
        def _call(*args, **kwargs):
            timeout = kwargs.pop("_timeout", self._default_timeout)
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
