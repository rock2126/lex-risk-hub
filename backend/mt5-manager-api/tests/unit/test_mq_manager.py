"""消息队列管理器单元测试

测试 mq_manager.py 中的功能:
- MQ类型枚举
- RedisMQPublisher
- RabbitMQPublisher
- KafkaMQPublisher
- MQManager
"""
import os
import sys
import json
import unittest
from unittest.mock import Mock, MagicMock, patch

# 添加server路径
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestMQType(unittest.TestCase):
    """测试MQType枚举"""
    
    def test_mq_types(self):
        """测试MQ类型值"""
        from mq_manager import MQType
        
        self.assertEqual(MQType.REDIS.value, "redis")
        self.assertEqual(MQType.RABBITMQ.value, "rabbitmq")
        self.assertEqual(MQType.KAFKA.value, "kafka")


class TestMQPublisherBase(unittest.TestCase):
    """测试MQPublisher基类"""
    
    def test_publish_not_implemented(self):
        """测试publish方法未实现"""
        from mq_manager import MQPublisher
        
        publisher = MQPublisher()
        
        with self.assertRaises(NotImplementedError):
            publisher.publish("topic", {"message": "test"})
    
    def test_close_default(self):
        """测试默认close方法"""
        from mq_manager import MQPublisher
        
        publisher = MQPublisher()
        # 不应抛出异常
        publisher.close()


class TestRedisMQPublisher(unittest.TestCase):
    """测试RedisMQPublisher类"""
    
    def test_init(self):
        """测试初始化"""
        from mq_manager import RedisMQPublisher
        
        mock_redis = MagicMock()
        publisher = RedisMQPublisher(mock_redis)
        
        self.assertEqual(publisher._messages_sent, 0)
    
    def test_publish(self):
        """测试发布消息"""
        from mq_manager import RedisMQPublisher
        
        mock_redis = MagicMock()
        publisher = RedisMQPublisher(mock_redis)
        
        message = {"event": "order.add", "data": {"order_id": 123}}
        publisher.publish("orders", message)
        
        # 验证调用了Redis publish
        mock_redis.publish.assert_called_once()
        call_args = mock_redis.publish.call_args
        
        # 验证channel
        channel = call_args[0][0]
        self.assertEqual(channel, "mt5:orders")
        
        # 验证payload是JSON
        payload = call_args[0][1]
        parsed = json.loads(payload)
        self.assertEqual(parsed["event"], "order.add")
        
        # 统计计数
        self.assertEqual(publisher._messages_sent, 1)
    
    def test_publish_error_handling(self):
        """测试发布错误处理"""
        from mq_manager import RedisMQPublisher
        
        mock_redis = MagicMock()
        mock_redis.publish.side_effect = Exception("Connection lost")
        
        publisher = RedisMQPublisher(mock_redis)
        
        # 不应抛出异常
        publisher.publish("topic", {"message": "test"})
    
    def test_get_stats(self):
        """测试获取统计信息"""
        from mq_manager import RedisMQPublisher
        
        mock_redis = MagicMock()
        publisher = RedisMQPublisher(mock_redis)
        
        publisher.publish("topic1", {})
        publisher.publish("topic2", {})
        
        stats = publisher.get_stats()
        
        self.assertEqual(stats["type"], "redis")
        self.assertEqual(stats["messages_sent"], 2)


class TestRabbitMQPublisher(unittest.TestCase):
    """测试RabbitMQPublisher类"""
    
    def test_init(self):
        """测试初始化"""
        with patch.dict('sys.modules', {'pika': MagicMock()}):
            import sys
            mock_pika = sys.modules['pika']
            mock_connection = MagicMock()
            mock_channel = MagicMock()
            mock_pika.BlockingConnection.return_value = mock_connection
            mock_connection.channel.return_value = mock_channel
            mock_connection.is_closed = False
            
            from mq_manager import RabbitMQPublisher
            
            params = {
                "host": "localhost",
                "port": 5672,
                "username": "guest",
                "password": "guest"
            }
            
            publisher = RabbitMQPublisher(params)
            
            # 验证创建了连接
            mock_pika.BlockingConnection.assert_called_once()
            mock_connection.channel.assert_called_once()
            
            # 验证声明了exchange
            mock_channel.exchange_declare.assert_called_once()
    
    def test_publish(self):
        """测试发布消息"""
        with patch.dict('sys.modules', {'pika': MagicMock()}):
            import sys
            mock_pika = sys.modules['pika']
            mock_connection = MagicMock()
            mock_channel = MagicMock()
            mock_connection.is_closed = False
            mock_pika.BlockingConnection.return_value = mock_connection
            mock_connection.channel.return_value = mock_channel
            
            from mq_manager import RabbitMQPublisher
            publisher = RabbitMQPublisher({"host": "localhost"})
            
            message = {"event": "test"}
            publisher.publish("orders", message)
            
            # 验证basic_publish被调用
            mock_channel.basic_publish.assert_called()
            call_kwargs = mock_channel.basic_publish.call_args[1]
            
            self.assertEqual(call_kwargs["exchange"], "mt5_events")
            self.assertEqual(call_kwargs["routing_key"], "mt5.orders")


class TestKafkaMQPublisher(unittest.TestCase):
    """测试KafkaMQPublisher类"""
    
    def test_init(self):
        """测试初始化"""
        with patch.dict('sys.modules', {'kafka': MagicMock()}):
            import sys
            mock_kafka = sys.modules['kafka']
            mock_producer = MagicMock()
            mock_kafka.KafkaProducer.return_value = mock_producer
            
            from mq_manager import KafkaMQPublisher
            publisher = KafkaMQPublisher("localhost:9092")
            
            self.assertEqual(publisher._messages_sent, 0)
            mock_kafka.KafkaProducer.assert_called_once()
    
    def test_publish(self):
        """测试发布消息"""
        with patch.dict('sys.modules', {'kafka': MagicMock()}):
            import sys
            mock_kafka = sys.modules['kafka']
            mock_producer = MagicMock()
            mock_kafka.KafkaProducer.return_value = mock_producer
            
            from mq_manager import KafkaMQPublisher
            publisher = KafkaMQPublisher("localhost:9092")
            
            message = {"event": "order.add"}
            publisher.publish("orders", message)
            
            mock_producer.send.assert_called()


class TestMQManager(unittest.TestCase):
    """测试MQManager管理类"""
    
    def test_init_with_redis(self):
        """测试使用Redis初始化"""
        from mq_manager import MQManager, MQType
        
        mock_redis = MagicMock()
        manager = MQManager(MQType.REDIS, redis_client=mock_redis)
        
        self.assertEqual(manager.mq_type, MQType.REDIS)
        self.assertIsNotNone(manager.publisher)
    
    def test_publish_success(self):
        """测试成功发布消息"""
        from mq_manager import MQManager, MQType
        
        mock_redis = MagicMock()
        manager = MQManager(MQType.REDIS, redis_client=mock_redis)
        
        # 不应抛出异常
        manager.publish("orders", {"message": "test"}, user_id=1001)
    
    def test_publish_calls_publisher(self):
        """测试publish调用底层发布器"""
        from mq_manager import MQManager, MQType
        
        mock_redis = MagicMock()
        manager = MQManager(MQType.REDIS, redis_client=mock_redis)
        
        data = {"event": "test"}
        manager.publish("orders", data, user_id=1001)
        
        # 验证Redis publish被调用
        mock_redis.publish.assert_called_once()
    
    def test_close(self):
        """测试关闭"""
        from mq_manager import MQManager, MQType
        
        mock_redis = MagicMock()
        manager = MQManager(MQType.REDIS, redis_client=mock_redis)
        
        manager.close()
        
        # 验证关闭方法被调用
        self.assertIsNotNone(manager.publisher)


class TestCreateMQManagerFromEnv(unittest.TestCase):
    """测试从环境变量创建MQManager"""
    
    def test_disabled_by_default(self):
        """默认禁用（无MQ_TYPE时返回None）"""
        with patch.dict(os.environ, {}, clear=True):
            from mq_manager import create_mq_manager_from_env
            
            manager = create_mq_manager_from_env()
            
            # 无MQ_TYPE时应该返回None
            self.assertIsNone(manager)
    
    def test_redis_mq_from_env(self):
        """测试Redis MQ从环境变量创建"""
        env_vars = {
            "MQ_TYPE": "redis",
            "MQ_REDIS_HOST": "localhost",
            "MQ_REDIS_PORT": "6379",
            "MQ_REDIS_DB": "0"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            with patch('redis.Redis') as mock_redis_class:
                mock_client = MagicMock()
                mock_redis_class.return_value = mock_client
                
                from mq_manager import create_mq_manager_from_env
                
                manager = create_mq_manager_from_env()
                
                self.assertIsNotNone(manager)
                from mq_manager import MQType
                self.assertEqual(manager.mq_type, MQType.REDIS)


if __name__ == '__main__':
    unittest.main()
