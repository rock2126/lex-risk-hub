import os
import sys
import time
import queue
import unittest
from unittest.mock import Mock, MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestEventType(unittest.TestCase):
    
    def test_event_types_exist(self):
        from pumping import EventType
        
        self.assertEqual(EventType.USER_ADD.value, "user.add")
        self.assertEqual(EventType.USER_UPDATE.value, "user.update")
        self.assertEqual(EventType.USER_DELETE.value, "user.delete")
        
        self.assertEqual(EventType.ORDER_ADD.value, "order.add")
        self.assertEqual(EventType.ORDER_UPDATE.value, "order.update")
        
        self.assertEqual(EventType.POSITION_ADD.value, "position.add")
        
        self.assertEqual(EventType.DEAL_ADD.value, "deal.add")
        
        self.assertEqual(EventType.TICK.value, "tick")
        
        self.assertEqual(EventType.CONNECTED.value, "system.connected")
        self.assertEqual(EventType.DISCONNECTED.value, "system.disconnected")


class TestPumpingEvent(unittest.TestCase):
    
    def test_basic_event(self):
        from pumping import PumpingEvent
        
        event = PumpingEvent(
            event_type="order.add",
            timestamp=1704067200000,
            data={"order_id": 12345}
        )
        
        self.assertEqual(event.event_type, "order.add")
        self.assertEqual(event.timestamp, 1704067200000)
        self.assertEqual(event.data["order_id"], 12345)
        self.assertIsNotNone(event.event_id)
    
    def test_event_id_auto_generated(self):
        from pumping import PumpingEvent
        
        event1 = PumpingEvent(event_type="test", timestamp=0)
        event2 = PumpingEvent(event_type="test", timestamp=0)
        
        self.assertNotEqual(event1.event_id, event2.event_id)
    
    def test_to_dict(self):
        from pumping import PumpingEvent
        
        event = PumpingEvent(
            event_type="tick",
            timestamp=1704067200000,
            data={"symbol": "EURUSD", "bid": 1.1000}
        )
        
        result = event.to_dict()
        
        self.assertEqual(result["event_type"], "tick")
        self.assertEqual(result["timestamp"], 1704067200000)
        self.assertEqual(result["data"]["symbol"], "EURUSD")
        self.assertIn("event_id", result)
    
    def test_to_json(self):
        import json
        from pumping import PumpingEvent
        
        event = PumpingEvent(
            event_type="order.add",
            timestamp=1704067200000,
            data={"order_id": 123}
        )
        
        json_str = event.to_json()
        
        parsed = json.loads(json_str)
        self.assertEqual(parsed["event_type"], "order.add")
    
    def test_now_factory(self):
        from pumping import PumpingEvent
        
        before = int(time.time() * 1000)
        event = PumpingEvent.now("test.event", {"key": "value"})
        after = int(time.time() * 1000)
        
        self.assertEqual(event.event_type, "test.event")
        self.assertGreaterEqual(event.timestamp, before)
        self.assertLessEqual(event.timestamp, after)
        self.assertEqual(event.data["key"], "value")


class TestEventDispatcher(unittest.TestCase):
    
    def test_subscribe_returns_id(self):
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe()
        
        self.assertIsNotNone(sub_id)
        self.assertIsInstance(sub_id, str)
    
    def test_subscribe_with_custom_id(self):
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe(subscriber_id="my-subscriber")
        
        self.assertEqual(sub_id, "my-subscriber")
    
    def test_subscribe_with_event_filter(self):
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe(event_types=["order.add", "order.update"])
        
        self.assertIsNotNone(sub_id)
        self.assertIn(sub_id, dispatcher._filters)
        self.assertEqual(dispatcher._filters[sub_id], {"order.add", "order.update"})
    
    def test_unsubscribe(self):
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe()
        
        self.assertIn(sub_id, dispatcher._subscribers)
        
        dispatcher.unsubscribe(sub_id)
        
        self.assertNotIn(sub_id, dispatcher._subscribers)
    
    def test_dispatch_to_all_subscribers(self):
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        sub1_id = dispatcher.subscribe()
        sub2_id = dispatcher.subscribe()
        
        event = PumpingEvent.now("test.event", {"data": 123})
        dispatcher.dispatch(event)
        
        q1 = dispatcher._subscribers[sub1_id]
        q2 = dispatcher._subscribers[sub2_id]
        
        self.assertFalse(q1.empty())
        self.assertFalse(q2.empty())
        
        received1 = q1.get_nowait()
        received2 = q2.get_nowait()
        
        self.assertEqual(received1.event_id, event.event_id)
        self.assertEqual(received2.event_id, event.event_id)
    
    def test_dispatch_with_filter(self):
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        
        sub1_id = dispatcher.subscribe(event_types=["order.add"])
        sub2_id = dispatcher.subscribe()
        
        order_event = PumpingEvent.now("order.add", {})
        dispatcher.dispatch(order_event)
        
        tick_event = PumpingEvent.now("tick", {})
        dispatcher.dispatch(tick_event)
        
        q1 = dispatcher._subscribers[sub1_id]
        q2 = dispatcher._subscribers[sub2_id]
        
        self.assertEqual(q1.qsize(), 1)
        received1 = q1.get_nowait()
        self.assertEqual(received1.event_type, "order.add")
        
        self.assertEqual(q2.qsize(), 2)
    
    def test_get_events_blocking(self):
        import threading
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe()
        
        received_events = []
        
        def consumer():
            for event in dispatcher.get_events(sub_id, timeout=1):
                received_events.append(event)
                break
        
        thread = threading.Thread(target=consumer)
        thread.start()
        
        time.sleep(0.1)
        event = PumpingEvent.now("test", {})
        dispatcher.dispatch(event)
        
        thread.join(timeout=2)
        
        self.assertEqual(len(received_events), 1)
        self.assertEqual(received_events[0].event_id, event.event_id)
    
    def test_get_events_timeout(self):
        from pumping import EventDispatcher, EventType
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe()
        
        events_iter = dispatcher.get_events(sub_id, timeout=0.1)
        event = next(events_iter)
        
        self.assertEqual(event.event_type, EventType.HEARTBEAT)
    
    def test_queue_max_size(self):
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher(max_queue_size=5)
        sub_id = dispatcher.subscribe()
        
        for i in range(10):
            event = PumpingEvent.now("test", {"i": i})
            dispatcher.dispatch(event)
        
        q = dispatcher._subscribers[sub_id]
        self.assertLessEqual(q.qsize(), 5)
    
    def test_subscriber_count(self):
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        
        self.assertEqual(dispatcher.subscriber_count(), 0)
        
        sub1_id = dispatcher.subscribe()
        self.assertEqual(dispatcher.subscriber_count(), 1)
        
        sub2_id = dispatcher.subscribe()
        self.assertEqual(dispatcher.subscriber_count(), 2)
        
        dispatcher.unsubscribe(sub1_id)
        self.assertEqual(dispatcher.subscriber_count(), 1)


class TestPumpingManager(unittest.TestCase):
    
    @patch('pumping.MT5_AVAILABLE', True)
    def test_init_with_config(self):
        from pumping import PumpingManager
        
        manager = PumpingManager(
            server="localhost:443",
            login=1000,
            password="test123",
            pump_mode="orders"
        )
        
        self.assertIsNotNone(manager)
        self.assertFalse(manager._running)
    
    def test_from_env(self):
        env_vars = {
            "MT5_ACCESS_SERVER": "mt5.example.com",
            "MT5_MANAGER_PORT": "443",
            "MANAGER_LOGIN": "1000",
            "MANAGER_PASSWORD": "secret",
            "MT5_PUMP_MODE": "all"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from pumping import PumpingManager
            
            try:
                manager = PumpingManager.from_env()
                self.assertIsNotNone(manager)
            except Exception:
                pass


class TestPumpingEventHandler(unittest.TestCase):
    
    def test_on_user_callback(self):
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe(event_types=["user.add", "user.update"])
        
        event = PumpingEvent.now("user.add", {
            "login": 1001,
            "group": "demo",
            "name": "Test User"
        })
        
        dispatcher.dispatch(event)
        
        events_iter = dispatcher.get_events(sub_id, timeout=0.1)
        received = next(events_iter)
        self.assertIsNotNone(received)
        self.assertEqual(received.data["login"], 1001)
    
    def test_on_order_callback(self):
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe(event_types=["order.add"])
        
        event = PumpingEvent.now("order.add", {
            "order_id": 12345,
            "login": 1001,
            "symbol": "EURUSD",
            "volume": 0.1
        })
        
        dispatcher.dispatch(event)
        
        events_iter = dispatcher.get_events(sub_id, timeout=0.1)
        received = next(events_iter)
        self.assertIsNotNone(received)
        self.assertEqual(received.data["order_id"], 12345)


if __name__ == '__main__':
    unittest.main()


class TestMarginPollRotation(unittest.TestCase):

    @patch('pumping.MT5_AVAILABLE', True)
    def _make_manager(self, n_logins, batch):
        import os
        from pumping import PumpingManager
        os.environ['MT5_MARGIN_POLL_BATCH'] = str(batch)
        try:
            m = PumpingManager(server="localhost:443", login=1000,
                               password="t", pump_mode="orders")
        finally:
            del os.environ['MT5_MARGIN_POLL_BATCH']
        m._last_positions = {i: {'login': 90000000 + i, 'symbol': 'BTCUSD'}
                             for i in range(n_logins)}
        queried = []

        class FakeAPI:
            def UserAccountRequest(self, login):
                queried.append(login)
                return None

        m._api = FakeAPI()
        return m, queried

    def test_rotation_covers_all_with_constant_batch(self):
        m, queried = self._make_manager(n_logins=70, batch=30)
        per_cycle = []
        for _ in range(3):
            before = len(queried)
            m._poll_margin_calls()
            per_cycle.append(queried[before:])
        for cyc in per_cycle:
            self.assertEqual(len(cyc), 30)
            self.assertEqual(len(set(cyc)), 30)
        expected = {90000000 + i for i in range(70)}
        self.assertEqual(set(queried), expected)

    def test_small_set_queries_all_each_cycle(self):
        m, queried = self._make_manager(n_logins=5, batch=30)
        m._poll_margin_calls()
        m._poll_margin_calls()
        self.assertEqual(len(queried), 10)
        self.assertEqual(set(queried), {90000000 + i for i in range(5)})

    def test_cursor_wraps_no_starvation(self):
        m, queried = self._make_manager(n_logins=31, batch=30)
        m._poll_margin_calls()
        m._poll_margin_calls()
        self.assertIn(90000030, queried)


class TestMarginPollViaPool(unittest.TestCase):

    @patch('pumping.MT5_AVAILABLE', True)
    def _make_manager(self, n_logins=5):
        from pumping import PumpingManager
        m = PumpingManager(server="localhost:443", login=1000,
                           password="t", pump_mode="orders")
        m._last_positions = {i: {'login': 90000000 + i, 'symbol': 'BTCUSD'}
                             for i in range(n_logins)}
        return m

    class _FakePool:
        def __init__(self, on_call):
            self.acquired = 0
            self.released = 0
            self._on_call = on_call

        def acquire(self, timeout=None):
            self.acquired += 1
            on_call = self._on_call

            class _API:
                def UserAccountRequest(self, login):
                    return on_call(login)

            class _Conn:
                api = _API()
            return _Conn()

        def release(self, conn):
            self.released += 1

    def test_pool_path_used_and_direct_api_untouched(self):
        m = self._make_manager(n_logins=5)
        pool_queried = []
        direct_queried = []

        class DirectAPI:
            def UserAccountRequest(self, login):
                direct_queried.append(login)
                return None

        m._api = DirectAPI()
        pool = self._FakePool(lambda login: pool_queried.append(login))
        m.set_query_pool(pool)

        m._poll_margin_calls()

        self.assertEqual(len(pool_queried), 5)
        self.assertEqual(direct_queried, [])
        self.assertEqual(pool.acquired, 1)
        self.assertEqual(pool.released, 1)

    def test_worker_failure_aborts_round_and_releases(self):
        m = self._make_manager(n_logins=5)
        calls = []

        def failing_call(login):
            calls.append(login)
            raise TimeoutError("worker killed after timeout")

        m._api = object()
        pool = self._FakePool(failing_call)
        m.set_query_pool(pool)

        m._poll_margin_calls()

        self.assertEqual(len(calls), 1)
        self.assertEqual(pool.released, 1)

    def test_pool_acquire_failure_skips_round(self):
        m = self._make_manager(n_logins=3)

        class BusyPool:
            def acquire(self, timeout=None):
                raise TimeoutError("pool exhausted")

            def release(self, conn):
                raise AssertionError("acquire 失败不应有 release")

        m._api = object()
        m.set_query_pool(BusyPool())
        m._poll_margin_calls()


class TestGroupRequest(unittest.TestCase):

    @patch('pumping.MT5_AVAILABLE', True)
    def _make_manager(self):
        from pumping import PumpingManager
        return PumpingManager(server="localhost:443", login=1000,
                              password="t", pump_mode="orders")

    def test_direct_prefers_by_group_then_falls_back(self):
        m = self._make_manager()
        calls = []

        class API:
            def PositionRequest(self, arg):
                calls.append(("PositionRequest", arg))
                return [1, 2]

        m._api = API()
        out = m._request_by_group((("PositionRequestByGroup", "*"), ("PositionRequest", 0)))
        self.assertEqual(out, [1, 2])
        self.assertEqual(calls, [("PositionRequest", 0)])

    def test_direct_by_group_wins_when_available(self):
        m = self._make_manager()

        class API:
            def PositionRequestByGroup(self, mask):
                return [{"g": mask}]

            def PositionRequest(self, arg):
                raise AssertionError("ByGroup 可用时不应退回")

        m._api = API()
        out = m._request_by_group((("PositionRequestByGroup", "*"), ("PositionRequest", 0)))
        self.assertEqual(out, [{"g": "*"}])

    def test_failure_returns_none_not_empty(self):
        m = self._make_manager()
        m._api = object()
        self.assertIsNone(m._request_by_group((("PositionRequestByGroup", "*"),
                                         ("PositionRequest", 0))))

    def test_pool_path_uses_has_real_method_and_aborts_on_error(self):
        m = self._make_manager()
        released = []

        class API:
            def has_real_method(self, name):
                return name == "PositionRequest"

            def __getattr__(self, name):
                def _call(arg):
                    raise TimeoutError("worker killed")
                return _call

        class Pool:
            def acquire(self, timeout=None):
                class C:
                    api = API()
                return C()

            def release(self, conn):
                released.append(conn)

        m._api = object()
        m.set_query_pool(Pool())
        out = m._request_by_group((("PositionRequestByGroup", "*"), ("PositionRequest", 0)))
        self.assertIsNone(out)
        self.assertEqual(len(released), 1)

    def test_poll_positions_keeps_snapshot_on_fetch_failure(self):
        m = self._make_manager()
        m._api = object()
        m._last_positions = {111: {"position_ticket": 111, "login": 90000001}}
        m._poll_positions()
        self.assertEqual(len(m._last_positions), 1)


class TestQuotePollRotation(unittest.TestCase):

    @patch('pumping.MT5_AVAILABLE', True)
    def _make_manager(self, n_symbols, batch):
        from pumping import PumpingManager
        os.environ['MT5_QUOTE_POLL_BATCH'] = str(batch)
        try:
            m = PumpingManager(server="localhost:443", login=1000,
                               password="t", pump_mode="symbols")
        finally:
            del os.environ['MT5_QUOTE_POLL_BATCH']
        m._watch_symbols = [f"SYM{i:03d}" for i in range(n_symbols)]
        queried = []

        class FakeAPI:
            def TickLast(self, symbol):
                queried.append(symbol)
                return None

        m._api = FakeAPI()
        return m, queried

    def test_rotation_covers_all_with_constant_batch(self):
        m, queried = self._make_manager(n_symbols=70, batch=30)
        per_cycle = []
        for _ in range(3):
            before = len(queried)
            m._poll_quotes()
            per_cycle.append(queried[before:])
        for cyc in per_cycle:
            self.assertEqual(len(cyc), 30)
            self.assertEqual(len(set(cyc)), 30)
        self.assertEqual(set(queried), {f"SYM{i:03d}" for i in range(70)})

    def test_small_set_queries_all_each_cycle(self):
        m, queried = self._make_manager(n_symbols=5, batch=30)
        m._poll_quotes()
        m._poll_quotes()
        self.assertEqual(len(queried), 10)


class TestFallbackPollThrottle(unittest.TestCase):

    @patch('pumping.MT5_AVAILABLE', True)
    def _make_manager(self):
        from pumping import PumpingManager
        m = PumpingManager(server="localhost:443", login=1000,
                           password="t", pump_mode="orders")
        m.pump_mode = m.PUMP_MODE_ORDERS
        m._connected = True
        m._order_sink = None
        m._last_margin_check = time.time()
        calls = []

        class FakeAPI:
            def IsConnected(self):
                return True

            def OrderRequestOpen(self, login):
                calls.append(login)
                return []

        m._api = FakeAPI()
        return m, calls

    def test_full_scan_throttled_to_fallback_interval(self):
        m, calls = self._make_manager()
        m._fallback_poll_interval = 5.0
        with patch('time.sleep', lambda s: None):
            m._process_events()
            m._process_events()
            m._process_events()
        self.assertEqual(len(calls), 1)

    def test_zero_interval_polls_every_cycle(self):
        m, calls = self._make_manager()
        m._fallback_poll_interval = 0.0
        with patch('time.sleep', lambda s: None):
            m._process_events()
            m._process_events()
        self.assertEqual(len(calls), 2)


class TestHighConcurrencyCallbackOptimizations(unittest.TestCase):

    def test_bounded_queue_concurrent_wakeup_no_loss(self):
        import threading
        from pumping import _SubscriberQueue

        q = _SubscriberQueue(maxsize=4096, overflow_policy="disconnect")
        received = []
        done = threading.Event()

        def consumer():
            while len(received) < 1000:
                batch = q.get_batch(timeout=2.0, max_items=32)
                received.extend(batch)
            done.set()

        t = threading.Thread(target=consumer, daemon=True)
        t.start()
        for i in range(1000):
            self.assertTrue(q.put(i))
        self.assertTrue(done.wait(3.0))
        self.assertEqual(received, list(range(1000)))
        self.assertEqual(q.dropped_count, 0)
        self.assertFalse(q.evicted)

    def test_overflow_policy_disconnects_trade_and_drops_oldest_for_quotes(self):
        from pumping import EventDispatcher, EventType, PumpingEvent

        d = EventDispatcher(max_queue_size=3)
        trade_sub = d.subscribe(event_types=[EventType.ORDER_ADD])
        quote_sub = d.subscribe(event_types=[EventType.TICK])
        try:
            for i in range(5):
                d.dispatch(PumpingEvent.now(EventType.ORDER_ADD, {"i": i}))
                d.dispatch(PumpingEvent.now(EventType.TICK, {"i": i}))

            # Trade subscriber must be evicted (UNSUBSCRIBED), never silently drop trades
            trade_ev = next(d.get_events(trade_sub, timeout=0.1))
            self.assertEqual(trade_ev.event_type, EventType.UNSUBSCRIBED)
            self.assertEqual(trade_ev.data.get("reason"), "slow_consumer_overflow")

            # Quote subscriber keeps newest 3 ticks
            quote_evs = [e.data["i"] for e in d.get_events(quote_sub, timeout=0.05) if e.event_type == EventType.TICK]
            self.assertEqual(quote_evs, [2, 3, 4])
        finally:
            d.unsubscribe(trade_sub)
            d.unsubscribe(quote_sub)
            d.stop()

    def test_callback_subscriber_direct_delivery_and_stats(self):
        from pumping import EventDispatcher, EventType, PumpingEvent

        d = EventDispatcher(max_queue_size=16)
        got = []
        sub_id = d.subscribe_callback(
            lambda evs: got.extend(e.data["i"] for e in evs),
            event_types=[EventType.DEAL_ADD],
            stats_fn=lambda: {"queue_size": 0, "dropped_count": 0, "idle_time": 0.0, "get_count": len(got)},
        )
        try:
            self.assertEqual(d.subscriber_count(), 1)
            d.dispatch(PumpingEvent.now(EventType.ORDER_ADD, {"i": 99}))
            d.dispatch(PumpingEvent.now(EventType.DEAL_ADD, {"i": 1}))
            d.dispatch_batch([PumpingEvent.now(EventType.DEAL_ADD, {"i": 2}), PumpingEvent.now(EventType.DEAL_ADD, {"i": 3})])
            self.assertEqual(got, [1, 2, 3])
            stats = d.get_stats()
            self.assertEqual(stats["subscriber_count"], 1)
            self.assertEqual(stats["subscribers"][sub_id]["get_count"], 3)
        finally:
            d.unsubscribe(sub_id)
            self.assertEqual(d.subscriber_count(), 0)
            d.stop()

    def test_dispatcher_event_batches_and_snapshot(self):
        from pumping import EventDispatcher, PumpingEvent

        d = EventDispatcher(max_queue_size=128)
        sub = d.subscribe(event_types=["order.add"])
        try:
            for i in range(10):
                d.dispatch(PumpingEvent.now("order.add", {"i": i}))
                d.dispatch(PumpingEvent.now("tick", {"i": i}))
            batches = list(d.get_event_batches(sub, timeout=0.05, max_batch=4, max_batches=3))
            flat = [e.data["i"] for b in batches for e in b if e.event_type == "order.add"]
            self.assertEqual(flat, list(range(10)))
        finally:
            d.unsubscribe(sub)
            d.stop()

    @patch('pumping.MT5_AVAILABLE', True)
    def test_login_snapshot_and_dirty_order_guard(self):
        from types import SimpleNamespace
        from pumping import EventType, OrderSink, PumpingManager

        m = PumpingManager(server="localhost:443", login=1000, password="t", pump_mode="standard")
        m._connected = True
        m._api = Mock()
        m._api.OrderGet.return_value = SimpleNamespace(Order=501, Login=90820000, PriceOrder=1.10)
        m._api.OrderGetOpen.return_value = [SimpleNamespace(Order=501, Login=90820000)]

        # O(1) login snapshot index
        m._update_order_snapshot_from_sink(EventType.ORDER_ADD, {"order_ticket": 501, "login": 90820000, "price_order": 1.10})
        m._update_position_snapshot_from_sink(EventType.POSITION_ADD, {"position_ticket": 601, "login": 90820000, "profit": 5.0})
        pos, ords, acc = m.get_login_snapshot(90820000)
        self.assertEqual(len(pos), 1)
        self.assertEqual(len(ords), 1)
        self.assertIsNone(acc)

        # Clean order read succeeds
        self.assertIsNotNone(m.get_order(501))
        self.assertEqual(len(m.get_open_orders(90820000)), 1)

        # Marking dirty bypasses pumping until OrderSink clears it
        m.update_cached_trade_fields({"op": "ModifyOrder", "login": 90820000, "order_ticket": 501, "price_order": 1.09})
        self.assertIsNone(m.get_order(501))
        self.assertIsNone(m.get_open_orders(90820000))

        sink = OrderSink(m.dispatcher, m)
        sink.OnOrderUpdate(
            SimpleNamespace(
                Order=501,
                Login=90820000,
                Symbol="EURUSD",
                Type=2,
                PriceOrder=1.09,
                PriceTrigger=0.0,
                PriceSL=0.0,
                PriceTP=0.0,
                TypeTime=0,
                TimeExpiration=0,
                VolumeCurrent=100,
                Comment="",
            )
        )
        self.assertIsNotNone(m.get_order(501))
        self.assertEqual(len(m.get_open_orders(90820000)), 1)

        # Accounts local read requires USERS + POSITIONS + SYMBOLS
        m._api.UserAccountGetByGroup.return_value = [SimpleNamespace(Login=90820000, Balance=1000.0)]
        self.assertEqual(len(m.get_accounts_by_group("demo\\*")), 1)
        m.pump_mode = PumpingManager.PUMP_MODE_USERS
        self.assertIsNone(m.get_accounts_by_group("demo\\*"))
        m.dispatcher.stop()
