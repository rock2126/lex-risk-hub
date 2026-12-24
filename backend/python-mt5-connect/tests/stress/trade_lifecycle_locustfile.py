import os
import sys
import time
import random

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_server_dir = os.path.join(_project_root, 'server')
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)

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
        r = self._call("Trade/SendOrder(market)", self.stub.SendOrder,
                       pb2.SendOrderRequest(login=TEST_LOGIN, symbol=ORDER_SYMBOL,
                                            volume_lots=VOLUME, order_type="BUY", price_order=0))
        oid = int(getattr(getattr(r, "result", None), "order_ticket", 0) or 0) if r else 0
        if not oid:
            return
        time.sleep(0.5)
        self._call("Trade/ClosePosition", self.stub.ClosePosition,
                   pb2.ClosePositionRequest(login=TEST_LOGIN, position_ticket=oid, volume_lots=VOLUME))

    @task(2)
    def pending_modify_cancel(self):
        px = round(self._ref_price * random.uniform(0.70, 0.85), 1)
        r = self._call("Trade/SendOrder(pending)", self.stub.SendOrder,
                       pb2.SendOrderRequest(login=TEST_LOGIN, symbol=ORDER_SYMBOL,
                                            volume_lots=VOLUME, order_type="buy_limit", price_order=px))
        oid = int(getattr(getattr(r, "result", None), "order_ticket", 0) or 0) if r else 0
        if not oid:
            return
        new_px = round(px * 0.95, 1)
        self._call("Trade/ModifyOrder", self.stub.ModifyOrder,
                   pb2.ModifyOrderRequest(
                       login=TEST_LOGIN,
                       order_ticket=oid,
                       price_order=new_px,
                       price_sl=round(new_px * 0.9, 1),
                       price_tp=round(self._ref_price * 1.2, 1)))
        self._call("Trade/CancelOrder", self.stub.CancelOrder,
                   pb2.CancelOrderRequest(order_ticket=oid, login=TEST_LOGIN))


@events.quitting.add_listener
def _sweep_cleanup(environment, **kwargs):
    try:
        channel, stub = _mk_stub(environment.host)
    except Exception as e:
        print(f"[SWEEP] 连接失败,跳过清扫: {e}")
        return
    try:
        closed = canceled = 0
        r = stub.GetPositions(pb2.GetPositionsRequest(login=TEST_LOGIN, force_refresh=True), timeout=15)
        for p in getattr(getattr(r, "result", None), "data", []) or []:
            pos_ticket = int(getattr(p, "position", 0) or 0)
            vol = float(getattr(p, "volume", 0) or 0) / 10000.0
            if pos_ticket:
                try:
                    cr = stub.ClosePosition(pb2.ClosePositionRequest(
                        login=TEST_LOGIN, position_ticket=pos_ticket, volume_lots=vol or VOLUME), timeout=20)
                    closed += 1 if cr.ret_code == 0 else 0
                except Exception:
                    pass
        ro = stub.GetOpenOrders(pb2.GetOpenOrdersRequest(login=TEST_LOGIN, force_refresh=True), timeout=15)
        for o in getattr(getattr(ro, "result", None), "data", []) or []:
            state = str(getattr(o, "state", ""))
            if "FILLED" in state or "CANCELED" in state or "REJECTED" in state:
                continue
            oid = int(getattr(o, "order", 0) or 0)
            if oid:
                try:
                    dr = stub.CancelOrder(pb2.CancelOrderRequest(order_ticket=oid, login=TEST_LOGIN), timeout=15)
                    canceled += 1 if dr.ret_code == 0 else 0
                except Exception:
                    pass
        print(f"[SWEEP] 清扫完成: 平仓 {closed} 笔, 撤单 {canceled} 笔")
    finally:
        try:
            channel.close()
        except Exception:
            pass
