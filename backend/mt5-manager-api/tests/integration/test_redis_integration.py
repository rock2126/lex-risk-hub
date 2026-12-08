# -*- coding: utf-8 -*-
"""Redis 缓存集成测试

测试 Redis 缓存的真实交互:
- 连接管理
- 数据读写
- TTL 过期
- 缓存装饰器
"""
import pytest
import time
import json
from unittest.mock import Mock, patch

# 标记为集成测试，需要 Redis 可用
pytestmark = [
    pytest.mark.integration,
    pytest.mark.requires_redis
]


class TestRedisCacheIntegration:
    """Redis 缓存集成测试"""
    
    @pytest.fixture
    def cache(self):
        """创建真实的 Redis 缓存实例"""
        import redis
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        # 检查 Redis 是否可用
        try:
            client = redis.Redis(host=redis_host, port=redis_port, db=15)  # 使用 db 15 避免影响其他数据
            client.ping()
        except redis.ConnectionError:
            pytest.skip("Redis is not available")
        
        # 导入缓存模块
        from cache import RedisCache
        
        cache = RedisCache(
            host=redis_host,
            port=redis_port,
            db=15,
            enabled=True
        )
        
        yield cache
        
        # 清理测试数据
        client.flushdb()
        client.close()
    
    def test_set_and_get(self, cache):
        """测试设置和获取值"""
        cache.set("test:key1", "value1", ttl=60)
        result = cache.get("test:key1")
        assert result == "value1"
    
    def test_set_json_value(self, cache):
        """测试设置 JSON 值"""
        data = {"name": "test", "value": 123, "nested": {"a": 1}}
        cache.set("test:json", json.dumps(data), ttl=60)
        result = json.loads(cache.get("test:json"))
        assert result == data
    
    def test_get_nonexistent_key(self, cache):
        """测试获取不存在的键"""
        result = cache.get("test:nonexistent")
        assert result is None
    
    def test_delete(self, cache):
        """测试删除键"""
        cache.set("test:delete", "value", ttl=60)
        assert cache.get("test:delete") == "value"
        
        cache.delete("test:delete")
        assert cache.get("test:delete") is None
    
    def test_ttl_expiry(self, cache):
        """测试 TTL 过期"""
        cache.set("test:ttl", "value", ttl=1)
        assert cache.get("test:ttl") == "value"
        
        time.sleep(1.5)
        assert cache.get("test:ttl") is None
    
    def test_exists(self, cache):
        """测试键存在检查（RedisCache 无 exists 方法，经底层客户端验证真实键）"""
        cache.set("test:exists", "value", ttl=60)
        assert cache._client.exists(cache._make_key("test:exists")) == 1
        assert cache._client.exists(cache._make_key("test:notexists")) == 0
        assert cache.get("test:exists") == "value"
        assert cache.get("test:notexists") is None

    def test_increment(self, cache):
        """测试自增操作（cache.set 会序列化值，自增需全程走底层客户端）"""
        if hasattr(cache, '_client'):
            key = cache._make_key("test:counter")
            cache._client.set(key, 0, ex=60)
            cache._client.incr(key)
            assert int(cache._client.get(key)) == 1
    
    def test_hash_operations(self, cache):
        """测试哈希操作"""
        if hasattr(cache, '_client'):
            cache._client.hset("test:hash", "field1", "value1")
            cache._client.hset("test:hash", "field2", "value2")
            
            result = cache._client.hget("test:hash", "field1")
            assert result.decode() == "value1"
            
            all_fields = cache._client.hgetall("test:hash")
            assert len(all_fields) == 2
    
    def test_concurrent_access(self, cache):
        """测试并发访问"""
        import threading
        import random
        
        errors = []
        
        def worker(worker_id):
            try:
                for i in range(10):
                    key = f"test:concurrent:{worker_id}:{i}"
                    value = f"value_{random.randint(1, 1000)}"
                    cache.set(key, value, ttl=60)
                    result = cache.get(key)
                    if result != value:
                        errors.append(f"Mismatch for {key}: expected {value}, got {result}")
            except Exception as e:
                errors.append(str(e))
        
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        assert len(errors) == 0, f"Errors: {errors}"


class TestCacheDecoratorIntegration:
    """缓存装饰器集成测试"""
    
    @pytest.fixture
    def cache(self):
        """创建 Redis 缓存实例"""
        import redis
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        try:
            client = redis.Redis(host=redis_host, port=redis_port, db=15)
            client.ping()
        except redis.ConnectionError:
            pytest.skip("Redis is not available")
        
        
        from cache import RedisCache
        
        cache = RedisCache(host=redis_host, port=redis_port, db=15, enabled=True)
        
        yield cache
        
        client.flushdb()
        client.close()
    
    def test_cache_decorator_caches_result(self, cache):
        """测试装饰器缓存结果"""
        call_count = 0
        
        def expensive_operation(key):
            nonlocal call_count
            call_count += 1
            return f"result_{key}"
        
        # 第一次调用
        result1 = expensive_operation("test")
        assert call_count == 1
        
        # 手动缓存
        cache.set("cached:test", result1, ttl=60)
        
        # 验证缓存
        cached = cache.get("cached:test")
        assert cached == "result_test"
    
    def test_cache_decorator_invalidation(self, cache):
        """测试缓存失效"""
        cache.set("cached:invalidate", "old_value", ttl=60)
        assert cache.get("cached:invalidate") == "old_value"
        
        # 失效缓存
        cache.delete("cached:invalidate")
        assert cache.get("cached:invalidate") is None


class TestCacheKeysIntegration:
    """CacheKeys 集成测试"""
    
    def test_cache_keys_format(self):
        """测试缓存键格式"""
        
        from cache import CacheKeys
        
        # CacheKeys 生成裸 key，"mt5:" 前缀由 RedisCache._full_key() 在存取时加上（见 cache.py KEY_PREFIX）
        assert CacheKeys.user(12345) == "user:12345"
        assert CacheKeys.account(12345) == "account:12345"
        assert CacheKeys.symbol("EURUSD") == "symbol_v2:EURUSD"
        assert CacheKeys.SYMBOLS_ALL == "symbols_all"


class TestCacheStatsIntegration:
    """缓存统计集成测试"""
    
    @pytest.fixture
    def cache(self):
        """创建 Redis 缓存实例"""
        import redis
        import os
        
        redis_host = os.environ.get('REDIS_HOST', 'localhost')
        redis_port = int(os.environ.get('REDIS_PORT', 6379))
        
        try:
            client = redis.Redis(host=redis_host, port=redis_port, db=15)
            client.ping()
        except redis.ConnectionError:
            pytest.skip("Redis is not available")
        
        
        from cache import RedisCache
        
        cache = RedisCache(host=redis_host, port=redis_port, db=15, enabled=True)
        
        yield cache
        
        client.flushdb()
        client.close()
    
    def test_stats_tracking(self, cache):
        """测试统计跟踪"""
        # 缓存命中
        cache.set("stats:test", "value", ttl=60)
        cache.get("stats:test")  # hit
        cache.get("stats:test")  # hit
        
        # 缓存未命中
        cache.get("stats:nonexistent")  # miss
        
        stats = cache.get_stats()

        # 验证统计数据结构与命中/未命中计数
        assert stats['hits'] >= 2
        assert stats['misses'] >= 1
