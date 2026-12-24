import hashlib
import hmac as _hmac
import os
import time
from typing import Optional

from fastapi import Header, HTTPException

try:
    import jwt as _jwt
    _JWT_OK = True
except ImportError:
    _JWT_OK = False


class RpcRequestProxy:
    """Lightweight attribute proxy emulating a protobuf request object for HTTP-to-service dispatch."""

    def __init__(self, **kwargs):
        object.__setattr__(self, "_data", kwargs)
        for k, v in kwargs.items():
            object.__setattr__(self, k, 0 if v is None else v)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return 0

    def HasField(self, name: str) -> bool:
        return self._data.get(name) is not None


class HttpRpcContext:
    """Minimal gRPC-compatible context stub for in-process HTTP calls."""

    def __init__(self):
        try:
            from metrics import record_request
            record_request()
        except Exception:
            pass

    def set_code(self, *_):
        pass

    def set_details(self, *_):
        pass

    def is_active(self):
        return True


def _verify_jwt(token: str) -> None:
    if not _JWT_OK:
        raise HTTPException(status_code=401, detail="JWT 不可用 (PyJWT 未安装)")
    secret = os.environ.get("AUTH_SECRET_KEY")
    if not secret:
        raise HTTPException(status_code=401, detail="JWT 未配置 (AUTH_SECRET_KEY 未设置)")
    try:
        _jwt.decode(token, secret, algorithms=["HS256"], options={"require": ["exp"]})
    except _jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token 已过期")
    except _jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail=f"无效 Token: {exc}")


def _verify_apikey(
    api_key: str,
    signature: Optional[str],
    timestamp_str: Optional[str],
) -> None:
    keys_str = os.environ.get("AUTH_API_KEYS", "")
    key_map: dict[str, str] = {}
    for entry in keys_str.split(","):
        parts = entry.strip().split(":")
        if len(parts) >= 2:
            key_map[parts[0]] = parts[1]

    if api_key not in key_map:
        raise HTTPException(status_code=401, detail="无效的 API Key")

    if not signature or not timestamp_str:
        raise HTTPException(status_code=401, detail="缺少 X-Signature 或 X-Timestamp 请求头")

    try:
        ts = int(timestamp_str)
    except ValueError:
        raise HTTPException(status_code=401, detail="无效的时间戳格式")

    tolerance = int(os.environ.get("AUTH_TIMESTAMP_TOLERANCE", "300"))
    if abs(int(time.time()) - ts) > tolerance:
        raise HTTPException(status_code=401, detail="请求已过期")

    secret = key_map[api_key]
    expected = _hmac.new(
        secret.encode(), f"HTTP|{ts}".encode(), hashlib.sha256
    ).hexdigest()
    if not _hmac.compare_digest(signature.lower(), expected.lower()):
        raise HTTPException(status_code=401, detail="签名验证失败")


async def require_auth(
    x_api_key: Optional[str] = Header(None, alias="X-Api-Key"),
    authorization: Optional[str] = Header(None),
    x_internal_token: Optional[str] = Header(None, alias="X-Internal-Token"),
    x_signature: Optional[str] = Header(None, alias="X-Signature"),
    x_timestamp: Optional[str] = Header(None, alias="X-Timestamp"),
) -> None:
    enabled = os.environ.get("AUTH_ENABLED", "false").lower() in ("true", "1", "yes")
    if not enabled:
        return

    mode = os.environ.get("AUTH_MODE", "all")

    if mode in ("internal", "all") and x_internal_token:
        expected = os.environ.get("AUTH_INTERNAL_TOKEN", "")
        if expected and _hmac.compare_digest(x_internal_token.encode(), expected.encode()):
            return
        raise HTTPException(status_code=401, detail="无效的内部服务令牌")

    if mode in ("jwt", "all") and authorization and authorization.startswith("Bearer "):
        _verify_jwt(authorization[7:])
        return

    if mode in ("apikey", "all") and x_api_key:
        _verify_apikey(x_api_key, x_signature, x_timestamp)
        return

    raise HTTPException(status_code=401, detail="需要认证")
