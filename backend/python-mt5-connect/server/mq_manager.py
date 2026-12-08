"""消息队列推送管理器

支持将 MT5 事件发布到消息队列系统:
- Redis Pub/Sub
- RabbitMQ
- Kafka
"""
import logging
import json
import threading
from typing import Dict, Any, Optional
from datetime import datetime
from enum import Enum

logger = logging.getLogger(__name__)


class MQType(Enum):
    """消息队列类型"""
    REDIS = "redis"
    RABBITMQ = "rabbitmq"
    KAFKA = "kafka"


class MQPublisher:
    """消息队列发布器基类"""
    
    def publish(self, topic: str, message: Dict[str, Any]):
        """发布消息到主题"""
        raise NotImplementedError
    
    def close(self):
        """关闭连接"""
        pass


class RedisMQPublisher(MQPublisher):
    """Redis Pub/Sub 发布器"""
    
    def __init__(self, redis_client):
        """初始化 Redis 发布器
        
        Args:
            redis_client: Redis 客户端实例
        """
        self.redis = redis_client
        self._messages_sent = 0
        logger.info("RedisMQPublisher initialized")
    
    def publish(self, topic: str, message: Dict[str, Any]):
        """发布消息到 Redis"""
        try:
            channel = f"mt5:{topic}"
            payload = json.dumps(message)
            self.redis.publish(channel, payload)
            self._messages_sent += 1
            logger.debug("Published to Redis channel '%s': %d bytes", channel, len(payload))
        except Exception as e:
            logger.error("Redis publish error: %s", e, exc_info=True)
    
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "type": "redis",
            "messages_sent": self._messages_sent,
        }


class RabbitMQPublisher(MQPublisher):
    """RabbitMQ 发布器"""
    
    def __init__(self, connection_params: Dict[str, Any]):
        """初始化 RabbitMQ 发布器
        
        Args:
            connection_params: 连接参数 (host, port, username, password, vhost)
        """
        try:
            import pika
            self.pika = pika
            PIKA_AVAILABLE = True
        except ImportError:
            logger.error("pika library not installed. Install with: pip install pika")
            raise RuntimeError("pika library required for RabbitMQ")
        
        self.connection_params = connection_params
        self.connection = None
        self.channel = None
        self._messages_sent = 0
        self._connect()
        logger.info("RabbitMQPublisher initialized")
    
    def _connect(self):
        """建立 RabbitMQ 连接"""
        try:
            credentials = self.pika.PlainCredentials(
                self.connection_params.get("username", "guest"),
                self.connection_params.get("password", "guest"),
            )
            parameters = self.pika.ConnectionParameters(
                host=self.connection_params.get("host", "localhost"),
                port=self.connection_params.get("port", 5672),
                virtual_host=self.connection_params.get("vhost", "/"),
                credentials=credentials,
            )
            self.connection = self.pika.BlockingConnection(parameters)
            self.channel = self.connection.channel()
            
            # 声明 exchange
            self.channel.exchange_declare(
                exchange="mt5_events",
                exchange_type="topic",
                durable=True,
            )
            logger.info("Connected to RabbitMQ")
        except Exception as e:
            logger.error("RabbitMQ connection error: %s", e, exc_info=True)
            raise
    
    def publish(self, topic: str, message: Dict[str, Any]):
        """发布消息到 RabbitMQ"""
        try:
            if not self.channel or self.connection.is_closed:
                self._connect()
            
            routing_key = f"mt5.{topic}"
            payload = json.dumps(message)
            
            self.channel.basic_publish(
                exchange="mt5_events",
                routing_key=routing_key,
                body=payload,
                properties=self.pika.BasicProperties(
                    delivery_mode=2,  # 持久化
                    content_type="application/json",
                    timestamp=int(datetime.now().timestamp()),
                ),
            )
            self._messages_sent += 1
            logger.debug("Published to RabbitMQ routing_key '%s': %d bytes", routing_key, len(payload))
        except Exception as e:
            logger.error("RabbitMQ publish error: %s", e, exc_info=True)
            # 重连尝试
            try:
                self._connect()
            except:
                pass
    
    def close(self):
        """关闭连接"""
        if self.connection and not self.connection.is_closed:
            self.connection.close()
            logger.info("RabbitMQ connection closed")
    
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "type": "rabbitmq",
            "messages_sent": self._messages_sent,
            "connected": self.connection and not self.connection.is_closed,
        }


class KafkaMQPublisher(MQPublisher):
    """Kafka 发布器（支持 SASL + TLS，兼容 AWS MSK）"""
    
    def __init__(self, bootstrap_servers: str,
                 sasl_username: str = "",
                 sasl_password: str = "",
                 sasl_mechanism: str = "SCRAM-SHA-512",
                 tls_enabled: bool = False):
        """初始化 Kafka 发布器
        
        Args:
            bootstrap_servers: Kafka broker 地址 (如 "b-1.xxx.kafka.amazonaws.com:9096")
            sasl_username: SASL 用户名（空则不启用 SASL）
            sasl_password: SASL 密码
            sasl_mechanism: SASL 机制，PLAIN / SCRAM-SHA-256 / SCRAM-SHA-512（默认）
            tls_enabled: 是否启用 TLS（AWS MSK 使用系统根证书池，无需指定证书文件）
        """
        try:
            from kafka import KafkaProducer
        except ImportError:
            logger.error("kafka-python library not installed. Install with: pip install kafka-python")
            raise RuntimeError("kafka-python library required for Kafka")

        producer_kwargs = dict(
            bootstrap_servers=bootstrap_servers,
            value_serializer=lambda v: json.dumps(v).encode('utf-8'),
            acks='all',
            retries=3,
        )

        # TLS（SSL）配置 — AWS MSK 使用系统根证书池，MinVersion TLS 1.2
        if tls_enabled:
            import ssl
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            producer_kwargs['security_protocol'] = 'SASL_SSL' if sasl_username else 'SSL'
            producer_kwargs['ssl_context'] = ssl_ctx
            logger.info("KafkaPublisher: TLS enabled (system root CA, TLSv1.2+)")
        elif sasl_username:
            producer_kwargs['security_protocol'] = 'SASL_PLAINTEXT'

        # SASL 配置
        if sasl_username:
            mechanism = sasl_mechanism.upper().strip()
            if mechanism == "PLAIN":
                producer_kwargs['sasl_mechanism'] = 'PLAIN'
                producer_kwargs['sasl_plain_username'] = sasl_username
                producer_kwargs['sasl_plain_password'] = sasl_password
                logger.info("KafkaPublisher: SASL PLAIN enabled for user=%s", sasl_username)
            elif mechanism == "SCRAM-SHA-256":
                producer_kwargs['sasl_mechanism'] = 'SCRAM-SHA-256'
                producer_kwargs['sasl_plain_username'] = sasl_username
                producer_kwargs['sasl_plain_password'] = sasl_password
                logger.info("KafkaPublisher: SASL SCRAM-SHA-256 enabled for user=%s", sasl_username)
            else:
                # 默认 SCRAM-SHA-512（AWS MSK 标准）
                producer_kwargs['sasl_mechanism'] = 'SCRAM-SHA-512'
                producer_kwargs['sasl_plain_username'] = sasl_username
                producer_kwargs['sasl_plain_password'] = sasl_password
                logger.info("KafkaPublisher: SASL SCRAM-SHA-512 enabled for user=%s", sasl_username)

        self.producer = KafkaProducer(**producer_kwargs)
        self._messages_sent = 0
        logger.info("KafkaPublisher initialized (servers=%s, tls=%s, sasl=%s)",
                    bootstrap_servers, tls_enabled, sasl_mechanism if sasl_username else "disabled")
    
    def publish(self, topic: str, message: Dict[str, Any]):
        """发布消息到 Kafka"""
        try:
            kafka_topic = f"mt5-{topic}"
            future = self.producer.send(kafka_topic, value=message)
            # 等待确认（可选，根据性能需求调整）
            # future.get(timeout=10)
            self._messages_sent += 1
            logger.debug("Published to Kafka topic '%s'", kafka_topic)
        except Exception as e:
            logger.error("Kafka publish error: %s", e, exc_info=True)
    
    def close(self):
        """关闭连接"""
        self.producer.flush()
        self.producer.close()
        logger.info("Kafka producer closed")
    
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "type": "kafka",
            "messages_sent": self._messages_sent,
        }


class MQManager:
    """消息队列管理器
    
    功能:
    - 支持多种 MQ 后端（Redis, RabbitMQ, Kafka）
    - 统一的发布接口
    - 自动故障处理
    """
    
    def __init__(self, mq_type: MQType, **kwargs):
        """初始化 MQ 管理器
        
        Args:
            mq_type: 消息队列类型
            **kwargs: 特定 MQ 的配置参数
        """
        self.mq_type = mq_type
        self.publisher: Optional[MQPublisher] = None
        self._lock = threading.Lock()
        self._start_time = datetime.now()
        
        # 创建发布器
        if mq_type == MQType.REDIS:
            redis_client = kwargs.get("redis_client")
            if not redis_client:
                raise ValueError("redis_client required for Redis MQ")
            self.publisher = RedisMQPublisher(redis_client)
        
        elif mq_type == MQType.RABBITMQ:
            connection_params = kwargs.get("connection_params", {})
            self.publisher = RabbitMQPublisher(connection_params)
        
        elif mq_type == MQType.KAFKA:
            self.publisher = KafkaMQPublisher(
                bootstrap_servers=kwargs.get("bootstrap_servers", "localhost:9092"),
                sasl_username=kwargs.get("sasl_username", ""),
                sasl_password=kwargs.get("sasl_password", ""),
                sasl_mechanism=kwargs.get("sasl_mechanism", "SCRAM-SHA-512"),
                tls_enabled=kwargs.get("tls_enabled", False),
            )
        
        else:
            raise ValueError(f"Unsupported MQ type: {mq_type}")
        
        logger.info("MQManager initialized (type=%s)", mq_type.value)
    
    def publish(self, topic: str, data: Dict[str, Any], user_id: Optional[int] = None):
        """发布消息
        
        Args:
            topic: 主题名称 (orders, quotes, configs 等)
            data: 要发送的数据
            user_id: 可选，用户 ID（包含在消息中）
        """
        with self._lock:
            if not self.publisher:
                logger.warning("MQ publisher not initialized")
                return
            
            message = {
                "topic": topic,
                "data": data,
                "user_id": user_id,
                "timestamp": int(datetime.now().timestamp() * 1000),
            }
            
            try:
                self.publisher.publish(topic, message)
            except Exception as e:
                logger.error("MQ publish error: %s", e, exc_info=True)
    
    def close(self):
        """关闭 MQ 连接"""
        with self._lock:
            if self.publisher:
                self.publisher.close()
                logger.info("MQ publisher closed")
    
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        with self._lock:
            uptime = (datetime.now() - self._start_time).total_seconds()
            stats = {
                "uptime_seconds": uptime,
            }
            if self.publisher:
                stats.update(self.publisher.get_stats())
            return stats


# 从环境变量创建 MQ 管理器的便捷函数
def create_mq_manager_from_env() -> Optional[MQManager]:
    """从环境变量创建 MQ 管理器
    
    环境变量:
    - MQ_TYPE: redis|rabbitmq|kafka
    - MQ_REDIS_HOST, MQ_REDIS_PORT, MQ_REDIS_DB (Redis)
    - MQ_RABBITMQ_HOST, MQ_RABBITMQ_PORT, MQ_RABBITMQ_USER, MQ_RABBITMQ_PASS (RabbitMQ)
    - MQ_KAFKA_SERVERS (Kafka)
    """
    import os
    
    mq_type_str = os.environ.get("MQ_TYPE", "").lower()
    if not mq_type_str:
        logger.info("MQ_TYPE not set, MQ publishing disabled")
        return None
    
    try:
        if mq_type_str == "redis":
            # Redis MQ
            try:
                import redis
            except ImportError:
                logger.error("redis library not installed")
                return None
            
            redis_client = redis.Redis(
                host=os.environ.get("MQ_REDIS_HOST", "localhost"),
                port=int(os.environ.get("MQ_REDIS_PORT", "6379")),
                db=int(os.environ.get("MQ_REDIS_DB", "0")),
                decode_responses=True,
            )
            return MQManager(MQType.REDIS, redis_client=redis_client)
        
        elif mq_type_str == "rabbitmq":
            # RabbitMQ
            connection_params = {
                "host": os.environ.get("MQ_RABBITMQ_HOST", "localhost"),
                "port": int(os.environ.get("MQ_RABBITMQ_PORT", "5672")),
                "username": os.environ.get("MQ_RABBITMQ_USER", "guest"),
                "password": os.environ.get("MQ_RABBITMQ_PASS", "guest"),
                "vhost": os.environ.get("MQ_RABBITMQ_VHOST", "/"),
            }
            return MQManager(MQType.RABBITMQ, connection_params=connection_params)
        
        elif mq_type_str == "kafka":
            # Kafka（支持 SASL + TLS，兼容 AWS MSK）
            bootstrap_servers = os.environ.get("MQ_KAFKA_SERVERS", "localhost:9092")
            sasl_username = os.environ.get("MQ_KAFKA_SASL_USERNAME", "")
            sasl_password = os.environ.get("MQ_KAFKA_SASL_PASSWORD", "")
            sasl_mechanism = os.environ.get("MQ_KAFKA_SASL_MECHANISM", "SCRAM-SHA-512")
            tls_enabled = os.environ.get("MQ_KAFKA_TLS_ENABLED", "false").lower() in ("true", "1", "yes")
            return MQManager(MQType.KAFKA,
                             bootstrap_servers=bootstrap_servers,
                             sasl_username=sasl_username,
                             sasl_password=sasl_password,
                             sasl_mechanism=sasl_mechanism,
                             tls_enabled=tls_enabled)
        
        else:
            logger.error("Unknown MQ_TYPE: %s", mq_type_str)
            return None
    
    except Exception as e:
        logger.error("Failed to create MQ manager: %s", e, exc_info=True)
        return None
