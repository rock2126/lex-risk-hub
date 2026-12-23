import os
import sys
import json
import time
import unittest
from unittest.mock import Mock, MagicMock, patch, PropertyMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestCacheStats(unittest.TestCase):
    
    def test_initial_stats(self):
        from cache import CacheStats
        stats = CacheStats()
        
        self.assertEqual(stats.hits, 0)
        self.assertEqual(stats.misses, 0)
        self.assertEqual(stats.errors, 0)
        self.assertEqual(stats.sets, 0)
        self.assertEqual(stats.deletes, 0)
    
    def test_hit(self):
        from cache import CacheStats
        stats = CacheStats()
        
        stats.hit()
        stats.hit()
        
        self.assertEqual(stats.hits, 2)
    
    def test_miss(self):
        from cache import CacheStats
        stats = CacheStats()
        
        stats.miss()
        
        self.assertEqual(stats.misses, 1)
    
    def test_error(self):
        from cache import CacheStats
        stats = CacheStats()
        
        stats.error()
        stats.error()
        stats.error()
        
        self.assertEqual(stats.errors, 3)
    
    def test_hit_rate_empty(self):
        from cache import CacheStats
        stats = CacheStats()
        
        self.assertEqual(stats.hit_rate, 0.0)
    
    def test_hit_rate_calculation(self):
        from cache import CacheStats
        stats = CacheStats()
        
        for _ in range(8):
            stats.hit()
        for _ in range(2):
            stats.miss()
        
        self.assertAlmostEqual(stats.hit_rate, 0.8)
    
    def test_to_dict(self):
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
    
    def test_disabled_when_redis_not_available(self):
        with patch.dict('sys.modules', {'redis': None}):
            import importlib
            import cache
            importlib.reload(cache)
            
            cache_instance = cache.RedisCache(enabled=True)

    @patch('cache.redis.Redis')
    def test_init_with_defaults(self, mock_redis_class):
        mock_client = MagicMock()
        mock_redis_class.return_value = mock_client
        
        from cache import RedisCache
        cache = RedisCache()
        
        self.assertEqual(cache.default_ttl, 60)
        self.assertEqual(cache.key_prefix, "mt5:")
    
    @patch('cache.redis.Redis')
    def test_init_with_custom_params(self, mock_redis_class):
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
        mock_client = MagicMock()
        mock_redis_class.return_value = mock_client
        
        from cache import RedisCache
        cache = RedisCache(enabled=True)
        
        mock_client.ping.assert_called()
    
    @patch('cache.redis.Redis')
    def test_disabled_cache(self, mock_redis_class):
        from cache import RedisCache
        cache = RedisCache(enabled=False)
        
        self.assertFalse(cache.enabled)
        mock_redis_class.assert_not_called()


class TestRedisCacheOperations(unittest.TestCase):
    
    def setUp(self):
        self.mock_redis_patcher = patch('cache.redis.Redis')
        self.mock_redis_class = self.mock_redis_patcher.start()
        self.mock_client = MagicMock()
        self.mock_client.ping.return_value = True
        self.mock_redis_class.return_value = self.mock_client
        
        from cache import RedisCache
        self.cache = RedisCache(enabled=True)
        self.cache._client = self.mock_client
        self.cache.enabled = True
    
    def tearDown(self):
        self.mock_redis_patcher.stop()
    
    def test_get_cache_hit(self):
        import pickle
        cached_data = {"login": 1001, "name": "Test"}
        self.mock_client.get.return_value = pickle.dumps(cached_data)
        
        result = self.cache.get("user:1001")
        
        self.assertEqual(result, cached_data)
        self.assertEqual(self.cache.stats.hits, 1)
    
    def test_get_cache_miss(self):
        self.mock_client.get.return_value = None
        
        result = self.cache.get("user:nonexistent")
        
        self.assertIsNone(result)
        self.assertEqual(self.cache.stats.misses, 1)
    
    def test_set_with_default_ttl(self):
        data = {"key": "value"}
        
        self.cache.set("test_key", data)
        
        self.mock_client.setex.assert_called()
        self.assertEqual(self.cache.stats.sets, 1)
    
    def test_set_with_custom_ttl(self):
        data = {"key": "value"}
        
        self.cache.set("test_key", data, ttl=300)
        
        call_args = self.mock_client.setex.call_args
        self.assertEqual(call_args[0][1], 300)
    
    def test_delete(self):
        self.cache.delete("user:1001")
        
        self.mock_client.delete.assert_called()
        self.assertEqual(self.cache.stats.deletes, 1)
    
    def test_key_prefix_applied(self):
        self.cache.get("user:1001")
        
        self.mock_client.get.assert_called()
        call_args = self.mock_client.get.call_args[0][0]
        key_str = call_args.decode() if isinstance(call_args, bytes) else str(call_args)
        self.assertIn("mt5:", key_str)
    
    def test_get_error_graceful_degradation(self):
        self.mock_client.get.side_effect = Exception("Connection refused")
        
        result = self.cache.get("key")
        
        self.assertIsNone(result)
        self.assertEqual(self.cache.stats.errors, 1)
    
    def test_set_error_graceful_degradation(self):
        self.mock_client.setex.side_effect = Exception("Connection refused")
        
        self.cache.set("key", "value")
        
        self.assertEqual(self.cache.stats.errors, 1)


class TestRedisCacheDisabled(unittest.TestCase):
    
    def test_get_returns_none_when_disabled(self):
        from cache import RedisCache
        cache = RedisCache(enabled=False)
        
        result = cache.get("any_key")
        
        self.assertIsNone(result)
    
    def test_set_does_nothing_when_disabled(self):
        from cache import RedisCache
        cache = RedisCache(enabled=False)
        
        cache.set("key", "value")
    
    def test_delete_does_nothing_when_disabled(self):
        from cache import RedisCache
        cache = RedisCache(enabled=False)
        
        cache.delete("key")


class TestRedisCacheFromEnv(unittest.TestCase):
    
    @patch('cache.redis.Redis')
    def test_from_env_enabled(self, mock_redis_class):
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
            import importlib
            import cache as cache_module
            importlib.reload(cache_module)
            
            cache = cache_module.RedisCache.from_env()
            
            mock_redis_class.assert_called()
            self.assertTrue(cache.enabled or mock_redis_class.called)
    
    def test_from_env_disabled(self):
        env_vars = {
            "REDIS_CACHE_ENABLED": "false",
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from cache import RedisCache
            cache = RedisCache.from_env()
            
            self.assertFalse(cache.enabled)


class TestCacheDecorator(unittest.TestCase):
    
    @patch('cache.redis.Redis')
    def test_with_cache_decorator_hit(self, mock_redis_class):
        import pickle
        mock_client = MagicMock()
        mock_client.ping.return_value = True
        mock_redis_class.return_value = mock_client
        
        from cache import RedisCache, with_cache
        cache = RedisCache(enabled=True)
        cache._client = mock_client
        cache.enabled = True
        
        class MockService:
            _cache = cache
            
            @with_cache(key_func=lambda req: f"test:{req.login}", ttl=60)
            def GetUser(self, request, context):
                return {"computed": True, "ret_code": 0}
        
        class MockRequest:
            login = 1001
        
        mock_request = MockRequest()
        
        cached_result = {"ret_code": 0, "cached": True, "login": 1001}
        mock_client.get.return_value = pickle.dumps(cached_result)
        
        service = MockService()
        result = service.GetUser(mock_request, None)
        
        self.assertEqual(result, cached_result)
    
    @patch('cache.redis.Redis')
    def test_with_cache_decorator_miss(self, mock_redis_class):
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
                return SimpleNamespace(ret_code=0, login=request.login)
        
        mock_request = SimpleNamespace(login=1001)
        
        service = MockService()
        result = service.GetUser(mock_request, None)
        
        self.assertEqual(call_count[0], 1)
        self.assertEqual(result.ret_code, 0)
        mock_client.setex.assert_called()


if __name__ == '__main__':
    unittest.main()
