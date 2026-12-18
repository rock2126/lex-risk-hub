"""MT4 HTTP API — 共享工具

提供 FastAPI 认证依赖 (require_auth) 和辅助类 (_R, _Ctx)，
用于将 Pydantic 模型适配到现有的 gRPC 服务方法调用。

认证环境变量 (与 gRPC 侧保持一致):
    AUTH_ENABLED          是否启用认证 (default: false)
    AUTH_MODE             认证模式 (apikey | jwt | internal | all)
    AUTH_SECRET_KEY       JWT / ApiKey HMAC 密钥
    AUTH_INTERNAL_TOKEN   内部服务令牌
    AUTH_API_KEYS         ApiKey 列表 (格式: key1:secret1,key2:secret2)
    AUTH_TIMESTAMP_TOLERANCE  时间戳宽容秒数 (default: 300)
"""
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


# ---------------------------------------------------------------------------
# 请求 / 上下文适配器
# ---------------------------------------------------------------------------

class _R:
    """将 dict 适配为类似 Protobuf 消息的对象（支持 HasField）。"""

    def __init__(self, **kwargs):
        # _data 保留原始值（含 None），供 HasField 判断"是否提供"
        object.__setattr__(self, "_data", kwargs)
        for k, v in kwargs.items():
            # 属性侧将 None 归一为 0：服务层存在 `request.x > 0` 式数值比较，
            # None 会抛 TypeError（Optional 请求字段显式传 None 时同样中招）
            object.__setattr__(self, k, 0 if v is None else v)

    def __getattr__(self, name):
        """未传入的字段返回 0（falsy），模拟 proto 标量缺省语义。

        服务层以 `if request.xxx:` 或 `request.xxx > 0` 判断字段是否提供；
        此前缺字段直接 AttributeError（如 UpdateUser 读 middle_name 而 HTTP
        模型未定义），任何 pydantic 模型未覆盖的服务层字段都会 500。
        不能返回 None：`request.agent > 0` 这类数值比较会对 None 抛 TypeError。
        """
        if name.startswith("_"):
            raise AttributeError(name)
        return 0

    def HasField(self, name: str) -> bool:
        """仅当字段值不为 None 时返回 True，模拟 proto optional 语义。"""
        return self._data.get(name) is not None


class _Ctx:
    """用于非流式调用的伪 gRPC context。"""

    def set_code(self, *_):
        pass

    def set_details(self, *_):
        pass

    def is_active(self):
        return True


# ---------------------------------------------------------------------------
# 认证
# ---------------------------------------------------------------------------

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
    """FastAPI 认证依赖 — 与 gRPC AuthInterceptor 使用相同环境变量。"""
    enabled = os.environ.get("AUTH_ENABLED", "false").lower() in ("true", "1", "yes")
    if not enabled:
        return

    mode = os.environ.get("AUTH_MODE", "all")

    # 1. 内部服务令牌
    if mode in ("internal", "all") and x_internal_token:
        expected = os.environ.get("AUTH_INTERNAL_TOKEN", "")
        if expected and _hmac.compare_digest(x_internal_token.encode(), expected.encode()):
            return
        raise HTTPException(status_code=401, detail="无效的内部服务令牌")

    # 2. JWT Bearer
    if mode in ("jwt", "all") and authorization and authorization.startswith("Bearer "):
        _verify_jwt(authorization[7:])
        return

    # 3. ApiKey + HMAC 签名
    if mode in ("apikey", "all") and x_api_key:
        _verify_apikey(x_api_key, x_signature, x_timestamp)
        return

    raise HTTPException(status_code=401, detail="需要认证")
