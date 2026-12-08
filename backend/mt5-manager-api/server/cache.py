"""Redis 缓存层

为 MT5 查询结果提供缓存支持，减少对 MT5 服务器的请求压力。

特性:
- 可选启用 (REDIS_CACHE_ENABLED=true)
- 可配置 TTL
- 自动序列化/反序列化 Protobuf 消息
- 缓存键前缀隔离
- 优雅降级（Redis 不可用时回退到直接查询）

使用示例:
    cache = RedisCache.from_env()
    
    # 手动使用
    cached = cache.get("user:12345")
    if cached:
        return cached
    result = api.UserGet(12345)
    cache.set("user:12345", result, ttl=60)
    
    # 使用装饰器
    @with_cache(key_func=lambda req: f"user:{req.login}", ttl=60)
    def GetUser(self, request, context):
        ...
"""
import hashlib
import json
import logging
import os
import pickle
import time
from functools import wraps
from typing import Any, Callable, Optional, Union

logger = logging.getLogger(__name__)

# 尝试导入 Redis
try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("redis-py not installed, caching disabled. Install with: pip install redis")


class CacheStats:
    """缓存统计"""
    
    def __init__(self):
        self.hits = 0
        self.misses = 0
        self.errors = 0
        self.sets = 0
        self.deletes = 0
    
    def hit(self):
        self.hits += 1
    
    def miss(self):
        self.misses += 1
    
    def error(self):
        self.errors += 1
    
    def set_op(self):
        self.sets += 1
    
    def delete_op(self):
        self.deletes += 1
    
    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0
    
    def to_dict(self) -> dict:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "errors": self.errors,
            "sets": self.sets,
            "deletes": self.deletes,
            "hit_rate": f"{self.hit_rate:.2%}"
        }
    
    def __repr__(self):
        return f"CacheStats(hits={self.hits}, misses={self.misses}, hit_rate={self.hit_rate:.2%})"


class RedisCache:
    """Redis 缓存客户端
    
    支持:
    - 字符串、字典、Protobuf 消息的缓存
    - TTL 过期
    - 键前缀隔离
    - 批量操作
    """
    
    DEFAULT_TTL = 60  # 默认 60 秒
    KEY_PREFIX = "mt5:"
    
    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        db: int = 0,
        password: Optional[str] = None,
        key_prefix: str = KEY_PREFIX,
        default_ttl: int = DEFAULT_TTL,
        enabled: bool = True,
        socket_timeout: float = 1.0,
        socket_connect_timeout: float = 1.0,
    ):
        """初始化缓存
        
        Args:
            host: Redis 主机
            port: Redis 端口
            db: 数据库编号
            password: 密码
            key_prefix: 键前缀
            default_ttl: 默认 TTL (秒)
            enabled: 是否启用
            socket_timeout: 操作超时
            socket_connect_timeout: 连接超时
        """
        self.enabled = enabled and REDIS_AVAILABLE
        self.key_prefix = key_prefix
        self.default_ttl = default_ttl
        self.stats = CacheStats()
        
        self._client: Optional[redis.Redis] = None
        
        if self.enabled:
            try:
                self._client = redis.Redis(
                    host=host,
                    port=port,
                    db=db,
                    password=password,
                    socket_timeout=socket_timeout,
                    socket_connect_timeout=socket_connect_timeout,
                    decode_responses=False,  # 使用二进制模式支持 pickle
                )
                # 测试连接
                self._client.ping()
                logger.info(
                    "Redis cache initialized: %s:%d db=%d prefix=%s",
                    host, port, db, key_prefix
                )
            except Exception as e:
                logger.warning("Redis connection failed, cache disabled: %s", e)
                self._client = None
                self.enabled = False
        else:
            logger.info("Redis cache disabled")
        
        # 周期性统计日志（每 5 分钟打印一次缓存命中率）
        self._last_stats_snapshot = {"hits": 0, "misses": 0, "errors": 0, "sets": 0}
        if self.enabled:
            import threading
            self._stats_thread = threading.Thread(
                target=self._log_stats_periodically,
                daemon=True,
                name="cache-stats-logger",
            )
            self._stats_thread.start()
    
    def _log_stats_periodically(self):
        """每 5 分钟输出缓存统计摘要（含最近 5 分钟增量和累计总量）"""
        import threading
        interval = 300  # 5 分钟
        stop_event = threading.Event()
        while not stop_event.wait(interval):
            try:
                current = self.stats.to_dict()
                prev = self._last_stats_snapshot
                delta_hits = self.stats.hits - prev["hits"]
                delta_misses = self.stats.misses - prev["misses"]
                delta_errors = self.stats.errors - prev["errors"]
                delta_sets = self.stats.sets - prev["sets"]
                delta_total = delta_hits + delta_misses
                delta_hit_rate = delta_hits / delta_total if delta_total > 0 else 0.0
                
                logger.info(
                    "[CACHE-STATS] last 5min: hits=%d misses=%d hit_rate=%.1f%% errors=%d sets=%d | cumulative: %s",
                    delta_hits, delta_misses, delta_hit_rate * 100, delta_errors, delta_sets, current
                )
                self._last_stats_snapshot = {
                    "hits": self.stats.hits,
                    "misses": self.stats.misses,
                    "errors": self.stats.errors,
                    "sets": self.stats.sets,
                }
            except Exception as e:
                logger.warning("Cache stats logging error: %s", e)
    
    @classmethod
    def from_env(cls) -> "RedisCache":
        """从环境变量创建缓存实例
        
        环境变量:
            REDIS_CACHE_ENABLED: 是否启用 (default: false)
            REDIS_HOST: 主机 (default: localhost)
            REDIS_PORT: 端口 (default: 6379)
            REDIS_DB: 数据库编号 (default: 0)
            REDIS_PASSWORD: 密码 (default: None)
            REDIS_KEY_PREFIX: 键前缀 (default: mt5:)
            REDIS_DEFAULT_TTL: 默认 TTL (default: 60)
        """
        enabled = os.environ.get("REDIS_CACHE_ENABLED", "false").lower() in ("true", "1", "yes")
        return cls(
            host=os.environ.get("REDIS_HOST", "localhost"),
            port=int(os.environ.get("REDIS_PORT", "6379")),
            db=int(os.environ.get("REDIS_DB", "0")),
            password=os.environ.get("REDIS_PASSWORD"),
            key_prefix=os.environ.get("REDIS_KEY_PREFIX", cls.KEY_PREFIX),
            default_ttl=int(os.environ.get("REDIS_DEFAULT_TTL", str(cls.DEFAULT_TTL))),
            enabled=enabled,
        )
    
    def _make_key(self, key: str) -> str:
        """生成完整的缓存键"""
        return f"{self.key_prefix}{key}"
    
    def _serialize(self, value: Any) -> bytes:
        """序列化值
        
        支持:
        - Protobuf 消息 (使用 SerializeToString)
        - 包含 Protobuf 消息的列表 (逐个序列化)
        - 其他 Python 对象 (使用 pickle)
        
        安全说明:
            pickle 仅用于内部缓存，数据由服务端产生和消费，
            不接受外部输入，因此安全风险可控。
        """
        # 检查是否是 Protobuf 消息
        if hasattr(value, "SerializeToString"):
            # 保存类型信息以便反序列化
            # protoc 生成的类 __module__ 是 "admin_pb2" 而不是 "pb2.admin_pb2"
            # 需要保存正确的模块路径才能在反序列化时正确导入
            module_name = value.__class__.__module__
            if module_name.endswith("_pb2") and not module_name.startswith("pb2."):
                module_name = f"pb2.{module_name}"
            data = {
                "_proto_": True,
                "_module_": module_name,
                "_class_": value.__class__.__name__,
                "_data_": value.SerializeToString(),
            }
            return pickle.dumps(data)
        
        # 检查是否是包含 Protobuf 消息的列表
        if isinstance(value, list) and value and hasattr(value[0], "SerializeToString"):
            module_name = value[0].__class__.__module__
            if module_name.endswith("_pb2") and not module_name.startswith("pb2."):
                module_name = f"pb2.{module_name}"
            data = {
                "_proto_list_": True,
                "_module_": module_name,
                "_class_": value[0].__class__.__name__,
                "_items_": [item.SerializeToString() for item in value],
            }
            return pickle.dumps(data)
        
        return pickle.dumps(value)
    
    def _deserialize(self, data: bytes) -> Any:
        """反序列化值"""
        value = pickle.loads(data)
        
        # 检查是否是 Protobuf 消息
        if isinstance(value, dict) and value.get("_proto_"):
            # 动态导入并反序列化
            import importlib
            module_name = value["_module_"]
            # 处理 Protobuf 生成代码的模块名问题
            # protoc 生成的类 __module__ 是 "admin_pb2" 而不是 "pb2.admin_pb2"
            # 需要添加 pb2. 前缀才能正确导入
            if module_name.endswith("_pb2") and not module_name.startswith("pb2."):
                module_name = f"pb2.{module_name}"
            module = importlib.import_module(module_name)
            cls = getattr(module, value["_class_"])
            msg = cls()
            msg.ParseFromString(value["_data_"])
            return msg
        
        # 检查是否是 Protobuf 消息列表
        if isinstance(value, dict) and value.get("_proto_list_"):
            import importlib
            module_name = value["_module_"]
            if module_name.endswith("_pb2") and not module_name.startswith("pb2."):
                module_name = f"pb2.{module_name}"
            module = importlib.import_module(module_name)
            cls = getattr(module, value["_class_"])
            result = []
            for item_data in value["_items_"]:
                msg = cls()
                msg.ParseFromString(item_data)
                result.append(msg)
            return result
        
        return value
    
    def get(self, key: str) -> Optional[Any]:
        """获取缓存值
        
        Args:
            key: 缓存键 (不含前缀)
            
        Returns:
            缓存值，不存在或出错返回 None
        """
        if not self.enabled or self._client is None:
            return None
        
        try:
            full_key = self._make_key(key)
            data = self._client.get(full_key)
            if data is None:
                self.stats.miss()
                return None
            
            self.stats.hit()
            return self._deserialize(data)
        except Exception as e:
            logger.warning("Cache get error for key %s: %s", key, e)
            self.stats.error()
            return None
    
    def set(
        self, 
        key: str, 
        value: Any, 
        ttl: Optional[int] = None
    ) -> bool:
        """设置缓存值
        
        Args:
            key: 缓存键 (不含前缀)
            value: 值
            ttl: 过期时间 (秒)，None 使用默认值
            
        Returns:
            是否成功
        """
        if not self.enabled or self._client is None:
            return False
        
        try:
            full_key = self._make_key(key)
            data = self._serialize(value)
            ttl = ttl if ttl is not None else self.default_ttl
            self._client.setex(full_key, ttl, data)
            self.stats.set_op()
            return True
        except Exception as e:
            logger.warning("Cache set error for key %s: %s", key, e)
            self.stats.error()
            return False
    
    def delete(self, key: str) -> bool:
        """删除缓存
        
        Args:
            key: 缓存键 (不含前缀)
            
        Returns:
            是否成功
        """
        if not self.enabled or self._client is None:
            return False
        
        try:
            full_key = self._make_key(key)
            self._client.delete(full_key)
            self.stats.delete_op()
            return True
        except Exception as e:
            logger.warning("Cache delete error for key %s: %s", key, e)
            self.stats.error()
            return False

    def delete_many(self, keys: list[str]) -> bool:
        """批量删除缓存 (1 次 Redis 往返，DEL 支持多个 key)

        Args:
            keys: 缓存键列表 (不含前缀)

        Returns:
            是否成功
        """
        if not self.enabled or self._client is None or not keys:
            return False

        try:
            full_keys = [self._make_key(k) for k in keys]
            self._client.delete(*full_keys)
            for _ in keys:
                self.stats.delete_op()
            return True
        except Exception as e:
            logger.warning("Cache delete_many error for %d keys: %s", len(keys), e)
            self.stats.error()
            return False

    def mget(self, keys: list[str]) -> list[Optional[Any]]:
        """批量获取缓存值 (1 次 Redis 往返)
        
        Args:
            keys: 缓存键列表 (不含前缀)
            
        Returns:
            值列表，与 keys 一一对应，不存在的返回 None
        """
        if not self.enabled or self._client is None or not keys:
            return [None] * len(keys)
        
        try:
            full_keys = [self._make_key(k) for k in keys]
            raw_results = self._client.mget(full_keys)
            results = []
            for data in raw_results:
                if data is None:
                    self.stats.miss()
                    results.append(None)
                else:
                    self.stats.hit()
                    results.append(self._deserialize(data))
            return results
        except Exception as e:
            logger.warning("Cache mget error for %d keys: %s", len(keys), e)
            self.stats.error()
            return [None] * len(keys)
    
    def mset(self, mapping: dict[str, Any], ttl: Optional[int] = None) -> bool:
        """批量设置缓存值 (使用 Pipeline，1 次 Redis 往返)
        
        Args:
            mapping: {缓存键: 值} 字典 (键不含前缀)
            ttl: 过期时间 (秒)，None 使用默认值
            
        Returns:
            是否成功
        """
        if not self.enabled or self._client is None or not mapping:
            return False
        
        try:
            ttl = ttl if ttl is not None else self.default_ttl
            pipe = self._client.pipeline(transaction=False)
            for key, value in mapping.items():
                full_key = self._make_key(key)
                data = self._serialize(value)
                pipe.setex(full_key, ttl, data)
            pipe.execute()
            self.stats.sets += len(mapping)
            return True
        except Exception as e:
            logger.warning("Cache mset error for %d keys: %s", len(mapping), e)
            self.stats.error()
            return False
    
    def delete_pattern(self, pattern: str) -> int:
        """删除匹配模式的所有键
        
        Args:
            pattern: 模式 (不含前缀)，如 "user:*"
            
        Returns:
            删除的键数量
        """
        if not self.enabled or self._client is None:
            return 0
        
        try:
            full_pattern = self._make_key(pattern)
            keys = self._client.keys(full_pattern)
            if keys:
                deleted = self._client.delete(*keys)
                self.stats.deletes += deleted
                return deleted
            return 0
        except Exception as e:
            logger.warning("Cache delete_pattern error for pattern %s: %s", pattern, e)
            self.stats.error()
            return 0
    
    def get_stats(self) -> dict:
        """获取缓存统计"""
        return self.stats.to_dict()
    
    def clear_all(self) -> bool:
        """清除所有带前缀的键（危险操作）"""
        return self.delete_pattern("*") >= 0
    
    def close(self):
        """关闭连接"""
        if self._client:
            self._client.close()
            self._client = None
            logger.info("Redis cache closed")


# ============== 缓存装饰器 ==============

def cache_key_from_request(request, method_name: str) -> str:
    """从 gRPC 请求生成缓存键
    
    使用请求的序列化数据的 MD5 作为键的一部分
    """
    if hasattr(request, "SerializeToString"):
        data = request.SerializeToString()
        key_hash = hashlib.md5(data).hexdigest()[:12]
        return f"{method_name}:{key_hash}"
    return f"{method_name}:{hash(str(request))}"


def with_cache(
    key_func: Optional[Callable] = None,
    ttl: Optional[int] = None,
    cache_attr: str = "_cache",
):
    """缓存装饰器
    
    用于 gRPC 服务方法，自动缓存响应结果。
    
    Args:
        key_func: 生成缓存键的函数，签名 (request) -> str
        ttl: 缓存 TTL (秒)
        cache_attr: 服务实例上缓存对象的属性名
    
    示例:
        @with_cache(key_func=lambda req: f"user:{req.login}", ttl=60)
        def GetUser(self, request, context):
            ...
    """
    def decorator(method):
        @wraps(method)
        def wrapper(self, request, context):
            # 获取缓存实例
            cache = getattr(self, cache_attr, None)
            if cache is None or not cache.enabled:
                return method(self, request, context)
            
            # 生成缓存键
            if key_func:
                key = key_func(request)
            else:
                key = cache_key_from_request(request, method.__name__)
            
            # 尝试从缓存获取
            cached = cache.get(key)
            if cached is not None:
                logger.debug("Cache hit for %s", key)
                return cached
            
            # 执行原方法
            result = method(self, request, context)
            
            # 缓存结果 (只缓存成功的响应)
            if hasattr(result, "ret_code") and result.ret_code == 0:
                cache.set(key, result, ttl)
            
            return result
        return wrapper
    return decorator


def invalidate_cache(
    patterns: list[str],
    cache_attr: str = "_cache",
):
    """缓存失效装饰器
    
    用于写操作方法，在执行后清除相关缓存。
    
    Args:
        patterns: 要清除的缓存模式列表
        cache_attr: 服务实例上缓存对象的属性名
    
    示例:
        @invalidate_cache(patterns=["user:*", "account:*"])
        def UpdateUser(self, request, context):
            ...
    """
    def decorator(method):
        @wraps(method)
        def wrapper(self, request, context):
            result = method(self, request, context)
            
            # 如果操作成功，清除缓存
            if hasattr(result, "ret_code") and result.ret_code == 0:
                cache = getattr(self, cache_attr, None)
                if cache and cache.enabled:
                    for pattern in patterns:
                        # 仅支持 {login}/{symbol}/{order_id} 占位符替换，其余占位符会静默失败（不清除缓存）
                        if "{" in pattern:
                            try:
                                pattern = pattern.format(
                                    login=getattr(request, "login", ""),
                                    symbol=getattr(request, "symbol", ""),
                                    order_id=getattr(request, "order_id", ""),
                                )
                            except Exception:
                                pass
                        cache.delete_pattern(pattern)
            
            return result
        return wrapper
    return decorator


# ============== 缓存键生成器 ==============

class CacheKeys:
    """预定义的缓存键模式"""
    
    # User
    USER = "user:{login}"
    USERS_GROUP = "users_group:{group}"
    USERS_TOTAL = "users_total"

    # Config
    HOLIDAYS = "holidays:{year}"
    
    # Account
    ACCOUNT = "account:{login}"
    ACCOUNTS_ALL = "accounts_all:{group}"
    
    # Positions
    POSITIONS = "positions:{login}"
    
    # Deals
    DEALS = "deals:{login}:{from_ts}:{to_ts}"
    DEALS_DAILY = "deals_daily:{login}:{date}"  # 按天存储，date 格式 YYYYMMDD
    
    # Orders
    ORDERS = "orders:{login}:{type}"
    ORDERS_HISTORY = "orders:{login}:History:{from_ts}:{to_ts}"
    ORDERS_HISTORY_DAILY = "orders_daily:{login}:{date}"  # 按天存储，date 格式 YYYYMMDD
    ORDER = "order:{order_id}"
    
    # Symbols
    SYMBOLS_ALL = "symbols_all"
    # v2: sessions_trade/sessions_quote 改由 worker 侧预抽取（symbol_request_full），
    # 升版避免命中旧版缓存里的空时段数据（TTL 6h）
    SYMBOL = "symbol_v2:{name}"
    
    # Groups
    GROUPS_ALL = "groups_all"
    
    # Ticks
    TICKS = "ticks:{symbol}:{from_ts}:{to_ts}"
    
    @classmethod
    def user(cls, login: int) -> str:
        return cls.USER.format(login=login)
    
    @classmethod
    def users_group(cls, group: str) -> str:
        return cls.USERS_GROUP.format(group=group)

    @classmethod
    def holidays(cls, year: int) -> str:
        """按年过滤的假期缓存 key，year=0 表示全部"""
        return cls.HOLIDAYS.format(year=year)
    
    @classmethod
    def account(cls, login: int) -> str:
        return cls.ACCOUNT.format(login=login)
    
    @classmethod
    def positions(cls, login: int) -> str:
        return cls.POSITIONS.format(login=login)
    
    @classmethod
    def deals(cls, login: int, from_ts: int, to_ts: int) -> str:
        return cls.DEALS.format(login=login, from_ts=from_ts, to_ts=to_ts)
    
    @classmethod
    def deals_daily(cls, login: int, date: str) -> str:
        """按天的 deals 缓存 key, date 格式 YYYYMMDD"""
        return cls.DEALS_DAILY.format(login=login, date=date)
    
    @classmethod
    def orders(cls, login: int, order_type: str) -> str:
        return cls.ORDERS.format(login=login, type=order_type)
    
    @classmethod
    def orders_history(cls, login: int, from_ts: int, to_ts: int) -> str:
        return cls.ORDERS_HISTORY.format(login=login, from_ts=from_ts, to_ts=to_ts)
    
    @classmethod
    def orders_history_daily(cls, login: int, date: str) -> str:
        """按天的 orders history 缓存 key, date 格式 YYYYMMDD"""
        return cls.ORDERS_HISTORY_DAILY.format(login=login, date=date)
    
    @classmethod
    def symbol(cls, name: str) -> str:
        return cls.SYMBOL.format(name=name)


# ============== 缓存 TTL 配置 ==============

class CacheTTL:
    """缓存 TTL 配置（秒）

    设计原则:
    - 交易相关（余额/持仓/订单）: 写操作会主动 invalidate，TTL 只影响无写操作时的
      读取新鲜度；PositionRequest/OrderRequestOpen 是同步阻塞的远程调用，
      TTL 放长可显著减少 DLL 调用量和超时风险
    - 配置数据（品种/分组）: 长 TTL，极少变更
    - 历史数据（成交/历史订单/历史 K 线/历史 Tick）: 持久化，不会变
    - 行情数据（当日 Tick/TickStat）: 短 TTL，兼顾性能和实时性
    """
    
    # ========== 用户 & 交易 ==========
    USER = 300             # 5 分钟 - 用户基本信息不常变，写操作主动 invalidate
    USERS_TOTAL = 60       # 60 秒 - 全库计数是最重的查询之一，总数变化缓慢
    USERS_GROUP = 60       # 60 秒 - 组成员全量拉取很重；AddUser/UpdateUser 主动 invalidate
    ACCOUNT = 15           # 15 秒 - 余额随交易变化，但写操作主动 invalidate
    POSITIONS = 60         # 60 秒 - PositionRequest 是远程 DLL 调用，交易后主动 invalidate
    ORDERS = 60            # 60 秒 - OrderRequestOpen 是远程 DLL 调用，交易后主动 invalidate
    
    # ========== 成交 & 历史订单 ==========
    DEALS = 60             # 1 分钟 - 今日成交可能新增 (用户端实时查询)
    DEALS_DAILY = 30 * 24 * 3600        # 30 天 - 历史天成交不变
    ORDERS_HISTORY_DAILY = 30 * 24 * 3600   # 30 天 - 历史天订单不变
    
    # ========== 配置数据 ==========
    SYMBOLS = 6 * 3600     # 6 小时 - 品种配置极少变更，后台操作后最多 6h 生效
    GROUPS = 10 * 60       # 10 分钟 - 分组配置用于点差计算，需要更快生效
    HOLIDAYS = 600         # 10 分钟 - 假期极少变；枚举走带锁 Admin 会话+N+1，必须缓存；
                           # DeleteHoliday 主动 invalidate，桌面客户端新增最多 10min 生效

    # ========== 行情数据 ==========
    TICKS = 10             # 10 秒 - 当天 Tick 查询缓存（含空结果，防击穿）
    TICKS_CLOSED = 3600    # 1 小时 - 已封闭时间窗（不含当前分钟）的 Tick 不再变化
    TICKS_DAILY = 7 * 24 * 3600        # 7 天 - 历史天 Tick 数据不变，7 天后自动清理
    TICK_STAT = 30         # 30 秒 - TickStat 日内统计
    KLINES_HISTORICAL = 30 * 24 * 3600   # 30 天 - 历史 K 线聚合数据不变
    HISTORY_KLINES = 30    # 30 秒 - GetHistoryKlines 实时查询缓存
