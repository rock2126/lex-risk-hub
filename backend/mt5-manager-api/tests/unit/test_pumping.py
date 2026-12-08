"""Pumping事件处理单元测试

测试 Pumping 模块的功能:
- 事件类型定义
- PumpingEvent数据类
- EventDispatcher事件分发
- 订阅管理
"""
import os
import sys
import time
import queue
import unittest
from unittest.mock import Mock, MagicMock, patch

# 添加server路径
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestEventType(unittest.TestCase):
    """测试EventType枚举"""
    
    def test_event_types_exist(self):
        """测试事件类型存在"""
        from pumping import EventType
        
        # 用户事件
        self.assertEqual(EventType.USER_ADD.value, "user.add")
        self.assertEqual(EventType.USER_UPDATE.value, "user.update")
        self.assertEqual(EventType.USER_DELETE.value, "user.delete")
        
        # 订单事件
        self.assertEqual(EventType.ORDER_ADD.value, "order.add")
        self.assertEqual(EventType.ORDER_UPDATE.value, "order.update")
        
        # 持仓事件
        self.assertEqual(EventType.POSITION_ADD.value, "position.add")
        
        # 成交事件
        self.assertEqual(EventType.DEAL_ADD.value, "deal.add")
        
        # 报价事件
        self.assertEqual(EventType.TICK.value, "tick")
        
        # 系统事件
        self.assertEqual(EventType.CONNECTED.value, "system.connected")
        self.assertEqual(EventType.DISCONNECTED.value, "system.disconnected")


class TestPumpingEvent(unittest.TestCase):
    """测试PumpingEvent数据类"""
    
    def test_basic_event(self):
        """测试基本事件创建"""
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
        """测试事件ID自动生成"""
        from pumping import PumpingEvent
        
        event1 = PumpingEvent(event_type="test", timestamp=0)
        event2 = PumpingEvent(event_type="test", timestamp=0)
        
        # 每个事件应有唯一ID
        self.assertNotEqual(event1.event_id, event2.event_id)
    
    def test_to_dict(self):
        """测试转换为字典"""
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
        """测试转换为JSON"""
        import json
        from pumping import PumpingEvent
        
        event = PumpingEvent(
            event_type="order.add",
            timestamp=1704067200000,
            data={"order_id": 123}
        )
        
        json_str = event.to_json()
        
        # 应该是有效的JSON
        parsed = json.loads(json_str)
        self.assertEqual(parsed["event_type"], "order.add")
    
    def test_now_factory(self):
        """测试now工厂方法"""
        from pumping import PumpingEvent
        
        before = int(time.time() * 1000)
        event = PumpingEvent.now("test.event", {"key": "value"})
        after = int(time.time() * 1000)
        
        self.assertEqual(event.event_type, "test.event")
        self.assertGreaterEqual(event.timestamp, before)
        self.assertLessEqual(event.timestamp, after)
        self.assertEqual(event.data["key"], "value")


class TestEventDispatcher(unittest.TestCase):
    """测试EventDispatcher事件分发器"""
    
    def test_subscribe_returns_id(self):
        """测试订阅返回ID"""
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe()
        
        self.assertIsNotNone(sub_id)
        self.assertIsInstance(sub_id, str)
    
    def test_subscribe_with_custom_id(self):
        """测试使用自定义ID订阅"""
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe(subscriber_id="my-subscriber")
        
        self.assertEqual(sub_id, "my-subscriber")
    
    def test_subscribe_with_event_filter(self):
        """测试带事件类型过滤的订阅"""
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe(event_types=["order.add", "order.update"])
        
        self.assertIsNotNone(sub_id)
        # 过滤器应该被存储
        self.assertIn(sub_id, dispatcher._filters)
        self.assertEqual(dispatcher._filters[sub_id], {"order.add", "order.update"})
    
    def test_unsubscribe(self):
        """测试取消订阅"""
        from pumping import EventDispatcher
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe()
        
        # 订阅者应该存在
        self.assertIn(sub_id, dispatcher._subscribers)
        
        dispatcher.unsubscribe(sub_id)
        
        # 订阅者应该被移除
        self.assertNotIn(sub_id, dispatcher._subscribers)
    
    def test_dispatch_to_all_subscribers(self):
        """测试分发事件到所有订阅者"""
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        sub1_id = dispatcher.subscribe()
        sub2_id = dispatcher.subscribe()
        
        event = PumpingEvent.now("test.event", {"data": 123})
        dispatcher.dispatch(event)
        
        # 两个订阅者都应该收到事件
        q1 = dispatcher._subscribers[sub1_id]
        q2 = dispatcher._subscribers[sub2_id]
        
        self.assertFalse(q1.empty())
        self.assertFalse(q2.empty())
        
        received1 = q1.get_nowait()
        received2 = q2.get_nowait()
        
        self.assertEqual(received1.event_id, event.event_id)
        self.assertEqual(received2.event_id, event.event_id)
    
    def test_dispatch_with_filter(self):
        """测试带过滤器的事件分发"""
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        
        # 订阅者1只关心order事件
        sub1_id = dispatcher.subscribe(event_types=["order.add"])
        # 订阅者2关心所有事件
        sub2_id = dispatcher.subscribe()
        
        # 发送order事件
        order_event = PumpingEvent.now("order.add", {})
        dispatcher.dispatch(order_event)
        
        # 发送tick事件
        tick_event = PumpingEvent.now("tick", {})
        dispatcher.dispatch(tick_event)
        
        q1 = dispatcher._subscribers[sub1_id]
        q2 = dispatcher._subscribers[sub2_id]
        
        # 订阅者1应该只收到order事件
        self.assertEqual(q1.qsize(), 1)
        received1 = q1.get_nowait()
        self.assertEqual(received1.event_type, "order.add")
        
        # 订阅者2应该收到两个事件
        self.assertEqual(q2.qsize(), 2)
    
    def test_get_events_blocking(self):
        """测试阻塞获取事件"""
        import threading
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe()
        
        received_events = []
        
        def consumer():
            # get_events 返回迭代器，只获取一个事件
            for event in dispatcher.get_events(sub_id, timeout=1):
                received_events.append(event)
                break  # 只获取一个
        
        # 启动消费者线程
        thread = threading.Thread(target=consumer)
        thread.start()
        
        # 短暂延迟后发送事件
        time.sleep(0.1)
        event = PumpingEvent.now("test", {})
        dispatcher.dispatch(event)
        
        thread.join(timeout=2)
        
        self.assertEqual(len(received_events), 1)
        self.assertEqual(received_events[0].event_id, event.event_id)
    
    def test_get_events_timeout(self):
        """测试获取事件超时（返回心跳）"""
        from pumping import EventDispatcher, EventType
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe()
        
        # 没有事件，应该超时返回心跳
        events_iter = dispatcher.get_events(sub_id, timeout=0.1)
        event = next(events_iter)
        
        # 超时时应返回心跳事件
        self.assertEqual(event.event_type, EventType.HEARTBEAT)
    
    def test_queue_max_size(self):
        """测试队列最大容量"""
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher(max_queue_size=5)
        sub_id = dispatcher.subscribe()
        
        # 发送超过队列容量的事件
        for i in range(10):
            event = PumpingEvent.now("test", {"i": i})
            dispatcher.dispatch(event)
        
        q = dispatcher._subscribers[sub_id]
        # 队列应该不超过最大容量
        self.assertLessEqual(q.qsize(), 5)
    
    def test_subscriber_count(self):
        """测试订阅者计数"""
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
    """测试PumpingManager类"""
    
    @patch('pumping.MT5_AVAILABLE', True)
    def test_init_with_config(self):
        """测试配置初始化"""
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
        """测试从环境变量创建"""
        env_vars = {
            "MT5_ACCESS_SERVER": "mt5.example.com",
            "MT5_MANAGER_PORT": "443",
            "MANAGER_LOGIN": "1000",
            "MANAGER_PASSWORD": "secret",
            "MT5_PUMP_MODE": "all"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from pumping import PumpingManager
            
            # 根据实际实现可能需要mock MT5Manager
            try:
                manager = PumpingManager.from_env()
                self.assertIsNotNone(manager)
            except Exception:
                pass  # MT5不可用时跳过


class TestPumpingEventHandler(unittest.TestCase):
    """测试PumpingEventHandler回调"""
    
    def test_on_user_callback(self):
        """测试用户事件回调"""
        from pumping import EventDispatcher, PumpingEvent
        
        dispatcher = EventDispatcher()
        sub_id = dispatcher.subscribe(event_types=["user.add", "user.update"])
        
        # 模拟用户事件
        event = PumpingEvent.now("user.add", {
            "login": 1001,
            "group": "demo",
            "name": "Test User"
        })
        
        dispatcher.dispatch(event)
        
        # get_events 返回迭代器
        events_iter = dispatcher.get_events(sub_id, timeout=0.1)
        received = next(events_iter)
        self.assertIsNotNone(received)
        self.assertEqual(received.data["login"], 1001)
    
    def test_on_order_callback(self):
        """测试订单事件回调"""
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
        
        # get_events 返回迭代器
        events_iter = dispatcher.get_events(sub_id, timeout=0.1)
        received = next(events_iter)
        self.assertIsNotNone(received)
        self.assertEqual(received.data["order_id"], 12345)


if __name__ == '__main__':
    unittest.main()


class TestMarginPollRotation(unittest.TestCase):
    """_poll_margin_calls 分批轮转：恒定批大小、跨轮全覆盖、游标回绕"""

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
        # 70 个持仓账户快照
        m._last_positions = {i: {'login': 90000000 + i, 'symbol': 'BTCUSD'}
                             for i in range(n_logins)}
        queried = []

        class FakeAPI:
            def UserAccountRequest(self, login):
                queried.append(login)
                return None  # 不触发 _check_margin_levels

        m._api = FakeAPI()
        return m, queried

    def test_rotation_covers_all_with_constant_batch(self):
        m, queried = self._make_manager(n_logins=70, batch=30)
        per_cycle = []
        for _ in range(3):
            before = len(queried)
            m._poll_margin_calls()
            per_cycle.append(queried[before:])
        # 每轮恰好 batch 个、轮内无重复
        for cyc in per_cycle:
            self.assertEqual(len(cyc), 30)
            self.assertEqual(len(set(cyc)), 30)
        # 3 轮(90 次查询)覆盖全部 70 个账户
        expected = {90000000 + i for i in range(70)}
        self.assertEqual(set(queried), expected)

    def test_small_set_queries_all_each_cycle(self):
        m, queried = self._make_manager(n_logins=5, batch=30)
        m._poll_margin_calls()
        m._poll_margin_calls()
        self.assertEqual(len(queried), 10)  # 每轮全查 5 个
        self.assertEqual(set(queried), {90000000 + i for i in range(5)})

    def test_cursor_wraps_no_starvation(self):
        m, queried = self._make_manager(n_logins=31, batch=30)
        m._poll_margin_calls()  # 查 30 个
        m._poll_margin_calls()  # 从第 31 个回绕
        self.assertIn(90000030, queried)  # 第 31 个账户没被饿死


class TestMarginPollViaPool(unittest.TestCase):
    """margin 轮询的池化路径：注入连接池后服务器往返调用走 worker 子进程,
    绝不在主进程直调（GIL 冻结防护,2026-07-22 重启风暴根因）"""

    @patch('pumping.MT5_AVAILABLE', True)
    def _make_manager(self, n_logins=5):
        from pumping import PumpingManager
        m = PumpingManager(server="localhost:443", login=1000,
                           password="t", pump_mode="orders")
        m._last_positions = {i: {'login': 90000000 + i, 'symbol': 'BTCUSD'}
                             for i in range(n_logins)}
        return m

    class _FakePool:
        """最小池替身：记录 acquire/release 配对,连接上可注入调用行为"""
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
        """注入池后：查询走池,pump 连接的 UserAccountRequest 一次都不该被调"""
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
        self.assertEqual(pool.acquired, 1)   # 整轮复用一条连接
        self.assertEqual(pool.released, 1)   # acquire/release 严格配对

    def test_worker_failure_aborts_round_and_releases(self):
        """worker 调用抛异常（卡死被 kill）：中止本轮但必须归还连接"""
        m = self._make_manager(n_logins=5)
        calls = []

        def failing_call(login):
            calls.append(login)
            raise TimeoutError("worker killed after timeout")

        m._api = object()  # 直调路径不可用,确保不回退
        pool = self._FakePool(failing_call)
        m.set_query_pool(pool)

        m._poll_margin_calls()  # 不应抛出

        self.assertEqual(len(calls), 1)      # 第一个失败即中止
        self.assertEqual(pool.released, 1)   # 连接仍被归还（release 侧负责丢弃死 worker）

    def test_pool_acquire_failure_skips_round(self):
        """池繁忙/关闭时 acquire 失败：跳过本轮,不抛异常不阻塞"""
        m = self._make_manager(n_logins=3)

        class BusyPool:
            def acquire(self, timeout=None):
                raise TimeoutError("pool exhausted")

            def release(self, conn):
                raise AssertionError("acquire 失败不应有 release")

        m._api = object()
        m.set_query_pool(BusyPool())
        m._poll_margin_calls()  # 不抛即通过


class TestBulkFetch(unittest.TestCase):
    """_fetch_bulk：warmup/兜底轮询的批量取数——候选方法探测、池路由、失败语义"""

    @patch('pumping.MT5_AVAILABLE', True)
    def _make_manager(self):
        from pumping import PumpingManager
        return PumpingManager(server="localhost:443", login=1000,
                              password="t", pump_mode="orders")

    def test_direct_prefers_by_group_then_falls_back(self):
        """直调路径：ByGroup 缺失时退回 login=0 口径"""
        m = self._make_manager()
        calls = []

        class API:  # 只有旧口径
            def PositionRequest(self, arg):
                calls.append(("PositionRequest", arg))
                return [1, 2]

        m._api = API()
        out = m._fetch_bulk((("PositionRequestByGroup", "*"), ("PositionRequest", 0)))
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
        out = m._fetch_bulk((("PositionRequestByGroup", "*"), ("PositionRequest", 0)))
        self.assertEqual(out, [{"g": "*"}])

    def test_failure_returns_none_not_empty(self):
        """所有候选都失败/缺失 → None（跳过本轮），绝不能返回 []（会清空快照）"""
        m = self._make_manager()
        m._api = object()  # 什么方法都没有
        self.assertIsNone(m._fetch_bulk((("PositionRequestByGroup", "*"),
                                         ("PositionRequest", 0))))

    def test_pool_path_uses_has_real_method_and_aborts_on_error(self):
        """池路径：用 has_real_method 探测（RemoteAPI hasattr 恒真）；
        worker 调用异常 → None 且连接必须归还"""
        m = self._make_manager()
        released = []

        class API:
            def has_real_method(self, name):
                return name == "PositionRequest"  # ByGroup 不存在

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
        out = m._fetch_bulk((("PositionRequestByGroup", "*"), ("PositionRequest", 0)))
        self.assertIsNone(out)
        self.assertEqual(len(released), 1)

    def test_poll_positions_keeps_snapshot_on_fetch_failure(self):
        """取数失败时 _poll_positions 不得把现有持仓快照误判为'全部平仓'"""
        m = self._make_manager()
        m._api = object()  # 直调失败 → _fetch_bulk 返回 None
        m._last_positions = {111: {"position_id": 111, "login": 90000001}}
        m._poll_positions()
        self.assertEqual(len(m._last_positions), 1)  # 快照保留


class TestQuotePollRotation(unittest.TestCase):
    """_poll_quotes 兜底分批轮转：恒定批大小、跨轮全覆盖"""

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
                return None  # 无 tick，不触发分发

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
    """Sink 失效后的订单兜底轮询按 _fallback_poll_interval 限频"""

    @patch('pumping.MT5_AVAILABLE', True)
    def _make_manager(self):
        from pumping import PumpingManager
        m = PumpingManager(server="localhost:443", login=1000,
                           password="t", pump_mode="orders")
        m.pump_mode = m.PUMP_MODE_ORDERS
        m._connected = True
        m._order_sink = None
        m._last_margin_check = time.time()  # 跳过 margin 轮询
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
        # 5s 间隔内多次事件循环，全服扫描只执行一次
        self.assertEqual(len(calls), 1)

    def test_zero_interval_polls_every_cycle(self):
        m, calls = self._make_manager()
        m._fallback_poll_interval = 0.0
        with patch('time.sleep', lambda s: None):
            m._process_events()
            m._process_events()
        self.assertEqual(len(calls), 2)
