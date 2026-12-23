# -*- coding: utf-8 -*-
import pytest
import time
import json
import threading
from unittest.mock import Mock, patch

pytestmark = [
    pytest.mark.integration
]


class TestRedisMQIntegration:
    
    @pytest.fixture
    def redis_client(self):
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
        
        thread = threading.Thread(target=subscriber)
        thread.daemon = True
        thread.start()
        
        time.sleep(0.5)
        
        redis_client.publish('test:channel', 'message1')
        redis_client.publish('test:channel', 'message2')
        redis_client.publish('test:channel', 'message3')
        
        thread.join(timeout=5)
        
        assert len(received_messages) == 3
        assert 'message1' in received_messages
    
    def test_list_queue(self, redis_client):
        queue_key = 'test:queue'
        
        redis_client.lpush(queue_key, json.dumps({'id': 1, 'data': 'message1'}))
        redis_client.lpush(queue_key, json.dumps({'id': 2, 'data': 'message2'}))
        redis_client.lpush(queue_key, json.dumps({'id': 3, 'data': 'message3'}))
        
        messages = []
        while True:
            msg = redis_client.rpop(queue_key)
            if msg is None:
                break
            messages.append(json.loads(msg))
        
        assert len(messages) == 3
        assert messages[0]['id'] == 1
    
    def test_stream_queue(self, redis_client):
        stream_key = 'test:stream'
        
        redis_client.xadd(stream_key, {'event': 'order', 'data': 'order_data_1'})
        redis_client.xadd(stream_key, {'event': 'trade', 'data': 'trade_data_1'})
        redis_client.xadd(stream_key, {'event': 'position', 'data': 'position_data_1'})
        
        messages = redis_client.xread({stream_key: '0'}, count=10)
        
        assert len(messages) > 0
        stream_name, entries = messages[0]
        assert len(entries) == 3


class TestRedisMQPublisherIntegration:
    
    @pytest.fixture
    def publisher(self):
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
        import redis
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        subscriber = redis.Redis(host=redis_host, port=redis_port, db=15)
        pubsub = subscriber.pubsub()
        pubsub.subscribe('mt5:events')
        
        time.sleep(0.5)
        
        publisher.publish('mt5:events', {'type': 'order', 'login': 12345})
        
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
    
    @pytest.fixture
    def mq_manager(self):
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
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
        assert mq_manager is not None
        assert mq_manager.publisher is not None
    
    def test_manager_publish(self, mq_manager):
        import redis
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        subscriber = redis.Redis(host=redis_host, port=redis_port, db=15)
        pubsub = subscriber.pubsub()
        pubsub.subscribe('mt5:test_topic')
        time.sleep(0.5)
        
        mq_manager.publish('test_topic', {'test': 'data', 'value': 123})
        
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
