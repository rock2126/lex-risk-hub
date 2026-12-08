# -*- coding: utf-8 -*-
"""端到端消息流集成测试

测试完整的事件流:
- MQ 发布 → Redis → 订阅者接收
- 多主题消息路由
- 消息格式验证
"""
import pytest
import os
import time
import json
import threading
from queue import Queue

# 标记为集成测试
pytestmark = [
    pytest.mark.integration,
    pytest.mark.requires_redis,
    pytest.mark.timeout(60)  # 每个测试最多 60 秒
]


class TestMessageFlowIntegration:
    """端到端消息流集成测试"""
    
    @pytest.fixture
    def redis_client(self):
        """创建 Redis 客户端"""
        import redis
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        try:
            client = redis.Redis(host=redis_host, port=redis_port, db=15)
            client.ping()
        except redis.ConnectionError:
            pytest.skip("Redis is not available")
        
        yield client
        
        client.flushdb()
        client.close()
    
    @pytest.fixture
    def mq_manager(self, redis_client):
        """创建 MQManager"""
        from mq_manager import MQManager, MQType
        
        manager = MQManager(mq_type=MQType.REDIS, redis_client=redis_client)
        return manager
    
    def test_order_event_flow(self, redis_client, mq_manager):
        """测试订单事件流: 发布 → 订阅 → 验证"""
        received_messages = Queue()
        
        # 创建订阅者
        def subscriber():
            pubsub = redis_client.pubsub()
            pubsub.subscribe('mt5:orders')
            
            for message in pubsub.listen():
                if message['type'] == 'message':
                    data = json.loads(message['data'])
                    received_messages.put(data)
                    if received_messages.qsize() >= 2:
                        break
            pubsub.close()
        
        thread = threading.Thread(target=subscriber, daemon=True)
        thread.start()
        time.sleep(0.5)  # 等待订阅就绪
        
        # 发布订单事件
        mq_manager.publish('orders', {
            'type': 'order.add',
            'order_id': 12345,
            'symbol': 'EURUSD',
            'volume': 0.1,
            'price': 1.1000,
        }, user_id=1000)
        
        mq_manager.publish('orders', {
            'type': 'order.update',
            'order_id': 12345,
            'status': 'filled',
        }, user_id=1000)
        
        thread.join(timeout=5)
        
        # 验证消息
        assert received_messages.qsize() >= 2
        
        msg1 = received_messages.get()
        assert msg1['topic'] == 'orders'
        assert msg1['data']['type'] == 'order.add'
        assert msg1['data']['order_id'] == 12345
        assert msg1['user_id'] == 1000
        assert 'timestamp' in msg1
    
    def test_multi_topic_routing(self, redis_client, mq_manager):
        """测试多主题路由"""
        order_messages = Queue()
        quote_messages = Queue()
        
        def order_subscriber():
            pubsub = redis_client.pubsub()
            pubsub.subscribe('mt5:orders')
            for message in pubsub.listen():
                if message['type'] == 'message':
                    order_messages.put(json.loads(message['data']))
                    break
            pubsub.close()
        
        def quote_subscriber():
            pubsub = redis_client.pubsub()
            pubsub.subscribe('mt5:quotes')
            for message in pubsub.listen():
                if message['type'] == 'message':
                    quote_messages.put(json.loads(message['data']))
                    break
            pubsub.close()
        
        # 启动订阅者
        t1 = threading.Thread(target=order_subscriber, daemon=True)
        t2 = threading.Thread(target=quote_subscriber, daemon=True)
        t1.start()
        t2.start()
        time.sleep(0.5)
        
        # 发布到不同主题
        mq_manager.publish('orders', {'event': 'order_created'})
        mq_manager.publish('quotes', {'event': 'quote_update', 'symbol': 'EURUSD'})
        
        t1.join(timeout=3)
        t2.join(timeout=3)
        
        # 验证消息路由正确
        assert order_messages.qsize() == 1
        assert quote_messages.qsize() == 1
        
        order_msg = order_messages.get()
        quote_msg = quote_messages.get()
        
        assert order_msg['data']['event'] == 'order_created'
        assert quote_msg['data']['event'] == 'quote_update'
    
    def test_message_format(self, redis_client, mq_manager):
        """测试消息格式符合规范"""
        received = Queue()
        
        def subscriber():
            pubsub = redis_client.pubsub()
            pubsub.subscribe('mt5:test')
            for message in pubsub.listen():
                if message['type'] == 'message':
                    received.put(json.loads(message['data']))
                    break
            pubsub.close()
        
        thread = threading.Thread(target=subscriber, daemon=True)
        thread.start()
        time.sleep(0.5)
        
        mq_manager.publish('test', {'key': 'value'}, user_id=999)
        
        thread.join(timeout=3)
        
        msg = received.get()
        
        # 验证消息格式
        assert 'topic' in msg, "Message must have 'topic' field"
        assert 'data' in msg, "Message must have 'data' field"
        assert 'timestamp' in msg, "Message must have 'timestamp' field"
        assert 'user_id' in msg, "Message must have 'user_id' field"
        
        assert msg['topic'] == 'test'
        assert msg['data']['key'] == 'value'
        assert msg['user_id'] == 999
        assert isinstance(msg['timestamp'], int)


class TestEventDispatcherMQIntegration:
    """EventDispatcher + MQ 集成测试"""
    
    @pytest.fixture
    def redis_client(self):
        """创建 Redis 客户端"""
        import redis
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        try:
            client = redis.Redis(host=redis_host, port=redis_port, db=15)
            client.ping()
        except redis.ConnectionError:
            pytest.skip("Redis is not available")
        
        yield client
        
        client.flushdb()
        client.close()
    
    def test_event_to_mq_pipeline(self, redis_client):
        """测试事件分发到 MQ 的完整管道"""
        from pumping import EventDispatcher, EventType, PumpingEvent
        from mq_manager import MQManager, MQType
        
        dispatcher = EventDispatcher()
        mq_manager = MQManager(mq_type=MQType.REDIS, redis_client=redis_client)
        
        received_in_mq = Queue()
        
        # 订阅 Redis 消息
        def redis_subscriber():
            pubsub = redis_client.pubsub()
            pubsub.subscribe('mt5:orders')
            for message in pubsub.listen():
                if message['type'] == 'message':
                    received_in_mq.put(json.loads(message['data']))
                    break
            pubsub.close()
        
        thread = threading.Thread(target=redis_subscriber, daemon=True)
        thread.start()
        time.sleep(0.5)
        
        # 订阅 EventDispatcher
        sub_id = dispatcher.subscribe(event_types=[EventType.ORDER_ADD])
        
        # 分发事件
        event = PumpingEvent.now(EventType.ORDER_ADD, {
            'order_id': 99999,
            'symbol': 'GBPUSD',
            'action': 'buy',
        })
        dispatcher.dispatch(event)
        
        # 从 dispatcher 获取事件并转发到 MQ
        events = list(dispatcher.get_events(sub_id, timeout=0.5))
        for e in events:
            if e.event_type != EventType.HEARTBEAT:
                mq_manager.publish('orders', {
                    'type': e.event_type.value,
                    **e.data
                })
        
        thread.join(timeout=3)
        
        # 验证消息到达 MQ
        assert received_in_mq.qsize() == 1
        msg = received_in_mq.get()
        assert msg['data']['type'] == 'order.add'
        assert msg['data']['order_id'] == 99999
