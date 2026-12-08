"""交易生命周期定向压测(自清理)

与 locustfile.py 的 TraderUser 的区别：
- 只打 TEST_LOGIN(默认 90994021) + ORDER_SYMBOL(默认 BTCUSD)——
  TraderUser 的 _random_login 会把真实成交喷到随机账户且市价开仓
  后不平仓，违反 tests/README 的"不要留残仓"要求
- 每个任务自清理：市价开→平；挂单→改→撤
- 结束时兜底清扫：平掉全部残余持仓、撤掉全部残余挂单

用法(隧道口径,先起 tsh proxy)：
    .venv/bin/python -m locust -f stress/trade_lifecycle_locustfile.py \
        --host=127.0.0.1:9002 --headless -u 6 -r 2 -t 90s --only-summary

指标名：
    Trade/SendOrder(market) / Trade/ClosePosition
    Trade/SendOrder(pending) / Trade/UpdateOrder / Trade/DeleteOrder
"""
import os
import sys
import time
import random

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_server_dir = os.path.join(_project_root, 'server')
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)

# gRPC + gevent 兼容(顺序不能变,同 locustfile.py)
import gevent.monkey
gevent.monkey.patch_all()

import grpc.experimental.gevent as grpc_gevent
grpc_gevent.init_gevent()

import grpc
from locust import User, task, between, events

import pb2
from pb2 import mt5_service_pb2_grpc

import pytest
pytestmark = [pytest.mark.stress]

TEST_LOGIN = int(os.environ.get("TEST_LOGIN", "90994021"))
ORDER_SYMBOL = os.environ.get("ORDER_SYMBOL", "BTCUSD")
VOLUME = 0.01


def _mk_stub(host):
    channel = grpc.insecure_channel(host)
    grpc.channel_ready_future(channel).result(timeout=10)
    return channel, mt5_service_pb2_grpc.MT5ManagerStub(channel)


class TradeLifecycleUser(User):
    wait_time = between(0.5, 1.5)

    def on_start(self):
        self._channel, self.stub = _mk_stub(self.environment.host)
        # 市价参考(挂单价基于此偏移),失败用保守常数
        self._ref_price = 60000.0
        try:
            r = self.stub.GetLatestQuote(pb2.GetLatestQuoteRequest(symbol=ORDER_SYMBOL), timeout=10)
            bid = getattr(getattr(r, "result", None), "bid", 0) or 0
            if bid > 0:
                self._ref_price = float(bid)
        except Exception:
            pass

    def on_stop(self):
        try:
            self._channel.close()
        except Exception:
            pass

    def _fire(self, name, start, response=None, exc=None):
        events.request.fire(
            request_type="gRPC", name=name,
            response_time=(time.time() - start) * 1000,
            response_length=0, exception=exc,
            context={}, response=response)

    def _call(self, name, method, request, timeout=30, ok=lambda r: r.ret_code == 0):
        start = time.time()
        try:
            resp = method(request, timeout=timeout)
            if ok(resp):
                self._fire(name, start, resp)
            else:
                self._fire(name, start, resp, exc=Exception(f"ret={resp.ret_code} {resp.ret_msg}"))
            return resp
        except Exception as e:
            self._fire(name, start, exc=e)
            return None

    @task(3)
    def market_open_then_close(self):
        """市价开仓 → 平仓(此 dev 服务器 position id == 开仓 order id,残留由 sweep 兜底)"""
        r = self._call("Trade/SendOrder(market)", self.stub.SendOrder,
                       pb2.SendOrderRequest(login=TEST_LOGIN, symbol=ORDER_SYMBOL,
                                            volume=VOLUME, type="BUY", price=0))
        oid = int(getattr(getattr(r, "result", None), "order_id", 0) or 0) if r else 0
        if not oid:
            return
        time.sleep(0.5)  # 等成交落库
        self._call("Trade/ClosePosition", self.stub.ClosePosition,
                   pb2.ClosePositionRequest(login=TEST_LOGIN, position=oid, volume=VOLUME))

    @task(2)
    def pending_update_delete(self):
        """挂单 → 改价/SL/TP → 撤单"""
        px = round(self._ref_price * random.uniform(0.70, 0.85), 1)  # 远低于市价,不会成交
        r = self._call("Trade/SendOrder(pending)", self.stub.SendOrder,
                       pb2.SendOrderRequest(login=TEST_LOGIN, symbol=ORDER_SYMBOL,
                                            volume=VOLUME, type="buylimit", price=px))
        oid = int(getattr(getattr(r, "result", None), "order_id", 0) or 0) if r else 0
        if not oid:
            return
        new_px = round(px * 0.95, 1)
        self._call("Trade/UpdateOrder", self.stub.UpdateOrder,
                   pb2.UpdateOrderRequest(order_id=oid, order=pb2.MTOrder(
                       price_order=new_px,
                       price_sl=round(new_px * 0.9, 1),
                       price_tp=round(self._ref_price * 1.2, 1))))
        self._call("Trade/DeleteOrder", self.stub.DeleteOrder,
                   pb2.DeleteOrderRequest(order_id=oid, login=TEST_LOGIN))


@events.quitting.add_listener
def _sweep_cleanup(environment, **kwargs):
    """压测结束兜底清扫:平掉全部残余持仓、撤掉全部残余挂单(不留残仓)"""
    try:
        channel, stub = _mk_stub(environment.host)
    except Exception as e:
        print(f"[SWEEP] 连接失败,跳过清扫: {e}")
        return
    try:
        closed = deleted = 0
        r = stub.GetPositions(pb2.GetPositionsRequest(login=TEST_LOGIN, force_refresh=True), timeout=15)
        for p in getattr(getattr(r, "result", None), "data", []) or []:
            pos_id = int(getattr(p, "expert_position_id", 0) or 0)
            vol = float(getattr(p, "volume", 0) or 0) / 10000.0  # volume 为 0.01lot=100 的整数表示
            if pos_id:
                try:
                    cr = stub.ClosePosition(pb2.ClosePositionRequest(
                        login=TEST_LOGIN, position=pos_id, volume=vol or VOLUME), timeout=20)
                    closed += 1 if cr.ret_code == 0 else 0
                except Exception:
                    pass
        ro = stub.GetAllOrders(pb2.GetAllOrdersRequest(login=TEST_LOGIN, force_refresh=True), timeout=15)
        for o in getattr(getattr(ro, "result", None), "data", []) or []:
            # GetAllOrders 默认返回含历史成交(ORDER_STATE_FILLED)的记录,
            # 只撤真正的挂单。注意:实测 DeleteOrder 对 FILLED 订单会返回
            # ret_code=0 但实际无操作(应报错,已知服务端正确性问题)。
            state = str(getattr(o, "state", ""))
            if "FILLED" in state or "CANCELED" in state or "REJECTED" in state:
                continue
            oid = int(getattr(o, "order", 0) or 0)
            if oid:
                try:
                    dr = stub.DeleteOrder(pb2.DeleteOrderRequest(order_id=oid, login=TEST_LOGIN), timeout=15)
                    deleted += 1 if dr.ret_code == 0 else 0
                except Exception:
                    pass
        print(f"[SWEEP] 清扫完成: 平仓 {closed} 笔, 撤单 {deleted} 笔")
    finally:
        try:
            channel.close()
        except Exception:
            pass
