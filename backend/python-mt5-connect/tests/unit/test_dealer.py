from types import SimpleNamespace as Row
from unittest.mock import Mock

import pytest
from dealer import DealerSink, send_dealer_request


def answer(code=10009):
    return Row(
        ResultRetcode=code,
        ResultOrder=101,
        ResultDeal=102,
        ResultPrice=1.20,
        ResultVolumeExt=1_000_000,
        Order=77,
        Position=78,
    )


@pytest.mark.parametrize("legacy_first", [False, True])
def test_answer_can_arrive_before_send_returns(legacy_first):
    api = Mock()

    def send(order, sink):
        if legacy_first:
            sink.OnDealerResult(Row(Retcode=10006))
        sink.OnDealerAnswer(answer())
        sink.OnDealerAnswer(answer(10006))
        return True

    api.DealerSend.side_effect = send
    result = send_dealer_request(api, {"Action": 202}, wait_timeout=0)
    assert result == dict(status="ok", retcode=10009, order_ticket=101, deal_ticket=102, price=1.20, volume_ext=1_000_000)


def test_legacy_callback_alone_does_not_confirm_execution():
    api = Mock()
    api.DealerSend.side_effect = lambda order, sink: sink.OnDealerResult(Row(Retcode=10009)) or True
    assert send_dealer_request(api, {"Action": 202}, 0)["status"] == "wait_timeout"
    api.DealerSend.assert_called_once()
    api.DealerUnsubscribe.assert_called_once()


def test_sink_does_not_retain_sdk_object():
    req = answer()
    sink = DealerSink()
    sink.OnDealerAnswer(req)
    req.ResultOrder = 0
    assert sink.wait(0).order_ticket == 101


def test_send_failure_is_not_a_timeout():
    api = Mock()
    api.DealerSend.return_value = False
    assert send_dealer_request(api, {}, 0)["status"] == "send_failed"
    api.DealerUnsubscribe.assert_not_called()


@pytest.mark.parametrize(
    ("code", "pending", "status"),
    [
        (10008, True, "ok"),
        (10008, False, "sink_exception"),
        (10010, False, "sink_exception"),
        (10006, True, "sink_exception"),
        (10036, False, "sink_exception"),
        (10039, False, "sink_exception"),
    ],
)
def test_result_states_are_not_interchangeable(code, pending, status):
    sink = DealerSink()
    sink.OnDealerAnswer(answer(code))
    result = sink.wait(0).outcome(pending=pending)
    assert result["status"] == status and result["retcode"] == code


def _make_fake_mt5_module(send_fn):
    import types

    created_apis = []

    class FakeRequest:
        def __init__(self, api):
            self._api = api

    class FakeAPI:
        def __init__(self):
            self.idx = len(created_apis)
            self.connected = False
            self.disconnected = False
            self.sent_logins = []
            created_apis.append(self)

        def Connect(self, addr, login, pw, mode, timeout_ms):
            self.connected = True
            return True

        def IsConnected(self):
            return self.connected and not self.disconnected

        def Disconnect(self):
            self.disconnected = True

        def DealerSend(self, request, sink):
            self.sent_logins.append(request.Login)
            return send_fn(self, request, sink)

        def DealerUnsubscribe(self, sink):
            pass

    mod = types.SimpleNamespace(
        ManagerAPI=FakeAPI,
        MTRequest=FakeRequest,
        LastError=lambda: (1, 1, "Common error"),
        _created_apis=created_apis,
    )
    return mod


def test_inprocess_dealer_ewma_weighted_routing_avoids_slow_shard(monkeypatch):
    import sys
    import threading
    import time
    from dealer_stream import InProcessDealerPool

    def fake_send(api, request, sink):
        # Shard 0 is simulated slow via pre-seeded EWMA; respond immediately in unit test.
        sink.OnDealerAnswer(answer(10009))
        return True

    fake_mt5 = _make_fake_mt5_module(fake_send)
    monkeypatch.setitem(sys.modules, "MT5Manager", fake_mt5)
    monkeypatch.setenv("MT5_DEALER_RECYCLE_RATIO", "0")

    pool = InProcessDealerPool("127.0.0.1", 443, 1000, "pw", connections=4, wait_seconds=2.0)
    try:
        # Mark shard 0 as 4x slower than shards 1..3
        with pool._sched_lock:
            pool._ewma_ms = [4000.0, 1000.0, 1000.0, 1000.0]
            pool._shard_samples = [10, 10, 10, 10]

        done = threading.Event()
        results = []
        lock = threading.Lock()

        def on_row(row):
            with lock:
                results.append(row)
                if len(results) == 40:
                    done.set()

        items = [
            (
                {"login": 1000 + i, "op": "SendOrder"},
                {"Login": 1000 + i, "Action": 200},
                on_row,
            )
            for i in range(40)
        ]
        pool.submit_many_cb(items)
        assert done.wait(timeout=3.0)
        assert len(results) == 40
        assert all(r["code"] == 0 for r in results)

        counts = [len(api.sent_logins) for api in fake_mt5._created_apis]
        # Shard 0 (4x slower) must receive far fewer requests than shards 1..3
        assert counts[0] <= 4
        assert min(counts[1:]) >= 10
        # Zero leaked inflight counters or login pins
        deadline = time.monotonic() + 1.0
        while any(s["inflight"] != 0 for s in pool.shard_stats()) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert all(s["inflight"] == 0 for s in pool.shard_stats())
        assert pool._login_shard == {}
    finally:
        pool.shutdown()


def test_inprocess_dealer_pins_concurrent_same_login_and_releases_on_timeout(monkeypatch):
    import sys
    import threading
    from dealer_stream import InProcessDealerPool

    blocked = threading.Event()

    def fake_send(api, request, sink):
        if request.Login == 7777:
            # Never answer -> force watchdog timeout
            return True
        if request.Login == 8888:
            # Delay slightly so two concurrent same-login requests overlap
            def _reply():
                blocked.wait(timeout=1.0)
                sink.OnDealerAnswer(answer(10009))

            threading.Thread(target=_reply, daemon=True).start()
            return True
        return False

    fake_mt5 = _make_fake_mt5_module(fake_send)
    monkeypatch.setitem(sys.modules, "MT5Manager", fake_mt5)
    monkeypatch.setenv("MT5_DEALER_RECYCLE_RATIO", "0")

    pool = InProcessDealerPool("127.0.0.1", 443, 1000, "pw", connections=4, wait_seconds=0.3)
    try:
        f1, f2 = pool.submit_many(
            [
                ({"login": 8888, "op": "SendOrder"}, {"Login": 8888, "Action": 200}),
                ({"login": 8888, "op": "SendOrder"}, {"Login": 8888, "Action": 200}),
            ]
        )
        blocked.set()
        assert f1.result(timeout=2.0)["code"] == 0
        assert f2.result(timeout=2.0)["code"] == 0
        # Both requests for login 8888 must have landed on the exact same shard
        shards_hit = [api.idx for api in fake_mt5._created_apis if 8888 in api.sent_logins]
        assert len(shards_hit) == 1

        # Timeout path and send-failure path must both release inflight and penalize EWMA
        ft = pool.submit({"login": 7777, "op": "SendOrder"}, {"Login": 7777, "Action": 200})
        ff = pool.submit({"login": 9999, "op": "SendOrder"}, {"Login": 9999, "Action": 200})
        rt = ft.result(timeout=2.0)
        rf = ff.result(timeout=2.0)
        assert rt["unknown"] is True and rt["message"] == "Confirmation outstanding"
        assert rf["unknown"] is True and rf["message"] == "DealerSend failed"
        assert all(s["inflight"] == 0 for s in pool.shard_stats())
        assert pool._login_shard == {}
    finally:
        pool.shutdown()


def test_inprocess_dealer_recycles_isolated_slow_shard_but_not_global_congestion(monkeypatch):
    import sys
    import time
    from dealer_stream import InProcessDealerPool

    fake_mt5 = _make_fake_mt5_module(lambda api, req, sink: (sink.OnDealerAnswer(answer(10009)), True)[1])
    monkeypatch.setitem(sys.modules, "MT5Manager", fake_mt5)
    monkeypatch.setenv("MT5_DEALER_RECYCLE_RATIO", "2.5")
    monkeypatch.setenv("MT5_DEALER_RECYCLE_MIN_MS", "2500")
    monkeypatch.setenv("MT5_DEALER_RECYCLE_COOLDOWN_S", "5")

    pool = InProcessDealerPool("127.0.0.1", 443, 1000, "pw", connections=8, wait_seconds=2.0)
    try:
        # Case 1: Global congestion (>25% shards slow = 4 of 8) -> MUST NOT recycle
        with pool._sched_lock:
            pool._ewma_ms = [5000.0, 5000.0, 5000.0, 5000.0, 800.0, 800.0, 800.0, 800.0]
            pool._shard_samples = [6] * 8
        pool._maybe_schedule_recycle(time.perf_counter())
        time.sleep(0.1)
        assert len(fake_mt5._created_apis) == 8

        # Case 2: Isolated sticky degraded shard (only shard 2 slow) -> MUST recycle cleanly
        old_api2 = pool._apis[2]
        with pool._sched_lock:
            pool._ewma_ms = [800.0, 800.0, 4800.0, 800.0, 800.0, 800.0, 800.0, 800.0]
            pool._shard_samples = [6] * 8
        pool._maybe_schedule_recycle(time.perf_counter())
        deadline = time.monotonic() + 2.0
        while pool._apis[2] is old_api2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert pool._apis[2] is not old_api2
        assert old_api2.disconnected is True
        stats2 = pool.shard_stats()[2]
        assert stats2["draining"] is False
        assert stats2["ewma_ms"] == 800.0
        assert stats2["samples"] == 0
    finally:
        pool.shutdown()


def test_inprocess_dealer_clamps_fast_shard_to_prevent_iw10_overload(monkeypatch):
    import sys
    from dealer_stream import InProcessDealerPool

    fake_mt5 = _make_fake_mt5_module(lambda api, req, sink: (sink.OnDealerAnswer(answer(10009)), True)[1])
    monkeypatch.setitem(sys.modules, "MT5Manager", fake_mt5)
    monkeypatch.setenv("MT5_DEALER_RECYCLE_RATIO", "0")

    pool = InProcessDealerPool("127.0.0.1", 443, 1000, "pw", connections=4, wait_seconds=2.0)
    try:
        # Shard 0 has 10x lower EWMA than median, but clamp (0.65 * med) caps its share to <= ~1.6x average
        with pool._sched_lock:
            pool._ewma_ms = [100.0, 1000.0, 1000.0, 1000.0]
            pool._shard_samples = [10, 10, 10, 10]
        assigned = pool._assign_shards(list(range(2000, 2040)))
        counts = [sum(1 for sh, _ in assigned if sh == i) for i in range(4)]
        assert counts[0] <= 16  # capped well below 30+ that unclamped 10x weight would give
        assert min(counts[1:]) >= 7
        for i, (sh, depth) in enumerate(assigned):
            pool._release_shard(sh, 2000 + i, dealer_ms=1000.0, depth=depth)
        assert all(s["inflight"] == 0 for s in pool.shard_stats())
    finally:
        pool.shutdown()
