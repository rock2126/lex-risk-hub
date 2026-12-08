from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetOnlineUsersRequest(_message.Message):
    __slots__ = ("group",)
    GROUP_FIELD_NUMBER: _ClassVar[int]
    group: str
    def __init__(self, group: _Optional[str] = ...) -> None: ...

class GetOnlineUsersResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("users", "total")
        USERS_FIELD_NUMBER: _ClassVar[int]
        TOTAL_FIELD_NUMBER: _ClassVar[int]
        users: _containers.RepeatedCompositeFieldContainer[GetOnlineUsersResponse.OnlineUser]
        total: int
        def __init__(self, users: _Optional[_Iterable[_Union[GetOnlineUsersResponse.OnlineUser, _Mapping]]] = ..., total: _Optional[int] = ...) -> None: ...
    class OnlineUser(_message.Message):
        __slots__ = ("login", "group", "ip", "connected_at")
        LOGIN_FIELD_NUMBER: _ClassVar[int]
        GROUP_FIELD_NUMBER: _ClassVar[int]
        IP_FIELD_NUMBER: _ClassVar[int]
        CONNECTED_AT_FIELD_NUMBER: _ClassVar[int]
        login: int
        group: str
        ip: str
        connected_at: int
        def __init__(self, login: _Optional[int] = ..., group: _Optional[str] = ..., ip: _Optional[str] = ..., connected_at: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetOnlineUsersResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetOnlineUsersResponse.Result, _Mapping]] = ...) -> None: ...

class GetSystemMetricsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetSystemMetricsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("cpu_usage", "memory_usage", "active_connections", "pending_orders", "orders_per_second", "uptime_seconds")
        CPU_USAGE_FIELD_NUMBER: _ClassVar[int]
        MEMORY_USAGE_FIELD_NUMBER: _ClassVar[int]
        ACTIVE_CONNECTIONS_FIELD_NUMBER: _ClassVar[int]
        PENDING_ORDERS_FIELD_NUMBER: _ClassVar[int]
        ORDERS_PER_SECOND_FIELD_NUMBER: _ClassVar[int]
        UPTIME_SECONDS_FIELD_NUMBER: _ClassVar[int]
        cpu_usage: float
        memory_usage: float
        active_connections: int
        pending_orders: int
        orders_per_second: float
        uptime_seconds: int
        def __init__(self, cpu_usage: _Optional[float] = ..., memory_usage: _Optional[float] = ..., active_connections: _Optional[int] = ..., pending_orders: _Optional[int] = ..., orders_per_second: _Optional[float] = ..., uptime_seconds: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetSystemMetricsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetSystemMetricsResponse.Result, _Mapping]] = ...) -> None: ...

class GetConnectionPoolStatsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetConnectionPoolStatsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("pool_size", "active", "idle", "timeout_count", "avg_wait_time_ms", "pending")
        POOL_SIZE_FIELD_NUMBER: _ClassVar[int]
        ACTIVE_FIELD_NUMBER: _ClassVar[int]
        IDLE_FIELD_NUMBER: _ClassVar[int]
        TIMEOUT_COUNT_FIELD_NUMBER: _ClassVar[int]
        AVG_WAIT_TIME_MS_FIELD_NUMBER: _ClassVar[int]
        PENDING_FIELD_NUMBER: _ClassVar[int]
        pool_size: int
        active: int
        idle: int
        timeout_count: int
        avg_wait_time_ms: float
        pending: int
        def __init__(self, pool_size: _Optional[int] = ..., active: _Optional[int] = ..., idle: _Optional[int] = ..., timeout_count: _Optional[int] = ..., avg_wait_time_ms: _Optional[float] = ..., pending: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetConnectionPoolStatsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetConnectionPoolStatsResponse.Result, _Mapping]] = ...) -> None: ...

class GetSubscriberStatsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetSubscriberStatsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("subscriber_count", "zombie_count", "max_queue_size", "active_streams", "pumping_connected", "subscribers")
        SUBSCRIBER_COUNT_FIELD_NUMBER: _ClassVar[int]
        ZOMBIE_COUNT_FIELD_NUMBER: _ClassVar[int]
        MAX_QUEUE_SIZE_FIELD_NUMBER: _ClassVar[int]
        ACTIVE_STREAMS_FIELD_NUMBER: _ClassVar[int]
        PUMPING_CONNECTED_FIELD_NUMBER: _ClassVar[int]
        SUBSCRIBERS_FIELD_NUMBER: _ClassVar[int]
        subscriber_count: int
        zombie_count: int
        max_queue_size: int
        active_streams: int
        pumping_connected: bool
        subscribers: _containers.RepeatedCompositeFieldContainer[GetSubscriberStatsResponse.SubscriberInfo]
        def __init__(self, subscriber_count: _Optional[int] = ..., zombie_count: _Optional[int] = ..., max_queue_size: _Optional[int] = ..., active_streams: _Optional[int] = ..., pumping_connected: bool = ..., subscribers: _Optional[_Iterable[_Union[GetSubscriberStatsResponse.SubscriberInfo, _Mapping]]] = ...) -> None: ...
    class SubscriberInfo(_message.Message):
        __slots__ = ("subscriber_id", "queue_size", "dropped_count", "idle_time", "get_count", "is_zombie")
        SUBSCRIBER_ID_FIELD_NUMBER: _ClassVar[int]
        QUEUE_SIZE_FIELD_NUMBER: _ClassVar[int]
        DROPPED_COUNT_FIELD_NUMBER: _ClassVar[int]
        IDLE_TIME_FIELD_NUMBER: _ClassVar[int]
        GET_COUNT_FIELD_NUMBER: _ClassVar[int]
        IS_ZOMBIE_FIELD_NUMBER: _ClassVar[int]
        subscriber_id: str
        queue_size: int
        dropped_count: int
        idle_time: float
        get_count: int
        is_zombie: bool
        def __init__(self, subscriber_id: _Optional[str] = ..., queue_size: _Optional[int] = ..., dropped_count: _Optional[int] = ..., idle_time: _Optional[float] = ..., get_count: _Optional[int] = ..., is_zombie: bool = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetSubscriberStatsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetSubscriberStatsResponse.Result, _Mapping]] = ...) -> None: ...

class HealthCheckRequest(_message.Message):
    __slots__ = ("service",)
    SERVICE_FIELD_NUMBER: _ClassVar[int]
    service: str
    def __init__(self, service: _Optional[str] = ...) -> None: ...

class HealthCheckResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("status", "components")
        STATUS_FIELD_NUMBER: _ClassVar[int]
        COMPONENTS_FIELD_NUMBER: _ClassVar[int]
        status: str
        components: _containers.RepeatedCompositeFieldContainer[HealthCheckResponse.ComponentStatus]
        def __init__(self, status: _Optional[str] = ..., components: _Optional[_Iterable[_Union[HealthCheckResponse.ComponentStatus, _Mapping]]] = ...) -> None: ...
    class ComponentStatus(_message.Message):
        __slots__ = ("name", "status", "message")
        NAME_FIELD_NUMBER: _ClassVar[int]
        STATUS_FIELD_NUMBER: _ClassVar[int]
        MESSAGE_FIELD_NUMBER: _ClassVar[int]
        name: str
        status: str
        message: str
        def __init__(self, name: _Optional[str] = ..., status: _Optional[str] = ..., message: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: HealthCheckResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[HealthCheckResponse.Result, _Mapping]] = ...) -> None: ...

class GetServerTimeRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetServerTimeResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("server_time", "timezone_offset", "timezone_name")
        SERVER_TIME_FIELD_NUMBER: _ClassVar[int]
        TIMEZONE_OFFSET_FIELD_NUMBER: _ClassVar[int]
        TIMEZONE_NAME_FIELD_NUMBER: _ClassVar[int]
        server_time: int
        timezone_offset: int
        timezone_name: str
        def __init__(self, server_time: _Optional[int] = ..., timezone_offset: _Optional[int] = ..., timezone_name: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetServerTimeResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetServerTimeResponse.Result, _Mapping]] = ...) -> None: ...

class GetServerInfoRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetServerInfoResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("server_name", "server_address")
        SERVER_NAME_FIELD_NUMBER: _ClassVar[int]
        SERVER_ADDRESS_FIELD_NUMBER: _ClassVar[int]
        server_name: str
        server_address: str
        def __init__(self, server_name: _Optional[str] = ..., server_address: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetServerInfoResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetServerInfoResponse.Result, _Mapping]] = ...) -> None: ...
