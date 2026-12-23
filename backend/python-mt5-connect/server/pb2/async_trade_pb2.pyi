import trade_pb2 as _trade_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class BatchClosePositionsRequest(_message.Message):
    __slots__ = ("login", "positions", "volume")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    POSITIONS_FIELD_NUMBER: _ClassVar[int]
    VOLUME_FIELD_NUMBER: _ClassVar[int]
    login: int
    positions: _containers.RepeatedScalarFieldContainer[int]
    volume: float
    def __init__(self, login: _Optional[int] = ..., positions: _Optional[_Iterable[int]] = ..., volume: _Optional[float] = ...) -> None: ...

class BatchClosePositionsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("results",)
        RESULTS_FIELD_NUMBER: _ClassVar[int]
        results: _containers.RepeatedCompositeFieldContainer[BatchClosePositionsResponse.CloseResult]
        def __init__(self, results: _Optional[_Iterable[_Union[BatchClosePositionsResponse.CloseResult, _Mapping]]] = ...) -> None: ...
    class CloseResult(_message.Message):
        __slots__ = ("position", "success", "error", "profit", "deal_id", "profit_confirmed")
        POSITION_FIELD_NUMBER: _ClassVar[int]
        SUCCESS_FIELD_NUMBER: _ClassVar[int]
        ERROR_FIELD_NUMBER: _ClassVar[int]
        PROFIT_FIELD_NUMBER: _ClassVar[int]
        DEAL_ID_FIELD_NUMBER: _ClassVar[int]
        PROFIT_CONFIRMED_FIELD_NUMBER: _ClassVar[int]
        position: int
        success: bool
        error: str
        profit: float
        deal_id: int
        profit_confirmed: bool
        def __init__(self, position: _Optional[int] = ..., success: bool = ..., error: _Optional[str] = ..., profit: _Optional[float] = ..., deal_id: _Optional[int] = ..., profit_confirmed: bool = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: BatchClosePositionsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[BatchClosePositionsResponse.Result, _Mapping]] = ...) -> None: ...

class BatchSendOrdersRequest(_message.Message):
    __slots__ = ("orders",)
    ORDERS_FIELD_NUMBER: _ClassVar[int]
    orders: _containers.RepeatedCompositeFieldContainer[_trade_pb2.SendOrderRequest]
    def __init__(self, orders: _Optional[_Iterable[_Union[_trade_pb2.SendOrderRequest, _Mapping]]] = ...) -> None: ...

class BatchSendOrdersResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("results",)
        RESULTS_FIELD_NUMBER: _ClassVar[int]
        results: _containers.RepeatedCompositeFieldContainer[BatchSendOrdersResponse.OrderResult]
        def __init__(self, results: _Optional[_Iterable[_Union[BatchSendOrdersResponse.OrderResult, _Mapping]]] = ...) -> None: ...
    class OrderResult(_message.Message):
        __slots__ = ("order_id", "success", "error")
        ORDER_ID_FIELD_NUMBER: _ClassVar[int]
        SUCCESS_FIELD_NUMBER: _ClassVar[int]
        ERROR_FIELD_NUMBER: _ClassVar[int]
        order_id: int
        success: bool
        error: str
        def __init__(self, order_id: _Optional[int] = ..., success: bool = ..., error: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: BatchSendOrdersResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[BatchSendOrdersResponse.Result, _Mapping]] = ...) -> None: ...

class BatchDeleteOrdersRequest(_message.Message):
    __slots__ = ("order_ids",)
    ORDER_IDS_FIELD_NUMBER: _ClassVar[int]
    order_ids: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, order_ids: _Optional[_Iterable[int]] = ...) -> None: ...

class BatchDeleteOrdersResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("results",)
        RESULTS_FIELD_NUMBER: _ClassVar[int]
        results: _containers.RepeatedCompositeFieldContainer[BatchDeleteOrdersResponse.DeleteResult]
        def __init__(self, results: _Optional[_Iterable[_Union[BatchDeleteOrdersResponse.DeleteResult, _Mapping]]] = ...) -> None: ...
    class DeleteResult(_message.Message):
        __slots__ = ("order_id", "success", "error")
        ORDER_ID_FIELD_NUMBER: _ClassVar[int]
        SUCCESS_FIELD_NUMBER: _ClassVar[int]
        ERROR_FIELD_NUMBER: _ClassVar[int]
        order_id: int
        success: bool
        error: str
        def __init__(self, order_id: _Optional[int] = ..., success: bool = ..., error: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: BatchDeleteOrdersResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[BatchDeleteOrdersResponse.Result, _Mapping]] = ...) -> None: ...

class CopyTradeRequest(_message.Message):
    __slots__ = ("master_login", "follower_logins", "symbol", "volume_multiplier", "direction", "master_position", "lots")
    MASTER_LOGIN_FIELD_NUMBER: _ClassVar[int]
    FOLLOWER_LOGINS_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    VOLUME_MULTIPLIER_FIELD_NUMBER: _ClassVar[int]
    DIRECTION_FIELD_NUMBER: _ClassVar[int]
    MASTER_POSITION_FIELD_NUMBER: _ClassVar[int]
    LOTS_FIELD_NUMBER: _ClassVar[int]
    master_login: int
    follower_logins: _containers.RepeatedScalarFieldContainer[int]
    symbol: str
    volume_multiplier: float
    direction: str
    master_position: int
    lots: float
    def __init__(self, master_login: _Optional[int] = ..., follower_logins: _Optional[_Iterable[int]] = ..., symbol: _Optional[str] = ..., volume_multiplier: _Optional[float] = ..., direction: _Optional[str] = ..., master_position: _Optional[int] = ..., lots: _Optional[float] = ...) -> None: ...

class CopyCloseRequest(_message.Message):
    __slots__ = ("master_login", "follower_logins", "master_position", "lots")
    MASTER_LOGIN_FIELD_NUMBER: _ClassVar[int]
    FOLLOWER_LOGINS_FIELD_NUMBER: _ClassVar[int]
    MASTER_POSITION_FIELD_NUMBER: _ClassVar[int]
    LOTS_FIELD_NUMBER: _ClassVar[int]
    master_login: int
    follower_logins: _containers.RepeatedScalarFieldContainer[int]
    master_position: int
    lots: float
    def __init__(self, master_login: _Optional[int] = ..., follower_logins: _Optional[_Iterable[int]] = ..., master_position: _Optional[int] = ..., lots: _Optional[float] = ...) -> None: ...

class CopyTradeResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("results",)
        RESULTS_FIELD_NUMBER: _ClassVar[int]
        results: _containers.RepeatedCompositeFieldContainer[CopyTradeResponse.CopyResult]
        def __init__(self, results: _Optional[_Iterable[_Union[CopyTradeResponse.CopyResult, _Mapping]]] = ...) -> None: ...
    class CopyResult(_message.Message):
        __slots__ = ("follower_login", "order_id", "success", "error")
        FOLLOWER_LOGIN_FIELD_NUMBER: _ClassVar[int]
        ORDER_ID_FIELD_NUMBER: _ClassVar[int]
        SUCCESS_FIELD_NUMBER: _ClassVar[int]
        ERROR_FIELD_NUMBER: _ClassVar[int]
        follower_login: int
        order_id: int
        success: bool
        error: str
        def __init__(self, follower_login: _Optional[int] = ..., order_id: _Optional[int] = ..., success: bool = ..., error: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: CopyTradeResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[CopyTradeResponse.Result, _Mapping]] = ...) -> None: ...
