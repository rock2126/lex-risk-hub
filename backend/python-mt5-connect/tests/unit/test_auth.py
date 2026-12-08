"""认证拦截器单元测试

测试 AuthInterceptor 类的功能:
- 公开/私有方法识别
- ApiKey + HMAC签名验证
- JWT Token验证
- 内部服务Token验证
- 认证上下文创建
"""
import os
import sys
import time
import hmac
import hashlib
import unittest
from unittest.mock import Mock, MagicMock, patch
from dataclasses import dataclass

# 添加server路径
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestAuthContext(unittest.TestCase):
    """测试AuthContext数据类"""
    
    def test_default_values(self):
        """测试默认值"""
        from auth import AuthContext
        ctx = AuthContext()
        
        self.assertFalse(ctx.authenticated)
        self.assertEqual(ctx.auth_method, "")
        self.assertIsNone(ctx.user_id)
        self.assertIsNone(ctx.login)
        self.assertEqual(ctx.permissions, [])
        self.assertEqual(ctx.metadata, {})
    
    def test_authenticated_context(self):
        """测试认证成功的上下文"""
        from auth import AuthContext
        ctx = AuthContext(
            authenticated=True,
            auth_method="apikey",
            login=1001,
            permissions=["read", "trade"]
        )
        
        self.assertTrue(ctx.authenticated)
        self.assertEqual(ctx.auth_method, "apikey")
        self.assertEqual(ctx.login, 1001)
        self.assertIn("read", ctx.permissions)


class TestApiKeyStore(unittest.TestCase):
    """测试ApiKeyStore类"""
    
    def test_add_and_get_key(self):
        """测试添加和获取ApiKey"""
        from auth import ApiKeyStore
        store = ApiKeyStore()
        
        store.add_key(
            access_key="test_access_key",
            secret_key="test_secret_key",
            login=1001,
            permissions=["read", "trade"]
        )
        
        key_info = store.get_key("test_access_key")
        
        self.assertIsNotNone(key_info)
        self.assertEqual(key_info["secret_key"], "test_secret_key")
        self.assertEqual(key_info["login"], 1001)
        self.assertIn("read", key_info["permissions"])
    
    def test_get_nonexistent_key(self):
        """测试获取不存在的Key"""
        from auth import ApiKeyStore
        store = ApiKeyStore()
        
        result = store.get_key("nonexistent")
        
        self.assertIsNone(result)
    
    def test_load_from_env(self):
        """测试从环境变量加载"""
        from auth import ApiKeyStore
        store = ApiKeyStore()
        
        env_vars = {
            "AUTH_API_KEYS": "access1:secret1:1001,access2:secret2:1002"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            store.load_from_env()
        
        key1 = store.get_key("access1")
        key2 = store.get_key("access2")
        
        self.assertIsNotNone(key1)
        self.assertEqual(key1["login"], 1001)
        self.assertIsNotNone(key2)
        self.assertEqual(key2["login"], 1002)
    
    def test_load_from_env_empty(self):
        """测试空环境变量"""
        from auth import ApiKeyStore
        store = ApiKeyStore()
        
        with patch.dict(os.environ, {"AUTH_API_KEYS": ""}, clear=False):
            store.load_from_env()
        
        # 不应有任何Key
        self.assertIsNone(store.get_key("anything"))


class TestAuthInterceptorInit(unittest.TestCase):
    """测试AuthInterceptor初始化"""
    
    def test_init_disabled(self):
        """测试禁用状态初始化"""
        from auth import AuthInterceptor
        
        interceptor = AuthInterceptor(enabled=False)
        
        self.assertFalse(interceptor.enabled)
    
    def test_init_enabled(self):
        """测试启用状态初始化"""
        from auth import AuthInterceptor
        
        interceptor = AuthInterceptor(
            enabled=True,
            mode="all",
            secret_key="test_secret",
            internal_token="internal_123"
        )
        
        self.assertTrue(interceptor.enabled)
        self.assertEqual(interceptor.mode, "all")
        self.assertEqual(interceptor.secret_key, "test_secret")
    
    def test_init_with_skip_methods(self):
        """测试跳过方法列表"""
        from auth import AuthInterceptor
        
        skip_methods = {"GetAllSymbols", "GetTicks", "HealthCheck"}
        interceptor = AuthInterceptor(
            enabled=True,
            skip_methods=skip_methods
        )
        
        self.assertEqual(interceptor.skip_methods, skip_methods)
    
    def test_from_env(self):
        """测试从环境变量创建"""
        env_vars = {
            "AUTH_ENABLED": "true",
            "AUTH_MODE": "jwt",
            "AUTH_SECRET_KEY": "env_secret",
            "AUTH_SKIP_METHODS": "GetAllSymbols,HealthCheck"
        }
        
        with patch.dict(os.environ, env_vars, clear=False):
            from auth import AuthInterceptor
            interceptor = AuthInterceptor.from_env()
            
            self.assertTrue(interceptor.enabled)
            self.assertEqual(interceptor.mode, "jwt")


class TestAuthInterceptorSkipMethods(unittest.TestCase):
    """测试跳过认证的方法"""
    
    def test_should_skip_auth_for_public_method(self):
        """公开方法应跳过认证（通过intercept_service返回值判断）"""
        from auth import AuthInterceptor
        
        skip_methods = {"/mt5.MT5Manager/GetAllSymbols", "/mt5.MT5Manager/GetTicks"}
        interceptor = AuthInterceptor(enabled=True, skip_methods=skip_methods)
        
        # 验证skip_methods被正确设置
        self.assertIn("/mt5.MT5Manager/GetAllSymbols", interceptor.skip_methods)
        self.assertIn("/mt5.MT5Manager/GetTicks", interceptor.skip_methods)
    
    def test_should_not_skip_auth_for_private_method(self):
        """私有方法不应跳过认证"""
        from auth import AuthInterceptor
        
        skip_methods = {"/mt5.MT5Manager/GetAllSymbols"}
        interceptor = AuthInterceptor(enabled=True, skip_methods=skip_methods)
        
        # 这些方法不在skip_methods中
        self.assertNotIn("/mt5.MT5Manager/Deposit", interceptor.skip_methods)
        self.assertNotIn("/mt5.MT5Manager/SendOrder", interceptor.skip_methods)


class TestApiKeyAuthentication(unittest.TestCase):
    """测试ApiKey认证"""
    
    def setUp(self):
        """设置测试环境"""
        from auth import AuthInterceptor, ApiKeyStore
        
        self.store = ApiKeyStore()
        self.store.add_key(
            access_key="test_access",
            secret_key="test_secret_12345",
            login=1001,
            permissions=["read", "trade"]
        )
        
        self.interceptor = AuthInterceptor(
            enabled=True,
            mode="apikey",
            apikey_store=self.store,
            timestamp_tolerance=300
        )
    
    def test_valid_signature(self):
        """测试有效签名"""
        timestamp = str(int(time.time()))
        access_key = "test_access"
        secret_key = "test_secret_12345"
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        # 生成签名 (method|timestamp)
        message = f"{method_name}|{timestamp}"
        signature = hmac.new(
            secret_key.encode(),
            message.encode(),
            hashlib.sha256
        ).hexdigest()
        
        # 模拟metadata
        metadata = {
            "x-api-key": access_key,
            "x-signature": signature,
            "x-timestamp": timestamp
        }
        
        ctx, err = self.interceptor._verify_apikey(method_name, metadata)
        
        self.assertIsNone(err)
        self.assertIsNotNone(ctx)
        self.assertTrue(ctx.authenticated)
        self.assertEqual(ctx.login, 1001)
    
    def test_invalid_signature(self):
        """测试无效签名"""
        timestamp = str(int(time.time()))
        method_name = "/mt5.MT5Manager/GetUserInfo"
        metadata = {
            "x-api-key": "test_access",
            "x-signature": "invalid_signature",
            "x-timestamp": timestamp
        }
        
        ctx, err = self.interceptor._verify_apikey(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)
        self.assertIn("signature", err.lower())
    
    def test_expired_timestamp(self):
        """测试过期时间戳"""
        # 使用10分钟前的时间戳（超过5分钟容差）
        timestamp = str(int(time.time()) - 600)
        access_key = "test_access"
        secret_key = "test_secret_12345"
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        message = f"{method_name}|{timestamp}"
        signature = hmac.new(
            secret_key.encode(),
            message.encode(),
            hashlib.sha256
        ).hexdigest()
        
        metadata = {
            "x-api-key": access_key,
            "x-signature": signature,
            "x-timestamp": timestamp
        }
        
        ctx, err = self.interceptor._verify_apikey(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)
        self.assertIn("expired", err.lower())
    
    def test_unknown_access_key(self):
        """测试未知的AccessKey"""
        timestamp = str(int(time.time()))
        method_name = "/mt5.MT5Manager/GetUserInfo"
        metadata = {
            "x-api-key": "unknown_key",
            "x-signature": "some_signature",
            "x-timestamp": timestamp
        }
        
        ctx, err = self.interceptor._verify_apikey(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)
        self.assertIn("key", err.lower())


class TestJWTAuthentication(unittest.TestCase):
    """测试JWT认证"""
    
    def setUp(self):
        """设置测试环境"""
        from auth import AuthInterceptor
        
        self.secret_key = "jwt_test_secret_key_12345"
        self.interceptor = AuthInterceptor(
            enabled=True,
            mode="jwt",
            secret_key=self.secret_key
        )
    
    def test_valid_jwt_token(self):
        """测试有效JWT Token"""
        # 需要安装PyJWT才能运行此测试
        try:
            import jwt as jwt_module
        except ImportError:
            self.skipTest("PyJWT not installed")
        
        # 创建一个真实的JWT token
        token = jwt_module.encode(
            {
                "sub": "1001",  # sub 必须是字符串
                "login": 1001,
                "user_id": 100,
                "exp": int(time.time()) + 3600,
                "permissions": ["read", "trade"]
            },
            self.secret_key,
            algorithm="HS256"
        )
        
        metadata = {
            "authorization": f"Bearer {token}"
        }
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = self.interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(err)
        self.assertIsNotNone(ctx)
        self.assertTrue(ctx.authenticated)
        self.assertEqual(ctx.login, 1001)
    
    def test_expired_jwt_token(self):
        """测试过期JWT Token"""
        # 需要安装PyJWT才能运行此测试
        try:
            import jwt as jwt_module
        except ImportError:
            self.skipTest("PyJWT not installed")
        
        # 创建一个过期的JWT token
        token = jwt_module.encode(
            {
                "sub": "1001",  # sub 必须是字符串
                "login": 1001,
                "exp": int(time.time()) - 3600,  # 1小时前过期
                "permissions": ["read", "trade"]
            },
            self.secret_key,
            algorithm="HS256"
        )
        
        metadata = {
            "authorization": f"Bearer {token}"
        }
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = self.interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)
        self.assertIn("expired", err.lower())
    
    def test_missing_authorization_header(self):
        """测试缺少Authorization头"""
        metadata = {}
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = self.interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)
    
    def test_invalid_authorization_format(self):
        """测试无效的Authorization格式"""
        metadata = {
            "authorization": "InvalidFormat token"
        }
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = self.interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)


class TestInternalTokenAuthentication(unittest.TestCase):
    """测试内部服务Token认证"""
    
    def test_valid_internal_token(self):
        """测试有效内部Token"""
        from auth import AuthInterceptor
        
        internal_token = "internal_secret_token_12345"
        interceptor = AuthInterceptor(
            enabled=True,
            mode="internal",
            internal_token=internal_token
        )
        
        metadata = {
            "x-internal-token": internal_token
        }
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(err)
        self.assertIsNotNone(ctx)
        self.assertTrue(ctx.authenticated)
        self.assertEqual(ctx.auth_method, "internal")
    
    def test_invalid_internal_token(self):
        """测试无效内部Token"""
        from auth import AuthInterceptor
        
        interceptor = AuthInterceptor(
            enabled=True,
            mode="internal",
            internal_token="correct_token"
        )
        
        metadata = {
            "x-internal-token": "wrong_token"
        }
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)
        self.assertIn("token", err.lower())
    
    def test_missing_internal_token(self):
        """测试缺少内部Token"""
        from auth import AuthInterceptor
        
        interceptor = AuthInterceptor(
            enabled=True,
            mode="internal",
            internal_token="some_token"
        )
        
        metadata = {}
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)


class TestAuthInterceptorDisabled(unittest.TestCase):
    """测试禁用状态的认证"""
    
    def test_always_pass_when_disabled(self):
        """禁用时应始终通过"""
        from auth import AuthInterceptor
        
        interceptor = AuthInterceptor(enabled=False)
        
        # 创建Mock上下文
        mock_context = MagicMock()
        mock_context.invocation_metadata.return_value = []
        
        # 应该不拦截任何请求
        # 注意：实际测试需要调用intercept_service方法


if __name__ == '__main__':
    unittest.main()
