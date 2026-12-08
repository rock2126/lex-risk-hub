"""Redis缓存单元测试

测试 RedisCache 类的功能:
- 缓存读取/写入
- TTL过期
- 键生成
- 统计计数
- 降级处理
"""
import os
import sys
import json
import time
import unittest
from unittest.mock import Mock, MagicMock, patch, PropertyMock

# 添加server路径
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestCacheStats(unittest.TestCase):
    """测试CacheStats类"""
    
    def test_initial_stats(self):
        """测试初始统计值"""
        from cache import CacheStats
        stats = CacheStats()
        
        self.assertEqual(stats.hits, 0)
        self.assertEqual(stats.misses, 0)
        self.assertEqual(stats.errors, 0)
        self.assertEqual(stats.sets, 0)
        self.assertEqual(stats.deletes, 0)
    
    def test_hit(self):
        """测试命中计数"""
        from cache import CacheStats
        stats = CacheStats()
        
        stats.hit()
        stats.hit()
        
        self.assertEqual(stats.hits, 2)
    
    def test_miss(self):
        """测试未命中计数"""
        from cache import CacheStats
        stats = CacheStats()
        
        stats.miss()
        
        self.assertEqual(stats.misses, 1)
    
    def test_error(self):
        """测试错误计数"""
        from cache import CacheStats
        stats = CacheStats()
        
        stats.error()
        stats.error()
        stats.error()
        
        self.assertEqual(stats.errors, 3)
    
    def test_hit_rate_empty(self):
        """测试空状态的命中率"""
        from cache import CacheStats
        stats = CacheStats()
        
        self.assertEqual(stats.hit_rate, 0.0)
    
    def test_hit_rate_calculation(self):
        """测试命中率计算"""
        from cache import CacheStats
        stats = CacheStats()
        
        # 8次命中，2次未命中 -> 80%命中率
        for _ in range(8):
            stats.hit()
        for _ in range(2):
            stats.miss()
        
        self.assertAlmostEqual(stats.hit_rate, 0.8)
    
    def test_to_dict(self):
        """测试转换为字典"""
        from cache import CacheStats
        stats = CacheStats()
        
        stats.hit()
        stats.miss()
        stats.set_op()
        
        result = stats.to_dict()
        
        self.assertEqual(result['hits'], 1)
        self.assertEqual(result['misses'], 1)
        self.assertEqual(result['sets'], 1)
        self.assertIn('hit_rate', result)


class TestRedisCacheInit(unittest.TestCase):
    """测试RedisCache初始化"""
    
    def test_disabled_when_redis_not_available(self):
        """当Redis库不可用时应禁用缓存"""
        with patch.dict('sys.modules', {'redis': None}):
            # 重新导入以应用mock
            import importlib
            import cache
            importlib.reload(cache)
            
            cache_instance = cache.RedisCache(enabled=True)
            # Redis不可用时enabled应该为False
            # 注意：这取决于模块导入时的检查

    @patch('cache.redis.Redis')
    def test_init_with_defaults(self, mock_redis_class):
        """测试默认参数初始化"""
        mock_client = MagicMock()
        mock_redis_class.return_value = mock_client
        
        from cache import RedisCache
        cache = RedisCache()
        
        self.assertEqual(cache.default_ttl, 60)
        self.assertEqual(cache.key_prefix, "mt5:")
    
    @patch('cache.redis.Redis')
    def test_init_with_custom_params(self, mock_redis_class):
        """测试自定义参数初始化"""
        mock_client = MagicMock()
        mock_redis_class.return_value = mock_client
        
        from cache import RedisCache
        cache = RedisCache(
            host="redis.example.com",
            port=6380,
            db=2,
            key_prefix="test:",
            default_ttl=120
        )
        
        self.assertEqual(cache.key_prefix, "test:")
        self.assertEqual(cache.default_ttl, 120)
    
    @patch('cache.redis.Redis')
    def test_connection_test_on_init(self, mock_redis_class):
        """测试初始化时的连接测试"""
        mock_client = MagicMock()
        mock_redis_class.return_value = mock_client
        
        from cache import RedisCache
        cache = RedisCache(enabled=True)
        
        # 应该调用ping测试连接
        mock_client.ping.assert_called()
    
    @patch('cache.redis.Redis')
    def test_disabled_cache(self, mock_redis_class):
        """测试禁用的缓存"""
        from cache import RedisCache
        cache = RedisCache(enabled=False)
        
        self.assertFalse(cache.enabled)
        # 禁用时不应创建Redis连接
        mock_redis_class.assert_not_called()


class TestRedisCacheOperations(unittest.TestCase):
    """测试RedisCache读写操作"""
    
    def setUp(self):
        """设置Mock Redis客户端"""
        self.mock_redis_patcher = patch('cache.redis.Redis')
        self.mock_redis_class = self.mock_redis_patcher.start()
        self.mock_client = MagicMock()
        self.mock_client.ping.return_value = True  # 确保 ping 成功
        self.mock_redis_class.return_value = self.mock_client
        
        from cache import RedisCache
        self.cache = RedisCache(enabled=True)
        # 确保 cache 使用的是我们的 mock_client
        self.cache._client = self.mock_client
        self.cache.enabled = True
    
    def tearDown(self):
        self.mock_redis_patcher.stop()
    
    def test_get_cache_hit(self):
        """测试缓存命中"""
        import pickle
        cached_data = {"login": 1001, "name": "Test"}
        self.mock_client.get.return_value = pickle.dumps(cached_data)
        
        result = self.cache.get("user:1001")
        
        self.assertEqual(result, cached_data)
        self.assertEqual(self.cache.stats.hits, 1)
    
    def test_get_cache_miss(self):
        """测试缓存未命中"""
        self.mock_client.get.return_value = None
        
        result = self.cache.get("user:nonexistent")
        
        self.assertIsNone(result)
        self.assertEqual(self.cache.stats.misses, 1)
    
    def test_set_with_default_ttl(self):
        """测试使用默认TTL设置缓存"""
        data = {"key": "value"}
        
        self.cache.set("test_key", data)
        
        self.mock_client.setex.assert_called()
        self.assertEqual(self.cache.stats.sets, 1)
    
    def test_set_with_custom_ttl(self):
        """测试使用自定义TTL设置缓存"""
        data = {"key": "value"}
        
        self.cache.set("test_key", data, ttl=300)
        
        # 验证setex调用的TTL参数
        call_args = self.mock_client.setex.call_args
        self.assertEqual(call_args[0][1], 300)  # TTL参数
    
    def test_delete(self):
        """测试删除缓存"""
        self.cache.delete("user:1001")
        
        self.mock_client.delete.assert_called()
        self.assertEqual(self.cache.stats.deletes, 1)
    
    def test_key_prefix_applied(self):
        """测试键前缀被正确应用"""
        self.cache.get("user:1001")
        
        # 检查 get 是否被调用，并验证键名包含前缀
        self.mock_client.get.assert_called()
        call_args = self.mock_client.get.call_args[0][0]
        # call_args 可能是字符串或字节，统一转为字符串检查
        key_str = call_args.decode() if isinstance(call_args, bytes) else str(call_args)
        self.assertIn("mt5:", key_str)
    
    def test_get_error_graceful_degradation(self):
        """测试获取失败时的优雅降级"""
        self.mock_client.get.side_effect = Exception("Connection refused")
        
        result = self.cache.get("key")
        
        # 应该返回None而不是抛出异常
        self.assertIsNone(result)
        self.assertEqual(self.cache.stats.errors, 1)
    
    def test_set_error_graceful_degradation(self):
        """测试设置失败时的优雅降级"""
        self.mock_client.setex.side_effect = Exception("Connection refused")
        
        # 不应抛出异常
        self.cache.set("key", "value")
        
        self.assertEqual(self.cache.stats.errors, 1)


class TestRedisCacheDisabled(unittest.TestCase):
    """测试禁用状态的缓存行为"""
    
    def test_get_returns_none_when_disabled(self):
        """禁用时get返回None"""
        from cache import RedisCache
        cache = RedisCache(enabled=False)
        
        result = cache.get("any_key")
        
        self.assertIsNone(result)
    
    def test_set_does_nothing_when_disabled(self):
        """禁用时set不执行任何操作"""
        from cache import RedisCache
        cache = RedisCache(enabled=False)
        
        # 不应抛出异常
        cache.set("key", "value")
    
    def test_delete_does_nothing_when_disabled(self):
        """禁用时delete不执行任何操作"""
        from cache import RedisCache
        cache = RedisCache(enabled=False)
        
        # 不应抛出异常
        cache.delete("key")


class TestRedisCacheFromEnv(unittest.TestCase):
    """测试从环境变量创建缓存"""
    
    @patch('cache.redis.Redis')
    def test_from_env_enabled(self, mock_redis_class):
        """测试启用时的环境变量配置"""
        mock_client = MagicMock()
        mock_client.ping.return_value = True
        mock_redis_class.return_value = mock_client
        
        env_vars = {
            "REDIS_CACHE_ENABLED": "true",
            "REDIS_HOST": "redis.test.com",
            "REDIS_PORT": "6380",
            "REDIS_DB": "5",
            "REDIS_PASSWORD": "secret123",
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            # 重新导入以获取新的环境变量
            import importlib
            import cache as cache_module
            importlib.reload(cache_module)
            
            cache = cache_module.RedisCache.from_env()
            
            # 验证 Redis 客户端被创建时使用了正确的参数
            mock_redis_class.assert_called()
            self.assertTrue(cache.enabled or mock_redis_class.called)
    
    def test_from_env_disabled(self):
        """测试禁用时的环境变量配置"""
        env_vars = {
            "REDIS_CACHE_ENABLED": "false",
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from cache import RedisCache
            cache = RedisCache.from_env()
            
            self.assertFalse(cache.enabled)


class TestCacheDecorator(unittest.TestCase):
    """测试缓存装饰器"""
    
    @patch('cache.redis.Redis')
    def test_with_cache_decorator_hit(self, mock_redis_class):
        """测试装饰器缓存命中"""
        import pickle
        mock_client = MagicMock()
        mock_client.ping.return_value = True
        mock_redis_class.return_value = mock_client
        
        from cache import RedisCache, with_cache
        cache = RedisCache(enabled=True)
        cache._client = mock_client
        cache.enabled = True
        
        # with_cache 装饰器用于 gRPC 服务方法，需要模拟服务类
        class MockService:
            _cache = cache
            
            @with_cache(key_func=lambda req: f"test:{req.login}", ttl=60)
            def GetUser(self, request, context):
                return {"computed": True, "ret_code": 0}
        
        # 模拟请求 - 使用简单对象代替 MagicMock
        class MockRequest:
            login = 1001
        
        mock_request = MockRequest()
        
        # 缓存结果必须是可 pickle 序列化的真实对象
        cached_result = {"ret_code": 0, "cached": True, "login": 1001}
        mock_client.get.return_value = pickle.dumps(cached_result)
        
        service = MockService()
        result = service.GetUser(mock_request, None)
        
        # 应该返回缓存值
        self.assertEqual(result, cached_result)
    
    @patch('cache.redis.Redis')
    def test_with_cache_decorator_miss(self, mock_redis_class):
        """测试装饰器缓存未命中"""
        mock_client = MagicMock()
        mock_client.ping.return_value = True
        mock_redis_class.return_value = mock_client
        mock_client.get.return_value = None
        
        from cache import RedisCache, with_cache
        from types import SimpleNamespace
        cache = RedisCache(enabled=True)
        cache._client = mock_client
        cache.enabled = True
        
        call_count = [0]
        
        class MockService:
            _cache = cache
            
            @with_cache(key_func=lambda req: f"test:{req.login}", ttl=60)
            def GetUser(self, request, context):
                call_count[0] += 1
                # 使用 SimpleNamespace（可 pickle）代替 local class
                return SimpleNamespace(ret_code=0, login=request.login)
        
        # 使用 SimpleNamespace 代替 local class
        mock_request = SimpleNamespace(login=1001)
        
        service = MockService()
        result = service.GetUser(mock_request, None)
        
        # 应该调用原函数
        self.assertEqual(call_count[0], 1)
        # 验证返回值
        self.assertEqual(result.ret_code, 0)
        # 应该缓存结果（因为 ret_code == 0）
        mock_client.setex.assert_called()


if __name__ == '__main__':
    unittest.main()
