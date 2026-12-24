import trade_pb2 as _trade_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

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
        __slots__ = ("order_ticket", "deal_ticket", "success", "error")
        ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
        DEAL_TICKET_FIELD_NUMBER: _ClassVar[int]
        SUCCESS_FIELD_NUMBER: _ClassVar[int]
        ERROR_FIELD_NUMBER: _ClassVar[int]
        order_ticket: int
        deal_ticket: int
        success: bool
        error: str
        def __init__(self, order_ticket: _Optional[int] = ..., deal_ticket: _Optional[int] = ..., success: bool = ..., error: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: BatchSendOrdersResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[BatchSendOrdersResponse.Result, _Mapping]] = ...) -> None: ...

class BatchCancelOrdersRequest(_message.Message):
    __slots__ = ("login", "order_tickets")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    ORDER_TICKETS_FIELD_NUMBER: _ClassVar[int]
    login: int
    order_tickets: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, login: _Optional[int] = ..., order_tickets: _Optional[_Iterable[int]] = ...) -> None: ...

class BatchCancelOrdersResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("results",)
        RESULTS_FIELD_NUMBER: _ClassVar[int]
        results: _containers.RepeatedCompositeFieldContainer[BatchCancelOrdersResponse.CancelResult]
        def __init__(self, results: _Optional[_Iterable[_Union[BatchCancelOrdersResponse.CancelResult, _Mapping]]] = ...) -> None: ...
    class CancelResult(_message.Message):
        __slots__ = ("order_ticket", "success", "error")
        ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
        SUCCESS_FIELD_NUMBER: _ClassVar[int]
        ERROR_FIELD_NUMBER: _ClassVar[int]
        order_ticket: int
        success: bool
        error: str
        def __init__(self, order_ticket: _Optional[int] = ..., success: bool = ..., error: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: BatchCancelOrdersResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[BatchCancelOrdersResponse.Result, _Mapping]] = ...) -> None: ...

class BatchClosePositionsRequest(_message.Message):
    __slots__ = ("login", "position_tickets", "volume_lots")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    POSITION_TICKETS_FIELD_NUMBER: _ClassVar[int]
    VOLUME_LOTS_FIELD_NUMBER: _ClassVar[int]
    login: int
    position_tickets: _containers.RepeatedScalarFieldContainer[int]
    volume_lots: float
    def __init__(self, login: _Optional[int] = ..., position_tickets: _Optional[_Iterable[int]] = ..., volume_lots: _Optional[float] = ...) -> None: ...

class BatchClosePositionsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("results",)
        RESULTS_FIELD_NUMBER: _ClassVar[int]
        results: _containers.RepeatedCompositeFieldContainer[BatchClosePositionsResponse.CloseResult]
        def __init__(self, results: _Optional[_Iterable[_Union[BatchClosePositionsResponse.CloseResult, _Mapping]]] = ...) -> None: ...
    class CloseResult(_message.Message):
        __slots__ = ("position_ticket", "deal_ticket", "success", "error", "profit", "profit_confirmed")
        POSITION_TICKET_FIELD_NUMBER: _ClassVar[int]
        DEAL_TICKET_FIELD_NUMBER: _ClassVar[int]
        SUCCESS_FIELD_NUMBER: _ClassVar[int]
        ERROR_FIELD_NUMBER: _ClassVar[int]
        PROFIT_FIELD_NUMBER: _ClassVar[int]
        PROFIT_CONFIRMED_FIELD_NUMBER: _ClassVar[int]
        position_ticket: int
        deal_ticket: int
        success: bool
        error: str
        profit: float
        profit_confirmed: bool
        def __init__(self, position_ticket: _Optional[int] = ..., deal_ticket: _Optional[int] = ..., success: bool = ..., error: _Optional[str] = ..., profit: _Optional[float] = ..., profit_confirmed: bool = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: BatchClosePositionsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[BatchClosePositionsResponse.Result, _Mapping]] = ...) -> None: ...

class CopyTradeRequest(_message.Message):
    __slots__ = ("master_login", "follower_logins", "symbol", "volume_multiplier", "direction", "master_position_ticket", "fixed_volume_lots")
    MASTER_LOGIN_FIELD_NUMBER: _ClassVar[int]
    FOLLOWER_LOGINS_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    VOLUME_MULTIPLIER_FIELD_NUMBER: _ClassVar[int]
    DIRECTION_FIELD_NUMBER: _ClassVar[int]
    MASTER_POSITION_TICKET_FIELD_NUMBER: _ClassVar[int]
    FIXED_VOLUME_LOTS_FIELD_NUMBER: _ClassVar[int]
    master_login: int
    follower_logins: _containers.RepeatedScalarFieldContainer[int]
    symbol: str
    volume_multiplier: float
    direction: str
    master_position_ticket: int
    fixed_volume_lots: float
    def __init__(self, master_login: _Optional[int] = ..., follower_logins: _Optional[_Iterable[int]] = ..., symbol: _Optional[str] = ..., volume_multiplier: _Optional[float] = ..., direction: _Optional[str] = ..., master_position_ticket: _Optional[int] = ..., fixed_volume_lots: _Optional[float] = ...) -> None: ...

class CopyCloseRequest(_message.Message):
    __slots__ = ("master_login", "follower_logins", "master_position_ticket", "volume_lots")
    MASTER_LOGIN_FIELD_NUMBER: _ClassVar[int]
    FOLLOWER_LOGINS_FIELD_NUMBER: _ClassVar[int]
    MASTER_POSITION_TICKET_FIELD_NUMBER: _ClassVar[int]
    VOLUME_LOTS_FIELD_NUMBER: _ClassVar[int]
    master_login: int
    follower_logins: _containers.RepeatedScalarFieldContainer[int]
    master_position_ticket: int
    volume_lots: float
    def __init__(self, master_login: _Optional[int] = ..., follower_logins: _Optional[_Iterable[int]] = ..., master_position_ticket: _Optional[int] = ..., volume_lots: _Optional[float] = ...) -> None: ...

class CopyTradeResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("results",)
        RESULTS_FIELD_NUMBER: _ClassVar[int]
        results: _containers.RepeatedCompositeFieldContainer[CopyTradeResponse.CopyResult]
        def __init__(self, results: _Optional[_Iterable[_Union[CopyTradeResponse.CopyResult, _Mapping]]] = ...) -> None: ...
    class CopyResult(_message.Message):
        __slots__ = ("follower_login", "order_ticket", "success", "error")
        FOLLOWER_LOGIN_FIELD_NUMBER: _ClassVar[int]
        ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
        SUCCESS_FIELD_NUMBER: _ClassVar[int]
        ERROR_FIELD_NUMBER: _ClassVar[int]
        follower_login: int
        order_ticket: int
        success: bool
        error: str
        def __init__(self, follower_login: _Optional[int] = ..., order_ticket: _Optional[int] = ..., success: bool = ..., error: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: CopyTradeResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[CopyTradeResponse.Result, _Mapping]] = ...) -> None: ...
