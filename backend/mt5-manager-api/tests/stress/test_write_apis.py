# -*- coding: utf-8 -*-
"""写操作 + 流式订阅压测（真实执行，自清理）

覆盖 test_all_apis.py 中因"写操作"跳过的接口，用真实业务操作压测并输出 P95/P99：
- 出入金 Deposit/Withdraw、信用 CreditDeposit/CreditWithdraw（成对执行，净额归零）
- 市价单生命周期 SendOrder → GetPositions → ClosePosition（真实成交，测完平仓）
- 挂单生命周期 SendOrder buylimit → UpdateOrder → DeleteOrder（远离市价，不成交）
- 批量交易 BatchSendOrders → BatchClosePositions
- 品种生命周期 CreateOrUpdateSymbol → DeleteSymbol（临时品种）
- SubscribeQuotes 并发流式订阅；通知流收真实交易事件

护栏（任何 MT5 写压测前先评估服务器负载）：
- 双闸门：RUN_STRESS + RUN_WRITE_STRESS 都要设置才会执行
- 低并发默认值（WRITE_WORKERS=4），只打 dev；绝不对 live 开启
- 全部自清理：平掉持仓、删掉挂单/临时品种、资金净额归零

不在此覆盖（原因见各处注释）：
- AddUser 压测：服务无 DeleteUser RPC，压测会永久刷出大量真实账户
- AddHoliday：Python SDK 未绑定 HolidayCreate，服务端诚实返回不支持
- UpdateRoute/UpdateServerConfig：与 admin 部署共用 Admin 账号，并发会互踢会话
- Dealer Request*：需账户组开启 dealer 确认模式才有真实请求

运行方式:
    RUN_STRESS=1 RUN_WRITE_STRESS=1 MT5_HOST=127.0.0.1 MT5_PORT=9001 \
        pytest stress/test_write_apis.py -v -s
"""
import os
import time
import threading
import statistics
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable, Dict, Any, List

import grpc
import pytest

pytestmark = [pytest.mark.stress]

if not os.environ.get('RUN_WRITE_STRESS'):
    pytest.skip(
        "写操作压测会产生真实出入金/真实成交，设置 RUN_WRITE_STRESS=1 显式开启（只打 dev）",
        allow_module_level=True,
    )

TEST_HOST = os.environ.get('MT5_HOST', '127.0.0.1')
TEST_PORT = os.environ.get('MT5_PORT', '9001')
LOGIN = int(os.environ.get('TEST_LOGIN', '90994021'))
SYMBOL = os.environ.get('ORDER_SYMBOL', 'BTCUSD')

# 低并发护栏：写操作直打 MT5 主服务器，并发过高会攥住 Manager API
WRITE_CYCLES = int(os.environ.get('WRITE_CYCLES', '10'))
FUND_REQUESTS = int(os.environ.get('FUND_REQUESTS', '20'))
WRITE_WORKERS = int(os.environ.get('WRITE_WORKERS', '4'))
DEFAULT_TIMEOUT = 30


# ==================== 指标收集 ====================

@dataclass
class OpResult:
    success: bool
    response_time_ms: float
    error: str = None


class Metrics:
    def __init__(self, name: str):
        self.name = name
        self.results: List[OpResult] = []
        self.lock = threading.Lock()

    def add(self, result: OpResult):
        with self.lock:
            self.results.append(result)

    def timed(self, fn: Callable, *args, **kwargs):
        """执行并计时，返回响应（异常记为失败并返回 None）"""
        start = time.time()
        try:
            response = fn(*args, **kwargs)
            elapsed = (time.time() - start) * 1000
            success = getattr(response, 'ret_code', 0) == 0
            self.add(OpResult(success, elapsed,
                              None if success else getattr(response, 'ret_msg', '')[:100]))
            return response
        except Exception as e:
            self.add(OpResult(False, (time.time() - start) * 1000, str(e)[:100]))
            return None

    def summary(self) -> Dict[str, Any]:
        times = sorted(r.response_time_ms for r in self.results)
        ok = sum(1 for r in self.results if r.success)
        n = len(self.results)
        return {
            "total": n,
            "successful": ok,
            "success_rate": ok / n * 100 if n else 0.0,
            "avg_ms": statistics.mean(times) if times else 0.0,
            "p95_ms": times[int(len(times) * 0.95)] if len(times) > 1 else (times[0] if times else 0.0),
            "p99_ms": times[int(len(times) * 0.99)] if len(times) > 1 else (times[0] if times else 0.0),
        }

    def report(self, min_success_rate: float = 90.0) -> Dict[str, Any]:
        s = self.summary()
        print(f"\n=== {self.name} Write Stress ===")
        print(f"Total requests: {s['total']}")
        print(f"Successful: {s['successful']}")
        print(f"Success rate: {s['success_rate']:.2f}%")
        print(f"Avg response time: {s['avg_ms']:.2f}ms")
        print(f"P95 response time: {s['p95_ms']:.2f}ms")
        print(f"P99 response time: {s['p99_ms']:.2f}ms")
        failed = [r for r in self.results if not r.success]
        for r in failed[:3]:
            print(f"  Error: {r.error}")
        assert s['success_rate'] >= min_success_rate, \
            f"{self.name} success rate too low: {s['success_rate']:.2f}%"
        return s


def run_concurrent(fn: Callable[[int], None], count: int, workers: int = WRITE_WORKERS):
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for future in as_completed([executor.submit(fn, i) for i in range(count)]):
            future.result()


# ==================== fixtures ====================

@pytest.fixture(scope="module")
def stub():
    channel = grpc.insecure_channel(f"{TEST_HOST}:{TEST_PORT}")
    try:
        grpc.channel_ready_future(channel).result(timeout=10)
    except grpc.FutureTimeoutError:
        pytest.skip(f"Cannot connect to gRPC server at {TEST_HOST}:{TEST_PORT}")
    from pb2 import mt5_service_pb2_grpc
    yield mt5_service_pb2_grpc.MT5ManagerStub(channel)
    channel.close()


def _positions(stub, login=LOGIN):
    """真实持仓列表 [(position_id, symbol)]，绕过缓存"""
    import pb2
    resp = stub.GetPositions(
        pb2.GetPositionsRequest(login=login, force_refresh=True), timeout=DEFAULT_TIMEOUT)
    return [(p.position, p.symbol) for p in resp.result.data]


def _close_all(stub, login=LOGIN, symbol=SYMBOL):
    """平掉该品种全部持仓（volume=0 全平），返回平掉数量"""
    import pb2
    closed = 0
    for pid, sym in _positions(stub, login):
        if sym == symbol:
            stub.ClosePosition(
                pb2.ClosePositionRequest(login=login, position=pid, volume=0),
                timeout=DEFAULT_TIMEOUT)
            closed += 1
    return closed


def _market_price(stub, symbol=SYMBOL) -> float:
    import pb2
    resp = stub.GetLatestQuote(pb2.GetLatestQuoteRequest(symbol=symbol), timeout=DEFAULT_TIMEOUT)
    return float(resp.result.bid)


@pytest.fixture(scope="module", autouse=True)
def funding_and_cleanup(stub):
    """入金保证保证金充足，测完平残仓并把本金取回（净额归零）"""
    import pb2
    stub.Deposit(pb2.DepositRequest(login=LOGIN, amount=500, comment="write-stress funding"),
                 timeout=DEFAULT_TIMEOUT)
    yield
    residual = _close_all(stub)
    if residual:
        print(f"\n[cleanup] 平掉残余持仓 {residual} 笔")
    stub.Withdraw(pb2.WithdrawRequest(login=LOGIN, amount=500, comment="write-stress funding return"),
                  timeout=DEFAULT_TIMEOUT)


# ==================== 资金类 ====================

class TestBalanceWriteStress:
    """出入金成对压测：每次入金 1.00 后立刻出金 1.00，净额归零"""

    def test_deposit_withdraw_paired(self, stub):
        import pb2
        dep, wd = Metrics("Deposit"), Metrics("Withdraw")
        imbalance = {"count": 0}
        lock = threading.Lock()

        def cycle(idx):
            d = dep.timed(stub.Deposit,
                          pb2.DepositRequest(login=LOGIN, amount=1.0, comment=f"stress dep {idx}"),
                          timeout=DEFAULT_TIMEOUT)
            if d is None or d.ret_code != 0:
                return
            w = wd.timed(stub.Withdraw,
                         pb2.WithdrawRequest(login=LOGIN, amount=1.0, comment=f"stress wd {idx}"),
                         timeout=DEFAULT_TIMEOUT)
            if w is None or w.ret_code != 0:
                with lock:
                    imbalance["count"] += 1

        run_concurrent(cycle, FUND_REQUESTS)
        # 入金成功但出金失败的残额，补一笔冲平
        if imbalance["count"]:
            stub.Withdraw(pb2.WithdrawRequest(login=LOGIN, amount=float(imbalance["count"]),
                                              comment="stress imbalance fix"),
                          timeout=DEFAULT_TIMEOUT)
        dep.report()
        wd.report()

    def test_credit_deposit_withdraw_paired(self, stub):
        import pb2
        dep, wd = Metrics("CreditDeposit"), Metrics("CreditWithdraw")
        imbalance = {"count": 0}
        lock = threading.Lock()

        def cycle(idx):
            d = dep.timed(stub.CreditDeposit,
                          pb2.CreditDepositRequest(login=LOGIN, amount=1.0,
                                                   comment=f"stress credit {idx}"),
                          timeout=DEFAULT_TIMEOUT)
            if d is None or d.ret_code != 0:
                return
            w = wd.timed(stub.CreditWithdraw,
                         pb2.CreditWithdrawRequest(login=LOGIN, amount=1.0,
                                                   comment=f"stress credit {idx}"),
                         timeout=DEFAULT_TIMEOUT)
            if w is None or w.ret_code != 0:
                with lock:
                    imbalance["count"] += 1

        run_concurrent(cycle, FUND_REQUESTS)
        if imbalance["count"]:
            stub.CreditWithdraw(
                pb2.CreditWithdrawRequest(login=LOGIN, amount=float(imbalance["count"]),
                                          comment="stress credit imbalance fix"),
                timeout=DEFAULT_TIMEOUT)
        dep.report()
        wd.report()


# ==================== 交易类（真实成交） ====================

class TestTradeWriteStress:
    """真实交易生命周期压测，全部自清理"""

    def test_market_order_close_lifecycle(self, stub):
        """SendOrder 市价 BUY 0.01 真实成交 → ClosePosition 真实平仓"""
        import pb2
        opens, closes = Metrics("SendOrder(market)"), Metrics("ClosePosition")

        before = {pid for pid, sym in _positions(stub) if sym == SYMBOL}

        def open_one(idx):
            opens.timed(stub.SendOrder,
                        pb2.SendOrderRequest(login=LOGIN, symbol=SYMBOL, volume=0.01,
                                             type="BUY", price=0,
                                             comment=f"stress mkt {idx}"),
                        timeout=DEFAULT_TIMEOUT)

        run_concurrent(open_one, WRITE_CYCLES)
        time.sleep(2)  # 等成交落地生成持仓

        new_pids = [pid for pid, sym in _positions(stub)
                    if sym == SYMBOL and pid not in before]
        print(f"\n真实成交生成持仓: {len(new_pids)} 笔")

        def close_one(idx):
            closes.timed(stub.ClosePosition,
                         pb2.ClosePositionRequest(login=LOGIN, position=new_pids[idx], volume=0),
                         timeout=DEFAULT_TIMEOUT)

        run_concurrent(close_one, len(new_pids))
        opens.report()
        if new_pids:
            closes.report()

        # 零残仓核对（残余的由 module teardown 兜底，但这里就应该干净）
        residual = [pid for pid, sym in _positions(stub)
                    if sym == SYMBOL and pid not in before]
        assert not residual, f"平仓后仍有残余持仓: {residual}"

    def test_pending_order_lifecycle(self, stub):
        """buylimit 挂单（远低于市价不成交）→ UpdateOrder 改价 → DeleteOrder"""
        import pb2
        creates, updates, deletes = (
            Metrics("SendOrder(buylimit)"), Metrics("UpdateOrder"), Metrics("DeleteOrder"))
        px = _market_price(stub)
        assert px > 0, f"无法获取 {SYMBOL} 市价"
        orphans = []
        lock = threading.Lock()

        def cycle(idx):
            limit_px = round(px * 0.5, 1)
            r = creates.timed(stub.SendOrder,
                              pb2.SendOrderRequest(login=LOGIN, symbol=SYMBOL, volume=0.01,
                                                   type="buylimit", price=limit_px,
                                                   comment=f"stress pending {idx}"),
                              timeout=DEFAULT_TIMEOUT)
            oid = r.result.order_id if (r is not None and r.ret_code == 0) else 0
            if not oid:
                return
            with lock:
                orphans.append(oid)

            new_px = round(px * 0.45, 1)
            updates.timed(stub.UpdateOrder,
                          pb2.UpdateOrderRequest(order_id=oid,
                                                 order=pb2.MTOrder(price_order=new_px)),
                          timeout=DEFAULT_TIMEOUT)

            d = deletes.timed(stub.DeleteOrder,
                              pb2.DeleteOrderRequest(order_id=oid, login=LOGIN),
                              timeout=DEFAULT_TIMEOUT)
            if d is not None and d.ret_code == 0:
                with lock:
                    orphans.remove(oid)

        run_concurrent(cycle, WRITE_CYCLES)

        # 清理删单失败的孤儿挂单
        for oid in orphans:
            stub.DeleteOrder(pb2.DeleteOrderRequest(order_id=oid, login=LOGIN),
                             timeout=DEFAULT_TIMEOUT)
        creates.report()
        updates.report()
        deletes.report()

    def test_batch_orders_lifecycle(self, stub):
        """BatchSendOrders 2 笔市价真实成交 → BatchClosePositions 真实平仓"""
        import pb2
        batch_send, batch_close = Metrics("BatchSendOrders"), Metrics("BatchClosePositions")
        cycles = max(WRITE_CYCLES // 2, 3)

        before = {pid for pid, sym in _positions(stub) if sym == SYMBOL}
        for i in range(cycles):
            batch_send.timed(stub.BatchSendOrders,
                             pb2.BatchSendOrdersRequest(orders=[
                                 pb2.SendOrderRequest(login=LOGIN, symbol=SYMBOL, volume=0.01,
                                                      type="buy", price=0),
                                 pb2.SendOrderRequest(login=LOGIN, symbol=SYMBOL, volume=0.01,
                                                      type="buy", price=0)]),
                             timeout=DEFAULT_TIMEOUT)
        time.sleep(2)

        new_pids = [pid for pid, sym in _positions(stub)
                    if sym == SYMBOL and pid not in before]
        print(f"\n批量成交生成持仓: {len(new_pids)} 笔")
        # 每批平 4 个，避免单请求太重
        for i in range(0, len(new_pids), 4):
            batch_close.timed(stub.BatchClosePositions,
                              pb2.BatchClosePositionsRequest(login=LOGIN,
                                                             positions=new_pids[i:i + 4]),
                              timeout=DEFAULT_TIMEOUT)
        batch_send.report()
        if new_pids:
            batch_close.report()


class TestCopyTradeStress:
    """跟单 CopyTrade → 跟单平仓 CopyClose 真实链路压测（master/follower 双账户）"""

    FOLLOWER = int(os.environ.get('FOLLOWER_LOGIN', '90994015'))

    def test_copy_trade_and_copy_close(self, stub):
        import pb2
        opens = Metrics("SendOrder(master)")
        copies = Metrics("CopyTrade")
        copy_closes = Metrics("CopyClose")
        cycles = max(WRITE_CYCLES // 2, 3)

        # follower 备足保证金，测完取回
        stub.Deposit(pb2.DepositRequest(login=self.FOLLOWER, amount=200,
                                        comment="copy stress funding"),
                     timeout=DEFAULT_TIMEOUT)
        try:
            before_m = {pid for pid, sym in _positions(stub, LOGIN) if sym == SYMBOL}
            before_f = {pid for pid, sym in _positions(stub, self.FOLLOWER) if sym == SYMBOL}

            # 1) master 真实开仓
            for i in range(cycles):
                opens.timed(stub.SendOrder,
                            pb2.SendOrderRequest(login=LOGIN, symbol=SYMBOL, volume=0.01,
                                                 type="BUY", price=0,
                                                 comment=f"copy stress {i}"),
                            timeout=DEFAULT_TIMEOUT)
            time.sleep(2)
            master_pids = [pid for pid, sym in _positions(stub, LOGIN)
                           if sym == SYMBOL and pid not in before_m]
            print(f"\nmaster 开仓 {len(master_pids)} 笔: {master_pids}")
            assert master_pids, "master 无新持仓，无法跟单"

            # 2) 每笔主仓下发跟单
            for pid in master_pids:
                copies.timed(stub.CopyTrade,
                             pb2.CopyTradeRequest(master_login=LOGIN,
                                                  follower_logins=[self.FOLLOWER],
                                                  symbol=SYMBOL, volume_multiplier=1.0,
                                                  direction="same", master_position=pid),
                             timeout=DEFAULT_TIMEOUT)
            time.sleep(2)
            follower_pids = [pid for pid, sym in _positions(stub, self.FOLLOWER)
                             if sym == SYMBOL and pid not in before_f]
            print(f"follower 真实跟随持仓 {len(follower_pids)} 笔: {follower_pids}")
            assert follower_pids, "follower 未产生跟随持仓"

            # 3) 按主仓 ticket 跟单平仓（平 follower 的跟随仓）
            for pid in master_pids:
                copy_closes.timed(stub.CopyClose,
                                  pb2.CopyCloseRequest(master_login=LOGIN,
                                                       follower_logins=[self.FOLLOWER],
                                                       master_position=pid, lots=0),
                                  timeout=DEFAULT_TIMEOUT)
            time.sleep(2)

            # 4) 平掉 master 自己的仓
            for pid in master_pids:
                stub.ClosePosition(
                    pb2.ClosePositionRequest(login=LOGIN, position=pid, volume=0),
                    timeout=DEFAULT_TIMEOUT)

            opens.report()
            copies.report()
            copy_closes.report()

            # 双边零残仓核对
            residual_f = [pid for pid, sym in _positions(stub, self.FOLLOWER)
                          if sym == SYMBOL and pid not in before_f]
            assert not residual_f, f"follower 跟单平仓后仍有残仓: {residual_f}"
        finally:
            # 双边兜底清理 + follower 资金取回
            _close_all(stub, LOGIN)
            _close_all(stub, self.FOLLOWER)
            stub.Withdraw(pb2.WithdrawRequest(login=self.FOLLOWER, amount=200,
                                              comment="copy stress funding return"),
                          timeout=DEFAULT_TIMEOUT)


# ==================== 管理类（临时品种） ====================

class TestSymbolWriteStress:
    """临时品种创建/改点差/删除，不影响真实行情品种"""

    def test_symbol_lifecycle(self, stub):
        import pb2
        creates, spreads, deletes = (
            Metrics("CreateOrUpdateSymbol"), Metrics("UpdateSpread"), Metrics("DeleteSymbol"))
        cycles = min(WRITE_CYCLES, 5)

        for i in range(cycles):
            name = f"TSTWR{i}"
            creates.timed(stub.CreateOrUpdateSymbol,
                          pb2.CreateOrUpdateSymbolRequest(symbol=pb2.MTConSymbol(
                              symbol=name, description="Write Stress Test",
                              currency_base="USD", currency_profit="USD",
                              currency_margin="USD", digits=2, point=0.01,
                              contract_size=1, volume_min=0.01, volume_max=100,
                              volume_step=0.01)),
                          timeout=DEFAULT_TIMEOUT)
            spreads.timed(stub.UpdateSpread,
                          pb2.UpdateSpreadRequest(symbol=name, spread=100, spread_balance=0),
                          timeout=DEFAULT_TIMEOUT)
            deletes.timed(stub.DeleteSymbol,
                          pb2.DeleteSymbolRequest(symbol=name),
                          timeout=DEFAULT_TIMEOUT)
        creates.report()
        spreads.report()
        deletes.report()


# ==================== 流式订阅 ====================

class TestStreamingStress:
    """流式订阅并发压测 + 真实交易事件送达验证"""

    def test_subscribe_quotes_concurrent(self, stub):
        """N 路并发 SubscribeQuotes，统计帧数与首帧延迟"""
        import pb2
        first_frame = Metrics("SubscribeQuotes(first-frame)")
        num_streams = 10
        duration = 5
        frames = {"total": 0}
        lock = threading.Lock()

        def one_stream(idx):
            start = time.time()
            got_first = False
            try:
                stream = stub.SubscribeQuotes(
                    pb2.SubscribeQuotesRequest(symbols=[SYMBOL]), timeout=duration + 10)
                deadline = time.time() + duration
                for _quote in stream:
                    if not got_first:
                        first_frame.add(OpResult(True, (time.time() - start) * 1000))
                        got_first = True
                    with lock:
                        frames["total"] += 1
                    if time.time() > deadline:
                        break
                stream.cancel()
            except grpc.RpcError as e:
                if not got_first:
                    first_frame.add(OpResult(False, (time.time() - start) * 1000,
                                             str(e.code())[:100]))

        run_concurrent(one_stream, num_streams, workers=num_streams)
        print(f"\n{num_streams} 路并发共收到报价帧: {frames['total']}")
        assert frames["total"] > 0, "所有订阅流均未收到任何报价帧"
        first_frame.report(min_success_rate=80)

    def test_notifications_receive_real_trade(self, stub):
        """挂着 order/deal/position 通知流时真实下单+平仓，验证事件实时送达"""
        import pb2
        received = {"order": 0, "deal": 0, "position": 0}
        lock = threading.Lock()
        stop = threading.Event()

        def listen(kind, call):
            try:
                for _n in call:
                    with lock:
                        received[kind] += 1
                    if stop.is_set():
                        break
            except grpc.RpcError:
                pass

        calls = {
            "order": stub.SubscribeOrderNotifications(
                pb2.SubscribeOrderNotificationsRequest(login=LOGIN), timeout=30),
            "deal": stub.SubscribeDealNotifications(
                pb2.SubscribeDealNotificationsRequest(login=LOGIN), timeout=30),
            "position": stub.SubscribePositionNotifications(
                pb2.SubscribePositionNotificationsRequest(login=LOGIN), timeout=30),
        }
        threads = [threading.Thread(target=listen, args=(k, c), daemon=True)
                   for k, c in calls.items()]
        for t in threads:
            t.start()
        time.sleep(2)  # 等订阅建立

        before = {pid for pid, sym in _positions(stub) if sym == SYMBOL}
        r = stub.SendOrder(
            pb2.SendOrderRequest(login=LOGIN, symbol=SYMBOL, volume=0.01, type="BUY", price=0,
                                 comment="stress notify"),
            timeout=DEFAULT_TIMEOUT)
        assert r.ret_code == 0, f"下单失败: {r.ret_msg}"
        time.sleep(2)
        for pid, sym in _positions(stub):
            if sym == SYMBOL and pid not in before:
                stub.ClosePosition(
                    pb2.ClosePositionRequest(login=LOGIN, position=pid, volume=0),
                    timeout=DEFAULT_TIMEOUT)

        # 最多等 10s 三类事件到齐
        deadline = time.time() + 10
        while time.time() < deadline:
            with lock:
                if all(received.values()):
                    break
            time.sleep(0.5)
        stop.set()
        for c in calls.values():
            c.cancel()

        print(f"\n收到通知: {received}")
        assert received["order"] > 0, "未收到 order 通知"
        assert received["deal"] > 0, "未收到 deal 通知"
        assert received["position"] > 0, "未收到 position 通知"
