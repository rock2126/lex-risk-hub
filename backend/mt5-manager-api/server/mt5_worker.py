"""MT5 调用子进程隔离

背景：mt5_timeout.py 的"另起线程 + Event.wait 超时"机制，对"原生 MT5 DLL
调用卡住且不释放 Python GIL"这一类场景完全无效——GIL 是进程级别的全局锁，
一旦有线程在原生代码里死死攥住不放，同进程里的所有其他线程都无法执行任何
Python 字节码，整个进程被拖死，不是只有触发问题的那一个调用/连接受影响。

本模块把每条 MT5 连接放进独立 OS 子进程：主进程和 worker 子进程是两个独立
进程、两把独立的 GIL，worker 卡死不会波及主进程执行 `Connection.poll(timeout)`
之后的收尾代码——超时判断真正有效，且可以直接 kill 掉卡死的 worker 而不需要
它配合，只影响这一条连接，不影响池子里其它 worker、也不影响其它请求。

组成：
- `_worker_main`：子进程入口，持有真正的 MT5 连接，读 Pipe 消息循环。
- `WorkerConnection`：主进程侧句柄，spawn worker、发起带真超时的调用、
  超时后 kill 并允许上层重新 spawn。
- `RemoteAPI`：透明代理，`__getattr__` 返回一个转发到 `WorkerConnection.call()`
  的可调用对象，让服务层 `api.SomeMethod(args)` 这种写法不用改。
- 复合操作注册表（`register_compound_op`）：少数"取原生对象→改字段→把同一个
  对象原样提交"的调用（原生对象不可跨进程传递），整段逻辑迁移进 worker 内部，
  对外暴露成一个具名复合操作。
"""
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

# 压测观测指标(可选依赖, 不可用时 no-op)
try:
    from metrics import observe_worker_call as _observe_worker_call
    from metrics import observe_worker_kill as _observe_worker_kill
except Exception:
    def _observe_worker_call(method, status, duration):
        pass

    def _observe_worker_kill():
        pass

# 跟 mt5_timeout.py 保持一致的默认超时
DEFAULT_TIMEOUT = float(os.getenv("MT5_API_CALL_TIMEOUT", "10"))

# ============== 复合操作注册表（worker 进程内部使用）==============
# 用于"取原生对象→改字段→把同一个对象原样提交"这类没法跨进程传递活对象的调用。
# 每个复合操作签名: fn(api, *args, **kwargs) -> Any（返回值会走 _serialize_result）
_COMPOUND_OPS: Dict[str, Callable] = {}


def register_compound_op(name: str):
    """装饰器：把一个 (api, *args, **kwargs) -> result 的函数注册为复合操作。

    Example:
        @register_compound_op("update_user")
        def _update_user(api, login, changes: dict):
            user = api.UserRequest(login)
            for k, v in changes.items():
                setattr(user, k, v)
            return api.UserUpdate(user)
    """
    def _decorator(fn: Callable) -> Callable:
        _COMPOUND_OPS[name] = fn
        return fn
    return _decorator


class _WorkerDealerSink:
    """DealerSend 的异步回调接收器 —— worker 进程内部版本。

    跟 trade_service.DealerSink 逻辑等价（先收到 OnDealerAnswer 拿到订单号，
    再收到 OnDealerResult 拿到最终结果），但必须是这个独立的副本：Sink 对象
    要跟随 DealerSend 调用绑定的连接活在同一个进程里，而 trade_service.py
    所在的服务进程已经不持有真实连接了。
    """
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
    """构建 MTRequest + DealerSend + 等待 DealerSink 回调，返回结构化 dict。

    SendOrder/ClosePosition/RequestSend/ModifyPosition(sltp)/
    BatchClosePositions/CopyTrade/BatchSendOrders 原本各自手写"新建
    MTRequest(api) → 挨个设置字段 → DealerSend"，现在统一走这个复合操作——
    MTRequest(api) 的构造函数需要绑定真实连接，不能在主进程构造后传过来。

    fields: MTRequest 属性名 -> 基本类型值（int/float/str），枚举字段传
    对应的 int 值（MT5 SDK 的枚举属性本身是 int 子类，读出来即是 int，
    设置时同样接受 int）。

    返回 dict（外层会被 _serialize_result 包成 SimpleNamespace），
    status 字段跟调用方原有的分支一一对应：
      - "send_failed": DealerSend() 直接返回 False（参数错误等）
      - "wait_timeout": 等待 DealerSink 回调超时
      - "sink_exception": OnDealerResult 报告了非成功 retcode
      - "ok": 成功
    """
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
    """构建 MTConfirm + DealerAnswer。用于 RequestConfirm——同样因为
    MTConfirm(api) 构造函数需要绑定真实连接，不能跨进程传对象。
    """
    confirm = mt5manager.MTConfirm(api)
    for k, v in fields.items():
        setattr(confirm, k, v)
    return bool(api.DealerAnswer(confirm))


@register_compound_op("user_add")
def _op_user_add(api, fields: dict, master_password: str, investor_password: str):
    """构建 MTUser + UserAdd。用于 AddUser——MTUser(api) 构造函数需要绑定
    真实连接，不能跨进程传对象。成功后 user.Login 会被 MT5 更新为实际分配
    的登录号，一并带回去。
    """
    user = mt5manager.MTUser(api)
    for k, v in fields.items():
        setattr(user, k, v)
    ok = api.UserAdd(user, master_password, investor_password)
    if ok is False:
        return {"ok": False}
    return {"ok": True, "assigned_login": user.Login}


@register_compound_op("user_update")
def _op_user_update(api, login: int, changes: dict):
    """UserRequest(取) → 改字段 → UserUpdate(提交)。用于 UpdateUser——
    取到的 MTUser 绑定着这个 worker 进程里的连接，不能跨进程传递去改字段
    再传回来提交，整段操作原地在 worker 内完成。

    返回 None 表示用户不存在；dict 的 ok=False 表示 UserUpdate 失败
    （调用方可通过已转发的 mt5manager.LastError() 取详情）；ok=True 时
    附带更新后的 user 对象（会被 _serialize_result 序列化）。
    """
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
    """OrderRequest(取) → 改字段 → OrderUpdate(提交)。用于 UpdateOrder 的
    挂单价格/止损止盈/到期时间修改路径，跟 user_update 同样的原因：取到的
    MTOrder 绑定着这个 worker 进程里的连接，不能跨进程传递去改字段再提交。

    返回 None 表示订单不存在；dict 的 ok 字段表示 OrderUpdate 是否成功。
    """
    order = api.OrderRequest(order_id)
    if not order:
        return None
    for k, v in changes.items():
        setattr(order, k, v)
    ok = api.OrderUpdate(order)
    return {"ok": bool(ok)}


@register_compound_op("group_request_array")
def _op_group_request_array(api, pattern: str):
    """GroupRequestArray + 每个 group 的品种覆盖列表一起在 worker 内取出。

    MTConGroup.SymbolGet()/SymbolTotal()+SymbolNext(pos) 都是方法，不是数据
    字段——_serialize_result 的反射逻辑会把可调用属性过滤掉，只保留数据
    字段（这是它的设计初衷：原生对象不能带着方法跨进程传递）。如果放着
    GroupRequestArray 的结果直接被序列化，每个 group 对象上这几个取
    symbol 覆盖列表的方法会在传回主进程前就被抹掉，之后用什么方式检测
    "这个方法还在不在"都找不回来了。所以要在这里、这些方法还挂在真实
    对象上的时候，就把每个 group 的 symbol 列表取出来，跟 group 本身一起
    打包返回，交给外层 _serialize_result 统一序列化。
    """
    groups = api.GroupRequestArray(pattern)
    if not isinstance(groups, (list, tuple)):
        return groups  # False/None：让调用方按现有的失败分支处理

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
    """按周抽取品种时段为纯数据: [[{open, close}, ...] x 7]，day 0=Sunday。

    必须在 worker 内、SessionTradeNext/SessionQuoteNext 方法还挂在真实对象上
    时调用——_serialize_result 会把可调用属性过滤掉（同 group_request_array
    注释描述的问题），对象传回主进程后这些方法就再也取不到了。
    open/close 单位为自当日 00:00 起的分钟数（MT5 SDK 约定）。
    """
    week = []
    method = getattr(symbol, method_name, None)
    for day in range(7):
        sessions = []
        if callable(method):
            for idx in range(10):  # 每天最多 10 个时段，防御无限循环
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
    """SymbolRequest + 交易/报价时段一起在 worker 内取出。

    MTConSymbol.SessionTradeNext()/SessionQuoteNext() 是方法不是数据字段，
    worker 序列化时会被过滤掉，主进程侧 build_sessions 拿到的对象已没有这些
    方法，导致 sessions_trade/sessions_quote 恒为空（2026-07-28 dev 实测：
    bifufx-api 下单前置时段检查因此把所有品种误判闭市）。在 worker 内抽取
    成纯数据随对象一起返回。
    """
    symbol = api.SymbolRequest(name)
    if not symbol:
        return symbol  # False/None：让调用方按现有失败分支处理
    return {
        "symbol": symbol,
        "sessions_trade": _extract_sessions(symbol, "SessionTradeNext"),
        "sessions_quote": _extract_sessions(symbol, "SessionQuoteNext"),
    }


def _serialize_result(value: Any) -> Any:
    """把 worker 内 MT5 SDK 调用的返回值转换成可以跨进程 pickle 的形式。

    原生 SDK 对象（MTUser/MTAccount/MTOrder/MTPosition/MTDeal/...）绑定着这个
    worker 进程里的连接句柄，不能直接跨进程传递。这里用反射抓取所有公开、非
    方法的属性，包成 SimpleNamespace——下游代码里既有 getattr(obj, 'Field',
    default) 也有大量直接属性访问（如 pos.Position/target_position.Symbol），
    必须是能做属性访问的对象，用 plain dict 会导致 getattr 静默拿到默认值、
    直接属性访问直接抛 AttributeError，不需要为每个 SDK 类型手写专门的转换函数。

    基本类型（含 MT5 的 IntFlag 枚举字段，它们本身是 int 子类）原样返回；
    list/tuple 递归处理每个元素；单个属性转换失败不影响整体（记警告、跳过）。
    """
    if value is None or isinstance(value, (bool, int, float, str, bytes)):
        return value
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
    """子进程入口：连接 MT5，然后跑一个读 Pipe 请求循环。

    必须是模块级函数（不能是闭包/lambda）——multiprocessing 在这个环境下
    只能用 spawn 方式启动（win32 平台没有 fork），spawn 需要按
    (module, qualname) 在子进程里重新 import 并调用它，子进程不继承父进程
    任何内存状态，包括已建立的 MT5 连接。模块级的 `import MT5Manager as
    mt5manager` 会在这次重新 import mt5_worker 模块时一并重新执行。
    """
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

    # 把真实 api 对象上有哪些方法一并带回主进程——RemoteAPI.__getattr__ 对
    # 任何方法名都会返回一个转发用的可调用对象，Python 内置 hasattr() 因此对
    # RemoteAPI 实例永远返回 True，没法用来做"这个方法在这个 SDK/连接类型下
    # 是否真的存在"的探测（服务层有几处 hasattr(api, 'XxxMethod') 探测可选/
    # 版本相关方法，比如 OnlineRequest 在这个 SDK 版本里其实不存在）。这里
    # 用 dir() 快照一次，供 RemoteAPI.has_real_method() 查询。
    available_methods = [name for name in dir(api) if not name.startswith('_')]
    conn.send(("__connected__", available_methods))

    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            break

        if msg is None:
            break  # 主进程要求退出

        req_id, method_name, args, kwargs = msg

        if method_name == "__simulate_hang__":
            # 仅用于 spike/回归测试：故意死循环，模拟"卡在原生调用里、对
            # 新消息完全没有响应"的外部可观察效果，用于验证主进程侧的
            # 超时+kill 机制，不需要复现真正的原生 GIL 卡死细节。
            while True:
                pass

        try:
            if method_name in _COMPOUND_OPS:
                result = _COMPOUND_OPS[method_name](api, *args, **kwargs)
            else:
                method = getattr(api, method_name)
                result = method(*args, **kwargs)
            # 顺带把这次调用后的 LastError() 一起带回去：`mt5manager.LastError()`
            # 是模块全局状态，只有在真正发起调用的这个 worker 进程里读才准确
            # ——主进程自己的 mt5manager 模块跟这次调用完全无关。服务层大量既有
            # 代码在 API 调用返回 False/None 后紧接着调 mt5_error()/
            # mt5manager.LastError() 获取详情，靠 install_last_error_shim() 里
            # 装的 shim 透明转发到这里，不需要改动那些调用点。
            conn.send((req_id, "ok", _serialize_result(result), _serialize_result(mt5manager.LastError())))
        except Exception as e:
            conn.send((req_id, "error", str(e), _serialize_result(mt5manager.LastError())))


class WorkerConnection:
    """主进程侧：管理一个 worker 子进程 + 它的 Pipe，提供带真超时的 call()。"""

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
        self.last_error: Any = None  # 最近一次 call() 之后 worker 侧的 mt5manager.LastError()
        self.available_methods: frozenset = frozenset()  # worker 内真实 api 对象有哪些方法
        self._spawn(connect_timeout)

    def _spawn(self, connect_timeout: float) -> None:
        parent_conn, child_conn = multiprocessing.Pipe(duplex=True)
        proc = multiprocessing.Process(
            target=_worker_main,
            args=(child_conn, self.host, self.port, self.login, self.password,
                  self.pump_mode, self.timeout_ms, self.api_type),
            daemon=True,
        )
        proc.start()
        child_conn.close()  # 父进程侧不需要这一端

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
        """向 worker 发起一次调用。超时会 kill 掉这个 worker（调用方需重新 spawn）。"""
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
        """SIGTERM 然后 SIGKILL，杀死卡死的 worker。SIGKILL 对卡在原生调用/
        忙等循环里的进程同样有效，不需要目标进程配合。"""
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
        """优雅关闭：通知 worker 退出；如果已经卡死/无响应则直接 kill。"""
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


# ============== mt5manager.LastError() 透明转发 ==============
# 服务层大量既有代码（trade_service.py/admin_service.py/async_trade_service.py，
# 共 20+ 处）在某次 API 调用返回 False/None 后，紧接着调用模块级的
# `mt5manager.LastError()`（或 mt5_utils.mt5_error()，内部同样调用
# `mt5manager.LastError()`）读取失败详情。子进程隔离后，真正的 MT5 连接和
# LastError() 状态都在 worker 进程里，主进程自己 import 的 mt5manager 模块
# 跟这次调用完全无关，直接调用会读到陈旧/无关的状态。
#
# 用一个线程本地变量记录"当前线程从连接池取出的是哪个 worker 连接"（由
# connection_pool.py 的 acquire()/release()/_close_connection() 维护），
# 再把 `mt5manager.LastError` 整个替换成一个从这个 worker 连接读取
# last_error 的 shim——服务层调用点完全不用改。
_current_worker_conn = threading.local()


def set_current_worker_conn(worker_conn: Optional["WorkerConnection"]) -> None:
    _current_worker_conn.conn = worker_conn


def clear_current_worker_conn() -> None:
    _current_worker_conn.conn = None


_last_error_shim_installed = False


def install_last_error_shim() -> None:
    """把 `mt5manager.LastError` 替换成读取当前线程 worker 连接 last_error 的 shim。

    幂等：多次调用只生效一次。Python 模块是 sys.modules 里的单例，任何地方
    `import MT5Manager as mt5manager` 拿到的都是同一个模块对象，这里替换一次
    对所有引用都生效。
    """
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
    """透明代理：`api.SomeMethod(args)` 转发成 `worker_conn.call("SomeMethod", args)`。

    让 base_service.py 的 self.api 属性、以及现有 ~100 个调用点
    (`api.UserRequest(login)` 这种写法) 不需要改动——唯一变化的是 self.api
    现在返回的是这个代理，而不是裸露的原生 SDK 对象。
    """

    def __init__(self, worker_conn: WorkerConnection, default_timeout: float = DEFAULT_TIMEOUT):
        self._worker_conn = worker_conn
        self._default_timeout = default_timeout

    def __getattr__(self, method_name: str):
        def _call(*args, **kwargs):
            timeout = kwargs.pop("_timeout", self._default_timeout)
            return self._worker_conn.call(method_name, args, kwargs, timeout=timeout)
        return _call

    def has_real_method(self, method_name: str) -> bool:
        """真正查询 worker 内原生 api 对象是否有这个方法/是否是注册过的复合操作。

        不要用内置 hasattr(remote_api, name) 做这个探测——__getattr__ 对任何
        名字都会返回一个转发用的可调用对象，永远不会抛 AttributeError，导致
        hasattr() 在 RemoteAPI 实例上永远返回 True。服务层有几处用 hasattr
        探测可选/版本相关的 SDK 方法（比如某些方法在特定 SDK 版本下不存在，
        探测到就走另一个 fallback），这些地方需要用这个方法代替 hasattr()。
        """
        return method_name in _COMPOUND_OPS or method_name in self._worker_conn.available_methods


def run_spike_selftest() -> dict:
    """[TEMP] Step 0 spike 自测，Step 1 验证完成后应随调试路由一起移除。"""
    report: dict = {
        "start_method": multiprocessing.get_start_method(),
        "platform": sys.platform,
    }

    host = os.environ.get("MT5_ACCESS_SERVER", "localhost")
    port = int(os.environ.get("MT5_PORT", 443))
    login = int(os.environ.get("MANAGER_LOGIN", "0"))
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

        # RemoteAPI 代理冒烟测试：走 api.UserGet(...) 这种"服务代码原样写法"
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
