import os
import sys
import time
import hmac
import hashlib
import unittest
from unittest.mock import Mock, MagicMock, patch
from dataclasses import dataclass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))


class TestAuthContext(unittest.TestCase):
    
    def test_default_values(self):
        from auth import AuthContext
        ctx = AuthContext()
        
        self.assertFalse(ctx.authenticated)
        self.assertEqual(ctx.auth_method, "")
        self.assertIsNone(ctx.user_id)
        self.assertIsNone(ctx.login)
        self.assertEqual(ctx.permissions, [])
        self.assertEqual(ctx.metadata, {})
    
    def test_authenticated_context(self):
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
    
    def test_add_and_get_key(self):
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
        from auth import ApiKeyStore
        store = ApiKeyStore()
        
        result = store.get_key("nonexistent")
        
        self.assertIsNone(result)
    
    def test_load_from_env(self):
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
        from auth import ApiKeyStore
        store = ApiKeyStore()
        
        with patch.dict(os.environ, {"AUTH_API_KEYS": ""}, clear=False):
            store.load_from_env()
        
        self.assertIsNone(store.get_key("anything"))


class TestAuthInterceptorInit(unittest.TestCase):
    
    def test_init_disabled(self):
        from auth import AuthInterceptor
        
        interceptor = AuthInterceptor(enabled=False)
        
        self.assertFalse(interceptor.enabled)
    
    def test_init_enabled(self):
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
        from auth import AuthInterceptor
        
        skip_methods = {"GetAllSymbols", "GetTicks", "HealthCheck"}
        interceptor = AuthInterceptor(
            enabled=True,
            skip_methods=skip_methods
        )
        
        self.assertEqual(interceptor.skip_methods, skip_methods)
    
    def test_from_env(self):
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
    
    def test_should_skip_auth_for_public_method(self):
        from auth import AuthInterceptor
        
        skip_methods = {"/mt5.MT5Manager/GetAllSymbols", "/mt5.MT5Manager/GetTicks"}
        interceptor = AuthInterceptor(enabled=True, skip_methods=skip_methods)
        
        self.assertIn("/mt5.MT5Manager/GetAllSymbols", interceptor.skip_methods)
        self.assertIn("/mt5.MT5Manager/GetTicks", interceptor.skip_methods)
    
    def test_should_not_skip_auth_for_private_method(self):
        from auth import AuthInterceptor
        
        skip_methods = {"/mt5.MT5Manager/GetAllSymbols"}
        interceptor = AuthInterceptor(enabled=True, skip_methods=skip_methods)
        
        self.assertNotIn("/mt5.MT5Manager/Deposit", interceptor.skip_methods)
        self.assertNotIn("/mt5.MT5Manager/SendOrder", interceptor.skip_methods)


class TestApiKeyAuthentication(unittest.TestCase):
    
    def setUp(self):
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
        timestamp = str(int(time.time()))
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
        
        self.assertIsNone(err)
        self.assertIsNotNone(ctx)
        self.assertTrue(ctx.authenticated)
        self.assertEqual(ctx.login, 1001)
    
    def test_invalid_signature(self):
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
    
    def setUp(self):
        from auth import AuthInterceptor
        
        self.secret_key = os.urandom(32).hex()
        self.interceptor = AuthInterceptor(
            enabled=True,
            mode="jwt",
            secret_key=self.secret_key
        )
    
    def test_valid_jwt_token(self):
        try:
            import jwt as jwt_module
        except ImportError:
            self.skipTest("PyJWT not installed")
        
        token = jwt_module.encode(
            {
                "sub": "1001",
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
        try:
            import jwt as jwt_module
        except ImportError:
            self.skipTest("PyJWT not installed")
        
        token = jwt_module.encode(
            {
                "sub": "1001",
                "login": 1001,
                "exp": int(time.time()) - 3600,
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
        metadata = {}
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = self.interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)
    
    def test_invalid_authorization_format(self):
        metadata = {
            "authorization": "InvalidFormat token"
        }
        method_name = "/mt5.MT5Manager/GetUserInfo"
        
        ctx, err = self.interceptor._authenticate(method_name, metadata)
        
        self.assertIsNone(ctx)
        self.assertIsNotNone(err)


class TestInternalTokenAuthentication(unittest.TestCase):
    
    def test_valid_internal_token(self):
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
    
    def test_always_pass_when_disabled(self):
        from auth import AuthInterceptor
        
        interceptor = AuthInterceptor(enabled=False)
        
        mock_context = MagicMock()
        mock_context.invocation_metadata.return_value = []
        

if __name__ == '__main__':
    unittest.main()
