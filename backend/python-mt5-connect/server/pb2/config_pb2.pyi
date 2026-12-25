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
    __slots__ = ("year", "symbol")
    YEAR_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    year: int
    symbol: str
    def __init__(self, year: _Optional[int] = ..., symbol: _Optional[str] = ...) -> None: ...

class GetHolidaysResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("holidays",)
        HOLIDAYS_FIELD_NUMBER: _ClassVar[int]
        holidays: _containers.RepeatedCompositeFieldContainer[GetHolidaysResponse.Holiday]
        def __init__(self, holidays: _Optional[_Iterable[_Union[GetHolidaysResponse.Holiday, _Mapping]]] = ...) -> None: ...
    class Holiday(_message.Message):
        __slots__ = ("name", "date", "full_day", "start_time", "end_time", "symbols", "enabled", "annual", "date_str", "index")
        NAME_FIELD_NUMBER: _ClassVar[int]
        DATE_FIELD_NUMBER: _ClassVar[int]
        FULL_DAY_FIELD_NUMBER: _ClassVar[int]
        START_TIME_FIELD_NUMBER: _ClassVar[int]
        END_TIME_FIELD_NUMBER: _ClassVar[int]
        SYMBOLS_FIELD_NUMBER: _ClassVar[int]
        ENABLED_FIELD_NUMBER: _ClassVar[int]
        ANNUAL_FIELD_NUMBER: _ClassVar[int]
        DATE_STR_FIELD_NUMBER: _ClassVar[int]
        INDEX_FIELD_NUMBER: _ClassVar[int]
        name: str
        date: int
        full_day: bool
        start_time: int
        end_time: int
        symbols: _containers.RepeatedScalarFieldContainer[str]
        enabled: bool
        annual: bool
        date_str: str
        index: int
        def __init__(self, name: _Optional[str] = ..., date: _Optional[int] = ..., full_day: bool = ..., start_time: _Optional[int] = ..., end_time: _Optional[int] = ..., symbols: _Optional[_Iterable[str]] = ..., enabled: bool = ..., annual: bool = ..., date_str: _Optional[str] = ..., index: _Optional[int] = ...) -> None: ...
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
    __slots__ = ("name", "start_date", "end_date", "full_day", "start_time", "end_time", "symbols", "enabled", "annual")
    NAME_FIELD_NUMBER: _ClassVar[int]
    START_DATE_FIELD_NUMBER: _ClassVar[int]
    END_DATE_FIELD_NUMBER: _ClassVar[int]
    FULL_DAY_FIELD_NUMBER: _ClassVar[int]
    START_TIME_FIELD_NUMBER: _ClassVar[int]
    END_TIME_FIELD_NUMBER: _ClassVar[int]
    SYMBOLS_FIELD_NUMBER: _ClassVar[int]
    ENABLED_FIELD_NUMBER: _ClassVar[int]
    ANNUAL_FIELD_NUMBER: _ClassVar[int]
    name: str
    start_date: str
    end_date: str
    full_day: bool
    start_time: int
    end_time: int
    symbols: _containers.RepeatedScalarFieldContainer[str]
    enabled: bool
    annual: bool
    def __init__(self, name: _Optional[str] = ..., start_date: _Optional[str] = ..., end_date: _Optional[str] = ..., full_day: bool = ..., start_time: _Optional[int] = ..., end_time: _Optional[int] = ..., symbols: _Optional[_Iterable[str]] = ..., enabled: bool = ..., annual: bool = ...) -> None: ...

class AddHolidayResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "created_count")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    CREATED_COUNT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    created_count: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., created_count: _Optional[int] = ...) -> None: ...

class DeleteHolidayRequest(_message.Message):
    __slots__ = ("holiday_id",)
    HOLIDAY_ID_FIELD_NUMBER: _ClassVar[int]
    holiday_id: str
    def __init__(self, holiday_id: _Optional[str] = ...) -> None: ...

class DeleteHolidayResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "deleted_count")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    DELETED_COUNT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    deleted_count: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., deleted_count: _Optional[int] = ...) -> None: ...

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
        __slots__ = ("name", "action", "type", "enabled")
        NAME_FIELD_NUMBER: _ClassVar[int]
        ACTION_FIELD_NUMBER: _ClassVar[int]
        TYPE_FIELD_NUMBER: _ClassVar[int]
        ENABLED_FIELD_NUMBER: _ClassVar[int]
        name: str
        action: str
        type: str
        enabled: bool
        def __init__(self, name: _Optional[str] = ..., action: _Optional[str] = ..., type: _Optional[str] = ..., enabled: bool = ...) -> None: ...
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
    __slots__ = ("route_name", "enabled")
    ROUTE_NAME_FIELD_NUMBER: _ClassVar[int]
    ENABLED_FIELD_NUMBER: _ClassVar[int]
    route_name: str
    enabled: bool
    def __init__(self, route_name: _Optional[str] = ..., enabled: bool = ...) -> None: ...

class UpdateRouteResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class GetFeedersRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetFeedersResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("feeders",)
        FEEDERS_FIELD_NUMBER: _ClassVar[int]
        feeders: _containers.RepeatedCompositeFieldContainer[GetFeedersResponse.Feeder]
        def __init__(self, feeders: _Optional[_Iterable[_Union[GetFeedersResponse.Feeder, _Mapping]]] = ...) -> None: ...
    class Feeder(_message.Message):
        __slots__ = ("name", "module", "server", "connected")
        NAME_FIELD_NUMBER: _ClassVar[int]
        MODULE_FIELD_NUMBER: _ClassVar[int]
        SERVER_FIELD_NUMBER: _ClassVar[int]
        CONNECTED_FIELD_NUMBER: _ClassVar[int]
        name: str
        module: str
        server: str
        connected: bool
        def __init__(self, name: _Optional[str] = ..., module: _Optional[str] = ..., server: _Optional[str] = ..., connected: bool = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetFeedersResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetFeedersResponse.Result, _Mapping]] = ...) -> None: ...
