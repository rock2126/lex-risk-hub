from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetServerConfigRequest(_message.Message):
    __slots__ = ("section",)
    SECTION_FIELD_NUMBER: _ClassVar[int]
    section: str
    def __init__(self, section: _Optional[str] = ...) -> None: ...

class GetServerConfigResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("config_json",)
        CONFIG_JSON_FIELD_NUMBER: _ClassVar[int]
        config_json: str
        def __init__(self, config_json: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetServerConfigResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetServerConfigResponse.Result, _Mapping]] = ...) -> None: ...

class UpdateServerConfigRequest(_message.Message):
    __slots__ = ("section", "config_json")
    SECTION_FIELD_NUMBER: _ClassVar[int]
    CONFIG_JSON_FIELD_NUMBER: _ClassVar[int]
    section: str
    config_json: str
    def __init__(self, section: _Optional[str] = ..., config_json: _Optional[str] = ...) -> None: ...

class UpdateServerConfigResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class GetHolidaysRequest(_message.Message):
    __slots__ = ("year",)
    YEAR_FIELD_NUMBER: _ClassVar[int]
    year: int
    def __init__(self, year: _Optional[int] = ...) -> None: ...

class GetHolidaysResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("holidays",)
        HOLIDAYS_FIELD_NUMBER: _ClassVar[int]
        holidays: _containers.RepeatedCompositeFieldContainer[GetHolidaysResponse.Holiday]
        def __init__(self, holidays: _Optional[_Iterable[_Union[GetHolidaysResponse.Holiday, _Mapping]]] = ...) -> None: ...
    class Holiday(_message.Message):
        __slots__ = ("name", "date", "full_day", "start_time", "end_time")
        NAME_FIELD_NUMBER: _ClassVar[int]
        DATE_FIELD_NUMBER: _ClassVar[int]
        FULL_DAY_FIELD_NUMBER: _ClassVar[int]
        START_TIME_FIELD_NUMBER: _ClassVar[int]
        END_TIME_FIELD_NUMBER: _ClassVar[int]
        name: str
        date: int
        full_day: bool
        start_time: int
        end_time: int
        def __init__(self, name: _Optional[str] = ..., date: _Optional[int] = ..., full_day: _Optional[bool] = ..., start_time: _Optional[int] = ..., end_time: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetHolidaysResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetHolidaysResponse.Result, _Mapping]] = ...) -> None: ...

class AddHolidayRequest(_message.Message):
    __slots__ = ("name", "start_date", "end_date", "full_day")
    NAME_FIELD_NUMBER: _ClassVar[int]
    START_DATE_FIELD_NUMBER: _ClassVar[int]
    END_DATE_FIELD_NUMBER: _ClassVar[int]
    FULL_DAY_FIELD_NUMBER: _ClassVar[int]
    name: str
    start_date: str
    end_date: str
    full_day: bool
    def __init__(self, name: _Optional[str] = ..., start_date: _Optional[str] = ..., end_date: _Optional[str] = ..., full_day: _Optional[bool] = ...) -> None: ...

class AddHolidayResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class DeleteHolidayRequest(_message.Message):
    __slots__ = ("holiday_id",)
    HOLIDAY_ID_FIELD_NUMBER: _ClassVar[int]
    holiday_id: str
    def __init__(self, holiday_id: _Optional[str] = ...) -> None: ...

class DeleteHolidayResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class GetRoutesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetRoutesResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("routes",)
        ROUTES_FIELD_NUMBER: _ClassVar[int]
        routes: _containers.RepeatedCompositeFieldContainer[GetRoutesResponse.Route]
        def __init__(self, routes: _Optional[_Iterable[_Union[GetRoutesResponse.Route, _Mapping]]] = ...) -> None: ...
    class Route(_message.Message):
        __slots__ = ("symbol", "gateway", "enabled")
        SYMBOL_FIELD_NUMBER: _ClassVar[int]
        GATEWAY_FIELD_NUMBER: _ClassVar[int]
        ENABLED_FIELD_NUMBER: _ClassVar[int]
        symbol: str
        gateway: str
        enabled: bool
        def __init__(self, symbol: _Optional[str] = ..., gateway: _Optional[str] = ..., enabled: _Optional[bool] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetRoutesResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetRoutesResponse.Result, _Mapping]] = ...) -> None: ...

class UpdateRouteRequest(_message.Message):
    __slots__ = ("route_id", "symbol", "gateway", "enabled")
    ROUTE_ID_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    GATEWAY_FIELD_NUMBER: _ClassVar[int]
    ENABLED_FIELD_NUMBER: _ClassVar[int]
    route_id: str
    symbol: str
    gateway: str
    enabled: bool
    def __init__(self, route_id: _Optional[str] = ..., symbol: _Optional[str] = ..., gateway: _Optional[str] = ..., enabled: _Optional[bool] = ...) -> None: ...

class UpdateRouteResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class GetDataSourcesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetDataSourcesResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("sources",)
        SOURCES_FIELD_NUMBER: _ClassVar[int]
        sources: _containers.RepeatedCompositeFieldContainer[GetDataSourcesResponse.DataSource]
        def __init__(self, sources: _Optional[_Iterable[_Union[GetDataSourcesResponse.DataSource, _Mapping]]] = ...) -> None: ...
    class DataSource(_message.Message):
        __slots__ = ("name", "type", "address", "connected")
        NAME_FIELD_NUMBER: _ClassVar[int]
        TYPE_FIELD_NUMBER: _ClassVar[int]
        ADDRESS_FIELD_NUMBER: _ClassVar[int]
        CONNECTED_FIELD_NUMBER: _ClassVar[int]
        name: str
        type: str
        address: str
        connected: bool
        def __init__(self, name: _Optional[str] = ..., type: _Optional[str] = ..., address: _Optional[str] = ..., connected: _Optional[bool] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetDataSourcesResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetDataSourcesResponse.Result, _Mapping]] = ...) -> None: ...

class ServerConfig(_message.Message):
    __slots__ = ("max_connections", "timeout_seconds", "enable_pumping", "enable_logging")
    MAX_CONNECTIONS_FIELD_NUMBER: _ClassVar[int]
    TIMEOUT_SECONDS_FIELD_NUMBER: _ClassVar[int]
    ENABLE_PUMPING_FIELD_NUMBER: _ClassVar[int]
    ENABLE_LOGGING_FIELD_NUMBER: _ClassVar[int]
    max_connections: int
    timeout_seconds: int
    enable_pumping: bool
    enable_logging: bool
    def __init__(self, max_connections: _Optional[int] = ..., timeout_seconds: _Optional[int] = ..., enable_pumping: _Optional[bool] = ..., enable_logging: _Optional[bool] = ...) -> None: ...

class ServerConfigResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "config")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    CONFIG_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    config: ServerConfig
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., config: _Optional[_Union[ServerConfig, _Mapping]] = ...) -> None: ...

class Holiday(_message.Message):
    __slots__ = ("holiday_id", "name", "start_date", "end_date", "enabled")
    HOLIDAY_ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    START_DATE_FIELD_NUMBER: _ClassVar[int]
    END_DATE_FIELD_NUMBER: _ClassVar[int]
    ENABLED_FIELD_NUMBER: _ClassVar[int]
    holiday_id: str
    name: str
    start_date: str
    end_date: str
    enabled: bool
    def __init__(self, holiday_id: _Optional[str] = ..., name: _Optional[str] = ..., start_date: _Optional[str] = ..., end_date: _Optional[str] = ..., enabled: _Optional[bool] = ...) -> None: ...

class HolidaysResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "holidays")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    HOLIDAYS_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    holidays: _containers.RepeatedCompositeFieldContainer[Holiday]
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., holidays: _Optional[_Iterable[_Union[Holiday, _Mapping]]] = ...) -> None: ...

class Route(_message.Message):
    __slots__ = ("route_id", "symbol", "gateway", "enabled")
    ROUTE_ID_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    GATEWAY_FIELD_NUMBER: _ClassVar[int]
    ENABLED_FIELD_NUMBER: _ClassVar[int]
    route_id: str
    symbol: str
    gateway: str
    enabled: bool
    def __init__(self, route_id: _Optional[str] = ..., symbol: _Optional[str] = ..., gateway: _Optional[str] = ..., enabled: _Optional[bool] = ...) -> None: ...

class RoutesResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "routes")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ROUTES_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    routes: _containers.RepeatedCompositeFieldContainer[Route]
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., routes: _Optional[_Iterable[_Union[Route, _Mapping]]] = ...) -> None: ...

class DataSource(_message.Message):
    __slots__ = ("name", "type", "address", "connected")
    NAME_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    ADDRESS_FIELD_NUMBER: _ClassVar[int]
    CONNECTED_FIELD_NUMBER: _ClassVar[int]
    name: str
    type: str
    address: str
    connected: bool
    def __init__(self, name: _Optional[str] = ..., type: _Optional[str] = ..., address: _Optional[str] = ..., connected: _Optional[bool] = ...) -> None: ...

class DataSourcesResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "data_sources")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    DATA_SOURCES_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    data_sources: _containers.RepeatedCompositeFieldContainer[DataSource]
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., data_sources: _Optional[_Iterable[_Union[DataSource, _Mapping]]] = ...) -> None: ...
