import hashlib
import hmac
import logging
import os
import time
from dataclasses import dataclass
from functools import wraps
from typing import Callable, Dict, List, Optional, Set, Tuple

import grpc

logger = logging.getLogger(__name__)

try:
    import jwt
    JWT_AVAILABLE = True
except ImportError:
    JWT_AVAILABLE = False
    logger.warning("PyJWT not available, JWT auth disabled")


@dataclass
class AuthContext:
    authenticated: bool = False
    auth_method: str = ""
    user_id: Optional[int] = None
    account_id: Optional[int] = None
    login: Optional[int] = None
    permissions: List[str] = None
    metadata: Dict[str, str] = None
    
    def __post_init__(self):
        if self.permissions is None:
            self.permissions = []
        if self.metadata is None:
            self.metadata = {}


class ApiKeyStore:
    
    def __init__(self):
        self._keys: Dict[str, dict] = {}
    
    def add_key(
        self, 
        access_key: str, 
        secret_key: str, 
        login: Optional[int] = None,
        permissions: Optional[List[str]] = None,
    ):
        self._keys[access_key] = {
            "secret_key": secret_key,
            "login": login,
            "permissions": permissions or ["read", "trade"],
        }
    
    def get_key(self, access_key: str) -> Optional[dict]:
        return self._keys.get(access_key)
    
    def load_from_env(self):
        keys_str = os.environ.get("AUTH_API_KEYS", "")
        if not keys_str:
            return
        
        for key_entry in keys_str.split(","):
            parts = key_entry.strip().split(":")
            if len(parts) >= 2:
                access_key = parts[0]
                secret_key = parts[1]
                login = int(parts[2]) if len(parts) > 2 else None
                self.add_key(access_key, secret_key, login)
                logger.info("Loaded ApiKey: %s", access_key[:8] + "****")


class AuthInterceptor(grpc.ServerInterceptor):
    
    HEADER_API_KEY = "x-api-key"
    HEADER_SIGNATURE = "x-signature"
    HEADER_TIMESTAMP = "x-timestamp"
    HEADER_AUTHORIZATION = "authorization"
    HEADER_INTERNAL_TOKEN = "x-internal-token"
    
    AUTH_CONTEXT_KEY = "auth_context"
    
    def __init__(
        self,
        enabled: bool = False,
        mode: str = "all",
        skip_methods: Optional[Set[str]] = None,
        secret_key: Optional[str] = None,
        internal_token: Optional[str] = None,
        apikey_store: Optional[ApiKeyStore] = None,
        timestamp_tolerance: int = 300,
    ):
        self.enabled = enabled
        self.mode = mode
        self.skip_methods = skip_methods or set()
        self.secret_key = secret_key
        self.internal_token = internal_token
        self.apikey_store = apikey_store or ApiKeyStore()
        self.timestamp_tolerance = timestamp_tolerance
        
        if enabled:
            logger.info(
                "AuthInterceptor enabled: mode=%s, skip_methods=%s",
                mode, self.skip_methods
            )
        else:
            logger.info("AuthInterceptor disabled")
    
    @classmethod
    def from_env(cls) -> "AuthInterceptor":
        skip_methods_str = os.environ.get("AUTH_SKIP_METHODS", "")
        skip_methods = set(m.strip() for m in skip_methods_str.split(",") if m.strip())
        
        skip_methods.add("grpc.health.v1.Health/Check")
        skip_methods.add("grpc.health.v1.Health/Watch")
        skip_methods.add("grpc.reflection.v1alpha.ServerReflection/ServerReflectionInfo")
        
        apikey_store = ApiKeyStore()
        apikey_store.load_from_env()
        
        return cls(
            enabled=os.environ.get("AUTH_ENABLED", "false").lower() in ("true", "1", "yes"),
            mode=os.environ.get("AUTH_MODE", "all"),
            skip_methods=skip_methods,
            secret_key=os.environ.get("AUTH_SECRET_KEY"),
            internal_token=os.environ.get("AUTH_INTERNAL_TOKEN"),
            apikey_store=apikey_store,
            timestamp_tolerance=int(os.environ.get("AUTH_TIMESTAMP_TOLERANCE", "300")),
        )
    
    def intercept_service(self, continuation, handler_call_details):
        method_name = handler_call_details.method
        
        if not self.enabled or method_name in self.skip_methods:
            return continuation(handler_call_details)
        
        metadata = dict(handler_call_details.invocation_metadata or [])
        
        auth_context, error = self._authenticate(method_name, metadata)
        
        if error:
            real_handler = continuation(handler_call_details)
            return self._create_abort_handler(error, real_handler)
        
        handler = continuation(handler_call_details)
        return self._wrap_handler(handler, auth_context)
    
    def _authenticate(
        self, 
        method_name: str, 
        metadata: Dict[str, str]
    ) -> Tuple[Optional[AuthContext], Optional[str]]:
        
        if self.mode in ("internal", "all"):
            internal_token = metadata.get(self.HEADER_INTERNAL_TOKEN)
            if internal_token:
                if self.internal_token and hmac.compare_digest(internal_token.encode(), self.internal_token.encode()):
                    return AuthContext(
                        authenticated=True,
                        auth_method="internal",
                        permissions=["all"],
                    ), None
                else:
                    return None, "Invalid internal token"
        
        if self.mode in ("jwt", "all"):
            auth_header = metadata.get(self.HEADER_AUTHORIZATION, "")
            if auth_header.startswith("Bearer "):
                ctx, err = self._verify_jwt(auth_header[7:])
                if ctx:
                    return ctx, None
                if err and self.mode == "jwt":
                    return None, err
        
        if self.mode in ("apikey", "all"):
            api_key = metadata.get(self.HEADER_API_KEY)
            if api_key:
                ctx, err = self._verify_apikey(method_name, metadata)
                if ctx:
                    return ctx, None
                if err:
                    return None, err
        
        return None, "Authentication required"
    
    def _verify_jwt(self, token: str) -> Tuple[Optional[AuthContext], Optional[str]]:
        if not JWT_AVAILABLE or not self.secret_key:
            return None, "JWT not configured"
        
        try:
            payload = jwt.decode(
                token, 
                self.secret_key, 
                algorithms=["HS256"],
                options={"require": ["exp", "sub"]},
            )
            
            return AuthContext(
                authenticated=True,
                auth_method="jwt",
                user_id=payload.get("user_id"),
                account_id=payload.get("account_id"),
                login=payload.get("login"),
                permissions=payload.get("permissions", ["read"]),
            ), None
            
        except jwt.ExpiredSignatureError:
            return None, "Token expired"
        except jwt.InvalidTokenError as e:
            return None, f"Invalid token: {e}"
    
    def _verify_apikey(
        self, 
        method_name: str, 
        metadata: Dict[str, str]
    ) -> Tuple[Optional[AuthContext], Optional[str]]:
        api_key = metadata.get(self.HEADER_API_KEY)
        signature = metadata.get(self.HEADER_SIGNATURE)
        timestamp_str = metadata.get(self.HEADER_TIMESTAMP)
        
        if not all([api_key, signature, timestamp_str]):
            return None, "Missing authentication headers"
        
        try:
            timestamp = int(timestamp_str)
        except ValueError:
            return None, "Invalid timestamp"
        
        current_time = int(time.time())
        if abs(current_time - timestamp) > self.timestamp_tolerance:
            return None, "Request expired"
        
        key_info = self.apikey_store.get_key(api_key)
        if not key_info:
            return None, "Invalid API key"
        
        sign_message = f"{method_name}|{timestamp}"
        expected_signature = hmac.new(
            key_info["secret_key"].encode(),
            sign_message.encode(),
            hashlib.sha256
        ).hexdigest()
        
        if not hmac.compare_digest(signature.lower(), expected_signature.lower()):
            return None, "Invalid signature"
        
        return AuthContext(
            authenticated=True,
            auth_method="apikey",
            login=key_info.get("login"),
            permissions=key_info.get("permissions", []),
        ), None
    
    def _create_abort_handler(self, error_message: str, real_handler=None):
        def abort_unary(request, context):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, error_message)

        def abort_unary_stream(request, context):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, error_message)

        def abort_stream_unary(request_iterator, context):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, error_message)

        def abort_stream_stream(request_iterator, context):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, error_message)

        request_deserializer = getattr(real_handler, "request_deserializer", None)
        response_serializer = getattr(real_handler, "response_serializer", None)

        if real_handler is not None and real_handler.unary_stream:
            return grpc.unary_stream_rpc_method_handler(
                abort_unary_stream,
                request_deserializer=request_deserializer,
                response_serializer=response_serializer,
            )
        if real_handler is not None and real_handler.stream_unary:
            return grpc.stream_unary_rpc_method_handler(
                abort_stream_unary,
                request_deserializer=request_deserializer,
                response_serializer=response_serializer,
            )
        if real_handler is not None and real_handler.stream_stream:
            return grpc.stream_stream_rpc_method_handler(
                abort_stream_stream,
                request_deserializer=request_deserializer,
                response_serializer=response_serializer,
            )
        return grpc.unary_unary_rpc_method_handler(
            abort_unary,
            request_deserializer=request_deserializer,
            response_serializer=response_serializer,
        )
    
    def _wrap_handler(self, handler, auth_context: AuthContext):
        if handler is None:
            return None
        
        def inject_auth_context(context):
            context.auth_context = auth_context
        
        if handler.unary_unary:
            original = handler.unary_unary
            def wrapped_unary_unary(request, context):
                inject_auth_context(context)
                return original(request, context)
            return grpc.unary_unary_rpc_method_handler(
                wrapped_unary_unary,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )
        
        if handler.unary_stream:
            original = handler.unary_stream
            def wrapped_unary_stream(request, context):
                inject_auth_context(context)
                return original(request, context)
            return grpc.unary_stream_rpc_method_handler(
                wrapped_unary_stream,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )
        
        if handler.stream_unary:
            original = handler.stream_unary
            def wrapped_stream_unary(request_iterator, context):
                inject_auth_context(context)
                return original(request_iterator, context)
            return grpc.stream_unary_rpc_method_handler(
                wrapped_stream_unary,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )
        
        if handler.stream_stream:
            original = handler.stream_stream
            def wrapped_stream_stream(request_iterator, context):
                inject_auth_context(context)
                return original(request_iterator, context)
            return grpc.stream_stream_rpc_method_handler(
                wrapped_stream_stream,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )
        
        return handler


def generate_signature(secret_key: str, method: str, timestamp: int) -> str:
    sign_message = f"{method}|{timestamp}"
    return hmac.new(
        secret_key.encode(),
        sign_message.encode(),
        hashlib.sha256
    ).hexdigest()


def generate_jwt_token(
    secret_key: str,
    user_id: Optional[int] = None,
    account_id: Optional[int] = None,
    login: Optional[int] = None,
    permissions: Optional[List[str]] = None,
    expire_seconds: int = 3600,
) -> str:
    if not JWT_AVAILABLE:
        raise RuntimeError("PyJWT not installed")
    
    payload = {
        "sub": str(user_id or login or "anonymous"),
        "iat": int(time.time()),
        "exp": int(time.time()) + expire_seconds,
    }
    
    if user_id:
        payload["user_id"] = user_id
    if account_id:
        payload["account_id"] = account_id
    if login:
        payload["login"] = login
    if permissions:
        payload["permissions"] = permissions
    
    return jwt.encode(payload, secret_key, algorithm="HS256")


def get_auth_context(context) -> Optional[AuthContext]:
    return getattr(context, "auth_context", None)


def require_permission(permission: str):
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(self, request, context):
            auth_ctx = get_auth_context(context)
            if not auth_ctx or not auth_ctx.authenticated:
                context.abort(grpc.StatusCode.UNAUTHENTICATED, "Not authenticated")
            
            if permission not in auth_ctx.permissions and "all" not in auth_ctx.permissions:
                context.abort(
                    grpc.StatusCode.PERMISSION_DENIED, 
                    f"Permission denied: {permission} required"
                )
            
            return func(self, request, context)
        return wrapper
    return decorator
