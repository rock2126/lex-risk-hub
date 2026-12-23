import hashlib
import json
import logging
import os
import pickle
import time
from functools import wraps
from typing import Any, Callable, Optional, Union

logger = logging.getLogger(__name__)

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("redis-py not installed, caching disabled. Install with: pip install redis")


class CacheStats:
    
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
    
    DEFAULT_TTL = 60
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
                    decode_responses=False,
                )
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
        import threading
        interval = 300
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
        return f"{self.key_prefix}{key}"
    
    def _serialize(self, value: Any) -> bytes:
        if hasattr(value, "SerializeToString"):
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
        value = pickle.loads(data)
        
        if isinstance(value, dict) and value.get("_proto_"):
            import importlib
            module_name = value["_module_"]
            if module_name.endswith("_pb2") and not module_name.startswith("pb2."):
                module_name = f"pb2.{module_name}"
            module = importlib.import_module(module_name)
            cls = getattr(module, value["_class_"])
            msg = cls()
            msg.ParseFromString(value["_data_"])
            return msg
        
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
        return self.stats.to_dict()
    
    def clear_all(self) -> bool:
        return self.delete_pattern("*") >= 0
    
    def close(self):
        if self._client:
            self._client.close()
            self._client = None
            logger.info("Redis cache closed")


def cache_key_from_request(request, method_name: str) -> str:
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
    def decorator(method):
        @wraps(method)
        def wrapper(self, request, context):
            cache = getattr(self, cache_attr, None)
            if cache is None or not cache.enabled:
                return method(self, request, context)
            
            if key_func:
                key = key_func(request)
            else:
                key = cache_key_from_request(request, method.__name__)
            
            cached = cache.get(key)
            if cached is not None:
                logger.debug("Cache hit for %s", key)
                return cached
            
            result = method(self, request, context)
            
            if hasattr(result, "ret_code") and result.ret_code == 0:
                cache.set(key, result, ttl)
            
            return result
        return wrapper
    return decorator


def invalidate_cache(
    patterns: list[str],
    cache_attr: str = "_cache",
):
    def decorator(method):
        @wraps(method)
        def wrapper(self, request, context):
            result = method(self, request, context)
            
            if hasattr(result, "ret_code") and result.ret_code == 0:
                cache = getattr(self, cache_attr, None)
                if cache and cache.enabled:
                    for pattern in patterns:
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


class CacheKeys:
    
    USER = "user:{login}"
    USERS_GROUP = "users_group:{group}"
    USERS_TOTAL = "users_total"

    HOLIDAYS = "holidays:{year}"
    
    ACCOUNT = "account:{login}"
    ACCOUNTS_ALL = "accounts_all:{group}"
    
    POSITIONS = "positions:{login}"
    
    DEALS = "deals:{login}:{from_ts}:{to_ts}"
    DEALS_DAILY = "deals_daily:{login}:{date}"
    
    ORDERS = "orders:{login}:{type}"
    ORDERS_HISTORY = "orders:{login}:History:{from_ts}:{to_ts}"
    ORDERS_HISTORY_DAILY = "orders_daily:{login}:{date}"
    ORDER = "order:{order_id}"
    
    SYMBOLS_ALL = "symbols_all"
    SYMBOL = "symbol_v2:{name}"
    
    GROUPS_ALL = "groups_all"
    
    TICKS = "ticks:{symbol}:{from_ts}:{to_ts}"
    
    @classmethod
    def user(cls, login: int) -> str:
        return cls.USER.format(login=login)
    
    @classmethod
    def users_group(cls, group: str) -> str:
        return cls.USERS_GROUP.format(group=group)

    @classmethod
    def holidays(cls, year: int) -> str:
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
        return cls.DEALS_DAILY.format(login=login, date=date)
    
    @classmethod
    def orders(cls, login: int, order_type: str) -> str:
        return cls.ORDERS.format(login=login, type=order_type)
    
    @classmethod
    def orders_history(cls, login: int, from_ts: int, to_ts: int) -> str:
        return cls.ORDERS_HISTORY.format(login=login, from_ts=from_ts, to_ts=to_ts)
    
    @classmethod
    def orders_history_daily(cls, login: int, date: str) -> str:
        return cls.ORDERS_HISTORY_DAILY.format(login=login, date=date)
    
    @classmethod
    def symbol(cls, name: str) -> str:
        return cls.SYMBOL.format(name=name)


class CacheTTL:

    USER = 300
    USERS_TOTAL = 60
    USERS_GROUP = 60
    ACCOUNT = 15
    POSITIONS = 60
    ORDERS = 60

    DEALS = 60
    DEALS_DAILY = 30 * 24 * 3600
    ORDERS_HISTORY_DAILY = 30 * 24 * 3600

    SYMBOLS = 6 * 3600
    GROUPS = 10 * 60
    HOLIDAYS = 600

    TICKS = 10
    TICKS_CLOSED = 3600
    TICKS_DAILY = 7 * 24 * 3600
    TICK_STAT = 30
    KLINES_HISTORICAL = 30 * 24 * 3600
    HISTORY_KLINES = 30
