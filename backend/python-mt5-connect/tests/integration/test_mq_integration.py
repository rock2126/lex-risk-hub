# -*- coding: utf-8 -*-
"""MQ (消息队列) 集成测试

测试消息队列的真实交互:
- Redis Pub/Sub
- RabbitMQ (如果可用)
- Kafka (如果可用)
"""
import pytest
import time
import json
import threading
from unittest.mock import Mock, patch

# 标记为集成测试
pytestmark = [
    pytest.mark.integration
]


class TestRedisMQIntegration:
    """Redis 消息队列集成测试"""
    
    @pytest.fixture
    def redis_client(self):
        """创建 Redis 客户端"""
        import redis
        import os
        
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
    
    def test_pubsub_publish_subscribe(self, redis_client):
        """测试发布订阅"""
        received_messages = []
        
        def subscriber():
            pubsub = redis_client.pubsub()
            pubsub.subscribe('test:channel')
            
            for message in pubsub.listen():
                if message['type'] == 'message':
                    received_messages.append(message['data'].decode())
                    if len(received_messages) >= 3:
                        break
            
            pubsub.close()
        
        # 启动订阅者线程
        thread = threading.Thread(target=subscriber)
        thread.daemon = True
        thread.start()
        
        # 等待订阅者就绪
        time.sleep(0.5)
        
        # 发布消息
        redis_client.publish('test:channel', 'message1')
        redis_client.publish('test:channel', 'message2')
        redis_client.publish('test:channel', 'message3')
        
        # 等待消息接收
        thread.join(timeout=5)
        
        assert len(received_messages) == 3
        assert 'message1' in received_messages
    
    def test_list_queue(self, redis_client):
        """测试列表作为队列"""
        queue_key = 'test:queue'
        
        # 生产者添加消息
        redis_client.lpush(queue_key, json.dumps({'id': 1, 'data': 'message1'}))
        redis_client.lpush(queue_key, json.dumps({'id': 2, 'data': 'message2'}))
        redis_client.lpush(queue_key, json.dumps({'id': 3, 'data': 'message3'}))
        
        # 消费者读取消息
        messages = []
        while True:
            msg = redis_client.rpop(queue_key)
            if msg is None:
                break
            messages.append(json.loads(msg))
        
        assert len(messages) == 3
        assert messages[0]['id'] == 1  # FIFO 顺序
    
    def test_stream_queue(self, redis_client):
        """测试 Stream 作为消息队列"""
        stream_key = 'test:stream'
        
        # 添加消息到 Stream
        redis_client.xadd(stream_key, {'event': 'order', 'data': 'order_data_1'})
        redis_client.xadd(stream_key, {'event': 'trade', 'data': 'trade_data_1'})
        redis_client.xadd(stream_key, {'event': 'position', 'data': 'position_data_1'})
        
        # 读取 Stream
        messages = redis_client.xread({stream_key: '0'}, count=10)
        
        assert len(messages) > 0
        stream_name, entries = messages[0]
        assert len(entries) == 3


class TestRedisMQPublisherIntegration:
    """RedisMQPublisher 集成测试"""
    
    @pytest.fixture
    def publisher(self):
        """创建 RedisMQPublisher 实例"""
        import redis
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        try:
            client = redis.Redis(host=redis_host, port=redis_port, db=15)
            client.ping()
        except redis.ConnectionError:
            pytest.skip("Redis is not available")
        
        from mq_manager import RedisMQPublisher
        
        publisher = RedisMQPublisher(redis_client=client)
        
        yield publisher
        
        client.flushdb()
        client.close()
    
    def test_publish_message(self, publisher):
        """测试发布消息"""
        import redis
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        # 创建订阅者
        subscriber = redis.Redis(host=redis_host, port=redis_port, db=15)
        pubsub = subscriber.pubsub()
        pubsub.subscribe('mt5:events')
        
        # 等待订阅就绪
        time.sleep(0.5)
        
        # 发布消息
        publisher.publish('mt5:events', {'type': 'order', 'login': 12345})
        
        # 读取消息
        for _ in range(10):
            message = pubsub.get_message(timeout=1)
            if message and message['type'] == 'message':
                data = json.loads(message['data'])
                assert data['type'] == 'order'
                assert data['login'] == 12345
                break
        
        pubsub.close()
        subscriber.close()


class TestMQManagerIntegration:
    """MQManager 集成测试"""
    
    @pytest.fixture
    def mq_manager(self):
        """创建 MQManager 实例"""
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        # 检查 Redis 可用性
        import redis
        try:
            client = redis.Redis(host=redis_host, port=redis_port, db=15)
            client.ping()
        except redis.ConnectionError:
            pytest.skip("Redis is not available")
        
        from mq_manager import MQManager, MQType
        
        manager = MQManager(mq_type=MQType.REDIS, redis_client=client)
        
        yield manager
        
        client.flushdb()
        client.close()
    
    def test_manager_initialization(self, mq_manager):
        """测试管理器初始化"""
        assert mq_manager is not None
        assert mq_manager.publisher is not None
    
    def test_manager_publish(self, mq_manager):
        """测试通过管理器发布消息并验证消息到达"""
        import redis
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        # 创建订阅者验证消息
        subscriber = redis.Redis(host=redis_host, port=redis_port, db=15)
        pubsub = subscriber.pubsub()
        pubsub.subscribe('mt5:test_topic')
        time.sleep(0.5)  # 等待订阅就绪
        
        # 发布消息
        mq_manager.publish('test_topic', {'test': 'data', 'value': 123})
        
        # 验证消息到达
        received = False
        for _ in range(10):
            message = pubsub.get_message(timeout=1)
            if message and message['type'] == 'message':
                data = json.loads(message['data'])
                assert data['data']['test'] == 'data'
                assert data['data']['value'] == 123
                received = True
                break
        
        pubsub.close()
        subscriber.close()
        assert received, "Message was not received"
