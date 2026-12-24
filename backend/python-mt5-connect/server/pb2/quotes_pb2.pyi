import common_pb2 as _common_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetTicksRequest(_message.Message):
    __slots__ = ("symbol", "from_time", "to_time", "limit", "raw")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    FROM_TIME_FIELD_NUMBER: _ClassVar[int]
    TO_TIME_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    RAW_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    from_time: int
    to_time: int
    limit: int
    raw: bool
    def __init__(self, symbol: _Optional[str] = ..., from_time: _Optional[int] = ..., to_time: _Optional[int] = ..., limit: _Optional[int] = ..., raw: bool = ...) -> None: ...

class GetTicksResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("data",)
        DATA_FIELD_NUMBER: _ClassVar[int]
        data: _containers.RepeatedCompositeFieldContainer[_common_pb2.MTTickShort]
        def __init__(self, data: _Optional[_Iterable[_Union[_common_pb2.MTTickShort, _Mapping]]] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetTicksResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetTicksResponse.Result, _Mapping]] = ...) -> None: ...

class GetChartBarsRequest(_message.Message):
    __slots__ = ("symbol", "timeframe", "from_time", "to_time", "limit")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    TIMEFRAME_FIELD_NUMBER: _ClassVar[int]
    FROM_TIME_FIELD_NUMBER: _ClassVar[int]
    TO_TIME_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    timeframe: str
    from_time: int
    to_time: int
    limit: int
    def __init__(self, symbol: _Optional[str] = ..., timeframe: _Optional[str] = ..., from_time: _Optional[int] = ..., to_time: _Optional[int] = ..., limit: _Optional[int] = ...) -> None: ...

class GetChartBarsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("bars",)
        BARS_FIELD_NUMBER: _ClassVar[int]
        bars: _containers.RepeatedCompositeFieldContainer[GetChartBarsResponse.ChartBar]
        def __init__(self, bars: _Optional[_Iterable[_Union[GetChartBarsResponse.ChartBar, _Mapping]]] = ...) -> None: ...
    class ChartBar(_message.Message):
        __slots__ = ("time", "open", "high", "low", "close", "volume")
        TIME_FIELD_NUMBER: _ClassVar[int]
        OPEN_FIELD_NUMBER: _ClassVar[int]
        HIGH_FIELD_NUMBER: _ClassVar[int]
        LOW_FIELD_NUMBER: _ClassVar[int]
        CLOSE_FIELD_NUMBER: _ClassVar[int]
        VOLUME_FIELD_NUMBER: _ClassVar[int]
        time: int
        open: float
        high: float
        low: float
        close: float
        volume: int
        def __init__(self, time: _Optional[int] = ..., open: _Optional[float] = ..., high: _Optional[float] = ..., low: _Optional[float] = ..., close: _Optional[float] = ..., volume: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetChartBarsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetChartBarsResponse.Result, _Mapping]] = ...) -> None: ...

class GetHistoryBarsRequest(_message.Message):
    __slots__ = ("symbol", "timeframe", "from_time", "to_time")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    TIMEFRAME_FIELD_NUMBER: _ClassVar[int]
    FROM_TIME_FIELD_NUMBER: _ClassVar[int]
    TO_TIME_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    timeframe: str
    from_time: int
    to_time: int
    def __init__(self, symbol: _Optional[str] = ..., timeframe: _Optional[str] = ..., from_time: _Optional[int] = ..., to_time: _Optional[int] = ...) -> None: ...

class GetHistoryBarsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("bars",)
        BARS_FIELD_NUMBER: _ClassVar[int]
        bars: _containers.RepeatedCompositeFieldContainer[GetHistoryBarsResponse.HistoryChartBar]
        def __init__(self, bars: _Optional[_Iterable[_Union[GetHistoryBarsResponse.HistoryChartBar, _Mapping]]] = ...) -> None: ...
    class HistoryChartBar(_message.Message):
        __slots__ = ("time", "open", "high", "low", "close", "volume", "tick_volume", "spread")
        TIME_FIELD_NUMBER: _ClassVar[int]
        OPEN_FIELD_NUMBER: _ClassVar[int]
        HIGH_FIELD_NUMBER: _ClassVar[int]
        LOW_FIELD_NUMBER: _ClassVar[int]
        CLOSE_FIELD_NUMBER: _ClassVar[int]
        VOLUME_FIELD_NUMBER: _ClassVar[int]
        TICK_VOLUME_FIELD_NUMBER: _ClassVar[int]
        SPREAD_FIELD_NUMBER: _ClassVar[int]
        time: int
        open: float
        high: float
        low: float
        close: float
        volume: int
        tick_volume: int
        spread: int
        def __init__(self, time: _Optional[int] = ..., open: _Optional[float] = ..., high: _Optional[float] = ..., low: _Optional[float] = ..., close: _Optional[float] = ..., volume: _Optional[int] = ..., tick_volume: _Optional[int] = ..., spread: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetHistoryBarsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetHistoryBarsResponse.Result, _Mapping]] = ...) -> None: ...

class GetLatestQuoteRequest(_message.Message):
    __slots__ = ("symbol",)
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    def __init__(self, symbol: _Optional[str] = ...) -> None: ...

class GetLatestQuoteResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.Quote
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.Quote, _Mapping]] = ...) -> None: ...

class GetLatestQuotesRequest(_message.Message):
    __slots__ = ("symbols",)
    SYMBOLS_FIELD_NUMBER: _ClassVar[int]
    symbols: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, symbols: _Optional[_Iterable[str]] = ...) -> None: ...

class GetLatestQuotesResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("data",)
        DATA_FIELD_NUMBER: _ClassVar[int]
        data: _containers.RepeatedCompositeFieldContainer[_common_pb2.Quote]
        def __init__(self, data: _Optional[_Iterable[_Union[_common_pb2.Quote, _Mapping]]] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetLatestQuotesResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetLatestQuotesResponse.Result, _Mapping]] = ...) -> None: ...

class GetTickStatRequest(_message.Message):
    __slots__ = ("symbol",)
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    def __init__(self, symbol: _Optional[str] = ...) -> None: ...

class GetTickStatResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.MTTickStat
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.MTTickStat, _Mapping]] = ...) -> None: ...
